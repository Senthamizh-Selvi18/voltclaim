"""
Thin wrapper around the Twilio SDK for sending status SMS to feature-phone
users, per Step 6 of the Technical Approach: "status via SMS (feature
phone) or app (smartphone)."

Guarded by ENABLE_TWILIO_SMS (default "false") so that:
  - Local dev and `pytest` never need real Twilio credentials and never
    make real network calls or incur any cost.
  - Turning it on for the actual demo is a one-line env change once you
    have a Twilio trial account (free) and a phone number.

Twilio's trial account sends real SMS for free up to the trial credit,
with a "Sent from your Twilio trial account" prefix on each message —
that's expected and fine for a hackathon demo.
"""

import os
import logging

logger = logging.getLogger("twilio_client")

ENABLE_TWILIO_SMS = os.getenv("ENABLE_TWILIO_SMS", "false").lower() == "true"
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER")

_client = None


def _get_client():
    global _client
    if _client is None:
        from twilio.rest import Client
        _client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    return _client


def send_sms(to: str, body: str) -> bool:
    """
    Sends an SMS status update. Returns True if a send was attempted
    successfully, False otherwise. Never raises — a failed SMS should
    never take down the webhook that triggered it.
    """
    if not ENABLE_TWILIO_SMS:
        logger.info(f"[twilio_client] (SMS disabled, would send to {to}): {body}")
        return False

    if not (TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER):
        logger.warning("[twilio_client] ENABLE_TWILIO_SMS=true but credentials are missing in .env")
        return False

    try:
        client = _get_client()
        client.messages.create(to=to, from_=TWILIO_FROM_NUMBER, body=body)
        return True
    except Exception as exc:
        logger.warning(f"[twilio_client] send_sms failed: {exc}")
        return False
