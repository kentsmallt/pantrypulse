#!/usr/bin/env python3
"""Deterministic seed & CSV export utility for PantryPulse."""

from __future__ import annotations

import csv
from pathlib import Path

from pantrypulse.config import Settings
from pantrypulse.seed import generate_seed_bundle
from pantrypulse.storage import create_backend


def main() -> None:
    settings = Settings.from_env()
    backend = create_backend(settings)
    counts = backend.ensure_seeded()

    # Also export CSV snapshots for ClickHouse Cloud web console drag-and-drop import
    bundle = generate_seed_bundle()
    out_dir = Path(settings.data_dir) / "seed_csv"
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in [
        ("pantries.csv", bundle.pantries),
        ("donors.csv", bundle.donors),
        ("pantry_events.csv", bundle.pantry_events),
        ("surplus_alerts.csv", bundle.surplus_alerts),
    ]:
        with (out_dir / name).open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    print(f"Seeded backend={backend.mode}: {counts}")
    print(f"Exported CSVs to {out_dir}")


if __name__ == "__main__":
    main()
