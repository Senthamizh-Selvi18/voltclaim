"""
Minimal API-key auth for admin/ops-triggered endpoints — Week 7.

This protects the actions a real deployment would restrict to staff, not
the consumer-facing app:
  - filing a claim (a legally meaningful action)
  - advancing a claim through under_review -> approved -> credited
  - manually triggering the escalation check

Deliberately simple: a single shared secret in ADMIN_API_KEY, checked via
the X-API-Key header. This is NOT the same as real production auth (no
per-user identity, no scopes, no token expiry, no audit log of who did
what) — see the README's "is this production-ready" section for what a
real deployment would need instead. For a hackathon demo where "admin" is
literally the two people who built it, a shared key stops the endpoints
being wide open to the internet, which is the actual risk this closes.

Fails closed: if ADMIN_API_KEY isn't set at all, protected endpoints are
blocked entirely (503) rather than silently left open. This is
deliberate — an unset secret should never mean "no auth," it should mean
"this deployment isn't configured yet."
"""

import os
import hmac
import logging

from fastapi import Header, HTTPException, status, Request

logger = logging.getLogger("security")


def require_admin_key(x_api_key: str = Header(None, description="Shared admin secret, set via ADMIN_API_KEY")):
    expected = os.getenv("ADMIN_API_KEY")

    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin API key not configured on this server (set ADMIN_API_KEY in .env)",
        )

    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid X-API-Key header",
        )

    return True


def is_admin_request(x_api_key: str = Header(None, description="Shared admin secret, set via ADMIN_API_KEY")) -> bool:
    """
    Soft version of require_admin_key — returns True/False instead of
    raising. Used where an endpoint should work for anyone (no fail-closed
    503), but can optionally show more to a holder of the real admin key.
    Currently used by GET /api/reports to decide whether to mask phone
    numbers (see app/services/privacy.py) — an ops person with the real
    key sees full numbers, everyone else sees masked ones.
    """
    expected = os.getenv("ADMIN_API_KEY")
    if not expected or not x_api_key:
        return False
    return hmac.compare_digest(x_api_key, expected)


# ---------------------------------------------------------------------------
# Twilio webhook signature validation
# ---------------------------------------------------------------------------
"""
Unlike require_admin_key above, this is OPT-IN rather than fail-closed by
default: real signature validation needs a real Twilio auth token and the
exact public URL Twilio hit, neither of which exist in local dev/testing
or in the curl-based examples throughout this README. With it off, the
webhook endpoints work exactly as in Weeks 3-6 — anyone who discovers the
URL can POST a fake "missed call". Set ENABLE_TWILIO_SIGNATURE_VALIDATION
=true and PUBLIC_BASE_URL=<your ngrok/production URL> before any real
deployment, including the actual stage demo if you want it locked down.
"""


def _twilio_signature_validation_enabled() -> bool:
    return os.getenv("ENABLE_TWILIO_SIGNATURE_VALIDATION", "false").lower() == "true"


async def validate_twilio_signature(request: Request):
    if not _twilio_signature_validation_enabled():
        return

    auth_token = os.getenv("TWILIO_AUTH_TOKEN")
    if not auth_token:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="ENABLE_TWILIO_SIGNATURE_VALIDATION is true but TWILIO_AUTH_TOKEN is not set",
        )

    from twilio.request_validator import RequestValidator

    signature = request.headers.get("X-Twilio-Signature", "")
    form = await request.form()
    params = dict(form)

    base_url = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
    url = f"{base_url}{request.url.path}" if base_url else str(request.url)

    validator = RequestValidator(auth_token)
    if not validator.validate(url, params, signature):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid Twilio signature")


def log_security_posture_on_startup():
    """Logged once at startup so the current security posture is visible
    in the server logs, not something you have to go check .env to find."""
    if not os.getenv("ADMIN_API_KEY"):
        logger.warning(
            "[security] ADMIN_API_KEY is not set — claim filing, status "
            "advancement, and manual escalation are BLOCKED (503) until "
            "it's set. This is intentional (fail closed), not a bug."
        )
    if not _twilio_signature_validation_enabled():
        logger.warning(
            "[security] ENABLE_TWILIO_SIGNATURE_VALIDATION is off — the "
            "Twilio webhooks accept requests from anyone who knows the "
            "URL, not just real Twilio. Fine for local dev; enable before "
            "any real deployment."
        )
