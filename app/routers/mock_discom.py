"""
Stand-in for a real DISCOM SCADA/Outage Management System feed or a
smart-meter last-gasp aggregator — neither exists as a public API yet for
a hackathon team to call, so this mock plays that role locally.

Swap it out later: point DISCOM_FEED_URL (in .env) at the real feed once a
DISCOM partnership / API key exists. Nothing in the poller
(app/services/discom_poller.py) needs to change — it just expects the same
JSON shape this mock returns.
"""

import random
from datetime import datetime, timedelta

from fastapi import APIRouter

router = APIRouter(prefix="/mock", tags=["mock-discom-feed"])

# A handful of fake feeder/circle codes standing in for real DISCOM areas.
FAKE_AREAS = [
    {"areaCode": "CHN-COR-14", "areaType": "corporation"},
    {"areaCode": "CBE-URB-02", "areaType": "urban"},
    {"areaCode": "MDU-MUN-07", "areaType": "municipality"},
    {"areaCode": "TNJ-RUR-03", "areaType": "rural"},
]


@router.get("/discom-outage-feed")
def discom_outage_feed():
    """
    Simulates a live outage feed: on each call, a random subset of areas
    are "currently experiencing an outage." The poller calls this every
    POLL_INTERVAL_SECONDS and creates an OutageEvent for any area it
    hasn't already logged an open event for.
    """
    events = []
    for area in FAKE_AREAS:
        if random.random() < 0.3:  # ~30% chance any given area is "out" on this poll
            events.append({
                "areaCode": area["areaCode"],
                "areaType": area["areaType"],
                "source": "discom_api",
                "detectedStart": (datetime.utcnow() - timedelta(minutes=random.randint(5, 60))).isoformat(),
            })
    return {"events": events}
