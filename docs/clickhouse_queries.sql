-- PantryPulse ClickHouse Analytical Queries
-- Query 1: 7-day demand surge & stockout radar (z-score anomaly detection + days of supply)
WITH
    latest_inventory AS (
        SELECT
            pantry_id,
            category,
            argMax(kg_on_hand, event_time) AS current_kg_on_hand
        FROM pantrypulse.pantry_events
        GROUP BY pantry_id, category
    ),
    recent_7d AS (
        SELECT
            pantry_id,
            category,
            avg(total_kg_distributed) AS avg_7d_kg,
            sum(total_households) AS households_7d,
            sum(total_unmet_requests) AS unmet_7d
        FROM pantrypulse.pantry_daily_velocity
        WHERE event_date >= today() - 7
        GROUP BY pantry_id, category
    ),
    baseline_30d AS (
        SELECT
            pantry_id,
            category,
            avg(total_kg_distributed) AS avg_30d_kg,
            stddevPop(total_kg_distributed) AS std_30d_kg
        FROM pantrypulse.pantry_daily_velocity
        WHERE event_date >= today() - 30 AND event_date < today() - 7
        GROUP BY pantry_id, category
    )
SELECT
    p.pantry_id,
    p.name AS pantry_name,
    p.neighborhood,
    p.district_vulnerability_index,
    r.category,
    round(li.current_kg_on_hand, 1) AS kg_on_hand,
    round(r.avg_7d_kg, 1) AS avg_daily_demand_kg,
    round(li.current_kg_on_hand / greatest(r.avg_7d_kg, 1.0), 2) AS days_of_supply,
    round(((r.avg_7d_kg - b.avg_30d_kg) / greatest(b.avg_30d_kg, 1.0)) * 100, 1) AS demand_surge_pct,
    round((r.avg_7d_kg - b.avg_30d_kg) / greatest(b.std_30d_kg, 1.0), 2) AS surge_zscore,
    r.unmet_7d
FROM pantrypulse.pantries AS p FINAL
INNER JOIN recent_7d AS r ON p.pantry_id = r.pantry_id
INNER JOIN baseline_30d AS b ON p.pantry_id = b.pantry_id AND r.category = b.category
INNER JOIN latest_inventory AS li ON p.pantry_id = li.pantry_id AND r.category = li.category
ORDER BY days_of_supply ASC, p.district_vulnerability_index DESC;

-- Query 2: Real-time Surplus Rescue Matcher (Haversine distance + spoilage urgency + equity weighting)
SELECT
    a.alert_id,
    a.donor_name,
    a.category,
    a.item_description,
    a.kg_available,
    a.requires_refrigeration,
    dateDiff('minute', now(), a.expires_at) / 60.0 AS hours_until_expiry,
    p.pantry_id,
    p.name AS target_pantry_name,
    p.neighborhood AS target_neighborhood,
    round(geoDistance(d.lon, d.lat, p.lon, p.lat) / 1000.0, 2) AS distance_km,
    p.district_vulnerability_index
FROM pantrypulse.surplus_alerts AS a FINAL
INNER JOIN pantrypulse.donors AS d FINAL ON a.donor_id = d.donor_id
CROSS JOIN pantrypulse.pantries AS p FINAL
WHERE a.status = 'open'
  AND a.expires_at > now()
ORDER BY hours_until_expiry ASC, distance_km ASC;
