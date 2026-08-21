"""
Tests for multi-language SMS/WhatsApp replies.
"""

import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_i18n.db")
os.environ.setdefault("ENABLE_TWILIO_SMS", "false")
os.environ.setdefault("ENABLE_RATE_LIMITING", "false")

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database import Base, engine, SessionLocal
from app.models import ConsumerProfile

import itertools
_sms_sid_counter = itertools.count(1)



@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


def test_registration_with_language_code_stores_it():
    with TestClient(app) as client:
        r = client.post("/webhooks/twilio/sms", data={
            "From": "+919812350001", "Body": "REG URBAN CBE-URB-02 TA", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        assert r.status_code == 200

        db = SessionLocal()
        profile = db.query(ConsumerProfile).filter(ConsumerProfile.phone_number == "+919812350001").first()
        db.close()
        assert profile.language == "ta"
        # Tamil text should actually appear in the reply
        assert "VoltClaim" in r.text  # brand name stays untranslated
        assert "பதிவு" in r.text  # Tamil for "registered" appears


def test_registration_without_language_defaults_to_english():
    with TestClient(app) as client:
        r = client.post("/webhooks/twilio/sms", data={
            "From": "+919812350002", "Body": "REG URBAN CBE-URB-02", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        db = SessionLocal()
        profile = db.query(ConsumerProfile).filter(ConsumerProfile.phone_number == "+919812350002").first()
        db.close()
        assert profile.language == "en"
        assert "registered" in r.text.lower()


def test_registration_with_only_language_no_area_code():
    with TestClient(app) as client:
        r = client.post("/webhooks/twilio/sms", data={
            "From": "+919812350003", "Body": "REG RURAL HI", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        db = SessionLocal()
        profile = db.query(ConsumerProfile).filter(ConsumerProfile.phone_number == "+919812350003").first()
        db.close()
        assert profile.language == "hi"
        assert profile.area_code is None
        assert profile.area_type.value == "rural"


def test_reply_after_registration_uses_stored_language():
    with TestClient(app) as client:
        client.post("/webhooks/twilio/sms", data={"From": "+919812350004", "Body": "REG URBAN CBE-URB-02 HI", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        r = client.post("/webhooks/twilio/sms", data={"From": "+919812350004", "Body": "OUT", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        # Hindi "outage logged" message should appear, not the English one
        assert "दर्ज" in r.text


def test_unrecognized_language_code_falls_back_to_english():
    with TestClient(app) as client:
        r = client.post("/webhooks/twilio/sms", data={
            "From": "+919812350005", "Body": "REG URBAN CBE-URB-02 FR", "MessageSid": f"SM_test_{next(_sms_sid_counter)}"})
        db = SessionLocal()
        profile = db.query(ConsumerProfile).filter(ConsumerProfile.phone_number == "+919812350005").first()
        db.close()
        # "FR" isn't a valid area_code position marker either, so it's
        # treated as the area code, and language falls back to English.
        assert profile.language == "en"
