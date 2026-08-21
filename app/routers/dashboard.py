"""
Transparency dashboard — Week 6, the "Act 2" demo twist made real.

Every endpoint here is a pure aggregate: no phone numbers, no individual
report IDs, no consumer-identifying data of any kind is returned. That's
not just good practice — it's what the deck promises ("aggregated,
anonymized data shows which DISCOMs/areas fail their restoration
promises most often"). If you're extending this later, keep it that way;
don't join in anything from the `reports` table beyond area/status/timing
fields.

Area-performance results are sorted worst-first (highest average delay),
which is deliberately the framing: this is a live accountability signal,
not a neutral report.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, case

from app.database import get_db
from app.models import Report, ReportStatus, AreaType
from app.schemas import DashboardSummaryOut, AreaPerformanceOut, FaultTypeStatsOut

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummaryOut)
def get_summary(db: Session = Depends(get_db)):
    """Headline numbers for the top of the dashboard."""
    total_reports = db.query(func.count(Report.id)).scalar() or 0

    total_filed = (
        db.query(func.count(Report.id))
        .filter(Report.filed_at.isnot(None))
        .scalar() or 0
    )

    total_verified = (
        db.query(func.count(Report.id))
        .filter(Report.verified.is_(True))
        .scalar() or 0
    )

    total_credited = (
        db.query(func.coalesce(func.sum(Report.compensation_amount), 0))
        .filter(Report.status == ReportStatus.credited)
        .scalar() or 0
    )

    total_pending = (
        db.query(func.coalesce(func.sum(Report.compensation_amount), 0))
        .filter(Report.status.in_([ReportStatus.filed, ReportStatus.under_review, ReportStatus.approved]))
        .scalar() or 0
    )

    total_escalated = (
        db.query(func.count(Report.id))
        .filter(Report.status == ReportStatus.escalated)
        .scalar() or 0
    )

    avg_delay = db.query(func.avg(Report.delay_hours)).filter(Report.delay_hours.isnot(None)).scalar()

    closed_reports_query = db.query(Report).filter(Report.outage_hours.isnot(None))
    closed_count = closed_reports_query.count()
    compliant_count = closed_reports_query.filter(Report.delay_hours == 0).count()
    compliance_rate = (compliant_count / closed_count) if closed_count > 0 else None

    escalation_rate_percent = (total_escalated / total_filed * 100) if total_filed else 0.0

    return DashboardSummaryOut(
        totalReports=total_reports,
        totalClaimsFiled=total_filed,
        totalVerified=total_verified,
        totalCompensationCredited=int(total_credited),
        totalCompensationPending=int(total_pending),
        totalEscalated=total_escalated,
        avgDelayHours=round(avg_delay, 2) if avg_delay is not None else None,
        complianceRate=round(compliance_rate, 4) if compliance_rate is not None else None,
        escalationRatePercent=round(escalation_rate_percent, 1),
    )


@router.get("/area-performance", response_model=list[AreaPerformanceOut])
def get_area_performance(
    areaType: Optional[AreaType] = Query(None, description="Filter to a single area type"),
    db: Session = Depends(get_db),
):
    """
    Per-area breakdown, sorted by average delay descending — the worst
    performers surface first. This is the actual "which DISCOMs/areas are
    failing" view the demo's dashboard panel renders.
    """
    escalated_flag = case((Report.status == ReportStatus.escalated, 1), else_=0)

    query = db.query(
        Report.area_type,
        Report.area_code,
        func.count(Report.id).label("total_reports"),
        func.avg(Report.delay_hours).label("avg_delay_hours"),
        func.coalesce(func.sum(Report.compensation_amount), 0).label("total_compensation"),
        func.sum(escalated_flag).label("escalated_count"),
    ).filter(Report.outage_hours.isnot(None))  # only reports that have actually closed

    if areaType is not None:
        query = query.filter(Report.area_type == areaType)

    rows = (
        query.group_by(Report.area_type, Report.area_code)
        .order_by(func.avg(Report.delay_hours).desc().nulls_last())
        .all()
    )

    results = []
    for row in rows:
        escalation_rate = (row.escalated_count / row.total_reports * 100) if row.total_reports else 0.0
        results.append(
            AreaPerformanceOut(
                areaType=row.area_type,
                areaCode=row.area_code,
                totalReports=row.total_reports,
                avgDelayHours=round(row.avg_delay_hours, 2) if row.avg_delay_hours is not None else None,
                totalCompensation=int(row.total_compensation),
                escalatedCount=int(row.escalated_count or 0),
                escalationRatePercent=round(escalation_rate, 1),
            )
        )
    return results


@router.get("/by-fault-type", response_model=list[FaultTypeStatsOut])
def get_stats_by_fault_type(db: Session = Depends(get_db)):
    """Which kinds of faults cost DISCOMs the most in compensation — useful
    framing for the "where should the DISCOM invest to reduce its own
    liability" angle if a judge asks about the business case."""
    rows = (
        db.query(
            Report.fault_type,
            func.count(Report.id).label("report_count"),
            func.avg(Report.delay_hours).label("avg_delay"),
            func.coalesce(func.sum(Report.compensation_amount), 0).label("total_comp"),
        )
        .filter(Report.outage_hours.isnot(None))
        .group_by(Report.fault_type)
        .order_by(func.coalesce(func.sum(Report.compensation_amount), 0).desc())
        .all()
    )

    return [
        FaultTypeStatsOut(
            faultType=r.fault_type,
            reportCount=r.report_count,
            avgDelayHours=round(r.avg_delay, 2) if r.avg_delay is not None else None,
            totalCompensation=int(r.total_comp),
        )
        for r in rows
    ]
