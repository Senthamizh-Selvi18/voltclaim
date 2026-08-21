"""
Trust and anti-fraud checks — the logic that decides whether a report is
trustworthy enough to auto-file a real compensation claim, versus needing
a human to look at it first.

Checks, in the order they're actually applied (see
reports_service.close_existing_report and open_new_report):

0. Duplicate-connection — does an open report ALREADY exist for this
   household's connection_id (regardless of which family member's phone
   is reporting)? If so, reject creating a second one rather than paying
   out twice for one physical outage. This is the direct fix for
   "handle multiuser": a family member's phone numbers no longer count
   as independent evidence of anything, and can't double-claim.

1. Cooldown — does this phone number's report history look like normal
   use, or like someone rapidly opening/closing reports to farm
   compensation?

2. Planned maintenance — does this outage overlap a PROPERLY NOTIFIED
   DISCOM maintenance window? If so, it's excluded from compensation
   entirely — this is a deterministic legal exclusion, not something a
   human needs to review.

3. Plausibility — is the reported outage duration even physically
   sensible?

4. Peer corroboration — did other, DIFFERENT households (not just
   different phone numbers within the SAME household) report an outage
   in the same area around the same time? Reports sharing a
   connection_id with the report being checked are excluded from this
   count — a family of four texting from four phones is one household's
   evidence, not four independent ones.

None of this requires DISCOM/SCADA access to work — it's built entirely
from reports (and, for maintenance, admin-entered records) the system
already has.
"""

import os
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.models import Report, AreaType, PlannedMaintenance, ReportStatus


def _cooldown_minutes() -> int:
    return int(os.getenv("REOPEN_COOLDOWN_MINUTES", "30"))


def _min_plausible_minutes() -> float:
    return float(os.getenv("MIN_PLAUSIBLE_OUTAGE_MINUTES", "5"))


def _max_plausible_hours() -> float:
    return float(os.getenv("MAX_PLAUSIBLE_OUTAGE_HOURS", "720"))  # 30 days


def _min_corroborating_reports() -> int:
    return int(os.getenv("MIN_CORROBORATING_REPORTS", "2"))


def _corroboration_window_hours() -> float:
    return float(os.getenv("CORROBORATION_WINDOW_HOURS", "3"))


def _min_maintenance_notice_hours() -> float:
    """
    How far in advance a maintenance window must have been ANNOUNCED
    (announced_at, not start_time) before its start_time, for it to
    actually exempt the DISCOM from compensation. Stops "we're calling
    it maintenance now" from being used to dodge a real obligation after
    the fact.
    """
    return float(os.getenv("MIN_MAINTENANCE_NOTICE_HOURS", "24"))


class CooldownActiveError(Exception):
    """Raised when a phone number tries to open a new report too soon
    after closing its last one — the fastest, cheapest fraud signal to
    check, before any database aggregation is needed."""
    def __init__(self, minutes_remaining: float):
        self.minutes_remaining = minutes_remaining
        super().__init__(f"Please wait before reporting again ({minutes_remaining:.0f} min remaining)")


class DuplicateConnectionReportError(Exception):
    """
    Raised when a report is opened with a connection_id that already has
    an open report from ANY phone number — including a different one.
    One physical electricity connection should only ever have one open
    outage report at a time, no matter how many household members text
    in about it.
    """
    def __init__(self, existing_report_id):
        self.existing_report_id = existing_report_id
        super().__init__(
            f"An outage report is already open for this connection "
            f"(report {existing_report_id}) — reported by another number "
            f"in the household, or by you earlier."
        )


def check_cooldown(db: Session, phone_number: str) -> None:
    """Raises CooldownActiveError if this phone closed a report too
    recently. Does nothing (no return value) if it's fine to proceed —
    call it, don't check its return."""
    last_closed = (
        db.query(Report)
        .filter(Report.phone_number == phone_number, Report.outage_end.isnot(None))
        .order_by(Report.outage_end.desc())
        .first()
    )
    if not last_closed:
        return

    elapsed = datetime.utcnow() - last_closed.outage_end
    cooldown = timedelta(minutes=_cooldown_minutes())
    if elapsed < cooldown:
        remaining = (cooldown - elapsed).total_seconds() / 60
        raise CooldownActiveError(remaining)


def check_duplicate_connection(db: Session, connection_id: Optional[str]) -> None:
    """
    Raises DuplicateConnectionReportError if this connection_id already
    has an open report. No-op (including when connection_id is None —
    a household that hasn't linked an account gets no duplicate
    protection, same as before this feature existed) otherwise.
    """
    if not connection_id:
        return
    existing = (
        db.query(Report)
        .filter(Report.connection_id == connection_id, Report.outage_end.is_(None))
        .order_by(Report.created_at.desc())
        .first()
    )
    if existing:
        raise DuplicateConnectionReportError(existing.id)


def is_plausible_duration(outage_hours: float) -> bool:
    """A 'sanity check' on the outage length. Too short to be a real
    grid failure, or too long to be a single outage rather than an
    abandoned/forgotten report, are both treated as implausible."""
    if outage_hours is None:
        return True  # ongoing outage, nothing to check yet
    min_hours = _min_plausible_minutes() / 60
    return min_hours <= outage_hours <= _max_plausible_hours()


def check_planned_maintenance(db: Session, report: Report) -> Optional[str]:
    """
    Returns a human-readable exclusion reason if this report's outage
    window overlaps a PROPERLY NOTIFIED PlannedMaintenance record for the
    same area, else None.

    "Properly notified" means announced_at is at least
    MIN_MAINTENANCE_NOTICE_HOURS before start_time — a maintenance record
    created (or backdated) after the fact, or with too little warning,
    does NOT exempt the DISCOM. This is the real content of "what if the
    outage is for maintenance": maintenance only excuses the DISCOM if
    consumers genuinely had a chance to know in advance.
    """
    if not report.outage_end:
        return None  # still open, nothing to check yet

    query = db.query(PlannedMaintenance).filter(
        PlannedMaintenance.area_type == report.area_type,
        PlannedMaintenance.start_time <= report.outage_end,
        PlannedMaintenance.end_time >= report.outage_start,
    )
    if report.area_code:
        query = query.filter(
            (PlannedMaintenance.area_code == report.area_code) | (PlannedMaintenance.area_code.is_(None))
        )

    for window in query.all():
        notice = window.start_time - window.announced_at
        if notice >= timedelta(hours=_min_maintenance_notice_hours()):
            return (
                f"Overlaps announced maintenance window {window.start_time.strftime('%Y-%m-%d %H:%M')}"
                f"–{window.end_time.strftime('%Y-%m-%d %H:%M')} "
                f"(announced {notice.total_seconds() / 3600:.1f}h in advance)"
                + (f": {window.reason}" if window.reason else "")
            )
    return None


def count_corroborating_reports(
    db: Session,
    area_type: AreaType,
    area_code: Optional[str],
    outage_start: datetime,
    exclude_phone: str,
    exclude_connection_id: Optional[str] = None,
) -> int:
    """
    Counts DISTINCT phone numbers (other than this one, and other than
    any phone sharing this report's connection_id) that reported an
    outage in the same area within CORROBORATION_WINDOW_HOURS of this
    report's start time.

    Excluding same-connection numbers is the actual fix for "handle
    multiuser": without it, one household registering 3 phones under the
    same connection could "corroborate itself" into auto-filing — which
    isn't independent evidence of anything, just the same household
    texting from multiple phones.
    """
    window = timedelta(hours=_corroboration_window_hours())
    query = db.query(Report.phone_number).filter(
        Report.area_type == area_type,
        Report.phone_number != exclude_phone,
        Report.outage_start >= outage_start - window,
        Report.outage_start <= outage_start + window,
    )
    if area_code:
        query = query.filter(Report.area_code == area_code)
    if exclude_connection_id:
        query = query.filter(
            (Report.connection_id != exclude_connection_id) | (Report.connection_id.is_(None))
        )

    return query.distinct().count()


def determine_verification(db: Session, report: Report) -> tuple[bool, str]:
    """
    The actual trust decision. Returns (verified: bool, method: str).

    A report is "verified" — meaning trustworthy enough to auto-file a
    real claim without a human reviewing it first — only if:
      - its duration is plausible, AND
      - EITHER it was matched against real DISCOM/smart-meter data
        (detection_source == "auto"), OR at least
        MIN_CORROBORATING_REPORTS other distinct, DIFFERENT-HOUSEHOLD
        phone numbers reported an outage in the same area around the
        same time.

    Everything else stays unverified and waits for manual filing.

    Note: planned-maintenance exclusion is checked SEPARATELY and
    earlier, in close_existing_report — a maintenance-excluded report
    never reaches this function at all, since "verified but excluded" and
    "not verified" are different things (see Report.excluded_reason).
    """
    if not is_plausible_duration(report.outage_hours):
        return False, "implausible_duration"

    if report.detection_source.value == "auto":
        return True, "discom_match"

    corroboration = count_corroborating_reports(
        db, report.area_type, report.area_code, report.outage_start,
        report.phone_number, report.connection_id,
    )
    if corroboration >= _min_corroborating_reports():
        return True, "peer_corroboration"

    return False, "unverified"


def notify_other_households_in_area(db, report: Report, send_sms_fn) -> int:
    """
    Addresses "if the user isn't home, how will they know power is off":
    when a report becomes grid-verified (detection_source == 'auto' —
    meaning the outage is confirmed at the AREA level, not just for this
    one consumer), every OTHER registered consumer in the same area gets
    a heads-up SMS, even if they never reported anything themselves
    because they weren't home to notice. This does not require them to
    do anything; it's purely informational, and their own outage report
    (if any) still goes through the normal flow independently.

    Returns the number of consumers notified, for logging/testing.
    """
    from app.models import ConsumerProfile
    from app.services.i18n import t

    if report.detection_source.value != "auto":
        return 0  # only broadcast on genuine grid confirmation, not a single unconfirmed report

    query = db.query(ConsumerProfile).filter(
        ConsumerProfile.area_type == report.area_type,
        ConsumerProfile.phone_number != report.phone_number,
        ConsumerProfile.opted_out.is_(False),
    )
    if report.area_code:
        query = query.filter(ConsumerProfile.area_code == report.area_code)

    notified = 0
    for profile in query.all():
        send_sms_fn(profile.phone_number, t("area_outage_notice", profile.language, area_code=report.area_code or report.area_type.value))
        notified += 1
    return notified
