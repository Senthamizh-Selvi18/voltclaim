"""
Twilio webhooks — the feature-phone intake channel.

Three ways to trigger this, all handled by the same two endpoints:
  1. A real missed call to a purchased Twilio number  -> /webhooks/twilio/voice
  2. A plain SMS to a purchased Twilio number           -> /webhooks/twilio/sms
  3. A WhatsApp message via Twilio's free Sandbox        -> /webhooks/twilio/sms

Keywords (SMS/WhatsApp only — a missed call can't carry any of these,
see incoming_call below):
  REG <AREA_TYPE> <AREA_CODE> [LANG]   -> one-time registration
  CONN <account_number>                  -> link this phone to a household connection
  OUT [FAULT] [HOURS_AGO]                -> open a new outage report
  BACK                                    -> close the open report
  STATUS                                  -> check your most recent report
  CANCEL                                  -> cancel a currently-open report (misdial/false start)
  STOP / START                            -> opt out of / back into all messages

Idempotency: every handler checks app/services/idempotency.py FIRST,
before touching anything else — a retried Twilio request (same
CallSid/MessageSid) is detected and safely ignored rather than
double-processed. This is the direct fix for "calls network issue".
"""

import os
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session
from twilio.twiml.voice_response import VoiceResponse
from twilio.twiml.messaging_response import MessagingResponse

from app.database import get_db
from app.models import ConsumerProfile, Channel, FaultType, AreaType
from app.services.reports_service import open_new_report, close_existing_report, find_open_report_for_phone
from app.services.fraud_checks import CooldownActiveError, DuplicateConnectionReportError
from app.services.idempotency import already_processed
from app.services.twilio_client import send_sms
from app.services.i18n import t, SUPPORTED_LANGUAGES, DEFAULT_LANGUAGE
from app.security import validate_twilio_signature
from app.rate_limit import limiter

router = APIRouter(prefix="/webhooks/twilio", tags=["twilio-webhooks"])

VALID_AREA_TYPES = {a.value for a in AreaType}

FAULT_TYPE_KEYWORDS = {
    "INDIVIDUAL": FaultType.individual,
    "HT": FaultType.ht_supply_failure,
    "TRANSFORMER": FaultType.transformer_lt_pillar,
    "SUBSTATION": FaultType.distribution_transformer,
}


def _max_retroactive_hours() -> float:
    """
    Addresses "if the user isn't home, how will they know / how do they
    report it": a consumer can report an outage that already started
    (and possibly already ended) some hours ago, once they're back and
    notice it — not just outages happening at the exact moment they
    text. Capped to stop "OUT 9999" from backdating a claim to before
    VoltClaim even existed for this consumer.
    """
    return float(os.getenv("MAX_RETROACTIVE_HOURS", "72"))  # 3 days


def _twiml_response(twiml_obj) -> Response:
    return Response(content=str(twiml_obj), media_type="application/xml")


def _empty_twiml_response() -> Response:
    """Used for a detected retry — Twilio still needs a valid TwiML
    response, but we deliberately send no NEW message (avoids texting the
    consumer twice for one retried delivery)."""
    return _twiml_response(MessagingResponse())


def _normalize_phone(raw: str) -> str:
    return (raw or "").replace("whatsapp:", "").strip()


def _get_profile(db: Session, phone: str) -> ConsumerProfile | None:
    return db.query(ConsumerProfile).filter(ConsumerProfile.phone_number == phone).first()


def _register(db: Session, phone: str, area_type_raw: str, area_code: str | None, language: str) -> ConsumerProfile:
    existing = _get_profile(db, phone)
    if existing:
        existing.area_type = AreaType(area_type_raw)
        existing.area_code = area_code
        existing.language = language
        existing.updated_at = datetime.utcnow()
        db.commit()
        return existing
    profile = ConsumerProfile(
        phone_number=phone,
        area_type=AreaType(area_type_raw),
        area_code=area_code,
        preferred_channel=Channel.sms,
        language=language,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def _closed_report_message(closed, lang: str) -> str:
    """
    Picks the right reply for a just-closed report, based on what
    ACTUALLY happened in close_existing_report — every distinct outcome
    (excluded, needs review, no compensation, auto-filed, pending review)
    gets its own honest message. None of these ever claims a stronger
    outcome than what really happened.
    """
    if closed.excluded_reason:
        return t("closed_maintenance_excluded", lang, hours=closed.outage_hours)
    if closed.needs_manual_review:
        return t("closed_needs_review", lang, hours=closed.outage_hours)
    if not closed.compensation_amount:
        return t("closed_no_compensation", lang, hours=closed.outage_hours)
    if closed.status.value == "filed":
        return t("closed_and_filed", lang, hours=closed.outage_hours, ref=closed.claim_reference_number, amount=closed.compensation_amount)
    return t("closed_pending_review", lang, hours=closed.outage_hours, amount=closed.compensation_amount)


@router.post("/voice", dependencies=[Depends(validate_twilio_signature)])
@limiter.limit("60/minute")
def incoming_call(
    request: Request,
    From: str = Form(...),
    To: str = Form(...),
    CallSid: str = Form(...),
    db: Session = Depends(get_db),
):
    """Handles an incoming call. Always rejects the call immediately —
    all the actual work happens here in the webhook, not on the call."""
    vr = VoiceResponse()
    vr.reject()

    if already_processed(db, CallSid):
        return _twiml_response(vr)  # still reject the (retried) call, but do nothing else

    From = _normalize_phone(From)
    profile = _get_profile(db, From)

    if not profile:
        send_sms(From, t("please_register_first", DEFAULT_LANGUAGE))
        return _twiml_response(vr)

    if profile.opted_out:
        send_sms(From, t("opted_out_blocked", profile.language))
        return _twiml_response(vr)

    lang = profile.language
    open_report = find_open_report_for_phone(db, From)

    if open_report:
        closed = close_existing_report(db, open_report, datetime.utcnow())
        closed.closed_by_sid = CallSid
        db.commit()
        send_sms(From, _closed_report_message(closed, lang))
    else:
        try:
            report = open_new_report(
                db,
                phone_number=From,
                channel=profile.preferred_channel,
                area_type=profile.area_type,
                area_code=profile.area_code,
                fault_type=FaultType.not_sure,
                outage_start=datetime.utcnow(),
                connection_id=profile.connection_id,
            )
        except CooldownActiveError as e:
            send_sms(From, t("cooldown_active", lang, minutes=e.minutes_remaining))
            return _twiml_response(vr)
        except DuplicateConnectionReportError:
            send_sms(From, t("duplicate_connection", lang))
            return _twiml_response(vr)
        report.created_by_sid = CallSid
        db.commit()
        confirmed_note = t("outage_logged_confirmed_note", lang) if report.detection_source.value == "auto" else ""
        send_sms(From, t("outage_logged", lang, confirmed_note=confirmed_note))

    return _twiml_response(vr)


@router.post("/sms", dependencies=[Depends(validate_twilio_signature)])
@limiter.limit("60/minute")
def incoming_sms(
    request: Request,
    From: str = Form(...),
    Body: str = Form(...),
    MessageSid: str = Form(...),
    db: Session = Depends(get_db),
):
    From = _normalize_phone(From)

    if already_processed(db, MessageSid):
        return _empty_twiml_response()

    mr = MessagingResponse()
    text = (Body or "").strip()
    parts = text.split()
    keyword = parts[0].upper() if parts else ""

    # --- STOP / START: privacy opt-out, checked before anything else ---
    if keyword in ("STOP", "UNSUBSCRIBE"):
        profile = _get_profile(db, From)
        if profile:
            profile.opted_out = True
            profile.updated_at = datetime.utcnow()
            db.commit()
        mr.message(t("opted_out", profile.language if profile else DEFAULT_LANGUAGE))
        return _twiml_response(mr)

    if keyword == "START":
        profile = _get_profile(db, From)
        if profile:
            profile.opted_out = False
            profile.updated_at = datetime.utcnow()
            db.commit()
        mr.message(t("opted_back_in", profile.language if profile else DEFAULT_LANGUAGE))
        return _twiml_response(mr)

    profile = _get_profile(db, From)
    if profile and profile.opted_out:
        mr.message(t("opted_out_blocked", profile.language))
        return _twiml_response(mr)

    # --- REG: one-time registration, optional trailing language code ---
    if keyword == "REG" and len(parts) >= 2:
        area_type_raw = parts[1].lower()
        rest = parts[2:]

        language = DEFAULT_LANGUAGE
        if rest and rest[-1].lower() in SUPPORTED_LANGUAGES:
            language = rest[-1].lower()
            rest = rest[:-1]
        area_code = rest[0] if rest else None

        if area_type_raw not in VALID_AREA_TYPES:
            mr.message(t("invalid_area_type", DEFAULT_LANGUAGE, area=parts[1]))
            return _twiml_response(mr)

        _register(db, From, area_type_raw, area_code, language)
        mr.message(t("registered", language))
        return _twiml_response(mr)

    # --- CONN: link this phone to a household connection/account number ---
    # This is the actual fix for "handle multiuser": once two phones
    # share a connection_id, they can't open duplicate reports for the
    # same outage, and don't count as independent peer corroboration of
    # each other (see fraud_checks.py).
    if keyword == "CONN":
        profile = _get_profile(db, From)
        if not profile:
            mr.message(t("please_register_first", DEFAULT_LANGUAGE))
            return _twiml_response(mr)
        if len(parts) < 2:
            mr.message(t("connection_link_usage", profile.language))
            return _twiml_response(mr)

        profile.connection_id = parts[1]
        profile.updated_at = datetime.utcnow()
        db.commit()
        mr.message(t("connection_linked", profile.language))
        return _twiml_response(mr)

    # --- STATUS: check the most recent report for this number ---
    if keyword == "STATUS":
        profile = _get_profile(db, From)
        lang = profile.language if profile else DEFAULT_LANGUAGE

        from app.models import Report
        latest = (
            db.query(Report)
            .filter(Report.phone_number == From)
            .order_by(Report.created_at.desc())
            .first()
        )
        if not latest:
            mr.message(t("status_no_reports", lang))
            return _twiml_response(mr)

        if latest.outage_end is None:
            line = f"open since {latest.outage_start.strftime('%Y-%m-%d %H:%M')}, text BACK once power returns"
        elif latest.claim_reference_number:
            line = f"{latest.status.value}, ref {latest.claim_reference_number}, Rs.{latest.compensation_amount}"
        else:
            line = f"{latest.status.value}"
        mr.message(t("status_report", lang, status_line=line))
        return _twiml_response(mr)

    # --- CANCEL: undo an accidentally-opened report (a genuine "false
    # call" self-correction — the direct fix for that concern) ---
    if keyword == "CANCEL":
        profile = _get_profile(db, From)
        lang = profile.language if profile else DEFAULT_LANGUAGE

        open_report = find_open_report_for_phone(db, From)
        if not open_report:
            mr.message(t("cancel_none_open", lang))
            return _twiml_response(mr)

        db.delete(open_report)
        db.commit()
        mr.message(t("cancelled", lang))
        return _twiml_response(mr)

    # --- OUT: open a new outage report ---
    # Optional 2nd/3rd words: a fault-type keyword (INDIVIDUAL / HT /
    # TRANSFORMER / SUBSTATION) and/or a number of hours ago the outage
    # actually started — order-independent, e.g. "OUT INDIVIDUAL 6" and
    # "OUT 6 INDIVIDUAL" both work. The hours-ago option is the direct
    # fix for "if the user isn't home, how will they know" — they can
    # report retroactively once they're back and notice, instead of only
    # being able to report an outage starting at the exact texting moment.
    if keyword in ("OUT", "OUTAGE"):
        profile = _get_profile(db, From)
        if not profile:
            mr.message(t("please_register_first", DEFAULT_LANGUAGE))
            return _twiml_response(mr)

        lang = profile.language
        if find_open_report_for_phone(db, From):
            mr.message(t("already_open", lang))
            return _twiml_response(mr)

        fault_type = FaultType.not_sure
        hours_ago = 0.0
        capped = False
        for token in parts[1:]:
            if token.upper() in FAULT_TYPE_KEYWORDS:
                fault_type = FAULT_TYPE_KEYWORDS[token.upper()]
            else:
                try:
                    requested_hours = float(token)
                    max_hours = _max_retroactive_hours()
                    if requested_hours > max_hours:
                        hours_ago = max_hours
                        capped = True
                    else:
                        hours_ago = max(0.0, requested_hours)
                except ValueError:
                    pass  # not a fault keyword and not a number -- ignore silently

        outage_start = datetime.utcnow() - timedelta(hours=hours_ago)

        try:
            report = open_new_report(
                db,
                phone_number=From,
                channel=profile.preferred_channel,
                area_type=profile.area_type,
                area_code=profile.area_code,
                fault_type=fault_type,
                outage_start=outage_start,
                connection_id=profile.connection_id,
            )
        except CooldownActiveError as e:
            mr.message(t("cooldown_active", lang, minutes=e.minutes_remaining))
            return _twiml_response(mr)
        except DuplicateConnectionReportError:
            mr.message(t("duplicate_connection", lang))
            return _twiml_response(mr)

        report.created_by_sid = MessageSid
        db.commit()

        confirmed_note = t("outage_logged_confirmed_note", lang) if report.detection_source.value == "auto" else ""
        if capped:
            confirmed_note += t("retroactive_capped_note", lang, hours=_max_retroactive_hours())
        mr.message(t("outage_logged", lang, confirmed_note=confirmed_note))
        return _twiml_response(mr)

    # --- BACK: close the open report ---
    if keyword in ("BACK", "RESTORED"):
        profile = _get_profile(db, From)
        lang = profile.language if profile else DEFAULT_LANGUAGE

        open_report = find_open_report_for_phone(db, From)
        if not open_report:
            mr.message(t("no_open_report", lang))
            return _twiml_response(mr)

        closed = close_existing_report(db, open_report, datetime.utcnow())
        closed.closed_by_sid = MessageSid
        db.commit()
        mr.message(_closed_report_message(closed, lang))
        return _twiml_response(mr)

    # --- fallback help ---
    lang = profile.language if profile else DEFAULT_LANGUAGE
    mr.message(t("help", lang))
    return _twiml_response(mr)
