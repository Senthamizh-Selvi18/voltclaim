"""
Polls the DISCOM Outage API / smart-meter feed on an interval and creates
OutageEvent rows for anything new — this is "Step 1: Automatic Trigger"
from the Technical Approach slide, actually implemented.

Default interval is 300s (5 min), matching the deck. Overridable via
POLL_INTERVAL_SECONDS in .env — useful to set it to something short (e.g.
10s) while testing locally so you don't have to wait 5 minutes to see it
work.
"""

import os
import logging
from datetime import datetime

import httpx
from apscheduler.schedulers.background import BackgroundScheduler

from app.database import SessionLocal
from app.models import OutageEvent

logger = logging.getLogger("discom_poller")

DISCOM_FEED_URL = os.getenv("DISCOM_FEED_URL", "http://localhost:8000/mock/discom-outage-feed")
POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "300"))

scheduler = BackgroundScheduler()


def poll_discom_feed():
    """
    Fetches the feed, and for each reported area, creates a new
    OutageEvent unless one is already open (detected_end is null) for
    that same area_code — we don't want to double-log an ongoing outage
    every time the poller runs.
    """
    db = SessionLocal()
    try:
        resp = httpx.get(DISCOM_FEED_URL, timeout=5)
        resp.raise_for_status()
        events = resp.json().get("events", [])

        created = 0
        for e in events:
            already_open = db.query(OutageEvent).filter(
                OutageEvent.area_code == e["areaCode"],
                OutageEvent.detected_end.is_(None),
            ).first()
            if already_open:
                continue

            db.add(OutageEvent(
                area_type=e["areaType"],
                area_code=e["areaCode"],
                source=e.get("source", "discom_api"),
                detected_start=datetime.fromisoformat(e["detectedStart"]),
                raw_payload=e,
            ))
            created += 1

        db.commit()
        if created:
            logger.info(f"[discom_poller] logged {created} new outage event(s)")
    except Exception as exc:
        # Deliberately non-fatal: a failed poll (feed down, network blip)
        # should never crash the API server. It just tries again next cycle.
        logger.warning(f"[discom_poller] poll failed: {exc}")
    finally:
        db.close()


def start_scheduler():
    if scheduler.running:
        return
    scheduler.add_job(poll_discom_feed, "interval", seconds=POLL_INTERVAL_SECONDS, id="discom_poll", replace_existing=True)
    scheduler.start()
    logger.info(f"[discom_poller] started, polling every {POLL_INTERVAL_SECONDS}s")


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
