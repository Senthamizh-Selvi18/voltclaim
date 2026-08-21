"""
Week 7 tests: rate limiting actually works when enabled.

All other test files set ENABLE_RATE_LIMITING=false so their rapid,
repeated calls don't trip limits meant for real traffic. This file does
the opposite on purpose — it's the one place that turns rate limiting ON
and proves a low limit actually returns 429 once exceeded.
"""

import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_rate_limit.db")
os.environ.setdefault("ENABLE_TWILIO_SMS", "false")
os.environ.setdefault("ENABLE_POLLER", "false")
os.environ.setdefault("ENABLE_ESCALATION_CHECKER", "false")

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database import Base, engine
from app.rate_limit import limiter


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def rate_limiting_enabled_for_this_file_only():
    """
    The shared `limiter` singleton in app/rate_limit.py reads
    ENABLE_RATE_LIMITING once, at the moment it's first constructed —
    which may have already happened via an earlier test file (e.g.
    test_claims.py sets ENABLE_RATE_LIMITING=false and imports app.main
    before this file runs, in alphabetical collection order). Setting the
    env var here would be too late for that already-built instance, so
    this flips the actual attribute directly instead — the same "config
    read at import time, not call time" class of bug documented in
    app/services/escalation.py, just hitting a third-party library's
    constructor this time.

    Scoped to a fixture (not a bare module-level assignment) so it's
    restored after this file's tests run, and doesn't leak into every
    other test file's rapid repeated calls for the rest of the pytest
    session.
    """
    original = limiter.enabled
    limiter.enabled = True
    yield
    limiter.enabled = original


def test_calculate_endpoint_enforces_rate_limit():
    # /api/calculate is limited to 30/minute (see app/routers/calculate.py)
    with TestClient(app) as client:
        last_status = None
        for _ in range(35):
            r = client.post(
                "/api/calculate",
                json={"faultType": "individual", "areaType": "corporation", "outageHours": 5},
            )
            last_status = r.status_code
            if last_status == 429:
                break
        assert last_status == 429, "expected the 31st+ request in a minute to be rate-limited"


def test_rate_limit_is_per_endpoint_not_global():
    # Exhausting /api/calculate's limit should not block a completely
    # different, more generously-limited endpoint like the health check.
    with TestClient(app) as client:
        for _ in range(35):
            r = client.post(
                "/api/calculate",
                json={"faultType": "individual", "areaType": "corporation", "outageHours": 5},
            )
            if r.status_code == 429:
                break

        r = client.get("/")
        assert r.status_code == 200
