import uuid
from datetime import datetime
from typing import Optional, List

from pydantic import BaseModel, Field

from app.models import Channel, DetectionSource, FaultType, AreaType, ReportStatus, OutageSource


# ---------------------------------------------------------------------------
# /api/calculate — pure rule-engine contract (no DB write)
# ---------------------------------------------------------------------------
class CalculateRequest(BaseModel):
    faultType: FaultType
    areaType: AreaType
    outageHours: float = Field(..., ge=0)


class CalculateResponse(BaseModel):
    standardHours: Optional[float]
    delayHours: Optional[float]
    compensationAmount: Optional[int]
    blocks: Optional[int]
    needsManualReview: bool = False
    possibleRange: Optional[dict] = None  # only populated for faultType = not_sure


# ---------------------------------------------------------------------------
# /api/reports — channel-aware outage reports (Twilio IVR/SMS or app)
# ---------------------------------------------------------------------------
class ReportCreate(BaseModel):
    phoneNumber: str = Field(..., min_length=6, max_length=20)
    channel: Channel
    detectionSource: DetectionSource = DetectionSource.manual
    faultType: FaultType = FaultType.not_sure
    areaType: AreaType
    areaCode: Optional[str] = Field(
        None, description="Feeder/circle identifier, e.g. 'CHN-COR-14'. Used to match "
        "against an auto-detected OutageEvent for the same area. Optional — matching "
        "falls back to areaType alone if omitted."
    )
    outageStart: datetime
    connectionId: Optional[str] = Field(
        None, description="Electricity connection/account number. If provided, links this "
        "report to a household — a second open report on the same connectionId is rejected "
        "rather than treated as an independent claim (see fraud_checks.py)."
    )
    state: str = Field(
        "tamil_nadu", description="Which state's compensation regulation applies. Only "
        "'tamil_nadu' has real, verified figures configured — any other value is rejected."
    )


class ReportClose(BaseModel):
    outageEnd: datetime


class ReportOut(BaseModel):
    id: uuid.UUID
    phoneNumber: str
    channel: Channel
    detectionSource: DetectionSource
    outageEventId: Optional[uuid.UUID]
    faultType: FaultType
    areaType: AreaType
    areaCode: Optional[str]
    needsManualReview: bool
    state: str
    connectionId: Optional[str]
    outageStart: datetime
    outageEnd: Optional[datetime]
    outageHours: Optional[float]
    standardHours: Optional[float]
    delayHours: Optional[float]
    compensationAmount: Optional[int]
    blocks: Optional[int]
    status: ReportStatus
    verified: bool
    verificationMethod: str
    excludedReason: Optional[str]
    claimReferenceNumber: Optional[str]
    filedAt: Optional[datetime]
    underReviewAt: Optional[datetime]
    escalatedAt: Optional[datetime]
    createdAt: datetime

    class Config:
        from_attributes = True

    @classmethod
    def from_orm_report(cls, r, mask_phone: bool = False):
        from app.services.privacy import mask_phone_number
        phone = mask_phone_number(r.phone_number) if mask_phone else r.phone_number
        return cls(
            id=r.id,
            phoneNumber=phone,
            channel=r.channel,
            detectionSource=r.detection_source,
            outageEventId=r.outage_event_id,
            faultType=r.fault_type,
            areaType=r.area_type,
            areaCode=r.area_code,
            needsManualReview=r.needs_manual_review,
            state=r.state,
            connectionId=r.connection_id,
            outageStart=r.outage_start,
            outageEnd=r.outage_end,
            outageHours=r.outage_hours,
            standardHours=r.standard_hours,
            delayHours=r.delay_hours,
            compensationAmount=r.compensation_amount,
            blocks=r.blocks,
            status=r.status,
            verified=r.verified,
            verificationMethod=r.verification_method,
            excludedReason=r.excluded_reason,
            claimReferenceNumber=r.claim_reference_number,
            filedAt=r.filed_at,
            underReviewAt=r.under_review_at,
            escalatedAt=r.escalated_at,
            createdAt=r.created_at,
        )


# ---------------------------------------------------------------------------
# -- Week 4: claim filing and manual status advancement
# ---------------------------------------------------------------------------
class ClaimDocumentOut(BaseModel):
    claimReferenceNumber: str
    filedAt: datetime
    document: str


ADVANCEABLE_STATUSES = ["under_review", "approved", "credited"]


class AdvanceStatusRequest(BaseModel):
    status: ReportStatus = Field(..., description=f"One of: {', '.join(ADVANCEABLE_STATUSES)}")


# ---------------------------------------------------------------------------
# -- Week 6: transparency dashboard (aggregated, anonymized — no phone
# numbers or individual report IDs, matching the deck's Section 3.5)
# ---------------------------------------------------------------------------
class OutageEventOut(BaseModel):
    id: uuid.UUID
    areaType: AreaType
    areaCode: str
    source: OutageSource
    detectedStart: datetime
    detectedEnd: Optional[datetime]
    createdAt: datetime

    class Config:
        from_attributes = True

    @classmethod
    def from_orm_event(cls, e):
        return cls(
            id=e.id,
            areaType=e.area_type,
            areaCode=e.area_code,
            source=e.source,
            detectedStart=e.detected_start,
            detectedEnd=e.detected_end,
            createdAt=e.created_at,
        )


class DashboardSummaryOut(BaseModel):
    totalReports: int
    totalClaimsFiled: int
    totalVerified: int = Field(0, description="Reports auto-verified via DISCOM match or peer corroboration (see fraud_checks.py)")
    totalCompensationCredited: int
    totalCompensationPending: int
    totalEscalated: int
    avgDelayHours: Optional[float]
    complianceRate: Optional[float] = Field(
        None, description="Share (0-1) of closed reports where the DISCOM met its "
        "promised restoration time (delayHours == 0). Null if there are no closed reports yet."
    )
    escalationRatePercent: float = Field(
        0.0, description="Share (0-100) of filed claims that ended up escalated to the SERC."
    )


class AreaPerformanceOut(BaseModel):
    areaType: AreaType
    areaCode: Optional[str]
    totalReports: int
    avgDelayHours: Optional[float]
    totalCompensation: int
    escalatedCount: int
    escalationRatePercent: float


class FaultTypeStatsOut(BaseModel):
    faultType: FaultType
    reportCount: int
    avgDelayHours: Optional[float]
    totalCompensation: int


# ---------------------------------------------------------------------------
# -- Planned maintenance windows (admin-entered; see app/routers/maintenance.py)
# ---------------------------------------------------------------------------
class MaintenanceCreate(BaseModel):
    areaType: AreaType
    areaCode: Optional[str] = Field(None, description="Leave blank to cover the whole areaType, not just one feeder/circle.")
    startTime: datetime
    endTime: datetime
    reason: Optional[str] = None


class MaintenanceOut(BaseModel):
    id: uuid.UUID
    areaType: AreaType
    areaCode: Optional[str]
    startTime: datetime
    endTime: datetime
    announcedAt: datetime
    reason: Optional[str]
    createdAt: datetime

    class Config:
        from_attributes = True

    @classmethod
    def from_orm_maintenance(cls, m):
        return cls(
            id=m.id,
            areaType=m.area_type,
            areaCode=m.area_code,
            startTime=m.start_time,
            endTime=m.end_time,
            announcedAt=m.announced_at,
            reason=m.reason,
            createdAt=m.created_at,
        )
