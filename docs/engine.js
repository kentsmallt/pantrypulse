/* PantryPulse analytics engine — browser/Node port of pantrypulse/storage.py,
   llm_copilot.py (offline deterministic copilot) and langfuse_tracer.py evaluators.
   Zero dependencies. Parity with the Python reference is verified in tests/js. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.PantryEngine = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const CATEGORY_LABELS = {
    fresh_produce: "Fresh Produce",
    protein_dairy: "Protein & Dairy",
    infant_senior: "Infant & Senior Nutrition",
    shelf_stable: "Shelf-Stable Staples",
  };
  const JARGON_BANLIST = [
    "select ", "mergetree", "z-score", "stddev", "materialized view",
    "sql", "json", "payload", "endpoint", "latency",
  ];

  // Python round(): correctly-rounded decimal rounding of the exact binary value,
  // ties to even. toFixed rounds the exact value and breaks ties away from zero.
  function pyRound(x, n) {
    if (!isFinite(x)) return x;
    const neg = x < 0;
    const ax = Math.abs(x);
    let s = ax.toFixed(n);
    const scaled = ax * Math.pow(10, n);
    if (Number.isInteger(scaled * 2) && !Number.isInteger(scaled)) {
      // Exact tie: toFixed rounded away from zero; switch to even.
      const digits = s.replace(".", "");
      if (parseInt(digits[digits.length - 1], 10) % 2 === 1) {
        const unit = Math.pow(10, -n);
        s = (parseFloat(s) - unit).toFixed(n);
      }
    }
    const v = parseFloat(s);
    return neg ? -v : v;
  }

  function pyIsInteger(v) { return Number.isInteger(Number(v)); }
  // Python str(float): integral floats keep one decimal ("18.0").
  function pyFloatStr(v) { const n = Number(v); return Number.isInteger(n) ? n.toFixed(1) : String(n); }

  function haversineKm(lat1, lon1, lat2, lon2) {
    const r = 6371.0;
    const rad = Math.PI / 180;
    const p1 = lat1 * rad, p2 = lat2 * rad;
    const dp = (lat2 - lat1) * rad, dl = (lon2 - lon1) * rad;
    const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
    return pyRound(2 * r * Math.asin(Math.sqrt(a)), 2);
  }

  function createState(seed) {
    return {
      notice: seed.dataset_notice,
      pantries: seed.pantries.map(p => ({ ...p })),
      donors: seed.donors.map(d => ({ ...d })),
      events: seed.pantry_events.map(e => ({ ...e })),
      alerts: seed.surplus_alerts.map(a => ({
        ...a,
        assigned_pantry_id: "",
        dispatched_at: null,
        expires_in_h_at_start: a.hours_until_expiry,
      })),
      traces: [],
      startedAt: Date.now(),
    };
  }

  function stockoutRadar(state) {
    const pantries = Object.fromEntries(state.pantries.map(p => [p.pantry_id, p]));
    // Python iterates events ORDER BY event_time ASC == day_offset DESC.
    const events = state.events
      .map((e, i) => [e, i])
      .sort((a, b) => (b[0].day_offset - a[0].day_offset) || (a[1] - b[1]))
      .map(x => x[0]);
    if (!events.length) return [];
    const grouped = new Map();
    for (const ev of events) {
      const key = ev.pantry_id + "|" + ev.category;
      if (!grouped.has(key)) grouped.set(key, { pid: ev.pantry_id, cat: ev.category, rows: [] });
      grouped.get(key).rows.push(ev);
    }
    const radar = [];
    for (const { pid, cat, rows } of grouped.values()) {
      const p = pantries[pid];
      if (!p) continue;
      const recent = [], base = [];
      let unmet7 = 0, households7 = 0;
      for (const r of rows) {
        if (r.day_offset < 7) {
          recent.push(Number(r.kg_distributed));
          unmet7 += Number(r.unmet_requests);
          households7 += Number(r.households_served);
        } else base.push(Number(r.kg_distributed));
      }
      if (!recent.length) continue;
      const latestOnHand = Number(rows[rows.length - 1].kg_on_hand);
      const avg7 = recent.reduce((a, b) => a + b, 0) / recent.length;
      const avgBase = base.length ? base.reduce((a, b) => a + b, 0) / base.length : avg7;
      const variance = base.length ? base.reduce((a, v) => a + (v - avgBase) ** 2, 0) / base.length : 1.0;
      const stdBase = Math.max(Math.sqrt(variance), 1.0);
      const daysSupply = pyRound(latestOnHand / Math.max(avg7, 1.0), 2);
      const surgePct = pyRound(((avg7 - avgBase) / Math.max(avgBase, 1.0)) * 100.0, 1);
      const zscore = pyRound((avg7 - avgBase) / stdBase, 2);
      let risk;
      if (daysSupply <= 1.2 || surgePct >= 30.0) risk = "critical";
      else if (daysSupply <= 2.2 || surgePct >= 15.0) risk = "watch";
      else risk = "stable";
      radar.push({
        pantry_id: pid,
        pantry_name: p.name,
        neighborhood: p.neighborhood,
        coordinator_name: p.coordinator_name,
        coordinator_phone: p.coordinator_phone,
        district_vulnerability_index: p.district_vulnerability_index,
        category: cat,
        category_label: CATEGORY_LABELS[cat] || cat,
        kg_on_hand: pyRound(latestOnHand, 1),
        avg_daily_demand_kg: pyRound(avg7, 1),
        days_of_supply: daysSupply,
        demand_surge_pct: surgePct,
        surge_zscore: zscore,
        households_7d: households7,
        unmet_7d: unmet7,
        risk_level: risk,
      });
    }
    radar.sort((a, b) => (a.days_of_supply - b.days_of_supply) || (b.district_vulnerability_index - a.district_vulnerability_index));
    return radar;
  }

  function hoursLeft(state, alert, nowMs) {
    const elapsedH = ((nowMs ?? Date.now()) - state.startedAt) / 3600000;
    return pyRound(alert.expires_in_h_at_start - elapsedH, 1);
  }

  function rescueMatches(state, nowMs) {
    const radar = stockoutRadar(state);
    const radarByKey = new Map(radar.map(r => [r.pantry_id + "|" + r.category, r]));
    const donors = Object.fromEntries(state.donors.map(d => [d.donor_id, d]));
    const alerts = state.alerts
      .map((a, i) => [a, i])
      .sort((x, y) => {
        const sx = x[0].status === "open" ? 0 : 1, sy = y[0].status === "open" ? 0 : 1;
        return (sx - sy) || (x[0].expires_in_h_at_start - y[0].expires_in_h_at_start) || (x[1] - y[1]);
      })
      .map(x => x[0]);
    const matches = [];
    for (const alert of alerts) {
      const donor = donors[alert.donor_id];
      if (!donor) continue;
      const hl = hoursLeft(state, alert, nowMs);
      let best = null, bestScore = -1e9, bestDist = 0, bestRadar = null;
      for (const p of state.pantries) {
        const dist = haversineKm(donor.lat, donor.lon, p.lat, p.lon);
        const info = radarByKey.get(p.pantry_id + "|" + alert.category) || null;
        const daysSupply = info ? info.days_of_supply : 3.0;
        const surgePct = info ? info.demand_surge_pct : 0.0;
        const vuln = Number(p.district_vulnerability_index);
        const need = Math.max(0.0, 4.0 - daysSupply) * 28.0;
        const surge = Math.max(0.0, surgePct) * 0.45;
        const equity = vuln * 35.0;
        const penalty = dist * (alert.requires_refrigeration ? 2.6 : 1.2);
        const score = need + surge + equity - penalty;
        if (score > bestScore) { bestScore = score; best = p; bestDist = dist; bestRadar = info; }
      }
      if (!best) continue;
      const coldUrgent = Boolean(alert.requires_refrigeration && hl <= 6.0);
      const tier = coldUrgent ? "urgent_cold_chain" : (hl <= 12.0 ? "today_priority" : "scheduled_pickup");
      const fams = Math.max(1, pyRound(Number(alert.kg_available) / 3.2, 0));
      matches.push({
        alert_id: alert.alert_id,
        status: alert.status,
        donor_id: alert.donor_id,
        donor_name: alert.donor_name,
        donor_contact_name: donor.contact_name,
        donor_contact_phone: donor.contact_phone,
        donor_neighborhood: donor.neighborhood,
        category: alert.category,
        category_label: CATEGORY_LABELS[alert.category] || alert.category,
        item_description: alert.item_description,
        kg_available: pyRound(Number(alert.kg_available), 1),
        requires_refrigeration: Boolean(alert.requires_refrigeration),
        hours_until_expiry: Math.max(0.1, hl),
        urgency_tier: tier,
        estimated_families_fed: fams,
        target_pantry_id: alert.assigned_pantry_id || best.pantry_id,
        target_pantry_name: best.name,
        target_neighborhood: best.neighborhood,
        target_coordinator_name: best.coordinator_name,
        target_coordinator_phone: best.coordinator_phone,
        target_vulnerability_index: best.district_vulnerability_index,
        target_days_of_supply: bestRadar ? bestRadar.days_of_supply : 2.0,
        target_demand_surge_pct: bestRadar ? bestRadar.demand_surge_pct : 0.0,
        distance_km: bestDist,
        match_score: pyRound(bestScore, 1),
        dispatched_at: alert.dispatched_at,
      });
    }
    matches.sort((a, b) => {
      const sa = a.status === "open" ? 0 : 1, sb = b.status === "open" ? 0 : 1;
      const ua = a.urgency_tier === "urgent_cold_chain" ? 0 : 1, ub = b.urgency_tier === "urgent_cold_chain" ? 0 : 1;
      return (sa - sb) || (ua - ub) || (a.hours_until_expiry - b.hours_until_expiry);
    });
    return matches;
  }

  function kpis(state, nowMs) {
    const radar = stockoutRadar(state);
    const matches = rescueMatches(state, nowMs);
    const open = matches.filter(m => m.status === "open");
    const disp = matches.filter(m => m.status === "dispatched");
    const urgent = open.filter(m => m.urgency_tier === "urgent_cold_chain");
    const critical = new Set(radar.filter(r => r.risk_level === "critical").map(r => r.pantry_id));
    const sum = (arr, k) => arr.reduce((a, m) => a + m[k], 0);
    return {
      backend_mode: "browser-static-demo",
      open_rescue_alerts: open.length,
      urgent_cold_chain_count: urgent.length,
      dispatched_today_count: disp.length,
      critical_stockout_pantries: critical.size,
      kg_ready_to_rescue: pyRound(sum(open, "kg_available"), 1),
      kg_dispatched_today: pyRound(sum(disp, "kg_available"), 1),
      estimated_families_impacted: sum(open, "estimated_families_fed"),
      high_need_neighborhood_share_pct: open.length
        ? pyRound(100.0 * open.filter(m => m.target_vulnerability_index >= 0.75).length / open.length, 1)
        : 0.0,
    };
  }

  function kgText(kg) {
    return pyIsInteger(kg) ? String(Math.trunc(Number(kg))) : String(kg);
  }

  function offlineCopilot(m) {
    const kg = kgText(m.kg_available);
    const cold = m.requires_refrigeration && Number(m.hours_until_expiry) <= 6.0
      ? "Send a chilled van or insulated coolers immediately (urgent cold-chain pickup)."
      : (m.requires_refrigeration
        ? "Use insulated cooler crates for chilled transport."
        : "Standard volunteer van pickup is fine.");
    const action = `Pick up ${kg} kg of ${m.item_description} from ${m.donor_name} within ${pyFloatStr(m.hours_until_expiry)} hours and deliver to ${m.target_pantry_name} (${pyFloatStr(m.distance_km)} km away, feeding ~${m.estimated_families_fed} families). ${cold}`;
    const sms = `PantryPulse Dispatch: Please pick up ${kg} kg (${m.category_label}) at ${m.donor_name} (ask for ${m.donor_contact_name}, ${m.donor_contact_phone}) and drop off at ${m.target_pantry_name} (${m.target_coordinator_name}, ${m.target_coordinator_phone}). `
      + (m.requires_refrigeration ? "URGENT COLD-CHAIN: bring coolers!" : "No cooler needed.");
    const why = `${m.target_pantry_name} in ${m.target_neighborhood} has only ${pyFloatStr(m.target_days_of_supply)} days of ${m.category_label.toLowerCase()} left and serves a high-need neighborhood just ${pyFloatStr(m.distance_km)} km from the donor.`;
    return { action_summary: action, volunteer_sms: sms, why_this_pantry: why };
  }

  function evaluate(m, cardText, sms) {
    const combined = `${cardText} ${sms}`.toLowerCase();
    const kgStr = pyIsInteger(m.kg_available) ? Number(m.kg_available).toFixed(0) : String(m.kg_available);
    const checks = [
      combined.includes(m.donor_name.toLowerCase()),
      combined.includes(m.target_pantry_name.toLowerCase()),
      combined.includes(kgStr) || combined.includes(String(m.kg_available)),
    ];
    const grounding = pyRound(checks.filter(Boolean).length / checks.length, 2);
    let cold = 1.0;
    if (m.requires_refrigeration && Number(m.hours_until_expiry) <= 6.0) {
      cold = ["chilled", "refrigerat", "cold", "cooler", "urgent", "ice"].some(k => combined.includes(k)) ? 1.0 : 0.0;
    }
    const jargon = JARGON_BANLIST.filter(t => combined.includes(t));
    const words = (cardText.match(/\w+/g) || []).length;
    const concise = words >= 12 && words <= 95;
    const clarity = (!jargon.length && concise) ? 1.0 : (!jargon.length ? 0.5 : 0.0);
    const vuln = Number(m.target_vulnerability_index ?? 0.5);
    const equity = pyRound(Math.min(1.0, Math.max(0.2, vuln)), 2);
    return { numeric_grounding: grounding, cold_chain_safety: cold, plain_language_clarity: clarity, equity_coverage: equity };
  }

  function uuid() {
    if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID();
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, c => {
      const r = (Math.random() * 16) | 0; return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
    });
  }

  function buildCards(state, limit, traceName, nowMs) {
    const matches = rescueMatches(state, nowMs).slice(0, limit);
    const trace = {
      trace_id: uuid(),
      name: traceName,
      mode: "browser-demo (mirrors Langfuse trace schema)",
      started_at: new Date().toISOString(),
      spans: [{ name: "clickhouse-rescue-matching-query", output: { matched_alerts: matches.length } }],
      generations: [],
      scores: [],
    };
    const cards = matches.map(m => {
      const out = offlineCopilot(m);
      const scores = evaluate(m, out.action_summary, out.volunteer_sms);
      trace.generations.push({ name: `action-card-${m.alert_id}`, model: "pantrypulse-offline-deterministic-v1", output: out.action_summary });
      for (const [name, value] of Object.entries(scores)) trace.scores.push({ name, value, alert_id: m.alert_id });
      return { ...m, ...out, model_used: "pantrypulse-offline-deterministic-v1", eval_scores: scores, trace_id: trace.trace_id };
    });
    const vals = trace.scores.map(s => s.value);
    trace.avg_eval_score = vals.length ? pyRound(vals.reduce((a, b) => a + b, 0) / vals.length, 3) : 0;
    state.traces.unshift(trace);
    state.traces = state.traces.slice(0, 25);
    return cards;
  }

  function addSurplus(state, payload, nowMs) {
    const donor = state.donors.find(d => d.donor_id === payload.donor_id);
    if (!donor) throw new Error("Unknown donor_id: " + payload.donor_id);
    const desc = String(payload.item_description || "").trim();
    if (!desc) throw new Error("Please describe the food available.");
    const kg = Number(payload.kg_available);
    if (!(kg > 0)) throw new Error("Weight must be greater than 0 kg.");
    const alertId = `ALT-${101 + state.alerts.length + 1}`;
    state.alerts.push({
      alert_id: alertId,
      donor_id: donor.donor_id,
      donor_name: donor.name,
      category: String(payload.category || "fresh_produce"),
      item_description: desc,
      kg_available: pyRound(kg, 1),
      requires_refrigeration: Boolean(payload.requires_refrigeration),
      status: "open",
      hours_until_expiry: Number(payload.hours_until_expiry || 4),
      expires_in_h_at_start: Number(payload.hours_until_expiry || 4) + ((nowMs ?? Date.now()) - state.startedAt) / 3600000,
      assigned_pantry_id: "",
      dispatched_at: null,
    });
    return alertId;
  }

  function dispatch(state, alertId, pantryId) {
    const a = state.alerts.find(x => x.alert_id === alertId);
    if (!a) return null;
    a.status = "dispatched";
    a.assigned_pantry_id = pantryId;
    a.dispatched_at = new Date().toISOString();
    return a;
  }

  return {
    CATEGORY_LABELS, pyRound, haversineKm, createState, stockoutRadar, rescueMatches, kpis,
    offlineCopilot, evaluate, buildCards, addSurplus, dispatch,
  };
});
