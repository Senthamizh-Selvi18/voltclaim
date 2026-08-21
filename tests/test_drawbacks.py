"""
Tests for the drawback-resolution features added in this session:
  - Privacy: phone number masking on the public report list
  - Planned maintenance exclusion ("what if it's for maintenance?")
  - Retroactive reporting ("if I wasn't home, how do I report it?")
  - CANCEL (false-call self-correction)
  - STOP/START (privacy opt-out)
  - CONN (household linking, stops double-claiming and self-corroboration)
  - Idempotency (retried Twilio webhook doesn't double-process)
  - Area-wide notification on a grid-confirmed outage
"""

import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_drawbacks.db")
os.environ.setdefault("ENABLE_TWILIO_SMS", "false")
os.environ.setdefault("ENABLE_RATE_LIMITING", "false")
os.environ.setdefault("ADMIN_API_KEY", "test-admin-key-not-for-real-use")
os.environ.setdefault("MIN_CORROBORATING_REPORTS", "2")
os.environ.setdefault("CORROBORATION_WINDOW_HOURS", "3")
os.environ.setdefault("REOPEN_COOLDOWN_MINUTES", "30")
os.environ.setdefault("MIN_MAINTENANCE_NOTICE_HOURS", "24")
os.environ.setdefault("MAX_RETROACTIVE_HOURS", "72")

import itertools
_sid = itertools.count(1)

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient

from app.main import app
from app.database import Base, engine, SessionLocal
from app.models import Report, ConsumerProfile, Channel, DetectionSource, FaultType, AreaType, OutageEvent, OutageSource

ADMIN_HEADERS = {"X-API-Key": os.environ["ADMIN_API_KEY"]}


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


def _sms(client, From, Body):
    return client.post("/webhooks/twilio/sms", data={"From": From, "Body": Body, "MessageSid": f"SM_dbtest_{next(_sid)}"})


# ---------------------------------------------------------------------------
# Privacy: phone number masking
# ---------------------------------------------------------------------------
def test_report_list_masks_phone_number_by_default():
    with TestClient(app) as client:
        client.post("/api/reports", json={
            "phoneNumber": "+919812370001", "channel": "app", "detectionSource": "manual",
            "faultType": "individual", "areaType": "corporation", "areaCode": "CHN-COR-14",
            "outageStart": "2026-08-08T10:00:00",
        })
        reports = client.get("/api/reports").json()
        assert reports[0]["phoneNumber"] != "+919812370001"
        assert reports[0]["phoneNumber"].startswith("+91981")  # prefix still visible
        assert "*" in reports[0]["phoneNumber"]


def test_report_list_shows_full_number_with_admin_key():
    with TestClient(app) as client:
        client.post("/api/reports", json={
            "phoneNumber": "+919812370002", "channel": "app", "detectionSource": "manual",
            "faultType": "individual", "areaType": "corporation", "areaCode": "CHN-COR-14",
            "outageStart": "2026-08-08T10:00:00",
        })
        reports = client.get("/api/reports", headers=ADMIN_HEADERS).json()
        assert reports[0]["phoneNumber"] == "+919812370002"


# ---------------------------------------------------------------------------
# Planned maintenance exclusion
# ---------------------------------------------------------------------------
def test_maintenance_window_with_proper_notice_excludes_compensation():
    with TestClient(app) as client:
        announced_at = datetime.utcnow() - timedelta(hours=48)  # announced 48h ago
        start = datetime.utcnow() - timedelta(hours=5)
        end = datetime.utcnow() - timedelta(hours=1)

        db = SessionLocal()
        from app.models import PlannedMaintenance
        db.add(PlannedMaintenance(
            area_type=AreaType.corporation, area_code="CHN-COR-14",
            start_time=start, end_time=end, announced_at=announced_at,
            reason="Transformer upgrade",
        ))
        db.commit()
        db.close()

        r = client.post("/api/reports", json={
            "phoneNumber": "+919812370010", "channel": "app", "detectionSource": "manual",
            "faultType": "individual", "areaType": "corporation", "areaCode": "CHN-COR-14",
            "outageStart": start.isoformat(),
        })
        rid = r.json()["id"]
        r = client.patch(f"/api/reports/{rid}/close", json={"outageEnd": end.isoformat()})
        body = r.json()
        assert body["compensationAmount"] == 0
        assert body["excludedReason"] is not None
        assert "maintenance" in body["excludedReason"].lower()
        assert body["needsManualReview"] is False  # deterministic exclusion, not a review case
        assert body["status"] == "calculated"  # never auto-filed, nothing to file


def test_maintenance_window_with_insufficient_notice_does_not_exclude():
    with TestClient(app) as client:
        # Announced only 2 hours before it started -- below the 24h minimum
        announced_at = datetime.utcnow() - timedelta(hours=6)
        start = datetime.utcnow() - timedelta(hours=4)
        end = datetime.utcnow() - timedelta(hours=1)

        db = SessionLocal()
        from app.models import PlannedMaintenance
        db.add(PlannedMaintenance(
            area_type=AreaType.corporation, area_code="CHN-COR-14",
            start_time=start, end_time=end, announced_at=announced_at,
        ))
        db.commit()
        db.close()

        r = client.post("/api/reports", json={
            "phoneNumber": "+919812370011", "channel": "app", "detectionSource": "manual",
            "faultType": "individual", "areaType": "corporation", "areaCode": "CHN-COR-14",
            "outageStart": start.isoformat(),
        })
        rid = r.json()["id"]
        r = client.patch(f"/api/reports/{rid}/close", json={"outageEnd": end.isoformat()})
        body = r.json()
        # Late-announced maintenance does NOT exempt the DISCOM -- normal
        # compensation calculation applies.
        assert body["excludedReason"] is None


def test_maintenance_endpoint_requires_admin_key_to_create():
    with TestClient(app) as client:
        r = client.post("/api/maintenance", json={
            "areaType": "urban", "areaCode": "CBE-URB-02",
            "startTime": "2026-08-20T00:00:00", "endTime": "2026-08-20T06:00:00",
        })
        assert r.status_code in (401, 403, 503)

        r = client.post("/api/maintenance", json={
            "areaType": "urban", "areaCode": "CBE-URB-02",
            "startTime": "2026-08-20T00:00:00", "endTime": "2026-08-20T06:00:00",
        }, headers=ADMIN_HEADERS)
        assert r.status_code == 201

        r = client.get("/api/maintenance")  # listing is public
        assert r.status_code == 200
        assert len(r.json()) == 1


# ---------------------------------------------------------------------------
# Retroactive reporting ("wasn't home")
# ---------------------------------------------------------------------------
def test_out_with_hours_ago_backdates_outage_start():
    with TestClient(app) as client:
        _sms(client, "+919812370020", "REG URBAN CBE-URB-02")
        before = datetime.utcnow()
        r = _sms(client, "+919812370020", "OUT INDIVIDUAL 6")
        assert r.status_code == 200

        reports = client.get("/api/reports", headers=ADMIN_HEADERS).json()
        report = [x for x in reports if x["phoneNumber"] == "+919812370020"][0]
        outage_start = datetime.fromisoformat(report["outageStart"])
        expected = before - timedelta(hours=6)
        assert abs((outage_start - expected).total_seconds()) < 60  # within a minute of expected


def test_out_hours_ago_and_fault_keyword_are_order_independent():
    with TestClient(app) as client:
        _sms(client, "+919812370021", "REG URBAN CBE-URB-02")
        r = _sms(client, "+919812370021", "OUT 6 INDIVIDUAL")  # reversed order
        assert r.status_code == 200

        reports = client.get("/api/reports", headers=ADMIN_HEADERS).json()
        report = [x for x in reports if x["phoneNumber"] == "+919812370021"][0]
        assert report["faultType"] == "individual"


def test_retroactive_hours_capped_at_max():
    with TestClient(app) as client:
        _sms(client, "+919812370022", "REG URBAN CBE-URB-02")
        r = _sms(client, "+919812370022", "OUT INDIVIDUAL 9999")  # way beyond MAX_RETROACTIVE_HOURS=72
        assert r.status_code == 200

        reports = client.get("/api/reports", headers=ADMIN_HEADERS).json()
        report = [x for x in reports if x["phoneNumber"] == "+919812370022"][0]
        outage_start = datetime.fromisoformat(report["outageStart"])
        hours_back = (datetime.utcnow() - outage_start).total_seconds() / 3600
        assert 71 < hours_back < 73  # capped at 72h, not 9999h


# ---------------------------------------------------------------------------
# CANCEL: false-call self-correction
# ---------------------------------------------------------------------------
def test_cancel_removes_open_report():
    with TestClient(app) as client:
        _sms(client, "+919812370030", "REG URBAN CBE-URB-02")
        _sms(client, "+919812370030", "OUT")

        reports = client.get("/api/reports", headers=ADMIN_HEADERS).json()
        assert len([r for r in reports if r["phoneNumber"] == "+919812370030"]) == 1

        r = _sms(client, "+919812370030", "CANCEL")
        assert r.status_code == 200

        reports = client.get("/api/reports", headers=ADMIN_HEADERS).json()
        assert len([r for r in reports if r["phoneNumber"] == "+919812370030"]) == 0


def test_cancel_with_nothing_open_gives_clear_message():
    with TestClient(app) as client:
        _sms(client, "+919812370031", "REG URBAN CBE-URB-02")
        r = _sms(client, "+919812370031", "CANCEL")
        assert "no" in r.text.lower() or "none" in r.text.lower()


# ---------------------------------------------------------------------------
# STOP / START: privacy opt-out
# ---------------------------------------------------------------------------
def test_stop_blocks_further_reports():
    with TestClient(app) as client:
        _sms(client, "+919812370040", "REG URBAN CBE-URB-02")
        _sms(client, "+919812370040", "STOP")

        r = _sms(client, "+919812370040", "OUT")
        assert "stop" in r.text.lower() or "opt" in r.text.lower() or "start" in r.text.lower()

        reports = client.get("/api/reports", headers=ADMIN_HEADERS).json()
        assert len([r for r in reports if r["phoneNumber"] == "+919812370040"]) == 0


def test_start_reverses_stop():
    with TestClient(app) as client:
        _sms(client, "+919812370041", "REG URBAN CBE-URB-02")
        _sms(client, "+919812370041", "STOP")
        _sms(client, "+919812370041", "START")

        r = _sms(client, "+919812370041", "OUT")
        reports = client.get("/api/reports", headers=ADMIN_HEADERS).json()
        assert len([r for r in reports if r["phoneNumber"] == "+919812370041"]) == 1


# ---------------------------------------------------------------------------
# CONN: household linking -- stops double-claiming and self-corroboration
# ---------------------------------------------------------------------------
def test_conn_links_connection_and_blocks_duplicate_open_report():
    with TestClient(app) as client:
        _sms(client, "+919812370050", "REG URBAN CBE-URB-02")
        _sms(client, "+919812370051", "REG URBAN CBE-URB-02")
        _sms(client, "+919812370050", "CONN ACC12345")
        _sms(client, "+919812370051", "CONN ACC12345")

        _sms(client, "+919812370050", "OUT")  # first family member reports
        r = _sms(client, "+919812370051", "OUT")  # second family member, same connection
        assert "already" in r.text.lower() or "other" in r.text.lower()

        reports = client.get("/api/reports", headers=ADMIN_HEADERS).json()
        household_reports = [r for r in reports if r["phoneNumber"] in ("+919812370050", "+919812370051")]
        assert len(household_reports) == 1  # only ONE report for the shared connection


def test_same_household_numbers_do_not_corroborate_each_other():
    with TestClient(app) as client:
        # Two numbers, SAME connection -- should NOT count as independent
        # peer corroboration of each other.
        _sms(client, "+919812370060", "REG URBAN CBE-URB-02")
        _sms(client, "+919812370061", "REG URBAN CBE-URB-02")
        _sms(client, "+919812370060", "CONN ACC99999")
        _sms(client, "+919812370061", "CONN ACC99999")

        _sms(client, "+919812370060", "OUT INDIVIDUAL")
        r = _sms(client, "+919812370060", "BACK")
        # Only one household reported (the second number was blocked by
        # CONN's duplicate check above) -- should NOT be peer-corroborated
        assert "filed" not in r.text.lower()


# ---------------------------------------------------------------------------
# Idempotency: retried webhook doesn't double-process
# ---------------------------------------------------------------------------
def test_repeated_message_sid_is_not_double_processed():
    with TestClient(app) as client:
        client.post("/webhooks/twilio/sms", data={
            "From": "+919812370070", "Body": "REG URBAN CBE-URB-02", "MessageSid": "SM_fixed_001",
        })
        # Simulate Twilio retrying the EXACT same OUT request (same MessageSid)
        client.post("/webhooks/twilio/sms", data={
            "From": "+919812370070", "Body": "OUT", "MessageSid": "SM_fixed_002",
        })
        r = client.post("/webhooks/twilio/sms", data={
            "From": "+919812370070", "Body": "OUT", "MessageSid": "SM_fixed_002",  # SAME sid again
        })

        reports = client.get("/api/reports", headers=ADMIN_HEADERS).json()
        our_reports = [x for x in reports if x["phoneNumber"] == "+919812370070"]
        assert len(our_reports) == 1  # not two, despite two identical-sid requests


# ---------------------------------------------------------------------------
# Area-wide notification: "if I wasn't home, how will I know?"
# ---------------------------------------------------------------------------
def test_grid_confirmed_outage_notifies_other_registered_consumers(monkeypatch):
    notified = []

    def fake_send_sms(to, body):
        notified.append((to, body))
        return True

    monkeypatch.setattr("app.services.reports_service.send_sms", fake_send_sms)

    with TestClient(app) as client:
        # Two OTHER consumers registered in the same area, neither of whom
        # will report anything themselves (they're not home).
        _sms(client, "+919812370080", "REG URBAN CBE-URB-02")
        _sms(client, "+919812370081", "REG URBAN CBE-URB-02")

        db = SessionLocal()
        db.add(OutageEvent(
            area_type=AreaType.urban, area_code="CBE-URB-02", source=OutageSource.discom_api,
            detected_start=datetime.utcnow() - timedelta(hours=10),
        ))
        db.commit()
        db.close()

        # A third consumer's report matches the grid event -> discom_match
        r = client.post("/api/reports", json={
            "phoneNumber": "+919812370082", "channel": "app", "detectionSource": "manual",
            "faultType": "individual", "areaType": "urban", "areaCode": "CBE-URB-02",
            "outageStart": (datetime.utcnow() - timedelta(hours=10)).isoformat(),
        })
        rid = r.json()["id"]
        client.patch(f"/api/reports/{rid}/close", json={"outageEnd": datetime.utcnow().isoformat()})

        notified_numbers = [n for n, _ in notified]
        assert "+919812370080" in notified_numbers
        assert "+919812370081" in notified_numbers
        assert "+919812370082" not in notified_numbers  # the reporter isn't notified about their own report
