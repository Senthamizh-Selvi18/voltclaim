"""
Tests for the trust/verification system: automatic filing for
DISCOM-matched or peer-corroborated reports, manual-review-only for
unverified single reports, plausibility checks, and the cooldown
anti-abuse throttle.
"""

import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_verification.db")
os.environ.setdefault("ENABLE_TWILIO_SMS", "false")
os.environ.setdefault("ENABLE_RATE_LIMITING", "false")
os.environ.setdefault("ADMIN_API_KEY", "test-admin-key-not-for-real-use")
os.environ.setdefault("MIN_CORROBORATING_REPORTS", "2")
os.environ.setdefault("CORROBORATION_WINDOW_HOURS", "3")
os.environ.setdefault("REOPEN_COOLDOWN_MINUTES", "30")
os.environ.setdefault("MIN_PLAUSIBLE_OUTAGE_MINUTES", "5")

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient

from app.main import app
from app.database import Base, engine, SessionLocal
from app.models import Report, OutageEvent, OutageSource, Channel, DetectionSource, FaultType, AreaType, ReportStatus

import itertools
_sms_sid_counter = itertools.count(1)


ADMIN_HEADERS = {"X-API-Key": os.environ["ADMIN_API_KEY"]}


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


# ---------------------------------------------------------------------------
# Single unverified report -> stays "calculated", NOT auto-filed
# ---------------------------------------------------------------------------
def test_single_unverified_report_is_not_auto_filed():
    with TestClient(app) as client:
        r = client.post("/api/reports", json={
            "phoneNumber": "+919812360001", "channel": "app", "detectionSource": "manual",
            "faultType": "individual", "areaType": "corporation", "areaCode": "CHN-COR-14",
            "outageStart": "2026-08-08T10:00:00",
        })
        rid = r.json()["id"]

        r = client.patch(f"/api/reports/{rid}/close", json={"outageEnd": "2026-08-08T15:00:00"})
        body = r.json()
        assert body["status"] == "calculated"  # NOT auto-filed
        assert body["verified"] is False
        assert body["verificationMethod"] == "unverified"
        assert body["claimReferenceNumber"] is None

        # But a human can still manually file it -- the review path still works
        r = client.post(f"/api/reports/{rid}/file", headers=ADMIN_HEADERS)
        assert r.status_code == 200
        assert r.json()["status"] == "filed"


# ---------------------------------------------------------------------------
# DISCOM/smart-meter match -> auto-filed immediately on close
# ---------------------------------------------------------------------------
def test_discom_matched_report_is_auto_filed():
    db = SessionLocal()
    db.add(OutageEvent(
        area_type=AreaType.urban, area_code="CBE-URB-02", source=OutageSource.discom_api,
        detected_start=datetime(2026, 8, 8, 9, 0, 0),
    ))
    db.commit()
    db.close()

    with TestClient(app) as client:
        r = client.post("/api/reports", json={
            "phoneNumber": "+919812360002", "channel": "sms", "detectionSource": "manual",
            "faultType": "individual", "areaType": "urban", "areaCode": "CBE-URB-02",
            "outageStart": "2026-08-08T10:00:00",
        })
        assert r.json()["detectionSource"] == "auto"  # matched at creation time (Week 2 behavior)
        rid = r.json()["id"]

        r = client.patch(f"/api/reports/{rid}/close", json={"outageEnd": "2026-08-09T01:00:00"})  # 15h, exceeds urban/individual's 9h standard
        body = r.json()
        assert body["status"] == "filed"  # auto-filed, no admin action needed
        assert body["verified"] is True
        assert body["verificationMethod"] == "discom_match"
        assert body["claimReferenceNumber"] is not None
        assert body["claimReferenceNumber"].startswith("VC-")
        assert body["compensationAmount"] > 0


# ---------------------------------------------------------------------------
# Peer corroboration -> auto-filed once enough distinct numbers agree
# ---------------------------------------------------------------------------
def test_peer_corroboration_triggers_auto_filing():
    with TestClient(app) as client:
        # Two OTHER phone numbers report the same area/time first
        for i in range(2):
            client.post("/api/reports", json={
                "phoneNumber": f"+91981236001{i}", "channel": "app", "detectionSource": "manual",
                "faultType": "individual", "areaType": "municipality", "areaCode": "MDU-MUN-07",
                "outageStart": "2026-08-08T10:30:00",
            })

        # This report should now be corroborated by those 2 others
        r = client.post("/api/reports", json={
            "phoneNumber": "+919812360020", "channel": "app", "detectionSource": "manual",
            "faultType": "individual", "areaType": "municipality", "areaCode": "MDU-MUN-07",
            "outageStart": "2026-08-08T10:00:00",
        })
        rid = r.json()["id"]

        r = client.patch(f"/api/reports/{rid}/close", json={"outageEnd": "2026-08-09T04:00:00"})  # 18h, exceeds municipality/individual's 12h standard
        body = r.json()
        assert body["verified"] is True
        assert body["verificationMethod"] == "peer_corroboration"
        assert body["status"] == "filed"
        assert body["compensationAmount"] > 0


def test_single_report_with_only_one_corroborator_is_not_enough():
    with TestClient(app) as client:
        # Only ONE other number reports nearby -- below MIN_CORROBORATING_REPORTS=2
        client.post("/api/reports", json={
            "phoneNumber": "+919812360030", "channel": "app", "detectionSource": "manual",
            "faultType": "individual", "areaType": "rural", "areaCode": "TNJ-RUR-03",
            "outageStart": "2026-08-08T10:30:00",
        })

        r = client.post("/api/reports", json={
            "phoneNumber": "+919812360031", "channel": "app", "detectionSource": "manual",
            "faultType": "individual", "areaType": "rural", "areaCode": "TNJ-RUR-03",
            "outageStart": "2026-08-08T10:00:00",
        })
        rid = r.json()["id"]

        r = client.patch(f"/api/reports/{rid}/close", json={"outageEnd": "2026-08-08T15:00:00"})
        body = r.json()
        assert body["verified"] is False
        assert body["status"] == "calculated"


def test_corroboration_outside_time_window_does_not_count():
    with TestClient(app) as client:
        # Two other reports, but 10 hours away -- outside the 3-hour window
        for i in range(2):
            client.post("/api/reports", json={
                "phoneNumber": f"+91981236004{i}", "channel": "app", "detectionSource": "manual",
                "faultType": "individual", "areaType": "corporation", "areaCode": "CHN-COR-14",
                "outageStart": "2026-08-08T22:00:00",  # 10 hours later
            })

        r = client.post("/api/reports", json={
            "phoneNumber": "+919812360050", "channel": "app", "detectionSource": "manual",
            "faultType": "individual", "areaType": "corporation", "areaCode": "CHN-COR-14",
            "outageStart": "2026-08-08T10:00:00",
        })
        rid = r.json()["id"]

        r = client.patch(f"/api/reports/{rid}/close", json={"outageEnd": "2026-08-08T15:00:00"})
        assert r.json()["verified"] is False


# ---------------------------------------------------------------------------
# Implausible duration -> never verified, even with corroboration
# ---------------------------------------------------------------------------
def test_implausibly_short_duration_is_never_verified():
    db = SessionLocal()
    db.add(OutageEvent(
        area_type=AreaType.corporation, area_code="CHN-COR-14", source=OutageSource.discom_api,
        detected_start=datetime(2026, 8, 8, 9, 59, 0),
    ))
    db.commit()
    db.close()

    with TestClient(app) as client:
        r = client.post("/api/reports", json={
            "phoneNumber": "+919812360060", "channel": "app", "detectionSource": "manual",
            "faultType": "individual", "areaType": "corporation", "areaCode": "CHN-COR-14",
            "outageStart": "2026-08-08T10:00:00",
        })
        rid = r.json()["id"]

        # 30-second "outage" -- implausible even though it matched a real DISCOM event
        r = client.patch(f"/api/reports/{rid}/close", json={"outageEnd": "2026-08-08T10:00:30"})
        body = r.json()
        assert body["verified"] is False
        assert body["verificationMethod"] == "implausible_duration"
        assert body["status"] == "calculated"


# ---------------------------------------------------------------------------
# Cooldown: rapid open/close abuse is throttled
# ---------------------------------------------------------------------------
def test_cooldown_blocks_rapid_reopening():
    now = datetime.utcnow()
    with TestClient(app) as client:
        r = client.post("/api/reports", json={
            "phoneNumber": "+919812360070", "channel": "app", "detectionSource": "manual",
            "faultType": "individual", "areaType": "corporation", "areaCode": "CHN-COR-14",
            "outageStart": (now - timedelta(hours=1)).isoformat(),
        })
        rid = r.json()["id"]
        # Close it just now -- so a fresh reopen attempt is genuinely "too soon"
        client.patch(f"/api/reports/{rid}/close", json={"outageEnd": now.isoformat()})

        # Immediately try to open another one -- should be blocked (429)
        r = client.post("/api/reports", json={
            "phoneNumber": "+919812360070", "channel": "app", "detectionSource": "manual",
            "faultType": "individual", "areaType": "corporation", "areaCode": "CHN-COR-14",
            "outageStart": now.isoformat(),
        })
        assert r.status_code == 429


def test_cooldown_via_sms_gives_clear_message():
    with TestClient(app) as client:
        client.post("/webhooks/twilio/sms", data={"From": "+919812360080", "Body": "REG URBAN CBE-URB-02", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        client.post("/webhooks/twilio/sms", data={"From": "+919812360080", "Body": "OUT", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        client.post("/webhooks/twilio/sms", data={"From": "+919812360080", "Body": "BACK", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})

        # Immediately try OUT again via SMS
        r = client.post("/webhooks/twilio/sms", data={"From": "+919812360080", "Body": "OUT", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert "wait" in r.text.lower()

        # Confirm no second report was actually created
        # Use admin headers here specifically to see the real (unmasked)
        # phone number — GET /api/reports masks it by default for privacy
        # (see app/services/privacy.py) unless the caller is an admin.
        reports = client.get("/api/reports", headers=ADMIN_HEADERS).json()
        our_reports = [rep for rep in reports if rep["phoneNumber"] == "+919812360080"]
        assert len(our_reports) == 1


# ---------------------------------------------------------------------------
# Consumer-facing message must match what actually happened -- an
# unverified-but-owed report must NOT claim to be filed already
# ---------------------------------------------------------------------------
def test_verified_report_sms_says_filed_with_reference():
    """
    A bare 'OUT' always defaults to fault_type=not_sure, which permanently
    blocks auto-filing (compensation depends on which fault type applies).
    This is why the OUT command accepts an optional fault-type keyword —
    without it, NO SMS-channel report could ever reach auto-filing,
    regardless of corroboration or DISCOM match. This test exercises that
    keyword specifically to prove the SMS channel really can reach full
    end-to-end automation, not just the app channel.
    """
    from app.database import SessionLocal
    from app.models import Report

    with TestClient(app) as client:
        client.post("/webhooks/twilio/sms", data={"From": "+919812360090", "Body": "REG URBAN CBE-URB-02", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        client.post("/webhooks/twilio/sms", data={"From": "+919812360091", "Body": "REG URBAN CBE-URB-02", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        client.post("/webhooks/twilio/sms", data={"From": "+919812360090", "Body": "OUT INDIVIDUAL", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        client.post("/webhooks/twilio/sms", data={"From": "+919812360091", "Body": "OUT INDIVIDUAL", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})

        client.post("/webhooks/twilio/sms", data={"From": "+919812360092", "Body": "REG URBAN CBE-URB-02", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        r = client.post("/webhooks/twilio/sms", data={"From": "+919812360092", "Body": "OUT INDIVIDUAL", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert r.status_code == 200

        # Push all three reports' start times back together so a real
        # delay has elapsed by the time BACK closes 92, WITHOUT breaking
        # their mutual corroboration window (determine_verification checks
        # peer reports' outage_start against EACH OTHER, not against
        # wall-clock time — shifting only one report's start time would
        # accidentally move it outside the 3-hour corroboration window
        # relative to the other two).
        db = SessionLocal()
        reports = db.query(Report).filter(
            Report.phone_number.in_(["+919812360090", "+919812360091", "+919812360092"]),
            Report.outage_end.is_(None),
        ).all()
        for report in reports:
            report.outage_start = datetime.utcnow() - timedelta(hours=15)
        db.commit()
        db.close()

        r = client.post("/webhooks/twilio/sms", data={"From": "+919812360092", "Body": "BACK", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        # Corroborated by the 2 other numbers above, AND fault type was
        # confirmed via the keyword -> should genuinely auto-file
        assert "filed" in r.text.lower()
        assert "ref" in r.text.lower()


def test_bare_out_without_fault_keyword_can_never_auto_file_even_with_corroboration():
    """Documents the inherent limit: without a fault-type keyword (or a
    missed call, which can't carry one at all), a report stays
    'not_sure' and can never auto-file, no matter how well-corroborated
    it is. This is intentional -- compensation genuinely can't be
    calculated without knowing the fault type."""
    with TestClient(app) as client:
        client.post("/webhooks/twilio/sms", data={"From": "+919812360093", "Body": "REG URBAN CBE-URB-02", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        client.post("/webhooks/twilio/sms", data={"From": "+919812360094", "Body": "REG URBAN CBE-URB-02", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        client.post("/webhooks/twilio/sms", data={"From": "+919812360093", "Body": "OUT", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})  # no keyword
        client.post("/webhooks/twilio/sms", data={"From": "+919812360094", "Body": "OUT", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})  # no keyword

        client.post("/webhooks/twilio/sms", data={"From": "+919812360095", "Body": "REG URBAN CBE-URB-02", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        client.post("/webhooks/twilio/sms", data={"From": "+919812360095", "Body": "OUT", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})  # no keyword
        r = client.post("/webhooks/twilio/sms", data={"From": "+919812360095", "Body": "BACK", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert "filed" not in r.text.lower()
        assert "reviewing" in r.text.lower()


def test_unverified_but_owed_report_does_not_falsely_claim_filed():
    with TestClient(app) as client:
        client.post("/webhooks/twilio/sms", data={"From": "+919812360095", "Body": "REG RURAL TNJ-RUR-03", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        client.post("/webhooks/twilio/sms", data={"From": "+919812360095", "Body": "OUT", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        r = client.post("/webhooks/twilio/sms", data={"From": "+919812360095", "Body": "BACK", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        # Single, uncorroborated report -- should NOT claim to be auto-filed
        assert "filed" not in r.text.lower()
        assert "verifying" in r.text.lower() or "confirm" in r.text.lower()
