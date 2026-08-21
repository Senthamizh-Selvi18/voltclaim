"""
Reports API — the REST surface used by the Flutter app (smartphone
channel). The Twilio missed-call/SMS webhook (feature-phone channel, see
app/routers/twilio_webhook.py) creates and closes reports through the
exact same underlying logic in app/services/reports_service.py, so a
report behaves identically no matter which channel it came in on.
"""

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Report, ReportStatus
from app.schemas import ReportCreate, ReportClose, ReportOut
from app.services.reports_service import open_new_report, close_existing_report
from app.services.fraud_checks import CooldownActiveError, DuplicateConnectionReportError
from app.services.privacy import mask_phone_number
from app.security import is_admin_request
from app.rate_limit import limiter

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.post("", response_model=ReportOut, status_code=201)
@limiter.limit("10/minute")
def create_report(payload: ReportCreate, request: Request, db: Session = Depends(get_db)):
    try:
        report = open_new_report(
            db,
            phone_number=payload.phoneNumber,
            channel=payload.channel,
            area_type=payload.areaType,
            area_code=payload.areaCode,
            fault_type=payload.faultType,
            outage_start=payload.outageStart,
            detection_source=payload.detectionSource,
            connection_id=payload.connectionId,
            state=payload.state,
        )
    except CooldownActiveError as e:
        raise HTTPException(status_code=429, detail=str(e))
    except DuplicateConnectionReportError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return ReportOut.from_orm_report(report)


@router.get("/{report_id}", response_model=ReportOut)
def get_report(report_id: uuid.UUID, db: Session = Depends(get_db)):
    # Not masked: looked up by an effectively unguessable UUID, which
    # itself acts as the access token for this one record — this is how
    # a consumer's own app fetches its own report. See app/services/privacy.py.
    report = db.query(Report).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return ReportOut.from_orm_report(report)


@router.get("", response_model=list[ReportOut])
def list_reports(
    status: Optional[ReportStatus] = Query(None, description="Filter by status, e.g. ?status=escalated"),
    db: Session = Depends(get_db),
    admin: bool = Depends(is_admin_request),
):
    # Masked by default (see app/services/privacy.py) — this endpoint
    # returns many records at once and is trivially scrapeable without
    # masking. A holder of the real ADMIN_API_KEY (via X-API-Key) sees
    # full numbers, for legitimate ops use.
    query = db.query(Report)
    if status is not None:
        query = query.filter(Report.status == status)
    reports = query.order_by(Report.created_at.desc()).limit(100).all()

    results = [ReportOut.from_orm_report(r) for r in reports]
    if not admin:
        for r in results:
            r.phoneNumber = mask_phone_number(r.phoneNumber)
    return results


@router.patch("/{report_id}/close", response_model=ReportOut)
@limiter.limit("10/minute")
def close_report(report_id: uuid.UUID, payload: ReportClose, request: Request, db: Session = Depends(get_db)):
    report = db.query(Report).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")

    if payload.outageEnd <= report.outage_start:
        raise HTTPException(status_code=400, detail="outageEnd must be after outageStart")

    report = close_existing_report(db, report, payload.outageEnd)
    return ReportOut.from_orm_report(report)
