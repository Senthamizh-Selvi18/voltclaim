"""
ORM models — Week 2 adds `OutageEvent`, the automatic-detection layer that
was missing in Week 1.

Design, matching the corrected Technical Approach flow:
  - `OutageEvent`  -> created by the DISCOM Outage API / smart-meter poller
                      (Step 1, "Automatic Trigger"). This is area-level,
                      not tied to one consumer.
  - `Report`        -> a consumer's missed call / SMS / app report
                      (Step 2, "Backup Confirmation"). When a new report is
                      created, we check for a matching open OutageEvent in
                      the same area. If found, the report is linked via
                      `outage_event_id` and its `detection_source` is
                      upgraded to "auto" — the system detected it first,
                      the consumer's call just confirmed and timestamped
                      it. If no match exists yet, the report stands alone
                      as "manual" and still works — this is the guaranteed,
                      always-on fallback the deck promises.

Week 1 fields (Report core columns, FaultType/AreaType/Channel/etc. enums)
are unchanged below — only additions are marked "-- Week 2".
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import Column, String, Float, DateTime, Enum, Boolean, Integer, ForeignKey, JSON, Text
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


class Channel(str, enum.Enum):
    sms = "sms"          # feature phone — status delivered by SMS
    app = "app"           # smartphone — status delivered in-app


class DetectionSource(str, enum.Enum):
    auto = "auto"          # DISCOM Outage API / smart-meter last-gasp signal
    manual = "manual"      # missed call / SMS backup + verification


class FaultType(str, enum.Enum):
    ht_supply_failure = "ht_supply_failure"
    transformer_lt_pillar = "transformer_lt_pillar"
    distribution_transformer = "distribution_transformer"
    individual = "individual"
    not_sure = "not_sure"   # consumer/system couldn't classify -> manual review


class AreaType(str, enum.Enum):
    corporation = "corporation"
    urban = "urban"
    municipality = "municipality"
    rural = "rural"


class ReportStatus(str, enum.Enum):
    reported = "reported"                # outage open, not yet closed
    calculated = "calculated"            # closed, compensation computed
    filed = "filed"                      # CGRF claim filed (Week 4 scope)
    under_review = "under_review"
    approved = "approved"
    credited = "credited"
    escalated = "escalated"              # Week 5 scope


# -- Week 2 -------------------------------------------------------------
class OutageSource(str, enum.Enum):
    discom_api = "discom_api"     # DISCOM SCADA / Outage Management System feed
    smart_meter = "smart_meter"   # smart-meter "last gasp" signal aggregator


class OutageEvent(Base):
    """
    An area-level outage detected automatically, before any consumer has
    necessarily reported anything. Created by the poller in
    app/services/discom_poller.py.
    """
    __tablename__ = "outage_events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    area_type = Column(Enum(AreaType), nullable=False)
    area_code = Column(String(50), nullable=False, index=True)  # feeder/circle identifier

    source = Column(Enum(OutageSource), nullable=False)
    detected_start = Column(DateTime, nullable=False)
    detected_end = Column(DateTime, nullable=True)  # null while the outage is still open

    raw_payload = Column(JSON, nullable=True)  # the original feed payload, kept for audit/debug

    created_at = Column(DateTime, default=datetime.utcnow)
# -------------------------------------------------------------------------


# -- Week 3 -------------------------------------------------------------
class ConsumerProfile(Base):
    """
    A missed call carries zero input beyond the caller's phone number —
    there's no way to ask "which area?" mid-ring. So area/fault
    classification for the missed-call channel is registered once, in
    advance, via a simple SMS keyword (see app/routers/twilio_webhook.py,
    the "REG" flow). After that, any missed call from a registered number
    is enough on its own to open or close a report.

    App users don't need this — the app collects area/fault type directly
    on every report, same as Week 1/2.
    """
    __tablename__ = "consumer_profiles"

    phone_number = Column(String(20), primary_key=True)
    area_type = Column(Enum(AreaType), nullable=False)
    area_code = Column(String(50), nullable=True)
    preferred_channel = Column(Enum(Channel), nullable=False, default=Channel.sms)
    language = Column(String(5), nullable=False, default="en")  # -- multi-language: "en", "ta", "hi"

    # -- multi-user households: the electricity connection/consumer
    # account number, if the household chooses to link it (via the "CONN"
    # keyword). Several phone numbers CAN share one connection_id — see
    # Report.connection_id below for what that actually changes.
    connection_id = Column(String(50), nullable=True, index=True)

    # -- privacy: a consumer can opt out via the "STOP" keyword. An
    # opted-out number's future OUT/BACK reports are rejected with a
    # reminder of how to opt back in ("START") rather than silently
    # processed. Existing filed claims are NOT deleted on opt-out — those
    # are retained as a legal/audit record of a real compensation claim,
    # same as any filed regulatory document would be. A real deployment
    # needs a full privacy policy and legal review beyond what a keyword
    # toggle can provide; this is a real, working control, not a complete
    # privacy compliance story on its own.
    opted_out = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
# -------------------------------------------------------------------------


class PlannedMaintenance(Base):
    """
    A DISCOM-announced maintenance window for a given area. Most DSOP-style
    regulations exclude PROPERLY NOTIFIED planned maintenance from the
    compensation obligation — the restoration-time guarantee is about
    unplanned failures, not scheduled work the utility told consumers about
    in advance.

    "Properly notified" is doing real work here: a maintenance record
    created (or backdated) with less than MIN_MAINTENANCE_NOTICE_HOURS
    warning before it starts does NOT exempt the DISCOM — see
    app/services/fraud_checks.py: check_planned_maintenance(). This stops
    "we're calling it maintenance now that a report came in" as a way to
    dodge a real compensation obligation.

    No real DISCOM feed publishes these yet (same honest caveat as
    OutageEvent) — for now this is populated via the admin endpoint in
    app/routers/maintenance.py, standing in for what a real integration
    would push automatically.
    """
    __tablename__ = "planned_maintenance"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    area_type = Column(Enum(AreaType), nullable=False)
    area_code = Column(String(50), nullable=True, index=True)

    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=False)
    announced_at = Column(DateTime, nullable=False, default=datetime.utcnow)  # when this was actually entered/published
    reason = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
# -------------------------------------------------------------------------


class ProcessedWebhook(Base):
    """
    Idempotency guard against Twilio's own retry behavior. If a webhook
    call times out or the network hiccups, Twilio retries the SAME
    request with the same CallSid/MessageSid a few times. Without this,
    a retried "OUT" could open two reports for one real outage, or a
    retried "BACK" could double-close/double-file. Each sid is recorded
    the first time it's actually processed; a repeat sid short-circuits
    to "already handled" instead of running the logic again.
    """
    __tablename__ = "processed_webhooks"

    sid = Column(String(64), primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow)
# -------------------------------------------------------------------------


class Report(Base):
    __tablename__ = "reports"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    phone_number = Column(String(20), nullable=False, index=True)
    channel = Column(Enum(Channel), nullable=False)
    detection_source = Column(Enum(DetectionSource), nullable=False, default=DetectionSource.manual)

    # -- Week 2: link to the auto-detected event this report was matched
    # against, if any. Nullable — a report is still valid with no match.
    outage_event_id = Column(UUID(as_uuid=True), ForeignKey("outage_events.id"), nullable=True)

    fault_type = Column(Enum(FaultType), nullable=False, default=FaultType.not_sure)
    area_type = Column(Enum(AreaType), nullable=False)
    area_code = Column(String(50), nullable=True)  # -- Week 2: used to match against OutageEvent
    needs_manual_review = Column(Boolean, nullable=False, default=False)

    # -- multi-state: which state's DSOP-equivalent rules apply. Only
    # "tamil_nadu" has real, verified regulation numbers (see
    # app/rule_engine.py) — any other value is rejected with a clear
    # error rather than silently using wrong/invented figures.
    state = Column(String(30), nullable=False, default="tamil_nadu")

    # -- multi-user households: the electricity connection/consumer
    # account number, copied from the reporter's ConsumerProfile at
    # creation time if they've linked one via "CONN". Used to (a) stop
    # a family's own multiple phone numbers from "corroborating" each
    # other as if they were independent households, and (b) block a
    # second billable report for the same connection while one is
    # already open, regardless of which household member sends it.
    connection_id = Column(String(50), nullable=True, index=True)

    # -- idempotency: the Twilio CallSid/MessageSid that created or
    # closed this report, so a retried webhook delivery can be detected
    # and ignored instead of double-processed. Nullable because
    # app-channel reports (Week 1) don't go through Twilio at all.
    created_by_sid = Column(String(64), nullable=True, index=True)
    closed_by_sid = Column(String(64), nullable=True, index=True)

    outage_start = Column(DateTime, nullable=False)
    outage_end = Column(DateTime, nullable=True)   # null while outage is ongoing
    outage_hours = Column(Float, nullable=True)     # filled in when closed

    standard_hours = Column(Float, nullable=True)
    delay_hours = Column(Float, nullable=True)
    compensation_amount = Column(Integer, nullable=True)
    blocks = Column(Integer, nullable=True)

    status = Column(Enum(ReportStatus), nullable=False, default=ReportStatus.reported)

    # -- trust/anti-fraud: was this report confirmed by real grid data or
    # by other independent reports in the same area, or is it a single
    # unconfirmed report awaiting manual review?
    verified = Column(Boolean, nullable=False, default=False)
    verification_method = Column(String(30), nullable=False, default="unverified")  # discom_match | peer_corroboration | unverified | implausible_duration

    # -- planned-maintenance exclusion: set when this outage overlaps a
    # properly-notified PlannedMaintenance window (see
    # fraud_checks.check_planned_maintenance). A maintenance-excluded
    # report is NOT the same as "unverified" — it's a deterministic legal
    # exclusion, not an ambiguous case awaiting review, so it never enters
    # the manual-review queue and compensation_amount is forced to 0
    # regardless of what the rule engine would otherwise have computed.
    excluded_reason = Column(Text, nullable=True)

    # -- Week 4: claim filing
    claim_reference_number = Column(String(40), nullable=True, unique=True, index=True)
    claim_document = Column(Text, nullable=True)  # rendered CGRF-format claim text
    filed_at = Column(DateTime, nullable=True)

    # -- Week 5: escalation tracking
    under_review_at = Column(DateTime, nullable=True)  # set when status -> under_review; deadline clock starts here
    escalated_at = Column(DateTime, nullable=True)      # set when the escalation job actually escalates it

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
