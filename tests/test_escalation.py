"""
Week 5 tests: escalation of overdue under_review claims.

Uses ESCALATION_DEADLINE_HOURS=0 so a report placed into under_review
"now" is immediately overdue — no need to wait or fake the clock forward.
"""

import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_escalation.db")
os.environ.setdefault("ENABLE_TWILIO_SMS", "false")
os.environ.setdefault("ENABLE_ESCALATION_CHECKER", "false")  # tests trigger it manually
os.environ.setdefault("ESCALATION_DEADLINE_HOURS", "0")
os.environ.setdefault("ENABLE_RATE_LIMITING", "false")
os.environ.setdefault("ADMIN_API_KEY", "test-admin-key-not-for-real-use")

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient

from app.main import app
from app.database import Base, engine, SessionLocal
from app.models import Report, Channel, DetectionSource, FaultType, AreaType, ReportStatus

ADMIN_HEADERS = {"X-API-Key": os.environ["ADMIN_API_KEY"]}


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


def _make_filed_report(status=ReportStatus.filed, under_review_at=None):
    db = SessionLocal()
    report = Report(
        phone_number="+919812349999",
        channel=Channel.app,
        detection_source=DetectionSource.manual,
        fault_type=FaultType.individual,
        area_type=AreaType.corporation,
        needs_manual_review=False,
        outage_start=datetime(2026, 8, 1, 10, 0, 0),
        outage_end=datetime(2026, 8, 1, 15, 0, 0),
        outage_hours=5,
        standard_hours=3,
        delay_hours=2,
        compensation_amount=100,
        blocks=1,
        status=status,
        claim_reference_number="VC-TESTREF-20260801",
        filed_at=datetime(2026, 8, 1, 16, 0, 0),
        under_review_at=under_review_at,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    report_id = report.id
    db.close()
    return report_id


def test_overdue_under_review_report_gets_escalated():
    # under_review_at far enough in the past that a 0-hour deadline is exceeded
    report_id = _make_filed_report(
        status=ReportStatus.under_review,
        under_review_at=datetime.utcnow() - timedelta(hours=1),
    )
    with TestClient(app) as client:
        r = client.post("/api/admin/run-escalation-check", headers=ADMIN_HEADERS)
        assert r.status_code == 200
        escalated = r.json()
        assert len(escalated) == 1
        assert escalated[0]["id"] == str(report_id)
        assert escalated[0]["status"] == "escalated"
        assert escalated[0]["escalatedAt"] is not None


def test_report_not_yet_under_review_is_not_escalated():
    report_id = _make_filed_report(status=ReportStatus.filed, under_review_at=None)
    with TestClient(app) as client:
        r = client.post("/api/admin/run-escalation-check", headers=ADMIN_HEADERS)
        assert r.status_code == 200
        assert r.json() == []

        r = client.get(f"/api/reports/{report_id}")
        assert r.json()["status"] == "filed"


def test_approved_report_is_not_escalated_even_if_overdue():
    report_id = _make_filed_report(
        status=ReportStatus.approved,
        under_review_at=datetime.utcnow() - timedelta(hours=1000),
    )
    with TestClient(app) as client:
        r = client.post("/api/admin/run-escalation-check", headers=ADMIN_HEADERS)
        assert r.json() == []

        r = client.get(f"/api/reports/{report_id}")
        assert r.json()["status"] == "approved"


def test_advance_status_to_under_review_sets_under_review_at():
    report_id = _make_filed_report(status=ReportStatus.filed, under_review_at=None)
    with TestClient(app) as client:
        r = client.post(f"/api/reports/{report_id}/advance-status", json={"status": "under_review"}, headers=ADMIN_HEADERS)
        assert r.status_code == 200
        assert r.json()["underReviewAt"] is not None


def test_running_check_twice_does_not_double_escalate():
    report_id = _make_filed_report(
        status=ReportStatus.under_review,
        under_review_at=datetime.utcnow() - timedelta(hours=1),
    )
    with TestClient(app) as client:
        r1 = client.post("/api/admin/run-escalation-check", headers=ADMIN_HEADERS)
        assert len(r1.json()) == 1

        r2 = client.post("/api/admin/run-escalation-check", headers=ADMIN_HEADERS)
        assert r2.json() == []  # already escalated, status is no longer under_review
