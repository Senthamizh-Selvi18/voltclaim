"""
Rate limiting — Week 7.

A missed-call/SMS intake service is an obvious abuse target: nothing
stops a bad actor from hammering /webhooks/twilio/voice or /api/calculate
at scale. slowapi (built on the `limits` library) gives per-route limits
keyed by client IP, backed by in-memory storage by default.

Honest limitation, stated plainly: in-memory storage means limits are
per-process, not shared across multiple workers/instances. That's fine
for this project's zero-cost, single-instance deployment (see README),
but a real multi-instance production deployment would need a shared
backend (Redis) for the limits to actually hold across all instances —
this is flagged in the README's production-readiness section, not
silently glossed over.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

import os

# Disabled during tests via ENABLE_RATE_LIMITING=false so pytest's rapid
# repeated calls to the same endpoint (e.g. 6+ report-creation tests
# hitting POST /api/reports in the same process) don't trip limits meant
# for real internet traffic.
limiter = Limiter(
    key_func=get_remote_address,
    enabled=os.getenv("ENABLE_RATE_LIMITING", "true").lower() == "true",
)
