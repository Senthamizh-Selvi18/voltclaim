"""
Manual escalation trigger — Week 5.

The scheduled job in app/services/escalation.py runs automatically every
ESCALATION_CHECK_INTERVAL_SECONDS, but for testing and for the demo (you
don't want to wait 7 real days on stage to show escalation working),
this endpoint runs the exact same check on demand.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import ReportOut
from app.services.escalation import run_escalation_check
from app.security import require_admin_key

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post("/run-escalation-check", response_model=list[ReportOut], dependencies=[Depends(require_admin_key)])
def trigger_escalation_check(db: Session = Depends(get_db)):
    """Runs the escalation check immediately and returns whichever
    reports were just escalated (empty list if none were overdue)."""
    escalated = run_escalation_check(db)
    return [ReportOut.from_orm_report(r) for r in escalated]
