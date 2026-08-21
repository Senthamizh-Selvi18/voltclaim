from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import OutageEvent
from app.schemas import OutageEventOut

router = APIRouter(prefix="/api/outage-events", tags=["outage-events"])


@router.get("", response_model=list[OutageEventOut])
def list_outage_events(db: Session = Depends(get_db)):
    """
    All auto-detected outage events, most recent first. Useful for
    confirming the poller is working, and later becomes an input to the
    Week 6 transparency dashboard.
    """
    events = db.query(OutageEvent).order_by(OutageEvent.detected_start.desc()).limit(100).all()
    return [OutageEventOut.from_orm_event(e) for e in events]
