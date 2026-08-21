"""
Tests for the QR code generation endpoint.
"""

import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_qr.db")
os.environ.setdefault("ENABLE_RATE_LIMITING", "false")

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database import Base, engine


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


def test_qr_returns_valid_png():
    with TestClient(app) as client:
        r = client.get("/api/qr", params={"text": "REG URBAN CBE-URB-02"})
        assert r.status_code == 200
        assert r.headers["content-type"] == "image/png"
        assert r.content[:8] == b"\x89PNG\r\n\x1a\n"  # real PNG file signature


def test_qr_whatsapp_channel_uses_sandbox_number_by_default():
    with TestClient(app) as client:
        r = client.get("/api/qr", params={"text": "join happy-tiger", "channel": "whatsapp"})
        assert r.status_code == 200
        assert r.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_qr_sms_channel_works():
    with TestClient(app) as client:
        r = client.get("/api/qr", params={"text": "REG RURAL TNJ-RUR-03", "channel": "sms"})
        assert r.status_code == 200
        assert r.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_qr_rejects_invalid_channel():
    with TestClient(app) as client:
        r = client.get("/api/qr", params={"text": "REG URBAN CBE-URB-02", "channel": "carrier-pigeon"})
        assert r.status_code == 422  # FastAPI's pattern validation rejects it


def test_qr_requires_text_param():
    with TestClient(app) as client:
        r = client.get("/api/qr")
        assert r.status_code == 422
