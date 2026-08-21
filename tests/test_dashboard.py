"""
Week 6 tests: the transparency dashboard aggregate endpoints.

Seeds a handful of reports across two areas with deliberately different
delay/escalation profiles, then checks the aggregation math is right —
including that the worse-performing area sorts first.
"""

import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_dashboard.db")
os.environ.setdefault("ENABLE_TWILIO_SMS", "false")
os.environ.setdefault("ENABLE_RATE_LIMITING", "false")

import pytest
from datetime import datetime
from fastapi.testclient import TestClient

from app.main import app
from app.database import Base, engine, SessionLocal
from app.models import Report, Channel, DetectionSource, FaultType, AreaType, ReportStatus


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


_seed_counter = {"n": 0}


def _seed(area_type, area_code, delay_hours, compensation, status, phone="+919812340000"):
    db = SessionLocal()
    _seed_counter["n"] += 1
    db.add(Report(
        phone_number=phone,
        channel=Channel.app,
        detection_source=DetectionSource.manual,
        fault_type=FaultType.individual,
        area_type=area_type,
        area_code=area_code,
        needs_manual_review=False,
        outage_start=datetime(2026, 8, 1, 10, 0, 0),
        outage_end=datetime(2026, 8, 1, 15, 0, 0),
        outage_hours=5,
        standard_hours=3,
        delay_hours=delay_hours,
        compensation_amount=compensation,
        blocks=1,
        status=status,
        claim_reference_number=f"VC-TEST-{_seed_counter['n']:04d}" if status != ReportStatus.reported else None,
        filed_at=datetime(2026, 8, 1, 16, 0, 0) if status != ReportStatus.reported else None,
    ))
    db.commit()
    db.close()


def test_summary_totals_and_averages():
    _seed(AreaType.corporation, "CHN-COR-14", delay_hours=2, compensation=100, status=ReportStatus.credited)
    _seed(AreaType.corporation, "CHN-COR-14", delay_hours=4, compensation=100, status=ReportStatus.escalated)
    _seed(AreaType.urban, "CBE-URB-02", delay_hours=6, compensation=200, status=ReportStatus.filed)

    with TestClient(app) as client:
        r = client.get("/api/dashboard/summary")
        assert r.status_code == 200
        body = r.json()
        assert body["totalReports"] == 3
        assert body["totalClaimsFiled"] == 3  # all three have filed_at set
        assert body["totalCompensationCredited"] == 100  # only the credited one counts
        assert body["avgDelayHours"] == 4.0  # (2 + 4 + 6) / 3
        assert body["totalEscalated"] == 1
        assert round(body["escalationRatePercent"], 1) == round(1 / 3 * 100, 1)


def test_area_performance_sorted_worst_first():
    # CHN: lower average delay
    _seed(AreaType.corporation, "CHN-COR-14", delay_hours=1, compensation=100, status=ReportStatus.credited)
    _seed(AreaType.corporation, "CHN-COR-14", delay_hours=1, compensation=100, status=ReportStatus.credited)
    # CBE: higher average delay -> should sort first (worst offender)
    _seed(AreaType.urban, "CBE-URB-02", delay_hours=10, compensation=200, status=ReportStatus.escalated)
    _seed(AreaType.urban, "CBE-URB-02", delay_hours=8, compensation=200, status=ReportStatus.filed)

    with TestClient(app) as client:
        r = client.get("/api/dashboard/area-performance")
        assert r.status_code == 200
        rows = r.json()
        assert len(rows) == 2
        assert rows[0]["areaCode"] == "CBE-URB-02"
        assert rows[0]["avgDelayHours"] == 9.0
        assert rows[0]["escalatedCount"] == 1
        assert rows[0]["escalationRatePercent"] == 50.0
        assert rows[1]["areaCode"] == "CHN-COR-14"
        assert rows[1]["avgDelayHours"] == 1.0


def test_dashboard_response_contains_no_phone_numbers():
    _seed(AreaType.corporation, "CHN-COR-14", delay_hours=2, compensation=100, status=ReportStatus.credited, phone="+919999999999")

    with TestClient(app) as client:
        r = client.get("/api/dashboard/area-performance")
        assert "+919999999999" not in r.text

        r = client.get("/api/dashboard/summary")
        assert "+919999999999" not in r.text


def test_empty_database_returns_zeroed_summary_not_error():
    with TestClient(app) as client:
        r = client.get("/api/dashboard/summary")
        assert r.status_code == 200
        body = r.json()
        assert body["totalReports"] == 0
        assert body["avgDelayHours"] is None
        assert body["escalationRatePercent"] == 0.0

        r = client.get("/api/dashboard/area-performance")
        assert r.status_code == 200
        assert r.json() == []


def test_summary_compliance_rate_and_pending_compensation():
    # one fully-compliant closed report (zero delay), one non-compliant
    _seed(AreaType.corporation, "CHN-COR-14", delay_hours=0, compensation=0, status=ReportStatus.calculated)
    _seed(AreaType.urban, "CBE-URB-02", delay_hours=3, compensation=100, status=ReportStatus.under_review)
    _seed(AreaType.urban, "CBE-URB-02", delay_hours=5, compensation=150, status=ReportStatus.approved)

    with TestClient(app) as client:
        r = client.get("/api/dashboard/summary")
        body = r.json()
        assert body["complianceRate"] == round(1 / 3, 4)  # 1 of 3 closed reports had zero delay
        assert body["totalCompensationPending"] == 250  # under_review (100) + approved (150)


def test_area_performance_can_filter_by_area_type():
    _seed(AreaType.corporation, "CHN-COR-14", delay_hours=2, compensation=100, status=ReportStatus.filed)
    _seed(AreaType.rural, "TNJ-RUR-03", delay_hours=6, compensation=200, status=ReportStatus.filed)

    with TestClient(app) as client:
        r = client.get("/api/dashboard/area-performance", params={"areaType": "rural"})
        rows = r.json()
        assert len(rows) == 1
        assert rows[0]["areaType"] == "rural"


def test_by_fault_type_sorted_by_total_compensation():
    _seed_with_fault(AreaType.corporation, "CHN-COR-14", delay_hours=4, compensation=100,
                      status=ReportStatus.filed, fault_type=FaultType.individual)
    _seed_with_fault(AreaType.corporation, "CHN-COR-14", delay_hours=10, compensation=500,
                      status=ReportStatus.filed, fault_type=FaultType.distribution_transformer)

    with TestClient(app) as client:
        r = client.get("/api/dashboard/by-fault-type")
        assert r.status_code == 200
        rows = r.json()
        assert len(rows) == 2
        assert rows[0]["faultType"] == "distribution_transformer"
        assert rows[0]["totalCompensation"] == 500


def test_by_fault_type_contains_no_phone_numbers():
    _seed_with_fault(AreaType.corporation, "CHN-COR-14", delay_hours=2, compensation=100,
                      status=ReportStatus.filed, fault_type=FaultType.individual)

    with TestClient(app) as client:
        r = client.get("/api/dashboard/by-fault-type")
        assert "+919812340000" not in r.text
        assert "phoneNumber" not in r.text


def _seed_with_fault(area_type, area_code, delay_hours, compensation, status, fault_type):
    db = SessionLocal()
    _seed_counter["n"] += 1
    db.add(Report(
        phone_number="+919812340000",
        channel=Channel.app,
        detection_source=DetectionSource.manual,
        fault_type=fault_type,
        area_type=area_type,
        area_code=area_code,
        needs_manual_review=False,
        outage_start=datetime(2026, 8, 1, 10, 0, 0),
        outage_end=datetime(2026, 8, 1, 15, 0, 0),
        outage_hours=5,
        standard_hours=3,
        delay_hours=delay_hours,
        compensation_amount=compensation,
        blocks=1,
        status=status,
        claim_reference_number=f"VC-TEST-{_seed_counter['n']:04d}",
        filed_at=datetime(2026, 8, 1, 16, 0, 0),
    ))
    db.commit()
    db.close()


def test_summary_total_verified_is_actually_populated():
    """Regression test: totalVerified was computed but never wired into
    the response object — this asserts it reflects real verified reports,
    not just its schema default of 0."""
    from datetime import datetime
    from app.database import SessionLocal
    from app.models import Report, Channel, DetectionSource, FaultType, AreaType, ReportStatus

    db = SessionLocal()
    db.add(Report(
        phone_number="+919812370001", channel=Channel.app, detection_source=DetectionSource.auto,
        fault_type=FaultType.individual, area_type=AreaType.urban, area_code="CBE-URB-02",
        needs_manual_review=False, outage_start=datetime(2026, 8, 8, 10, 0, 0),
        outage_end=datetime(2026, 8, 8, 15, 0, 0), outage_hours=5, standard_hours=3, delay_hours=2,
        compensation_amount=100, blocks=1, status=ReportStatus.filed,
        verified=True, verification_method="discom_match",
    ))
    db.add(Report(
        phone_number="+919812370002", channel=Channel.app, detection_source=DetectionSource.manual,
        fault_type=FaultType.individual, area_type=AreaType.rural, area_code="TNJ-RUR-03",
        needs_manual_review=False, outage_start=datetime(2026, 8, 8, 10, 0, 0),
        outage_end=datetime(2026, 8, 8, 15, 0, 0), outage_hours=5, standard_hours=24, delay_hours=0,
        compensation_amount=0, blocks=0, status=ReportStatus.calculated,
        verified=False, verification_method="unverified",
    ))
    db.commit()
    db.close()

    with TestClient(app) as client:
        body = client.get("/api/dashboard/summary").json()
        assert body["totalVerified"] == 1
