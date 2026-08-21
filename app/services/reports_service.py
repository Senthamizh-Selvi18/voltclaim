"""
Shared report-lifecycle logic. Both app/routers/reports.py (the REST API,
used by the Flutter app) and app/routers/twilio_webhook.py (the missed-call
IVR, used by feature phones) create and close reports through these same
two functions — so a report behaves identically no matter which channel
it came in on.

This module owns the full trust/anti-fraud decision chain and automatic
claim filing:

  open_new_report()    -> rejects the request outright (before writing
                           anything) if this phone number is opening
                           reports too fast (CooldownActiveError), or if
                           this connection_id already has an open report
                           from another household member's phone
                           (DuplicateConnectionReportError).

  close_existing_report() -> after calculating compensation:
                           1. checks for planned-maintenance exclusion
                              (deterministic, skips everything else if it
                              applies — compensation forced to 0, never
                              enters manual review)
                           2. otherwise decides whether the report is
                              "verified" (see app/services/fraud_checks.py)
                              and, if so, AUTOMATICALLY generates and
                              files the claim right here
                           3. on a genuine grid-confirmed verification,
                              also notifies other registered consumers in
                              the same area who haven't reported anything
                              themselves (they might not be home)

An unverified, non-excluded report still lands in "calculated" status,
waiting for a human to review and manually file it via
POST /api/reports/{id}/file.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.models import Report, ReportStatus, DetectionSource, Channel, FaultType, AreaType
from app.rule_engine import calculate_compensation
from app.services.matching import find_matching_outage_event
from app.services.fraud_checks import (
    check_cooldown,
    check_duplicate_connection,
    check_planned_maintenance,
    determine_verification,
    notify_other_households_in_area,
)
from app.services.claim_generator import generate_claim_reference, generate_claim_document
from app.services.twilio_client import send_sms


def open_new_report(
    db: Session,
    phone_number: str,
    channel: Channel,
    area_type: AreaType,
    area_code: Optional[str],
    fault_type: FaultType,
    outage_start: datetime,
    detection_source: DetectionSource = DetectionSource.manual,
    connection_id: Optional[str] = None,
    state: str = "tamil_nadu",
) -> Report:
    """
    Creates a new outage report, auto-matching it against any open
    OutageEvent for the same area (see app/services/matching.py).

    Raises fraud_checks.CooldownActiveError if this phone number closed a
    report too recently, or fraud_checks.DuplicateConnectionReportError
    if connection_id is given and already has an open report from
    another number — callers should catch these and turn them into an
    appropriate user-facing message (an SMS reply, or an HTTP 429/409).
    Neither writes anything to the database before raising.
    """
    check_cooldown(db, phone_number)
    check_duplicate_connection(db, connection_id)

    matched_event = find_matching_outage_event(db, area_type, area_code, outage_start)
    final_detection_source = DetectionSource.auto if matched_event else detection_source

    report = Report(
        phone_number=phone_number,
        channel=channel,
        detection_source=final_detection_source,
        outage_event_id=matched_event.id if matched_event else None,
        fault_type=fault_type,
        area_type=area_type,
        area_code=area_code,
        needs_manual_review=(fault_type == FaultType.not_sure),
        outage_start=outage_start,
        status=ReportStatus.reported,
        connection_id=connection_id,
        state=state,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def close_existing_report(db: Session, report: Report, outage_end: datetime) -> Report:
    """
    Closes an open report: records outage_end, computes duration, checks
    for a planned-maintenance exclusion, and — if not excluded — runs the
    rule engine, determines verification, and auto-files if verified.
    """
    report.outage_end = outage_end
    report.outage_hours = (outage_end - report.outage_start).total_seconds() / 3600

    # -- Planned maintenance is checked FIRST and is a deterministic
    # exclusion, not an ambiguous case. A maintenance-excluded report
    # never enters verification or the manual-review queue at all.
    exclusion_reason = check_planned_maintenance(db, report)
    if exclusion_reason:
        report.excluded_reason = exclusion_reason
        report.standard_hours = None
        report.delay_hours = None
        report.compensation_amount = 0
        report.blocks = 0
        report.status = ReportStatus.calculated
        db.commit()
        db.refresh(report)
        return report

    result = calculate_compensation(report.fault_type, report.area_type, report.outage_hours, state=report.state)
    report.standard_hours = result["standardHours"]
    report.delay_hours = result["delayHours"]
    report.compensation_amount = result["compensationAmount"]
    report.blocks = result["blocks"]
    report.needs_manual_review = report.needs_manual_review or result["needsManualReview"]
    report.status = ReportStatus.calculated

    verified, method = determine_verification(db, report)
    report.verified = verified
    report.verification_method = method

    if verified and not report.needs_manual_review and report.compensation_amount and report.compensation_amount > 0:
        report.claim_reference_number = generate_claim_reference(report)
        report.filed_at = datetime.utcnow()
        report.claim_document = generate_claim_document(report)
        report.status = ReportStatus.filed

    db.commit()
    db.refresh(report)

    # -- "If the user isn't home, how will they know?" — on a genuine
    # grid-confirmed outage (not a single unconfirmed report), let other
    # registered consumers in the same area know, even if they haven't
    # reported anything themselves.
    if method == "discom_match":
        notify_other_households_in_area(db, report, send_sms)

    return report


def find_open_report_for_phone(db: Session, phone_number: str) -> Optional[Report]:
    """The most recent still-open report (outage_end is null) for a given
    phone number — used to decide whether an incoming missed call means
    'outage started' or 'power's back, close it out'."""
    return (
        db.query(Report)
        .filter(Report.phone_number == phone_number, Report.outage_end.is_(None))
        .order_by(Report.created_at.desc())
        .first()
    )
