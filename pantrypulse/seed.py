"""Deterministic synthetic benchmark dataset for PantryPulse.

All records are explicitly synthetic public-interest benchmark data modeled on
urban community food bank operations (12 neighborhood pantries, 18 surplus donors,
30 days of category-level distribution & inventory logs, and live cold-chain
surplus rescue alerts). No real personal phone numbers or private records exist.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

CATEGORIES = ("fresh_produce", "protein_dairy", "infant_senior", "shelf_stable")

CATEGORY_LABELS = {
    "fresh_produce": "Fresh Produce",
    "protein_dairy": "Protein & Dairy",
    "infant_senior": "Infant & Senior Nutrition",
    "shelf_stable": "Shelf-Stable Staples",
}

DATASET_NOTICE = (
    "Synthetic public-interest benchmark dataset (seed=20270104) modeled on urban "
    "community food bank logistics. All names and 555-xxxx phone numbers are fictional."
)

PANTRIES_SPEC: list[dict[str, Any]] = [
    {
        "pantry_id": "PAN-01",
        "name": "Wanhua Community Kitchen",
        "neighborhood": "Wanhua South",
        "district_vulnerability_index": 0.91,
        "lat": 25.0260,
        "lon": 121.4970,
        "cold_storage_kg": 420.0,
        "dry_storage_kg": 1200.0,
        "coordinator_name": "Mei-Ling Chen",
        "coordinator_phone": "555-0101",
        "open_hours": "08:00-18:00",
    },
    {
        "pantry_id": "PAN-02",
        "name": "Harborview Family Pantry",
        "neighborhood": "Keelung Port",
        "district_vulnerability_index": 0.87,
        "lat": 25.1280,
        "lon": 121.7419,
        "cold_storage_kg": 350.0,
        "dry_storage_kg": 980.0,
        "coordinator_name": "David Lin",
        "coordinator_phone": "555-0102",
        "open_hours": "09:00-17:30",
    },
    {
        "pantry_id": "PAN-03",
        "name": "Sanchong Riverbank Hub",
        "neighborhood": "Sanchong West",
        "district_vulnerability_index": 0.84,
        "lat": 25.0615,
        "lon": 121.4881,
        "cold_storage_kg": 480.0,
        "dry_storage_kg": 1400.0,
        "coordinator_name": "Hui-Fang Wu",
        "coordinator_phone": "555-0103",
        "open_hours": "08:30-18:30",
    },
    {
        "pantry_id": "PAN-04",
        "name": "Datong Senior Care Table",
        "neighborhood": "Datong Old Town",
        "district_vulnerability_index": 0.82,
        "lat": 25.0634,
        "lon": 121.5130,
        "cold_storage_kg": 310.0,
        "dry_storage_kg": 860.0,
        "coordinator_name": "Grace Tsai",
        "coordinator_phone": "555-0104",
        "open_hours": "07:30-16:30",
    },
    {
        "pantry_id": "PAN-05",
        "name": "Banqiao Youth & Family Pantry",
        "neighborhood": "Banqiao Station",
        "district_vulnerability_index": 0.76,
        "lat": 25.0143,
        "lon": 121.4637,
        "cold_storage_kg": 520.0,
        "dry_storage_kg": 1500.0,
        "coordinator_name": "Kevin Chang",
        "coordinator_phone": "555-0105",
        "open_hours": "09:00-19:00",
    },
    {
        "pantry_id": "PAN-06",
        "name": "Xizhi Hillside Relief Center",
        "neighborhood": "Xizhi Valley",
        "district_vulnerability_index": 0.79,
        "lat": 25.0672,
        "lon": 121.6625,
        "cold_storage_kg": 290.0,
        "dry_storage_kg": 900.0,
        "coordinator_name": "Pei-Shan Huang",
        "coordinator_phone": "555-0106",
        "open_hours": "08:00-17:00",
    },
    {
        "pantry_id": "PAN-07",
        "name": "Zhonghe Morning Market Pantry",
        "neighborhood": "Zhonghe South",
        "district_vulnerability_index": 0.73,
        "lat": 24.9994,
        "lon": 121.4988,
        "cold_storage_kg": 440.0,
        "dry_storage_kg": 1150.0,
        "coordinator_name": "Jason Liu",
        "coordinator_phone": "555-0107",
        "open_hours": "08:00-18:00",
    },
    {
        "pantry_id": "PAN-08",
        "name": "Shilin Bridge Community Fridge",
        "neighborhood": "Shilin North",
        "district_vulnerability_index": 0.65,
        "lat": 25.0928,
        "lon": 121.5246,
        "cold_storage_kg": 380.0,
        "dry_storage_kg": 1000.0,
        "coordinator_name": "Angela Kuo",
        "coordinator_phone": "555-0108",
        "open_hours": "09:00-20:00",
    },
    {
        "pantry_id": "PAN-09",
        "name": "Nangang Workers Support Pantry",
        "neighborhood": "Nangang East",
        "district_vulnerability_index": 0.69,
        "lat": 25.0553,
        "lon": 121.6070,
        "cold_storage_kg": 410.0,
        "dry_storage_kg": 1100.0,
        "coordinator_name": "Victor Hsu",
        "coordinator_phone": "555-0109",
        "open_hours": "08:30-18:00",
    },
    {
        "pantry_id": "PAN-10",
        "name": "Wenshan School-Break Pantry",
        "neighborhood": "Wenshan Muzha",
        "district_vulnerability_index": 0.62,
        "lat": 24.9896,
        "lon": 121.5700,
        "cold_storage_kg": 360.0,
        "dry_storage_kg": 950.0,
        "coordinator_name": "Sharon Yeh",
        "coordinator_phone": "555-0110",
        "open_hours": "09:00-17:00",
    },
    {
        "pantry_id": "PAN-11",
        "name": "Beitou Hot-Meal Outreach",
        "neighborhood": "Beitou Central",
        "district_vulnerability_index": 0.71,
        "lat": 25.1319,
        "lon": 121.5015,
        "cold_storage_kg": 330.0,
        "dry_storage_kg": 880.0,
        "coordinator_name": "Eric Yang",
        "coordinator_phone": "555-0111",
        "open_hours": "08:00-17:00",
    },
    {
        "pantry_id": "PAN-12",
        "name": "Songshan Civic Food Hub",
        "neighborhood": "Songshan Core",
        "district_vulnerability_index": 0.54,
        "lat": 25.0500,
        "lon": 121.5637,
        "cold_storage_kg": 600.0,
        "dry_storage_kg": 1700.0,
        "coordinator_name": "Nina Cheng",
        "coordinator_phone": "555-0112",
        "open_hours": "08:00-19:00",
    },
]

DONORS_SPEC: list[dict[str, Any]] = [
    {"donor_id": "DON-01", "name": "Eastgate Fresh Mart", "donor_type": "grocery", "neighborhood": "Wanhua", "lat": 25.0332, "lon": 121.5021, "contact_name": "Tom Wang", "contact_phone": "555-0201", "avg_weekly_surplus_kg": 420.0},
    {"donor_id": "DON-02", "name": "GreenValley Farm Co-op", "donor_type": "farm_coop", "neighborhood": "Sanchong", "lat": 25.0690, "lon": 121.4820, "contact_name": "Lina Chou", "contact_phone": "555-0202", "avg_weekly_surplus_kg": 610.0},
    {"donor_id": "DON-03", "name": "Sunrise Artisan Bakery", "donor_type": "bakery", "neighborhood": "Datong", "lat": 25.0580, "lon": 121.5162, "contact_name": "Ben Liao", "contact_phone": "555-0203", "avg_weekly_surplus_kg": 240.0},
    {"donor_id": "DON-04", "name": "Metro Wholesale Produce", "donor_type": "farm_coop", "neighborhood": "Wanhua", "lat": 25.0218, "lon": 121.4912, "contact_name": "Ivy Fan", "contact_phone": "555-0204", "avg_weekly_surplus_kg": 890.0},
    {"donor_id": "DON-05", "name": "Harbor Cold-Chain Dairy", "donor_type": "grocery", "neighborhood": "Keelung", "lat": 25.1310, "lon": 121.7365, "contact_name": "Ray Hung", "contact_phone": "555-0205", "avg_weekly_surplus_kg": 380.0},
    {"donor_id": "DON-06", "name": "Banqiao Family Superstore", "donor_type": "grocery", "neighborhood": "Banqiao", "lat": 25.0110, "lon": 121.4680, "contact_name": "Chloe Ho", "contact_phone": "555-0206", "avg_weekly_surplus_kg": 530.0},
    {"donor_id": "DON-07", "name": "Xizhi Organic Growers", "donor_type": "farm_coop", "neighborhood": "Xizhi", "lat": 25.0640, "lon": 121.6550, "contact_name": "Sam Kao", "contact_phone": "555-0207", "avg_weekly_surplus_kg": 310.0},
    {"donor_id": "DON-08", "name": "Nangang Commissary Kitchen", "donor_type": "restaurant_commissary", "neighborhood": "Nangang", "lat": 25.0522, "lon": 121.6010, "contact_name": "Wendy Pan", "contact_phone": "555-0208", "avg_weekly_surplus_kg": 460.0},
    {"donor_id": "DON-09", "name": "Zhonghe Morning Market", "donor_type": "grocery", "neighborhood": "Zhonghe", "lat": 25.0020, "lon": 121.5030, "contact_name": "Alex Su", "contact_phone": "555-0209", "avg_weekly_surplus_kg": 390.0},
    {"donor_id": "DON-10", "name": "Songshan Central Grocery", "donor_type": "grocery", "neighborhood": "Songshan", "lat": 25.0518, "lon": 121.5590, "contact_name": "Mina Lo", "contact_phone": "555-0210", "avg_weekly_surplus_kg": 510.0},
]


@dataclass
class SeedBundle:
    pantries: list[dict[str, Any]]
    donors: list[dict[str, Any]]
    pantry_events: list[dict[str, Any]]
    surplus_alerts: list[dict[str, Any]]


def generate_seed_bundle(
    now: datetime | None = None,
    seed: int = 20270104,
    days: int = 30,
) -> SeedBundle:
    """Generate a deterministic, realistic 30-day synthetic food bank dataset."""
    rng = random.Random(seed)
    ref_now = (now or datetime.now(timezone.utc)).replace(microsecond=0)

    # Deliberately create realistic operational pressure in 4 high-vulnerability pantries
    # over the last 7 days (month-end paygap + school holiday demand surge)
    surge_targets = {
        ("PAN-01", "fresh_produce"): 1.48,
        ("PAN-01", "protein_dairy"): 1.42,
        ("PAN-02", "protein_dairy"): 1.38,
        ("PAN-03", "fresh_produce"): 1.34,
        ("PAN-04", "infant_senior"): 1.45,
        ("PAN-06", "fresh_produce"): 1.29,
    }

    events: list[dict[str, Any]] = []
    event_seq = 1

    for day_offset in range(days - 1, -1, -1):
        event_dt = ref_now - timedelta(days=day_offset)
        is_recent_7d = day_offset < 7
        is_holiday = 1 if event_dt.weekday() in (5, 6) else 0
        is_month_end = 1 if event_dt.day >= 25 or event_dt.day <= 3 else 0
        temp_c = round(18.0 + rng.uniform(-3.0, 9.0), 1)

        for p in PANTRIES_SPEC:
            vuln = p["district_vulnerability_index"]
            for cat in CATEGORIES:
                base_kg = {
                    "fresh_produce": 72.0,
                    "protein_dairy": 55.0,
                    "infant_senior": 28.0,
                    "shelf_stable": 88.0,
                }[cat] * (0.75 + vuln * 0.65)

                mult = 1.0
                if is_holiday:
                    mult *= 1.12
                if is_month_end:
                    mult *= 1.14
                if is_recent_7d and (p["pantry_id"], cat) in surge_targets:
                    mult *= surge_targets[(p["pantry_id"], cat)]

                kg_dist = round(max(8.0, base_kg * mult * rng.uniform(0.90, 1.10)), 1)
                households = max(5, int(round(kg_dist / 3.2)))

                # Stock on hand: tighter in surge targets during last 2 days
                if day_offset == 0 and (p["pantry_id"], cat) in surge_targets:
                    days_cover = rng.uniform(0.55, 1.15)
                    unmet = rng.randint(6, 19)
                elif day_offset == 0 and vuln >= 0.78:
                    days_cover = rng.uniform(1.2, 2.2)
                    unmet = rng.randint(1, 7)
                else:
                    days_cover = rng.uniform(2.2, 5.0)
                    unmet = rng.randint(0, 3)

                kg_on_hand = round(max(10.0, kg_dist * days_cover), 1)

                events.append(
                    {
                        "event_id": f"EVT-{event_seq:05d}",
                        "event_time": event_dt.strftime("%Y-%m-%d %H:%M:%S"),
                        "pantry_id": p["pantry_id"],
                        "category": cat,
                        "households_served": households,
                        "kg_distributed": kg_dist,
                        "kg_on_hand": kg_on_hand,
                        "unmet_requests": unmet,
                        "weather_temp_c": temp_c,
                        "is_school_holiday": is_holiday,
                        "is_month_end_paygap": is_month_end,
                    }
                )
                event_seq += 1

    # Live surplus food rescue alerts with varied cold-chain urgency
    alerts_spec = [
        ("ALT-101", "DON-04", "fresh_produce", "Chilled leafy greens, bok choy & tomatoes (14 crates)", 185.0, 1, 3.5, "open"),
        ("ALT-102", "DON-05", "protein_dairy", "Pasteurized milk & yogurt cartons (best-by tonight)", 140.0, 1, 4.2, "open"),
        ("ALT-103", "DON-01", "protein_dairy", "Fresh tofu & chilled eggs from morning restock", 110.0, 1, 5.5, "open"),
        ("ALT-104", "DON-03", "infant_senior", "Soft oat porridge packs & enriched nutrition drinks", 75.0, 0, 18.0, "open"),
        ("ALT-105", "DON-02", "fresh_produce", "Sweet potatoes, cabbage & carrots (grade-B farm harvest)", 240.0, 0, 26.0, "open"),
        ("ALT-106", "DON-08", "protein_dairy", "Vacuum-sealed cooked chicken breast trays (4C cold chain)", 95.0, 1, 2.8, "open"),
        ("ALT-107", "DON-06", "shelf_stable", "5kg rice bags, canned beans & cooking oil pallets", 320.0, 0, 72.0, "open"),
        ("ALT-108", "DON-07", "fresh_produce", "Hydroponic spinach & squash boxes", 130.0, 1, 7.5, "open"),
    ]

    donor_by_id = {d["donor_id"]: d for d in DONORS_SPEC}
    surplus_alerts: list[dict[str, Any]] = []
    for aid, did, cat, desc, kg, refrig, hrs, status in alerts_spec:
        created = ref_now - timedelta(minutes=rng.randint(15, 75))
        expires = ref_now + timedelta(hours=hrs)
        surplus_alerts.append(
            {
                "alert_id": aid,
                "created_at": created.strftime("%Y-%m-%d %H:%M:%S"),
                "donor_id": did,
                "donor_name": donor_by_id[did]["name"],
                "category": cat,
                "item_description": desc,
                "kg_available": kg,
                "requires_refrigeration": refrig,
                "expires_at": expires.strftime("%Y-%m-%d %H:%M:%S"),
                "status": status,
                "assigned_pantry_id": "",
                "dispatched_at": None,
            }
        )

    return SeedBundle(
        pantries=[dict(p) for p in PANTRIES_SPEC],
        donors=[dict(d) for d in DONORS_SPEC],
        pantry_events=events,
        surplus_alerts=surplus_alerts,
    )
