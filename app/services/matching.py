"""
Matches an incoming consumer report (missed call / SMS / app) against an
already-open OutageEvent detected automatically by the DISCOM poller.

This is the code-level version of "Backup Confirmation" (Step 2) in the
Technical Approach flow: the missed call doesn't create the outage, it
confirms/timestamps one the system may already know about.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.models import OutageEvent, AreaType


def find_matching_outage_event(
    db: Session,
    area_type: AreaType,
    area_code: Optional[str],
    report_time: datetime,
) -> Optional[OutageEvent]:
    """
    Looks for a still-open OutageEvent (detected_end is null) in the same
    area. If the report supplies an area_code, match on that exactly —
    it's the more precise signal (a specific feeder/circle). Otherwise
    fall back to matching on area_type alone, which is coarser but still
    useful for areas where we don't have granular DISCOM data yet.
    """
    query = db.query(OutageEvent).filter(
        OutageEvent.area_type == area_type,
        OutageEvent.detected_end.is_(None),
    )
    if area_code:
        query = query.filter(OutageEvent.area_code == area_code)

    return query.order_by(OutageEvent.detected_start.desc()).first()
