-- PantryPulse ClickHouse Schema
-- Designed for real-time food bank demand forecasting, cold-chain surplus rescue,
-- and neighborhood food-security equity tracking.

CREATE DATABASE IF NOT EXISTS pantrypulse;

-- 1. Reference table: Community pantries and distribution kitchens
CREATE TABLE IF NOT EXISTS pantrypulse.pantries (
    pantry_id String,
    name String,
    neighborhood String,
    district_vulnerability_index Float32, -- 0.0 (low need) to 1.0 (highest food insecurity)
    lat Float64,
    lon Float64,
    cold_storage_kg Float32,
    dry_storage_kg Float32,
    coordinator_name String,
    coordinator_phone String,
    open_hours String,
    updated_at DateTime DEFAULT now()
) ENGINE = ReplacingMergeTree(updated_at)
ORDER BY (pantry_id);

-- 2. Reference table: Grocery, bakery, and farm surplus donors
CREATE TABLE IF NOT EXISTS pantrypulse.donors (
    donor_id String,
    name String,
    donor_type LowCardinality(String), -- grocery | farm_coop | bakery | restaurant_commissary
    neighborhood String,
    lat Float64,
    lon Float64,
    contact_name String,
    contact_phone String,
    avg_weekly_surplus_kg Float32,
    updated_at DateTime DEFAULT now()
) ENGINE = ReplacingMergeTree(updated_at)
ORDER BY (donor_id);

-- 3. High-volume time-series fact table: Daily pantry distributions, stockouts & intake
CREATE TABLE IF NOT EXISTS pantrypulse.pantry_events (
    event_id String,
    event_time DateTime,
    event_date Date MATERIALIZED toDate(event_time),
    pantry_id String,
    category LowCardinality(String), -- fresh_produce | protein_dairy | infant_senior | shelf_stable
    households_served UInt32,
    kg_distributed Float32,
    kg_on_hand Float32,
    unmet_requests UInt32,
    weather_temp_c Float32,
    is_school_holiday UInt8,
    is_month_end_paygap UInt8
) ENGINE = MergeTree()
PARTITION BY toYYYYMM(event_time)
ORDER BY (pantry_id, category, event_time)
TTL event_time + INTERVAL 365 DAY;

-- 4. Real-time operational queue: Surplus food rescue alerts with cold-chain countdowns
CREATE TABLE IF NOT EXISTS pantrypulse.surplus_alerts (
    alert_id String,
    created_at DateTime,
    donor_id String,
    donor_name String,
    category LowCardinality(String),
    item_description String,
    kg_available Float32,
    requires_refrigeration UInt8,
    expires_at DateTime,
    status LowCardinality(String), -- open | dispatched | delivered | expired
    assigned_pantry_id String DEFAULT '',
    dispatched_at Nullable(DateTime) DEFAULT NULL,
    updated_at DateTime DEFAULT now()
) ENGINE = ReplacingMergeTree(updated_at)
ORDER BY (alert_id);

-- 5. Materialized View: Daily pantry demand velocity & unmet need rollup
CREATE TABLE IF NOT EXISTS pantrypulse.pantry_daily_velocity (
    event_date Date,
    pantry_id String,
    category LowCardinality(String),
    total_households UInt64,
    total_kg_distributed Float64,
    total_unmet_requests UInt64,
    event_count UInt64
) ENGINE = SummingMergeTree()
PARTITION BY toYYYYMM(event_date)
ORDER BY (pantry_id, category, event_date);

CREATE MATERIALIZED VIEW IF NOT EXISTS pantrypulse.mv_pantry_daily_velocity
TO pantrypulse.pantry_daily_velocity AS
SELECT
    toDate(event_time) AS event_date,
    pantry_id,
    category,
    sum(households_served) AS total_households,
    sum(kg_distributed) AS total_kg_distributed,
    sum(unmet_requests) AS total_unmet_requests,
    count() AS event_count
FROM pantrypulse.pantry_events
GROUP BY event_date, pantry_id, category;
