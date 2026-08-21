"""
Claim filing & status tracking — Week 4.

Adds three endpoints on top of a calculated Report:
  POST  /api/reports/{id}/file            -> generate + "file" the CGRF claim
  GET   /api/reports/{id}/claim           -> retrieve the filed claim document
  POST  /api/reports/{id}/advance-status  -> move filed -> under_review -> approved -> credited

Status transitions are deliberately manual/admin-triggered here — there's
no real CGRF API to call (no such public API exists), so "filing" means
generating the correctly-formatted claim and recording it as filed, ready
to actually submit through whatever channel the pilot circle's CGRF
uses. Week 5 adds automatic escalation on top of `under_review`.
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Report, ReportStatus
from app.schemas import ReportOut, ClaimDocumentOut, AdvanceStatusRequest, ADVANCEABLE_STATUSES
from app.services.claim_generator import generate_claim_reference, generate_claim_document
from app.services.pdf_generator import generate_claim_pdf
from app.services.twilio_client import send_sms
from app.security import require_admin_key

router = APIRouter(prefix="/api/reports", tags=["claims"])

# Only these forward transitions are allowed via the manual endpoint.
# "escalated" is intentionally excluded — Week 5's escalation job is the
# only thing allowed to set that status, based on an actual missed deadline.
STATUS_ORDER = [
    ReportStatus.filed,
    ReportStatus.under_review,
    ReportStatus.approved,
    ReportStatus.credited,
]


def _get_report_or_404(db: Session, report_id: uuid.UUID) -> Report:
    report = db.query(Report).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


@router.post("/{report_id}/file", response_model=ReportOut, dependencies=[Depends(require_admin_key)])
def file_claim(report_id: uuid.UUID, db: Session = Depends(get_db)):
    report = _get_report_or_404(db, report_id)

    if report.status != ReportStatus.calculated:
        raise HTTPException(
            status_code=400,
            detail=f"Report must be in 'calculated' status to file a claim (currently '{report.status.value}')",
        )
    if report.needs_manual_review:
        raise HTTPException(
            status_code=400,
            detail="Fault type could not be confirmed ('not_sure') — resolve needsManualReview before filing",
        )
    if not report.compensation_amount or report.compensation_amount <= 0:
        raise HTTPException(
            status_code=400,
            detail="No compensation is owed for this report (outage did not exceed the promised restoration time) — nothing to file",
        )

    report.claim_reference_number = generate_claim_reference(report)
    report.filed_at = datetime.utcnow()
    report.claim_document = generate_claim_document(report)
    report.status = ReportStatus.filed

    db.commit()
    db.refresh(report)

    send_sms(
        report.phone_number,
        f"VoltClaim: your claim has been filed. Reference {report.claim_reference_number}. "
        f"Amount: Rs.{report.compensation_amount}. We'll notify you as it progresses.",
    )

    return ReportOut.from_orm_report(report)


@router.get("/{report_id}/claim", response_model=ClaimDocumentOut)
def get_claim(report_id: uuid.UUID, db: Session = Depends(get_db)):
    # Deliberately NOT admin-protected, unlike the two endpoints above:
    # the consumer who filed this claim should be able to view it (e.g.
    # from the app), and the report UUID isn't guessable. A real
    # deployment would still want the app to only fetch a claim the
    # logged-in consumer actually owns — that requires real user auth,
    # which is out of scope here (see README).
    report = _get_report_or_404(db, report_id)

    if not report.claim_document or not report.claim_reference_number or not report.filed_at:
        raise HTTPException(status_code=404, detail="No claim has been filed for this report yet")

    return ClaimDocumentOut(
        claimReferenceNumber=report.claim_reference_number,
        filedAt=report.filed_at,
        document=report.claim_document,
    )


@router.get("/{report_id}/claim/pdf")
def get_claim_pdf(report_id: uuid.UUID, db: Session = Depends(get_db)):
    """
    Same claim, rendered as a downloadable PDF instead of plain text.
    Generated fresh from the report's stored fields on every request —
    nothing extra is stored for this, so there's no risk of the PDF and
    the text version ever drifting out of sync with each other.
    """
    report = _get_report_or_404(db, report_id)

    if not report.claim_reference_number or not report.filed_at:
        raise HTTPException(status_code=404, detail="No claim has been filed for this report yet")

    pdf_bytes = generate_claim_pdf(report)
    filename = f"{report.claim_reference_number}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.post("/{report_id}/advance-status", response_model=ReportOut, dependencies=[Depends(require_admin_key)])
def advance_status(report_id: uuid.UUID, payload: AdvanceStatusRequest, db: Session = Depends(get_db)):
    report = _get_report_or_404(db, report_id)

    if payload.status.value not in ADVANCEABLE_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"status must be one of: {', '.join(ADVANCEABLE_STATUSES)}",
        )

    if report.status not in STATUS_ORDER:
        raise HTTPException(
            status_code=400,
            detail=f"Report must be filed before its status can advance (currently '{report.status.value}')",
        )

    current_index = STATUS_ORDER.index(report.status)
    target_index = STATUS_ORDER.index(payload.status)

    if target_index != current_index + 1:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot move from '{report.status.value}' to '{payload.status.value}' — statuses must advance one step at a time",
        )

    report.status = payload.status
    if payload.status == ReportStatus.under_review:
        # -- Week 5: this is when the DISCOM's response-deadline clock
        # starts. The escalation job checks against this timestamp, not
        # against filed_at — "under review" is when the DISCOM actually
        # picked it up, which is the fair point to start counting from.
        report.under_review_at = datetime.utcnow()
    db.commit()
    db.refresh(report)

    if payload.status == ReportStatus.credited:
        send_sms(
            report.phone_number,
            f"VoltClaim: Rs.{report.compensation_amount} has been credited to your account/bill. "
            f"Reference {report.claim_reference_number}. Thank you for using VoltClaim.",
        )
    elif payload.status == ReportStatus.approved:
        send_sms(
            report.phone_number,
            f"VoltClaim: your claim {report.claim_reference_number} has been approved. "
            "Compensation will be credited within the next 2 billing cycles.",
        )

    return ReportOut.from_orm_report(report)
