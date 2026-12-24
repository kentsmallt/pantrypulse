"""Data backend abstraction: ClickHouse HTTP API + zero-setup local SQLite fallback."""

from __future__ import annotations

import base64
import contextlib
import json
import math
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Protocol

from pantrypulse.config import Settings
from pantrypulse.seed import CATEGORY_LABELS, SeedBundle, generate_seed_bundle


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometers (matches ClickHouse geoDistance/1000)."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 2)


class DataBackend(Protocol):
    mode: str

    def ensure_seeded(self) -> dict[str, int]: ...
    def get_kpis(self) -> dict[str, Any]: ...
    def get_stockout_radar(self) -> list[dict[str, Any]]: ...
    def get_rescue_matches(self) -> list[dict[str, Any]]: ...
    def get_pantries(self) -> list[dict[str, Any]]: ...
    def get_donors(self) -> list[dict[str, Any]]: ...
    def add_surplus_alert(self, payload: dict[str, Any]) -> dict[str, Any]: ...
    def mark_alert_dispatched(self, alert_id: str, pantry_id: str) -> dict[str, Any] | None: ...


class LocalSQLiteBackend:
    """Zero-dependency local analytical fallback mirroring ClickHouse schema & queries."""

    mode = "local-sqlite-fallback"

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextlib.contextmanager
    def _connect(self):
        """Open a connection, commit/rollback like sqlite3's context manager, and always close it."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS pantries (
                    pantry_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    neighborhood TEXT NOT NULL,
                    district_vulnerability_index REAL NOT NULL,
                    lat REAL NOT NULL,
                    lon REAL NOT NULL,
                    cold_storage_kg REAL NOT NULL,
                    dry_storage_kg REAL NOT NULL,
                    coordinator_name TEXT NOT NULL,
                    coordinator_phone TEXT NOT NULL,
                    open_hours TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS donors (
                    donor_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    donor_type TEXT NOT NULL,
                    neighborhood TEXT NOT NULL,
                    lat REAL NOT NULL,
                    lon REAL NOT NULL,
                    contact_name TEXT NOT NULL,
                    contact_phone TEXT NOT NULL,
                    avg_weekly_surplus_kg REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pantry_events (
                    event_id TEXT PRIMARY KEY,
                    event_time TEXT NOT NULL,
                    pantry_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    households_served INTEGER NOT NULL,
                    kg_distributed REAL NOT NULL,
                    kg_on_hand REAL NOT NULL,
                    unmet_requests INTEGER NOT NULL,
                    weather_temp_c REAL NOT NULL,
                    is_school_holiday INTEGER NOT NULL,
                    is_month_end_paygap INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_events_pantry_cat_time
                    ON pantry_events (pantry_id, category, event_time);
                CREATE TABLE IF NOT EXISTS surplus_alerts (
                    alert_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    donor_id TEXT NOT NULL,
                    donor_name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    item_description TEXT NOT NULL,
                    kg_available REAL NOT NULL,
                    requires_refrigeration INTEGER NOT NULL,
                    expires_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    assigned_pantry_id TEXT DEFAULT '',
                    dispatched_at TEXT
                );
                """
            )

    def seed(self, bundle: SeedBundle, reset: bool = False) -> dict[str, int]:
        with self._connect() as conn:
            if reset:
                conn.executescript(
                    "DELETE FROM surplus_alerts; DELETE FROM pantry_events; DELETE FROM donors; DELETE FROM pantries;"
                )
            conn.executemany(
                """INSERT OR REPLACE INTO pantries VALUES (
                    :pantry_id, :name, :neighborhood, :district_vulnerability_index,
                    :lat, :lon, :cold_storage_kg, :dry_storage_kg,
                    :coordinator_name, :coordinator_phone, :open_hours
                )""",
                bundle.pantries,
            )
            conn.executemany(
                """INSERT OR REPLACE INTO donors VALUES (
                    :donor_id, :name, :donor_type, :neighborhood,
                    :lat, :lon, :contact_name, :contact_phone, :avg_weekly_surplus_kg
                )""",
                bundle.donors,
            )
            conn.executemany(
                """INSERT OR REPLACE INTO pantry_events VALUES (
                    :event_id, :event_time, :pantry_id, :category,
                    :households_served, :kg_distributed, :kg_on_hand,
                    :unmet_requests, :weather_temp_c, :is_school_holiday, :is_month_end_paygap
                )""",
                bundle.pantry_events,
            )
            conn.executemany(
                """INSERT OR REPLACE INTO surplus_alerts VALUES (
                    :alert_id, :created_at, :donor_id, :donor_name,
                    :category, :item_description, :kg_available, :requires_refrigeration,
                    :expires_at, :status, :assigned_pantry_id, :dispatched_at
                )""",
                bundle.surplus_alerts,
            )
        return {
            "pantries": len(bundle.pantries),
            "donors": len(bundle.donors),
            "pantry_events": len(bundle.pantry_events),
            "surplus_alerts": len(bundle.surplus_alerts),
        }

    def ensure_seeded(self) -> dict[str, int]:
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM pantries").fetchone()[0]
        if count == 0:
            return self.seed(generate_seed_bundle())
        with self._connect() as conn:
            return {
                "pantries": conn.execute("SELECT COUNT(*) FROM pantries").fetchone()[0],
                "donors": conn.execute("SELECT COUNT(*) FROM donors").fetchone()[0],
                "pantry_events": conn.execute("SELECT COUNT(*) FROM pantry_events").fetchone()[0],
                "surplus_alerts": conn.execute("SELECT COUNT(*) FROM surplus_alerts").fetchone()[0],
            }

    def get_pantries(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM pantries ORDER BY district_vulnerability_index DESC, pantry_id ASC"
            ).fetchall()
        return [dict(r) for r in rows]

    def get_donors(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM donors ORDER BY donor_id ASC").fetchall()
        return [dict(r) for r in rows]

    def get_stockout_radar(self) -> list[dict[str, Any]]:
        """Mirror ClickHouse Query 1: 7-day z-score surge & days-of-supply radar."""
        with self._connect() as conn:
            pantries = {r["pantry_id"]: dict(r) for r in conn.execute("SELECT * FROM pantries").fetchall()}
            events = [dict(r) for r in conn.execute("SELECT * FROM pantry_events ORDER BY event_time ASC").fetchall()]

        if not events:
            return []

        max_date = max(e["event_time"][:10] for e in events)
        max_dt = datetime.strptime(max_date, "%Y-%m-%d")

        grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for ev in events:
            grouped.setdefault((ev["pantry_id"], ev["category"]), []).append(ev)

        radar: list[dict[str, Any]] = []
        for (pid, cat), rows in grouped.items():
            p = pantries.get(pid)
            if not p:
                continue
            recent_vals: list[float] = []
            base_vals: list[float] = []
            unmet_7d = 0
            households_7d = 0

            for r in rows:
                dt = datetime.strptime(r["event_time"][:10], "%Y-%m-%d")
                age_days = (max_dt - dt).days
                if age_days < 7:
                    recent_vals.append(float(r["kg_distributed"]))
                    unmet_7d += int(r["unmet_requests"])
                    households_7d += int(r["households_served"])
                else:
                    base_vals.append(float(r["kg_distributed"]))

            if not recent_vals:
                continue
            latest_on_hand = float(rows[-1]["kg_on_hand"])
            avg_7d = sum(recent_vals) / len(recent_vals)
            avg_base = sum(base_vals) / len(base_vals) if base_vals else avg_7d
            variance = (
                sum((v - avg_base) ** 2 for v in base_vals) / len(base_vals)
                if base_vals
                else 1.0
            )
            std_base = max(math.sqrt(variance), 1.0)
            days_supply = round(latest_on_hand / max(avg_7d, 1.0), 2)
            surge_pct = round(((avg_7d - avg_base) / max(avg_base, 1.0)) * 100.0, 1)
            zscore = round((avg_7d - avg_base) / std_base, 2)

            if days_supply <= 1.2 or surge_pct >= 30.0:
                risk_level = "critical"
            elif days_supply <= 2.2 or surge_pct >= 15.0:
                risk_level = "watch"
            else:
                risk_level = "stable"

            radar.append(
                {
                    "pantry_id": pid,
                    "pantry_name": p["name"],
                    "neighborhood": p["neighborhood"],
                    "coordinator_name": p["coordinator_name"],
                    "coordinator_phone": p["coordinator_phone"],
                    "district_vulnerability_index": p["district_vulnerability_index"],
                    "category": cat,
                    "category_label": CATEGORY_LABELS.get(cat, cat),
                    "kg_on_hand": round(latest_on_hand, 1),
                    "avg_daily_demand_kg": round(avg_7d, 1),
                    "days_of_supply": days_supply,
                    "demand_surge_pct": surge_pct,
                    "surge_zscore": zscore,
                    "households_7d": households_7d,
                    "unmet_7d": unmet_7d,
                    "risk_level": risk_level,
                }
            )

        radar.sort(key=lambda r: (r["days_of_supply"], -r["district_vulnerability_index"]))
        return radar

    def get_rescue_matches(self) -> list[dict[str, Any]]:
        """Mirror ClickHouse Query 2: rank open surplus alerts and match to highest-impact pantry."""
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        radar = self.get_stockout_radar()
        radar_by_key = {(r["pantry_id"], r["category"]): r for r in radar}

        with self._connect() as conn:
            alerts = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM surplus_alerts ORDER BY CASE status WHEN 'open' THEN 0 ELSE 1 END, expires_at ASC"
                ).fetchall()
            ]
            donors = {r["donor_id"]: dict(r) for r in conn.execute("SELECT * FROM donors").fetchall()}
            pantries = [dict(r) for r in conn.execute("SELECT * FROM pantries").fetchall()]

        matches: list[dict[str, Any]] = []
        for alert in alerts:
            donor = donors.get(alert["donor_id"])
            if not donor:
                continue
            exp_dt = datetime.strptime(alert["expires_at"], "%Y-%m-%d %H:%M:%S")
            hours_left = round((exp_dt - now).total_seconds() / 3600.0, 1)

            best_pantry = None
            best_score = -1e9
            best_dist = 0.0
            best_radar = None

            for p in pantries:
                dist_km = haversine_km(donor["lat"], donor["lon"], p["lat"], p["lon"])
                r_info = radar_by_key.get((p["pantry_id"], alert["category"]))
                days_supply = r_info["days_of_supply"] if r_info else 3.0
                surge_pct = r_info["demand_surge_pct"] if r_info else 0.0
                vuln = float(p["district_vulnerability_index"])

                # Composite routing score balancing stockout urgency, equity, and cold-chain proximity
                need_score = max(0.0, 4.0 - days_supply) * 28.0
                surge_score = max(0.0, surge_pct) * 0.45
                equity_score = vuln * 35.0
                dist_penalty = dist_km * (2.6 if alert["requires_refrigeration"] else 1.2)
                score = need_score + surge_score + equity_score - dist_penalty

                if score > best_score:
                    best_score = score
                    best_pantry = p
                    best_dist = dist_km
                    best_radar = r_info

            if not best_pantry:
                continue

            is_cold_urgent = bool(alert["requires_refrigeration"] and hours_left <= 6.0)
            urgency_tier = (
                "urgent_cold_chain"
                if is_cold_urgent
                else ("today_priority" if hours_left <= 12.0 else "scheduled_pickup")
            )
            est_families = max(1, int(round(float(alert["kg_available"]) / 3.2)))

            matches.append(
                {
                    "alert_id": alert["alert_id"],
                    "status": alert["status"],
                    "donor_id": alert["donor_id"],
                    "donor_name": alert["donor_name"],
                    "donor_contact_name": donor["contact_name"],
                    "donor_contact_phone": donor["contact_phone"],
                    "donor_neighborhood": donor["neighborhood"],
                    "category": alert["category"],
                    "category_label": CATEGORY_LABELS.get(alert["category"], alert["category"]),
                    "item_description": alert["item_description"],
                    "kg_available": round(float(alert["kg_available"]), 1),
                    "requires_refrigeration": bool(alert["requires_refrigeration"]),
                    "hours_until_expiry": max(0.1, hours_left),
                    "urgency_tier": urgency_tier,
                    "estimated_families_fed": est_families,
                    "target_pantry_id": alert["assigned_pantry_id"] or best_pantry["pantry_id"],
                    "target_pantry_name": best_pantry["name"],
                    "target_neighborhood": best_pantry["neighborhood"],
                    "target_coordinator_name": best_pantry["coordinator_name"],
                    "target_coordinator_phone": best_pantry["coordinator_phone"],
                    "target_vulnerability_index": best_pantry["district_vulnerability_index"],
                    "target_days_of_supply": best_radar["days_of_supply"] if best_radar else 2.0,
                    "target_demand_surge_pct": best_radar["demand_surge_pct"] if best_radar else 0.0,
                    "distance_km": best_dist,
                    "match_score": round(best_score, 1),
                    "dispatched_at": alert["dispatched_at"],
                }
            )

        # Sort open urgent cold-chain alerts first
        matches.sort(
            key=lambda m: (
                0 if m["status"] == "open" else 1,
                0 if m["urgency_tier"] == "urgent_cold_chain" else 1,
                m["hours_until_expiry"],
            )
        )
        return matches

    def get_kpis(self) -> dict[str, Any]:
        radar = self.get_stockout_radar()
        matches = self.get_rescue_matches()
        open_matches = [m for m in matches if m["status"] == "open"]
        dispatched = [m for m in matches if m["status"] == "dispatched"]
        urgent_cold = [m for m in open_matches if m["urgency_tier"] == "urgent_cold_chain"]
        critical_pantries = {r["pantry_id"] for r in radar if r["risk_level"] == "critical"}
        kg_open = round(sum(m["kg_available"] for m in open_matches), 1)
        kg_dispatched = round(sum(m["kg_available"] for m in dispatched), 1)
        families_open = sum(m["estimated_families_fed"] for m in open_matches)
        high_vuln_share = 0.0
        if open_matches:
            high_vuln_share = round(
                100.0 * sum(1 for m in open_matches if m["target_vulnerability_index"] >= 0.75) / len(open_matches),
                1,
            )

        return {
            "backend_mode": self.mode,
            "open_rescue_alerts": len(open_matches),
            "urgent_cold_chain_count": len(urgent_cold),
            "dispatched_today_count": len(dispatched),
            "critical_stockout_pantries": len(critical_pantries),
            "kg_ready_to_rescue": kg_open,
            "kg_dispatched_today": kg_dispatched,
            "estimated_families_impacted": families_open,
            "high_need_neighborhood_share_pct": high_vuln_share,
        }

    def add_surplus_alert(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
        donor_id = str(payload.get("donor_id", "DON-01")).strip()
        category = str(payload.get("category", "fresh_produce")).strip()
        item_description = str(payload.get("item_description", "")).strip()
        kg_available = float(payload.get("kg_available", 0))
        hours_until_expiry = float(payload.get("hours_until_expiry", 6.0))
        requires_refrigeration = 1 if payload.get("requires_refrigeration", True) else 0

        if not item_description:
            raise ValueError("item_description is required")
        if kg_available <= 0 or kg_available > 10000:
            raise ValueError("kg_available must be between 0 and 10000")
        if hours_until_expiry <= 0 or hours_until_expiry > 720:
            raise ValueError("hours_until_expiry must be between 0 and 720")

        with self._connect() as conn:
            donor_row = conn.execute("SELECT name FROM donors WHERE donor_id = ?", (donor_id,)).fetchone()
            if not donor_row:
                raise ValueError(f"Unknown donor_id: {donor_id}")
            donor_name = donor_row["name"]
            count = conn.execute("SELECT COUNT(*) FROM surplus_alerts").fetchone()[0]
            alert_id = f"ALT-{101 + count + 1}"
            # Keep expiry in the same naive-UTC clock as created_at (timestamp() would shift by the host timezone).
            exp_str = (now + timedelta(hours=hours_until_expiry)).strftime("%Y-%m-%d %H:%M:%S")
            created_str = now.strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                """INSERT INTO surplus_alerts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', '', NULL)""",
                (
                    alert_id,
                    created_str,
                    donor_id,
                    donor_name,
                    category,
                    item_description,
                    round(kg_available, 1),
                    requires_refrigeration,
                    exp_str,
                ),
            )

        for m in self.get_rescue_matches():
            if m["alert_id"] == alert_id:
                return m
        raise RuntimeError("Failed to read back created surplus alert")

    def mark_alert_dispatched(self, alert_id: str, pantry_id: str) -> dict[str, Any] | None:
        now_str = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0).strftime("%Y-%m-%d %H:%M:%S")
        with self._connect() as conn:
            cur = conn.execute(
                """UPDATE surplus_alerts
                   SET status = 'dispatched', assigned_pantry_id = ?, dispatched_at = ?
                   WHERE alert_id = ?""",
                (pantry_id, now_str, alert_id),
            )
            if cur.rowcount == 0:
                return None
        for m in self.get_rescue_matches():
            if m["alert_id"] == alert_id:
                return m
        return None


class ClickHouseHTTPBackend:
    """Native ClickHouse HTTP client (MergeTree + Materialized Views) using Python stdlib.

    Connects directly to ClickHouse Cloud or Docker ClickHouse (:8123 / :8443)
    with zero external dependencies. Falls back to LocalSQLiteBackend only if
    CLICKHOUSE_URL is not configured.
    """

    mode = "clickhouse-http"

    def __init__(self, settings: Settings, schema_path: Path | None = None):
        self.url = settings.clickhouse_url
        self.database = settings.clickhouse_database
        self.user = settings.clickhouse_user
        self.password = settings.clickhouse_password
        self.schema_path = schema_path or Path(__file__).resolve().parent.parent / "sql" / "clickhouse" / "schema.sql"

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "text/plain; charset=utf-8"}
        if self.user:
            token = base64.b64encode(f"{self.user}:{self.password}".encode()).decode()
            headers["Authorization"] = f"Basic {token}"
        return headers

    def execute(self, sql: str, body: bytes | None = None) -> str:
        params = urllib.parse.urlencode({"database": self.database, "query": sql})
        req = urllib.request.Request(
            f"{self.url}/?{params}",
            data=body or b"",
            headers=self._headers(),
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.read().decode("utf-8")

    def query_json_rows(self, sql: str) -> list[dict[str, Any]]:
        raw = self.execute(f"{sql.strip().rstrip(';')} FORMAT JSONEachRow")
        return [json.loads(line) for line in raw.splitlines() if line.strip()]

    def insert_json_rows(self, table: str, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        payload = "\n".join(json.dumps(r) for r in rows).encode("utf-8")
        self.execute(f"INSERT INTO {self.database}.{table} FORMAT JSONEachRow", body=payload)

    def init_schema(self) -> None:
        ddl = self.schema_path.read_text(encoding="utf-8")
        for stmt in ddl.split(";"):
            cleaned = "\n".join(
                line for line in stmt.splitlines() if not line.strip().startswith("--")
            ).strip()
            if cleaned:
                self.execute(cleaned)

    def ensure_seeded(self) -> dict[str, int]:
        self.init_schema()
        rows = self.query_json_rows(f"SELECT count() AS c FROM {self.database}.pantries FINAL")
        if int(rows[0]["c"]) == 0:
            bundle = generate_seed_bundle()
            self.insert_json_rows("pantries", bundle.pantries)
            self.insert_json_rows("donors", bundle.donors)
            self.insert_json_rows("pantry_events", bundle.pantry_events)
            self.insert_json_rows("surplus_alerts", bundle.surplus_alerts)
        return {
            "pantries": int(self.query_json_rows(f"SELECT count() AS c FROM {self.database}.pantries FINAL")[0]["c"]),
            "donors": int(self.query_json_rows(f"SELECT count() AS c FROM {self.database}.donors FINAL")[0]["c"]),
            "pantry_events": int(self.query_json_rows(f"SELECT count() AS c FROM {self.database}.pantry_events")[0]["c"]),
            "surplus_alerts": int(self.query_json_rows(f"SELECT count() AS c FROM {self.database}.surplus_alerts FINAL")[0]["c"]),
        }

    def get_pantries(self) -> list[dict[str, Any]]:
        return self.query_json_rows(
            f"SELECT * FROM {self.database}.pantries FINAL ORDER BY district_vulnerability_index DESC"
        )

    def get_donors(self) -> list[dict[str, Any]]:
        return self.query_json_rows(f"SELECT * FROM {self.database}.donors FINAL ORDER BY donor_id ASC")

    def get_stockout_radar(self) -> list[dict[str, Any]]:
        sql = f"""
        WITH
            latest_inventory AS (
                SELECT pantry_id, category, argMax(kg_on_hand, event_time) AS current_kg_on_hand
                FROM {self.database}.pantry_events
                GROUP BY pantry_id, category
            ),
            recent_7d AS (
                SELECT pantry_id, category,
                       avg(total_kg_distributed) AS avg_7d_kg,
                       sum(total_households) AS households_7d,
                       sum(total_unmet_requests) AS unmet_7d
                FROM {self.database}.pantry_daily_velocity
                WHERE event_date >= today() - 7
                GROUP BY pantry_id, category
            ),
            baseline_30d AS (
                SELECT pantry_id, category,
                       avg(total_kg_distributed) AS avg_30d_kg,
                       stddevPop(total_kg_distributed) AS std_30d_kg
                FROM {self.database}.pantry_daily_velocity
                WHERE event_date >= today() - 30 AND event_date < today() - 7
                GROUP BY pantry_id, category
            )
        SELECT
            p.pantry_id AS pantry_id,
            p.name AS pantry_name,
            p.neighborhood AS neighborhood,
            p.coordinator_name AS coordinator_name,
            p.coordinator_phone AS coordinator_phone,
            p.district_vulnerability_index AS district_vulnerability_index,
            r.category AS category,
            round(li.current_kg_on_hand, 1) AS kg_on_hand,
            round(r.avg_7d_kg, 1) AS avg_daily_demand_kg,
            round(li.current_kg_on_hand / greatest(r.avg_7d_kg, 1.0), 2) AS days_of_supply,
            round(((r.avg_7d_kg - b.avg_30d_kg) / greatest(b.avg_30d_kg, 1.0)) * 100, 1) AS demand_surge_pct,
            round((r.avg_7d_kg - b.avg_30d_kg) / greatest(b.std_30d_kg, 1.0), 2) AS surge_zscore,
            r.households_7d AS households_7d,
            r.unmet_7d AS unmet_7d
        FROM {self.database}.pantries AS p FINAL
        INNER JOIN recent_7d AS r ON p.pantry_id = r.pantry_id
        INNER JOIN baseline_30d AS b ON p.pantry_id = b.pantry_id AND r.category = b.category
        INNER JOIN latest_inventory AS li ON p.pantry_id = li.pantry_id AND r.category = li.category
        ORDER BY days_of_supply ASC, p.district_vulnerability_index DESC
        """
        rows = self.query_json_rows(sql)
        for r in rows:
            r["category_label"] = CATEGORY_LABELS.get(r["category"], r["category"])
            ds = float(r["days_of_supply"])
            sp = float(r["demand_surge_pct"])
            r["risk_level"] = "critical" if (ds <= 1.2 or sp >= 30.0) else ("watch" if (ds <= 2.2 or sp >= 15.0) else "stable")
        return rows

    def get_rescue_matches(self) -> list[dict[str, Any]]:
        alerts = self.query_json_rows(f"SELECT * FROM {self.database}.surplus_alerts FINAL ORDER BY expires_at ASC")
        donors = {d["donor_id"]: d for d in self.get_donors()}
        pantries = self.get_pantries()
        radar = {(r["pantry_id"], r["category"]): r for r in self.get_stockout_radar()}
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        results: list[dict[str, Any]] = []
        for alert in alerts:
            donor = donors.get(alert["donor_id"])
            if not donor:
                continue
            exp_dt = datetime.strptime(alert["expires_at"][:19], "%Y-%m-%d %H:%M:%S")
            hours_left = max(0.1, round((exp_dt - now).total_seconds() / 3600.0, 1))
            best_p, best_score, best_dist, best_r = None, -1e9, 0.0, None
            for p in pantries:
                dist_km = haversine_km(float(donor["lat"]), float(donor["lon"]), float(p["lat"]), float(p["lon"]))
                r_info = radar.get((p["pantry_id"], alert["category"]))
                ds = float(r_info["days_of_supply"]) if r_info else 3.0
                sp = float(r_info["demand_surge_pct"]) if r_info else 0.0
                score = max(0.0, 4.0 - ds) * 28.0 + max(0.0, sp) * 0.45 + float(p["district_vulnerability_index"]) * 35.0 - dist_km * (2.6 if alert["requires_refrigeration"] else 1.2)
                if score > best_score:
                    best_p, best_score, best_dist, best_r = p, score, dist_km, r_info
            if not best_p:
                continue
            urgent = bool(alert["requires_refrigeration"] and hours_left <= 6.0)
            results.append(
                {
                    "alert_id": alert["alert_id"],
                    "status": alert["status"],
                    "donor_id": alert["donor_id"],
                    "donor_name": alert["donor_name"],
                    "donor_contact_name": donor["contact_name"],
                    "donor_contact_phone": donor["contact_phone"],
                    "donor_neighborhood": donor["neighborhood"],
                    "category": alert["category"],
                    "category_label": CATEGORY_LABELS.get(alert["category"], alert["category"]),
                    "item_description": alert["item_description"],
                    "kg_available": round(float(alert["kg_available"]), 1),
                    "requires_refrigeration": bool(alert["requires_refrigeration"]),
                    "hours_until_expiry": hours_left,
                    "urgency_tier": "urgent_cold_chain" if urgent else ("today_priority" if hours_left <= 12.0 else "scheduled_pickup"),
                    "estimated_families_fed": max(1, int(round(float(alert["kg_available"]) / 3.2))),
                    "target_pantry_id": alert.get("assigned_pantry_id") or best_p["pantry_id"],
                    "target_pantry_name": best_p["name"],
                    "target_neighborhood": best_p["neighborhood"],
                    "target_coordinator_name": best_p["coordinator_name"],
                    "target_coordinator_phone": best_p["coordinator_phone"],
                    "target_vulnerability_index": float(best_p["district_vulnerability_index"]),
                    "target_days_of_supply": float(best_r["days_of_supply"]) if best_r else 2.0,
                    "target_demand_surge_pct": float(best_r["demand_surge_pct"]) if best_r else 0.0,
                    "distance_km": best_dist,
                    "match_score": round(best_score, 1),
                    "dispatched_at": alert.get("dispatched_at"),
                }
            )
        return results

    def get_kpis(self) -> dict[str, Any]:
        radar = self.get_stockout_radar()
        matches = self.get_rescue_matches()
        open_m = [m for m in matches if m["status"] == "open"]
        disp_m = [m for m in matches if m["status"] == "dispatched"]
        return {
            "backend_mode": self.mode,
            "open_rescue_alerts": len(open_m),
            "urgent_cold_chain_count": sum(1 for m in open_m if m["urgency_tier"] == "urgent_cold_chain"),
            "dispatched_today_count": len(disp_m),
            "critical_stockout_pantries": len({r["pantry_id"] for r in radar if r["risk_level"] == "critical"}),
            "kg_ready_to_rescue": round(sum(m["kg_available"] for m in open_m), 1),
            "kg_dispatched_today": round(sum(m["kg_available"] for m in disp_m), 1),
            "estimated_families_impacted": sum(m["estimated_families_fed"] for m in open_m),
            "high_need_neighborhood_share_pct": round(
                100.0 * sum(1 for m in open_m if m["target_vulnerability_index"] >= 0.75) / max(len(open_m), 1), 1
            ),
        }

    def add_surplus_alert(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
        donor_id = str(payload.get("donor_id", "DON-01")).strip()
        donors = {d["donor_id"]: d for d in self.get_donors()}
        if donor_id not in donors:
            raise ValueError(f"Unknown donor_id: {donor_id}")
        count = int(self.query_json_rows(f"SELECT count() AS c FROM {self.database}.surplus_alerts FINAL")[0]["c"])
        alert_id = f"ALT-{101 + count + 1}"
        hrs = float(payload.get("hours_until_expiry", 6.0))
        exp = now + timedelta(hours=hrs)  # same naive-UTC clock as created_at, independent of host timezone
        self.insert_json_rows(
            "surplus_alerts",
            [
                {
                    "alert_id": alert_id,
                    "created_at": now.strftime("%Y-%m-%d %H:%M:%S"),
                    "donor_id": donor_id,
                    "donor_name": donors[donor_id]["name"],
                    "category": str(payload.get("category", "fresh_produce")),
                    "item_description": str(payload.get("item_description", "")).strip(),
                    "kg_available": round(float(payload.get("kg_available", 0)), 1),
                    "requires_refrigeration": 1 if payload.get("requires_refrigeration", True) else 0,
                    "expires_at": exp.strftime("%Y-%m-%d %H:%M:%S"),
                    "status": "open",
                    "assigned_pantry_id": "",
                    "dispatched_at": None,
                }
            ],
        )
        for m in self.get_rescue_matches():
            if m["alert_id"] == alert_id:
                return m
        raise RuntimeError("Failed to read back created alert from ClickHouse")

    def mark_alert_dispatched(self, alert_id: str, pantry_id: str) -> dict[str, Any] | None:
        rows = self.query_json_rows(
            f"SELECT * FROM {self.database}.surplus_alerts FINAL WHERE alert_id = '{alert_id}'"
        )
        if not rows:
            return None
        row = dict(rows[0])
        row["status"] = "dispatched"
        row["assigned_pantry_id"] = pantry_id
        row["dispatched_at"] = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0).strftime("%Y-%m-%d %H:%M:%S")
        self.insert_json_rows("surplus_alerts", [row])
        for m in self.get_rescue_matches():
            if m["alert_id"] == alert_id:
                return m
        return None


def create_backend(settings: Settings) -> DataBackend:
    if settings.clickhouse_url:
        return ClickHouseHTTPBackend(settings)
    return LocalSQLiteBackend(settings.data_dir / "pantrypulse.db")
