"""
Week 4 tests: filing a claim from a calculated report, retrieving the
generated CGRF document, and walking the status through
filed -> under_review -> approved -> credited.
"""

import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_claims.db")
os.environ.setdefault("ENABLE_TWILIO_SMS", "false")
os.environ.setdefault("ENABLE_RATE_LIMITING", "false")
os.environ.setdefault("ADMIN_API_KEY", "test-admin-key-not-for-real-use")

import pytest
from datetime import datetime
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


def _make_calculated_report(compensation_amount=100, needs_review=False, fault_type=FaultType.individual):
    """Helper: inserts a report already in 'calculated' status, as if
    /api/reports/{id}/close had already run — isolates these tests from
    the close-report flow, which is already covered elsewhere."""
    db = SessionLocal()
    report = Report(
        phone_number="+919812349999",
        channel=Channel.app,
        detection_source=DetectionSource.manual,
        fault_type=fault_type,
        area_type=AreaType.corporation,
        needs_manual_review=needs_review,
        outage_start=datetime(2026, 8, 8, 10, 0, 0),
        outage_end=datetime(2026, 8, 8, 15, 0, 0),
        outage_hours=5,
        standard_hours=3,
        delay_hours=2,
        compensation_amount=compensation_amount,
        blocks=1,
        status=ReportStatus.calculated,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    report_id = report.id
    db.close()
    return report_id


def test_file_claim_generates_reference_and_document():
    report_id = _make_calculated_report()
    with TestClient(app) as client:
        r = client.post(f"/api/reports/{report_id}/file", headers=ADMIN_HEADERS)
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "filed"
        assert body["claimReferenceNumber"].startswith("VC-")
        assert body["filedAt"] is not None

        r = client.get(f"/api/reports/{report_id}/claim")
        assert r.status_code == 200
        claim = r.json()
        assert claim["claimReferenceNumber"] == body["claimReferenceNumber"]
        assert "CONSUMER GRIEVANCE REDRESSAL FORUM" in claim["document"]
        assert "Rs. 100" in claim["document"]


def test_cannot_file_when_needs_manual_review():
    report_id = _make_calculated_report(needs_review=True, fault_type=FaultType.not_sure)
    with TestClient(app) as client:
        r = client.post(f"/api/reports/{report_id}/file", headers=ADMIN_HEADERS)
        assert r.status_code == 400
        assert "confirmed" in r.json()["detail"].lower()


def test_cannot_file_zero_compensation():
    report_id = _make_calculated_report(compensation_amount=0)
    with TestClient(app) as client:
        r = client.post(f"/api/reports/{report_id}/file", headers=ADMIN_HEADERS)
        assert r.status_code == 400
        assert "no compensation" in r.json()["detail"].lower()


def test_cannot_get_claim_before_filing():
    report_id = _make_calculated_report()
    with TestClient(app) as client:
        r = client.get(f"/api/reports/{report_id}/claim")
        assert r.status_code == 404


def test_status_advances_one_step_at_a_time():
    report_id = _make_calculated_report()
    with TestClient(app) as client:
        client.post(f"/api/reports/{report_id}/file", headers=ADMIN_HEADERS)

        # Can't skip straight to approved
        r = client.post(f"/api/reports/{report_id}/advance-status", json={"status": "approved"}, headers=ADMIN_HEADERS)
        assert r.status_code == 400

        r = client.post(f"/api/reports/{report_id}/advance-status", json={"status": "under_review"}, headers=ADMIN_HEADERS)
        assert r.status_code == 200
        assert r.json()["status"] == "under_review"

        r = client.post(f"/api/reports/{report_id}/advance-status", json={"status": "approved"}, headers=ADMIN_HEADERS)
        assert r.status_code == 200
        assert r.json()["status"] == "approved"

        r = client.post(f"/api/reports/{report_id}/advance-status", json={"status": "credited"}, headers=ADMIN_HEADERS)
        assert r.status_code == 200
        assert r.json()["status"] == "credited"


def test_cannot_advance_status_before_filing():
    report_id = _make_calculated_report()
    with TestClient(app) as client:
        r = client.post(f"/api/reports/{report_id}/advance-status", json={"status": "under_review"}, headers=ADMIN_HEADERS)
        assert r.status_code == 400


def test_filing_without_admin_key_is_rejected():
    report_id = _make_calculated_report()
    with TestClient(app) as client:
        r = client.post(f"/api/reports/{report_id}/file")  # no X-API-Key header at all
        assert r.status_code == 401


def test_filing_with_wrong_admin_key_is_rejected():
    report_id = _make_calculated_report()
    with TestClient(app) as client:
        r = client.post(f"/api/reports/{report_id}/file", headers={"X-API-Key": "totally-wrong-key"})
        assert r.status_code == 401
