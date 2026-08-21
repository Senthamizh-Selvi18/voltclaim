"""
Planned maintenance windows — admin-managed for now, standing in for what
a real DISCOM notice feed would push automatically (same honest caveat as
the mock DISCOM outage feed: no such public feed exists yet).

Answers "what if the power cut is for maintenance?" directly: a report
whose outage window overlaps a maintenance record entered here, with
enough advance notice (see fraud_checks.check_planned_maintenance), is
automatically excluded from compensation — deterministically, not left
for a human to guess about.

GET is public/unauthenticated on purpose — a consumer checking "was this
actually scheduled?" before they even bother reporting is a genuinely
useful, low-risk thing to expose. Only creating a maintenance record
(which affects money) is admin-key protected.
"""

import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import PlannedMaintenance, AreaType
from app.security import require_admin_key

router = APIRouter(prefix="/api/maintenance", tags=["maintenance"])


class PlannedMaintenanceCreate(BaseModel):
    areaType: AreaType
    areaCode: Optional[str] = None
    startTime: datetime
    endTime: datetime
    reason: Optional[str] = Field(None, description="e.g. 'Transformer upgrade, feeder 14'")


class PlannedMaintenanceOut(BaseModel):
    id: uuid.UUID
    areaType: AreaType
    areaCode: Optional[str]
    startTime: datetime
    endTime: datetime
    announcedAt: datetime
    reason: Optional[str]

    class Config:
        from_attributes = True

    @classmethod
    def from_orm_record(cls, m: PlannedMaintenance):
        return cls(
            id=m.id, areaType=m.area_type, areaCode=m.area_code,
            startTime=m.start_time, endTime=m.end_time,
            announcedAt=m.announced_at, reason=m.reason,
        )


@router.post("", response_model=PlannedMaintenanceOut, status_code=201, dependencies=[Depends(require_admin_key)])
def create_maintenance_window(payload: PlannedMaintenanceCreate, db: Session = Depends(get_db)):
    if payload.endTime <= payload.startTime:
        raise HTTPException(status_code=400, detail="endTime must be after startTime")

    record = PlannedMaintenance(
        area_type=payload.areaType,
        area_code=payload.areaCode,
        start_time=payload.startTime,
        end_time=payload.endTime,
        announced_at=datetime.utcnow(),
        reason=payload.reason,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return PlannedMaintenanceOut.from_orm_record(record)


@router.get("", response_model=list[PlannedMaintenanceOut])
def list_maintenance_windows(db: Session = Depends(get_db)):
    records = db.query(PlannedMaintenance).order_by(PlannedMaintenance.start_time.desc()).limit(100).all()
    return [PlannedMaintenanceOut.from_orm_record(m) for m in records]
