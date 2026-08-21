"""
Seed script — populates the database with a realistic, varied set of
demo data so the dashboard and report list have something worth showing
on stage, instead of a wall of zeros.

Run this AFTER `alembic upgrade head`, right before your demo:
    python3 scripts/seed_demo_data.py

Safe to re-run: it always adds a fresh batch (tagged with a
"+91DEMO..." phone number prefix) rather than trying to be idempotent,
so re-running just gives you more demo data, not duplicate-key errors.
To wipe ONLY the demo data before a clean re-seed:
    python3 scripts/seed_demo_data.py --clear
"""

import os
import sys
import argparse
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import SessionLocal
from app.models import Report, Channel, DetectionSource, FaultType, AreaType, ReportStatus

DEMO_PHONE_PREFIX = "+91DEMO"

# (area_type, area_code, fault_type, outage_hours, standard_hours, status)
# A deliberately uneven spread across areas and statuses, so:
#   - the dashboard's worst-first sort has something meaningful to show
#   - the report list shows the full lifecycle (reported -> credited/escalated)
#   - at least one report demonstrates the "not_sure" -> needs manual review path
DEMO_REPORTS = [
    (AreaType.urban, "CBE-URB-02", FaultType.transformer_lt_pillar, 12, 4, ReportStatus.escalated),
    (AreaType.urban, "CBE-URB-02", FaultType.individual, 15, 9, ReportStatus.filed),
    (AreaType.corporation, "CHN-COR-14", FaultType.individual, 5, 3, ReportStatus.credited),
    (AreaType.corporation, "CHN-COR-14", FaultType.ht_supply_failure, 2, 1, ReportStatus.credited),
    (AreaType.municipality, "MDU-MUN-07", FaultType.distribution_transformer, 30, 48, ReportStatus.calculated),  # compliant, no delay
    (AreaType.municipality, "MDU-MUN-07", FaultType.individual, 20, 12, ReportStatus.under_review),
    (AreaType.rural, "TNJ-RUR-03", FaultType.individual, 30, 24, ReportStatus.approved),
    (AreaType.rural, "TNJ-RUR-03", FaultType.transformer_lt_pillar, 18, 12, ReportStatus.filed),
]


def clear_demo_data(db):
    deleted = db.query(Report).filter(Report.phone_number.like(f"{DEMO_PHONE_PREFIX}%")).delete(synchronize_session=False)
    db.commit()
    print(f"Cleared {deleted} existing demo report(s).")


def seed(db):
    base_time = datetime.utcnow() - timedelta(days=3)

    created = 0
    for i, (area_type, area_code, fault_type, outage_hours, standard_hours, status) in enumerate(DEMO_REPORTS):
        outage_start = base_time + timedelta(hours=i * 7)
        outage_end = outage_start + timedelta(hours=outage_hours)
        delay_hours = max(0.0, outage_hours - standard_hours)
        blocks = int((delay_hours + 5) // 6) if delay_hours > 0 else 0
        compensation = min(blocks * 100, 2000)

        report = Report(
            phone_number=f"{DEMO_PHONE_PREFIX}{i:04d}",
            channel=Channel.sms if i % 2 == 0 else Channel.app,
            detection_source=DetectionSource.auto if i % 3 == 0 else DetectionSource.manual,
            fault_type=fault_type,
            area_type=area_type,
            area_code=area_code,
            needs_manual_review=False,
            outage_start=outage_start,
            outage_end=outage_end,
            outage_hours=outage_hours,
            standard_hours=standard_hours,
            delay_hours=delay_hours,
            compensation_amount=compensation,
            blocks=blocks,
            status=status,
            claim_reference_number=f"VC-DEMO{i:04d}-{outage_start.strftime('%Y%m%d')}" if status != ReportStatus.calculated else None,
            filed_at=outage_end + timedelta(hours=1) if status != ReportStatus.calculated else None,
            under_review_at=outage_end + timedelta(hours=2) if status in (
                ReportStatus.under_review, ReportStatus.approved, ReportStatus.credited, ReportStatus.escalated
            ) else None,
            escalated_at=outage_end + timedelta(hours=200) if status == ReportStatus.escalated else None,
        )
        db.add(report)
        created += 1

    # One extra "not sure" report, to demo the manual-review path in the
    # report list / dashboard without it being included in the compensation
    # stats table above (needs_manual_review reports can't be filed).
    not_sure_start = base_time + timedelta(hours=len(DEMO_REPORTS) * 7)
    db.add(Report(
        phone_number=f"{DEMO_PHONE_PREFIX}9999",
        channel=Channel.sms,
        detection_source=DetectionSource.manual,
        fault_type=FaultType.not_sure,
        area_type=AreaType.urban,
        area_code="CBE-URB-02",
        needs_manual_review=True,
        outage_start=not_sure_start,
        outage_end=not_sure_start + timedelta(hours=6),
        outage_hours=6,
        status=ReportStatus.calculated,
    ))
    created += 1

    db.commit()
    print(f"Seeded {created} demo report(s) across {len(set(r[1] for r in DEMO_REPORTS))} areas.")
    print("Try: GET /api/dashboard/summary and /api/dashboard/area-performance")


def main():
    parser = argparse.ArgumentParser(description="Seed VoltClaim demo data")
    parser.add_argument("--clear", action="store_true", help="Delete existing demo data instead of adding more")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        if args.clear:
            clear_demo_data(db)
        else:
            seed(db)
    finally:
        db.close()


if __name__ == "__main__":
    main()
