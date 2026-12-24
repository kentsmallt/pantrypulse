"""Export the deterministic PantryPulse benchmark dataset for the static GitHub Pages demo.

Timestamps are converted to relative offsets (day_offset / hours) so the browser demo
behaves identically no matter when a judge opens it.
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pantrypulse.seed import DATASET_NOTICE, generate_seed_bundle

REF = datetime(2027, 1, 10, 9, 0, 0, tzinfo=timezone.utc)


def main() -> None:
    bundle = generate_seed_bundle(now=REF, seed=20270104)
    ref_naive = REF.replace(tzinfo=None)
    events = []
    for e in bundle.pantry_events:
        dt = datetime.strptime(e["event_time"], "%Y-%m-%d %H:%M:%S")
        events.append(
            {
                "pantry_id": e["pantry_id"],
                "category": e["category"],
                "day_offset": (ref_naive.date() - dt.date()).days,
                "households_served": e["households_served"],
                "kg_distributed": e["kg_distributed"],
                "kg_on_hand": e["kg_on_hand"],
                "unmet_requests": e["unmet_requests"],
            }
        )
    # Mirror generate_seed_bundle(): created_at = ref - rng.randint(15, 75) minutes, same RNG stream.
    rng = random.Random(20270104)
    alerts = []
    for a in bundle.surplus_alerts:
        created = datetime.strptime(a["created_at"], "%Y-%m-%d %H:%M:%S")
        expires = datetime.strptime(a["expires_at"], "%Y-%m-%d %H:%M:%S")
        alerts.append(
            {
                **{k: a[k] for k in ("alert_id", "donor_id", "donor_name", "category", "item_description", "kg_available", "status")},
                "requires_refrigeration": bool(a["requires_refrigeration"]),
                "hours_until_expiry": round((expires - ref_naive).total_seconds() / 3600.0, 4),
                "created_minutes_ago": round((ref_naive - created).total_seconds() / 60.0),
            }
        )
    out = {
        "dataset_notice": DATASET_NOTICE,
        "reference_time": REF.isoformat(),
        "pantries": bundle.pantries,
        "donors": bundle.donors,
        "pantry_events": events,
        "surplus_alerts": alerts,
    }
    dest = Path(__file__).resolve().parent.parent / "docs" / "seed.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {dest} ({dest.stat().st_size} bytes): {len(events)} events, {len(alerts)} alerts")


if __name__ == "__main__":
    main()
