"""
Week 2 tests: the auto-detection matching flow.

Uses a throwaway SQLite file per test run so this doesn't require Docker/
Postgres just to run `pytest`. Postgres is still what the app and
migrations target for real use — see README.
"""

import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_matching.db")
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


def test_report_matches_open_outage_event():
    from app.database import SessionLocal
    from app.models import OutageEvent, OutageSource, AreaType
    from datetime import datetime

    db = SessionLocal()
    ev = OutageEvent(
        area_type=AreaType.urban,
        area_code="CBE-URB-02",
        source=OutageSource.discom_api,
        detected_start=datetime(2026, 8, 8, 9, 0, 0),
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    db.close()

    with TestClient(app) as client:
        r = client.post("/api/reports", json={
            "phoneNumber": "+919812345678",
            "channel": "sms",
            "detectionSource": "manual",
            "faultType": "individual",
            "areaType": "urban",
            "areaCode": "CBE-URB-02",
            "outageStart": "2026-08-08T10:00:00",
        })
        assert r.status_code == 201
        body = r.json()
        assert body["detectionSource"] == "auto"
        assert body["outageEventId"] is not None


def test_report_with_no_matching_event_stays_manual():
    with TestClient(app) as client:
        r = client.post("/api/reports", json={
            "phoneNumber": "+919812340000",
            "channel": "app",
            "detectionSource": "manual",
            "faultType": "not_sure",
            "areaType": "rural",
            "outageStart": "2026-08-08T11:00:00",
        })
        assert r.status_code == 201
        body = r.json()
        assert body["detectionSource"] == "manual"
        assert body["outageEventId"] is None
        assert body["needsManualReview"] is True


def test_mock_discom_feed_returns_valid_shape():
    with TestClient(app) as client:
        r = client.get("/mock/discom-outage-feed")
        assert r.status_code == 200
        assert "events" in r.json()
