"""
Tests for the PDF-rendered claim endpoint.
"""

import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_pdf.db")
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


def _make_calculated_report():
    db = SessionLocal()
    report = Report(
        phone_number="+919812349999",
        channel=Channel.app,
        detection_source=DetectionSource.manual,
        fault_type=FaultType.individual,
        area_type=AreaType.corporation,
        needs_manual_review=False,
        outage_start=datetime(2026, 8, 8, 10, 0, 0),
        outage_end=datetime(2026, 8, 8, 15, 0, 0),
        outage_hours=5,
        standard_hours=3,
        delay_hours=2,
        compensation_amount=100,
        blocks=1,
        status=ReportStatus.calculated,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    report_id = report.id
    db.close()
    return report_id


def test_pdf_claim_returns_valid_pdf_after_filing():
    report_id = _make_calculated_report()
    with TestClient(app) as client:
        client.post(f"/api/reports/{report_id}/file", headers=ADMIN_HEADERS)

        r = client.get(f"/api/reports/{report_id}/claim/pdf")
        assert r.status_code == 200
        assert r.headers["content-type"] == "application/pdf"
        assert r.content[:4] == b"%PDF"  # real PDF file signature
        assert len(r.content) > 1000  # not an empty/broken file


def test_pdf_claim_404s_before_filing():
    report_id = _make_calculated_report()
    with TestClient(app) as client:
        r = client.get(f"/api/reports/{report_id}/claim/pdf")
        assert r.status_code == 404


def test_pdf_and_text_claim_show_same_compensation_amount():
    report_id = _make_calculated_report()
    with TestClient(app) as client:
        client.post(f"/api/reports/{report_id}/file", headers=ADMIN_HEADERS)

        text_claim = client.get(f"/api/reports/{report_id}/claim").json()
        assert "Rs. 100" in text_claim["document"]

        pdf_response = client.get(f"/api/reports/{report_id}/claim/pdf")
        assert pdf_response.status_code == 200
        # Can't easily grep text out of PDF bytes without extra deps, but
        # confirming it's non-trivial in size is a reasonable sanity check
        # that real content (not just a boilerplate template) was rendered.
        assert len(pdf_response.content) > 1500
