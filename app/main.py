import os
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.routers import calculate, reports, outage_events, mock_discom, twilio_webhook, claims, escalation, dashboard, qr, maintenance
from app.services.discom_poller import start_scheduler as start_discom_scheduler, stop_scheduler as stop_discom_scheduler
from app.services.escalation import start_scheduler as start_escalation_scheduler, stop_scheduler as stop_escalation_scheduler
from app.security import log_security_posture_on_startup
from app.rate_limit import limiter

logging.basicConfig(level=logging.INFO)

app = FastAPI(title="VoltClaim Backend — Week 7", version="0.7.0")

# -- Week 7: rate limiting, shared Limiter instance from app/rate_limit.py
# (kept in its own module so routers can import it too without a
# circular import back to this file).
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # narrow this to the Flutter app's origin before the demo
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(calculate.router)
app.include_router(reports.router)
app.include_router(outage_events.router)     # -- Week 2
app.include_router(twilio_webhook.router)    # -- Week 3
app.include_router(claims.router)            # -- Week 4
app.include_router(escalation.router)        # -- Week 5
app.include_router(dashboard.router)         # -- Week 6
app.include_router(qr.router)                # -- QR codes for frictionless registration
app.include_router(maintenance.router)       # -- planned maintenance exclusion

# -- Week 2: the mock feed stands in for a real DISCOM/smart-meter API.
# Keep it enabled for local dev/demo; set ENABLE_MOCK_DISCOM=false once a
# real feed URL is available so this dev-only endpoint isn't exposed.
if os.getenv("ENABLE_MOCK_DISCOM", "true").lower() == "true":
    app.include_router(mock_discom.router)


@app.on_event("startup")
def on_startup():
    # -- Week 2: schema is now owned by Alembic migrations, not
    # create_all(). Run `alembic upgrade head` before starting the server
    # (see README) — this app no longer creates tables itself.
    if os.getenv("ENABLE_POLLER", "true").lower() == "true":
        start_discom_scheduler()
    # -- Week 5: separate background scheduler for the escalation check.
    if os.getenv("ENABLE_ESCALATION_CHECKER", "true").lower() == "true":
        start_escalation_scheduler()
    # -- Week 7: makes the current security posture visible in the logs
    # every time the server starts, rather than something you'd only
    # notice by reading .env.
    log_security_posture_on_startup()


@app.on_event("shutdown")
def on_shutdown():
    stop_discom_scheduler()
    stop_escalation_scheduler()


@app.get("/")
def health_check():
    return {"status": "ok", "service": "VoltClaim backend", "week": 7}
