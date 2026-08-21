"""
Week 3 tests: the missed-call/SMS webhook flow, simulated the way Twilio
actually calls these endpoints — application/x-www-form-urlencoded POSTs,
not JSON. ENABLE_TWILIO_SMS is left at its default "false" so these tests
send zero real SMS and need zero Twilio credentials.
"""

import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_twilio.db")
os.environ.setdefault("ENABLE_TWILIO_SMS", "false")
os.environ.setdefault("ENABLE_RATE_LIMITING", "false")

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database import Base, engine

import itertools
_sms_sid_counter = itertools.count(1)



@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


def test_registration_via_sms():
    with TestClient(app) as client:
        r = client.post("/webhooks/twilio/sms", data={
            "From": "+919812340001",
            "Body": "REG URBAN CBE-URB-02", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert r.status_code == 200
        assert "registered" in r.text.lower()

        from app.database import SessionLocal
        from app.models import ConsumerProfile
        db = SessionLocal()
        profile = db.query(ConsumerProfile).filter(ConsumerProfile.phone_number == "+919812340001").first()
        assert profile is not None
        assert profile.area_type.value == "urban"
        assert profile.area_code == "CBE-URB-02"
        db.close()


def test_registration_rejects_invalid_area_type():
    with TestClient(app) as client:
        r = client.post("/webhooks/twilio/sms", data={
            "From": "+919812340002",
            "Body": "REG SPACESHIP XX-99", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert r.status_code == 200
        assert "isn't a valid area type" in r.text.lower()


def test_missed_call_without_registration_prompts_registration():
    with TestClient(app) as client:
        r = client.post("/webhooks/twilio/voice", data={
            "From": "+919812340003",
            "To": "+911234567890",
            "CallSid": "CA_test_1", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert r.status_code == 200
        assert "<Reject" in r.text  # call is always rejected regardless of profile state

        from app.database import SessionLocal
        from app.models import Report
        db = SessionLocal()
        assert db.query(Report).count() == 0  # no profile -> no report created yet
        db.close()


def test_first_missed_call_opens_report_second_closes_it():
    with TestClient(app) as client:
        # Register first
        client.post("/webhooks/twilio/sms", data={
            "From": "+919812340004",
            "Body": "REG CORPORATION CHN-COR-14", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})

        # First missed call -> opens a report
        r = client.post("/webhooks/twilio/voice", data={
            "From": "+919812340004", "To": "+911234567890", "CallSid": "CA_test_2", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert r.status_code == 200

        r = client.get("/api/reports")
        reports = r.json()
        assert len(reports) == 1
        assert reports[0]["status"] == "reported"
        assert reports[0]["outageEnd"] is None
        assert reports[0]["areaType"] == "corporation"
        assert reports[0]["areaCode"] == "CHN-COR-14"

        # Second missed call -> closes the same report
        r = client.post("/webhooks/twilio/voice", data={
            "From": "+919812340004", "To": "+911234567890", "CallSid": "CA_test_3", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert r.status_code == 200

        r = client.get("/api/reports")
        reports = r.json()
        assert len(reports) == 1  # still one report, now closed — not a second one
        assert reports[0]["status"] == "calculated"
        assert reports[0]["outageEnd"] is not None
        assert reports[0]["outageHours"] is not None


def test_missed_call_matches_auto_detected_outage_event():
    from app.database import SessionLocal
    from app.models import OutageEvent, OutageSource, AreaType
    from datetime import datetime

    db = SessionLocal()
    db.add(OutageEvent(
        area_type=AreaType.municipality,
        area_code="MDU-MUN-07",
        source=OutageSource.discom_api,
        detected_start=datetime(2026, 8, 8, 9, 0, 0),
    ))
    db.commit()
    db.close()

    with TestClient(app) as client:
        client.post("/webhooks/twilio/sms", data={
            "From": "+919812340005",
            "Body": "REG MUNICIPALITY MDU-MUN-07", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        client.post("/webhooks/twilio/voice", data={
            "From": "+919812340005", "To": "+911234567890", "CallSid": "CA_test_4", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})

        r = client.get("/api/reports")
        report = r.json()[0]
        assert report["detectionSource"] == "auto"
        assert report["outageEventId"] is not None


def test_out_and_back_full_cycle_via_sms():
    with TestClient(app) as client:
        client.post("/webhooks/twilio/sms", data={"From": "+919812340010", "Body": "REG CORPORATION CHN-COR-14", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})

        r = client.post("/webhooks/twilio/sms", data={"From": "+919812340010", "Body": "OUT", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert r.status_code == 200
        assert "outage logged" in r.text.lower()

        reports = client.get("/api/reports").json()
        assert len(reports) == 1
        assert reports[0]["status"] == "reported"

        r = client.post("/webhooks/twilio/sms", data={"From": "+919812340010", "Body": "BACK", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert r.status_code == 200
        assert "restored" in r.text.lower() or "reviewing" in r.text.lower()

        reports = client.get("/api/reports").json()
        assert reports[0]["status"] == "calculated"
        assert reports[0]["outageEnd"] is not None


def test_out_without_registration_prompts_registration():
    with TestClient(app) as client:
        r = client.post("/webhooks/twilio/sms", data={"From": "+919812340011", "Body": "OUT", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert "register first" in r.text.lower()


def test_back_without_open_report_gives_clear_message():
    with TestClient(app) as client:
        client.post("/webhooks/twilio/sms", data={"From": "+919812340012", "Body": "REG URBAN CBE-URB-02", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        r = client.post("/webhooks/twilio/sms", data={"From": "+919812340012", "Body": "BACK", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert "no open outage report" in r.text.lower()


def test_whatsapp_prefixed_number_treated_same_as_plain_number():
    with TestClient(app) as client:
        # Register using a WhatsApp-style "whatsapp:+91..." From header
        r = client.post("/webhooks/twilio/sms", data={
            "From": "whatsapp:+919812340013", "Body": "REG RURAL TNJ-RUR-03", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert r.status_code == 200

        from app.database import SessionLocal
        from app.models import ConsumerProfile
        db = SessionLocal()
        profile = db.query(ConsumerProfile).filter(ConsumerProfile.phone_number == "+919812340013").first()
        db.close()
        assert profile is not None, "the whatsapp: prefix should have been stripped before storing the number"

        # Reporting an outage via WhatsApp should work against that same stored profile
        r = client.post("/webhooks/twilio/sms", data={
            "From": "whatsapp:+919812340013", "Body": "OUT", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert "outage logged" in r.text.lower()
