"""
Escalation logic — Week 5.

Regulation 24 requires TANGEDCO to have auto-escalation as part of its
CRM (see the deck's Section 4), but the exact statutory response-time
deadline for a CGRF complaint under review isn't part of the regulation
text this project has verified (Regulations 20-23 cover restoration
times and compensation slabs, not a specific CGRF response SLA). Rather
than invent a number and present it as law, `ESCALATION_DEADLINE_HOURS`
is a configurable placeholder — confirm the real CGRF response deadline
for your pilot circle and set it accordingly before relying on this for
anything beyond a demo.

How it works: any report sitting in `under_review` for longer than
ESCALATION_DEADLINE_HOURS (measured from `under_review_at`, i.e. when the
DISCOM actually picked it up — not from when it was first filed) gets
flipped to `escalated` and the consumer is texted. This mirrors the
deck's "if the DISCOM misses its own response deadline, the claim
auto-escalates to the SERC" line — for a hackathon, "escalates" means the
status change + notification; a real SERC API integration is out of
scope here since no such public API exists to integrate with.
"""

import os
import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Report, ReportStatus
from app.services.twilio_client import send_sms

logger = logging.getLogger("escalation")

scheduler = BackgroundScheduler()


def _deadline_hours() -> float:
    # Read at call time, not at module import time — a module-level
    # constant here would get "frozen" to whatever ESCALATION_DEADLINE_HOURS
    # was set to the first time this module got imported in a process
    # (e.g. by an earlier test file), ignoring any later os.environ change.
    return float(os.getenv("ESCALATION_DEADLINE_HOURS", "168"))


def _check_interval_seconds() -> int:
    return int(os.getenv("ESCALATION_CHECK_INTERVAL_SECONDS", "3600"))


def run_escalation_check(db: Session) -> list[Report]:
    """
    Finds every report stuck in 'under_review' past the configured
    deadline and escalates it. Returns the list of reports that were
    just escalated (empty if none were overdue) — used both by the
    scheduled job and by the manual trigger endpoint.
    """
    cutoff = datetime.utcnow() - timedelta(hours=_deadline_hours())

    overdue = (
        db.query(Report)
        .filter(
            Report.status == ReportStatus.under_review,
            Report.under_review_at.isnot(None),
            Report.under_review_at <= cutoff,
        )
        .all()
    )

    for report in overdue:
        report.status = ReportStatus.escalated
        report.escalated_at = datetime.utcnow()
        send_sms(
            report.phone_number,
            f"VoltClaim: your claim {report.claim_reference_number} has been "
            "escalated to the State Electricity Regulatory Commission (SERC) "
            "after the DISCOM's response deadline passed. We'll keep you updated.",
        )

    if overdue:
        db.commit()
        logger.info(f"[escalation] escalated {len(overdue)} report(s)")

    return overdue


def _scheduled_run():
    db = SessionLocal()
    try:
        run_escalation_check(db)
    except Exception as exc:
        # Never let a failed check take down the scheduler thread.
        logger.warning(f"[escalation] check failed: {exc}")
    finally:
        db.close()


def start_scheduler():
    if scheduler.running:
        return
    scheduler.add_job(_scheduled_run, "interval", seconds=_check_interval_seconds(), id="escalation_check", replace_existing=True)
    scheduler.start()
    logger.info(f"[escalation] started, checking every {_check_interval_seconds()}s, deadline {_deadline_hours()}h")


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
