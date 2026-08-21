"""
Idempotency guard against Twilio's own retry behavior — this is the
actual fix for "calls network issue": if a webhook response is slow or a
network hiccup happens, Twilio retries the SAME request (same CallSid or
MessageSid) a few times. Without this, a retried "OUT" could silently
open two reports for one real outage, or a retried "BACK" could
double-close/double-file a claim.
"""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ProcessedWebhook


def already_processed(db: Session, sid: str) -> bool:
    """
    Returns True if this Twilio SID has been seen before (caller should
    short-circuit and NOT reprocess). Returns False and records the SID
    if this is genuinely the first time — safe even under a race between
    two near-simultaneous retries, via the unique-constraint fallback.
    """
    if not sid:
        return False  # defensive: never block processing just because Twilio omitted a SID

    existing = db.query(ProcessedWebhook).filter(ProcessedWebhook.sid == sid).first()
    if existing:
        return True

    db.add(ProcessedWebhook(sid=sid))
    try:
        db.commit()
    except IntegrityError:
        # Another concurrent request for the same retried SID won the
        # race and inserted it first — still means "already processed"
        # from this request's point of view.
        db.rollback()
        return True
    return False
