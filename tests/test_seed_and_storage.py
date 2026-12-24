"""Tests for deterministic seeding, ClickHouse SQL artifacts, and analytical queries."""

from datetime import datetime, timezone
from pathlib import Path

from pantrypulse.seed import generate_seed_bundle
from pantrypulse.storage import LocalSQLiteBackend, haversine_km


def test_seed_is_deterministic() -> None:
    ref = datetime(2027, 1, 10, 9, 0, 0, tzinfo=timezone.utc)
    b1 = generate_seed_bundle(now=ref, seed=20270104)
    b2 = generate_seed_bundle(now=ref, seed=20270104)
    assert len(b1.pantries) == 12
    assert len(b1.donors) == 10
    assert len(b1.pantry_events) == 30 * 12 * 4
    assert len(b1.surplus_alerts) == 8
    assert b1.pantry_events == b2.pantry_events
    assert b1.surplus_alerts == b2.surplus_alerts


def test_haversine_distance_sanity() -> None:
    d = haversine_km(25.0260, 121.4970, 25.0634, 121.5130)
    assert 3.5 < d < 5.5
    assert haversine_km(25.0, 121.5, 25.0, 121.5) == 0.0


def test_stockout_radar_flags_critical_surge_pantries(tmp_path: Path) -> None:
    backend = LocalSQLiteBackend(tmp_path / "test.db")
    counts = backend.ensure_seeded()
    assert counts["pantries"] == 12
    assert counts["pantry_events"] == 1440

    radar = backend.get_stockout_radar()
    assert len(radar) == 48
    critical = [r for r in radar if r["risk_level"] == "critical"]
    assert len(critical) >= 4
    assert radar[0]["days_of_supply"] <= radar[-1]["days_of_supply"]


def test_rescue_matches_prioritize_urgent_cold_chain(tmp_path: Path) -> None:
    backend = LocalSQLiteBackend(tmp_path / "test.db")
    backend.ensure_seeded()
    matches = backend.get_rescue_matches()
    assert len(matches) == 8
    assert matches[0]["status"] == "open"
    assert matches[0]["urgency_tier"] == "urgent_cold_chain"
    assert matches[0]["requires_refrigeration"] is True
    assert matches[0]["hours_until_expiry"] <= 6.0


def test_add_and_dispatch_surplus_alert(tmp_path: Path) -> None:
    backend = LocalSQLiteBackend(tmp_path / "test.db")
    backend.ensure_seeded()

    created = backend.add_surplus_alert(
        {
            "donor_id": "DON-01",
            "category": "fresh_produce",
            "item_description": "Chilled spinach crates",
            "kg_available": 150,
            "hours_until_expiry": 3.0,
            "requires_refrigeration": True,
        }
    )
    assert created["status"] == "open"
    assert created["urgency_tier"] == "urgent_cold_chain"
    assert created["kg_available"] == 150.0

    updated = backend.mark_alert_dispatched(created["alert_id"], created["target_pantry_id"])
    assert updated is not None
    assert updated["status"] == "dispatched"
    assert updated["dispatched_at"] is not None


def test_clickhouse_sql_files_contain_required_engines_and_mv() -> None:
    root = Path(__file__).resolve().parent.parent
    schema = (root / "sql" / "clickhouse" / "schema.sql").read_text(encoding="utf-8")
    queries = (root / "sql" / "clickhouse" / "queries.sql").read_text(encoding="utf-8")
    assert "ENGINE = MergeTree()" in schema
    assert "ENGINE = ReplacingMergeTree" in schema
    assert "ENGINE = SummingMergeTree()" in schema
    assert "CREATE MATERIALIZED VIEW" in schema
    assert "geoDistance" in queries
    assert "stddevPop" in queries


def test_new_surplus_alert_expiry_is_timezone_independent(tmp_path: Path) -> None:
    """A newly logged alert must expire hours_until_expiry after creation on any host timezone."""
    import os
    import time

    old_tz = os.environ.get("TZ")
    try:
        for tz in ("UTC", "Asia/Taipei", "America/Los_Angeles"):
            os.environ["TZ"] = tz
            time.tzset()
            backend = LocalSQLiteBackend(tmp_path / f"tz_{tz.replace('/', '_')}.db")
            backend.ensure_seeded()
            created = backend.add_surplus_alert(
                {
                    "donor_id": "DON-09",
                    "category": "fresh_produce",
                    "item_description": "Chilled spinach crates",
                    "kg_available": 160,
                    "hours_until_expiry": 3.0,
                    "requires_refrigeration": True,
                }
            )
            assert 2.8 <= created["hours_until_expiry"] <= 3.0, (tz, created["hours_until_expiry"])
            assert created["urgency_tier"] == "urgent_cold_chain"
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        time.tzset()
