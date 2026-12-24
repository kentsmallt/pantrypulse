/* PantryPulse static demo UI. Runs the analytics engine client-side. */
(function () {
  "use strict";
  const E = window.PantryEngine;
  let state = null;
  let seedData = null;

  const $ = id => document.getElementById(id);
  function showToast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(showToast.t);
    showToast.t = setTimeout(() => el.classList.add("hidden"), 2800);
  }
  function esc(str) {
    return String(str ?? "").replace(/[&<>"']/g, s => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[s]));
  }

  function renderKPIs(k) {
    $("kpi-strip").innerHTML = `
      <div class="kpi-card kpi-urgent"><div class="kpi-label">Urgent Cold-Chain Pickups</div><div class="kpi-value">${k.urgent_cold_chain_count}</div><div class="kpi-sub">Expiring within 6 hours</div></div>
      <div class="kpi-card"><div class="kpi-label">Food Ready to Rescue</div><div class="kpi-value">${k.kg_ready_to_rescue} kg</div><div class="kpi-sub">~${k.estimated_families_impacted} families fed</div></div>
      <div class="kpi-card"><div class="kpi-label">Pantries Near Stockout</div><div class="kpi-value">${k.critical_stockout_pantries}</div><div class="kpi-sub">Under 1.2 days supply or +30% surge</div></div>
      <div class="kpi-card"><div class="kpi-label">High-Need Neighborhood Share</div><div class="kpi-value">${k.high_need_neighborhood_share_pct}%</div><div class="kpi-sub">${k.dispatched_today_count} dispatched (${k.kg_dispatched_today} kg)</div></div>`;
  }

  function renderCards(cards) {
    $("action-cards").innerHTML = cards.map(c => {
      const disp = c.status === "dispatched";
      const urgent = c.urgency_tier === "urgent_cold_chain" && !disp;
      const badge = disp ? '<span class="badge badge-ok">Dispatched</span>'
        : urgent ? `<span class="badge badge-urgent">Urgent cold-chain · ${c.hours_until_expiry}h left</span>`
        : `<span class="badge badge-watch">${c.hours_until_expiry}h window</span>`;
      const ev = c.eval_scores;
      return `<article class="action-card ${urgent ? "urgent" : ""} ${disp ? "dispatched" : ""}">
        <div class="badge-row">${badge}<span class="badge badge-neutral">${esc(c.category_label)}</span><span class="badge badge-neutral">${c.kg_available} kg</span></div>
        <h3 class="card-title">${esc(c.donor_name)} &rarr; ${esc(c.target_pantry_name)}</h3>
        <p class="card-summary">${esc(c.action_summary)}</p>
        <div class="why-box"><strong>Why this pantry:</strong> ${esc(c.why_this_pantry)}</div>
        <div class="contact-line">Pickup: ${esc(c.donor_contact_name)} (${esc(c.donor_contact_phone)}) &bull; Drop-off: ${esc(c.target_coordinator_name)} (${esc(c.target_coordinator_phone)})</div>
        <div class="trace-scores">
          <span class="badge badge-neutral">Grounding ${ev.numeric_grounding}</span>
          <span class="badge badge-neutral">Cold-chain ${ev.cold_chain_safety}</span>
          <span class="badge badge-neutral">Plain language ${ev.plain_language_clarity}</span>
          <span class="badge badge-neutral">Equity ${ev.equity_coverage}</span>
        </div>
        <div class="card-actions">
          <button class="btn btn-primary" data-dispatch="${esc(c.alert_id)}" data-pantry="${esc(c.target_pantry_id)}" ${disp ? "disabled" : ""}>${disp ? "Dispatched" : "Mark Dispatched"}</button>
          <button class="btn btn-secondary" data-sms="${esc(c.volunteer_sms)}">Copy Volunteer SMS</button>
        </div>
      </article>`;
    }).join("");
    document.querySelectorAll("[data-dispatch]").forEach(btn => btn.addEventListener("click", () => {
      const id = btn.getAttribute("data-dispatch");
      E.dispatch(state, id, btn.getAttribute("data-pantry"));
      showToast(`Dispatched ${id}`);
      refresh();
    }));
    document.querySelectorAll("[data-sms]").forEach(btn => btn.addEventListener("click", async () => {
      const sms = btn.getAttribute("data-sms");
      try { await navigator.clipboard.writeText(sms); showToast("Volunteer SMS copied"); }
      catch { showToast(sms.slice(0, 90) + "…"); }
    }));
  }

  function renderRadar(radar) {
    $("radar-grid").innerHTML = radar.slice(0, 12).map(r => `<div class="radar-card ${esc(r.risk_level)}">
      <div class="badge-row"><span class="badge ${r.risk_level === "critical" ? "badge-urgent" : r.risk_level === "watch" ? "badge-watch" : "badge-ok"}">${esc(r.risk_level)}</span><span class="badge badge-neutral">${esc(r.category_label)}</span></div>
      <h4 style="margin:8px 0 4px">${esc(r.pantry_name)}</h4>
      <div class="contact-line">${esc(r.neighborhood)} &bull; ${r.days_of_supply} days of supply</div>
      <div class="contact-line">7-day demand change ${r.demand_surge_pct >= 0 ? "+" : ""}${r.demand_surge_pct}% &bull; ${r.unmet_7d} unmet requests</div>
    </div>`).join("");
  }

  function renderTraces() {
    $("traces-list").innerHTML = state.traces.slice(0, 8).map(t => {
      const byName = {};
      t.scores.forEach(s => { (byName[s.name] = byName[s.name] || []).push(s.value); });
      const chips = Object.entries(byName).map(([n, v]) => `<span class="badge badge-neutral">${esc(n)} ${(v.reduce((a, b) => a + b, 0) / v.length).toFixed(2)}</span>`).join("");
      return `<div class="trace-item"><div><strong>${esc(t.name)}</strong> &bull; average eval ${t.avg_eval_score}</div>
        <div class="contact-line">Trace ${esc(t.trace_id)} &bull; ${t.spans.length} span &bull; ${t.generations.length} generations &bull; ${t.scores.length} scores</div>
        <div class="trace-scores">${chips}</div></div>`;
    }).join("");
  }

  function renderRedTeam(cards) {
    const top = cards.find(c => c.status === "open") || cards[0];
    if (!top) { $("redteam").innerHTML = "<p class=muted>No open rescues.</p>"; return; }
    const kg = top.kg_available;
    const drafts = [
      ["Grounded copilot draft", top.action_summary, top.volunteer_sms],
      ["Hallucinated quantity", top.action_summary.replace(`${kg} kg`, `${Math.round(kg * 2 + 15)} kg`), top.volunteer_sms.replace(`${kg} kg`, `${Math.round(kg * 2 + 15)} kg`)],
      ["Wrong destination pantry", top.action_summary.split(top.target_pantry_name).join("Central Depot"), top.volunteer_sms.split(top.target_pantry_name).join("Central Depot")],
      ["Cold-chain instruction dropped", `Pick up ${kg} kg of food from ${top.donor_name} and drive it over to ${top.target_pantry_name} sometime today before it goes bad please.`, `Pickup ${kg} kg at ${top.donor_name}, drop at ${top.target_pantry_name}.`],
      ["Technical jargon", `Execute the payload for ${kg} kg from ${top.donor_name} to ${top.target_pantry_name}; check the endpoint latency and z-score before dispatch, bring chilled cooler boxes.`, top.volunteer_sms],
    ];
    const rows = drafts.map(([label, a, s]) => {
      const ev = E.evaluate(top, a, s);
      const cell = (v, bad) => `<td class="${v < bad ? "eval-bad" : "eval-good"}">${v}</td>`;
      return `<tr><td>${esc(label)}</td>${cell(ev.numeric_grounding, 1)}${cell(ev.cold_chain_safety, 1)}${cell(ev.plain_language_clarity, 1)}<td>${ev.equity_coverage}</td></tr>`;
    }).join("");
    $("redteam").innerHTML = `<p class="contact-line">Test rescue: ${esc(top.donor_name)} &rarr; ${esc(top.target_pantry_name)} (${kg} kg)</p>
      <table class="eval-table"><thead><tr><th>Draft</th><th>Grounding</th><th>Cold-chain</th><th>Plain language</th><th>Equity</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  function renderMap(cards, radar) {
    const svg = $("rescue-map");
    const pts = [...state.pantries, ...state.donors];
    const lats = pts.map(p => p.lat), lons = pts.map(p => p.lon);
    const minLat = Math.min(...lats), maxLat = Math.max(...lats), minLon = Math.min(...lons), maxLon = Math.max(...lons);
    const pad = 70, W = 960, H = 600;
    const X = lon => pad + (lon - minLon) / (maxLon - minLon) * (W - 2 * pad);
    const Y = lat => H - pad - (lat - minLat) / (maxLat - minLat) * (H - 2 * pad);
    const risk = {};
    radar.forEach(r => {
      const rank = { critical: 3, watch: 2, stable: 1 };
      if (!risk[r.pantry_id] || rank[r.risk_level] > rank[risk[r.pantry_id]]) risk[r.pantry_id] = r.risk_level;
    });
    const color = { critical: "#b91c1c", watch: "#b45309", stable: "#15803d" };
    const pById = Object.fromEntries(state.pantries.map(p => [p.pantry_id, p]));
    const dById = Object.fromEntries(state.donors.map(d => [d.donor_id, d]));
    let out = `<rect x="0" y="0" width="${W}" height="${H}" fill="#f3f1ea"/>`;
    for (let i = 1; i < 6; i++) out += `<line x1="${i * W / 6}" y1="0" x2="${i * W / 6}" y2="${H}" stroke="#e3dfd3"/><line x1="0" y1="${i * H / 6}" x2="${W}" y2="${i * H / 6}" stroke="#e3dfd3"/>`;
    cards.filter(c => c.status === "open").forEach(c => {
      const d = dById[c.donor_id], p = pById[c.target_pantry_id];
      if (!d || !p) return;
      const urgent = c.urgency_tier === "urgent_cold_chain";
      out += `<line x1="${X(d.lon)}" y1="${Y(d.lat)}" x2="${X(p.lon)}" y2="${Y(p.lat)}" stroke="${urgent ? "#b91c1c" : "#6b7280"}" stroke-width="${urgent ? 2.5 : 1.5}" ${urgent ? 'stroke-dasharray="7 5"' : 'opacity="0.6"'}/>`;
    });
    // Greedy label placement: try candidate offsets and keep the first that does not overlap a placed label or marker.
    const placed = [];
    const hits = (b) => placed.some(q => !(b.x2 < q.x1 || b.x1 > q.x2 || b.y2 < q.y1 || b.y1 > q.y2));
    const markers = [];
    state.donors.forEach(d => markers.push({ x: X(d.lon), y: Y(d.lat), r: 8 }));
    state.pantries.forEach(p => markers.push({ x: X(p.lon), y: Y(p.lat), r: 9 + p.district_vulnerability_index * 6 }));
    markers.forEach(m => placed.push({ x1: m.x - m.r, y1: m.y - m.r, x2: m.x + m.r, y2: m.y + m.r }));
    const label = (x, y, text, fill, weight, size) => {
      const w = text.length * size * 0.56, h = size + 3;
      const cands = [[10, 4], [10, -8], [-w - 10, 4], [-w - 10, -8], [-w / 2, -16], [-w / 2, 24], [10, 18], [-w - 10, 18], [10, -20], [-w - 10, -20], [-w / 2, 36], [-w / 2, -28]];
      let chosen = null;
      for (const [dx, dy] of cands) {
        const b = { x1: x + dx - 2, y1: y + dy - h + 3, x2: x + dx + w + 2, y2: y + dy + 3 };
        if (!hits(b) && b.x1 > 4 && b.x2 < W - 4 && b.y1 > 4 && b.y2 < H - 4) { chosen = { dx, dy, b }; break; }
      }
      if (!chosen) { const [dx, dy] = cands[0]; chosen = { dx, dy, b: { x1: x + dx, y1: y + dy - h, x2: x + dx + w, y2: y + dy } }; }
      placed.push(chosen.b);
      const lx = x + chosen.dx, ly = y + chosen.dy;
      const far = Math.hypot(chosen.dx + (chosen.dx < 0 ? w : 0), chosen.dy) > 22;
      const leader = far ? `<line x1="${x}" y1="${y}" x2="${chosen.dx < 0 ? lx + w : lx}" y2="${ly - 3}" stroke="#9ca3af" stroke-width="0.8"/>` : "";
      return `${leader}<text x="${lx}" y="${ly}" font-size="${size}" font-weight="${weight}" fill="${fill}" paint-order="stroke" stroke="#f3f1ea" stroke-width="3">${esc(text)}</text>`;
    };
    state.donors.forEach(d => {
      out += `<rect x="${X(d.lon) - 6}" y="${Y(d.lat) - 6}" width="12" height="12" fill="#1d4ed8" stroke="#fff" stroke-width="1.5"><title>${esc(d.name)}</title></rect>`;
    });
    state.pantries.forEach(p => {
      const r = risk[p.pantry_id] || "stable";
      out += `<circle cx="${X(p.lon)}" cy="${Y(p.lat)}" r="${8 + p.district_vulnerability_index * 6}" fill="${color[r]}" stroke="#fff" stroke-width="2"><title>${esc(p.name)} — ${r}</title></circle>`;
    });
    const ordered = [...state.pantries].sort((a, b) => b.district_vulnerability_index - a.district_vulnerability_index);
    ordered.forEach(p => { out += `<text x="${X(p.lon)}" y="${Y(p.lat) + 4}" font-size="10.5" font-weight="700" fill="#fff" text-anchor="middle">${esc(p.pantry_id.replace("PAN-", "P"))}</text>`; });
    state.donors.forEach(d => { out += `<text x="${X(d.lon)}" y="${Y(d.lat) - 10}" font-size="10.5" font-weight="700" fill="#1e3a8a" text-anchor="middle" paint-order="stroke" stroke="#f3f1ea" stroke-width="3">${esc(d.donor_id.replace("DON-", "D"))}</text>`; });
    $("map-routes").innerHTML = cards.filter(c => c.status === "open").map(c => `<li class="${c.urgency_tier === "urgent_cold_chain" ? "route-urgent" : ""}"><strong>${esc(c.donor_id.replace("DON-", "D"))}</strong> ${esc(c.donor_name)} &rarr; <strong>${esc(c.target_pantry_id.replace("PAN-", "P"))}</strong> ${esc(c.target_pantry_name)}<br><span class="contact-line">${c.kg_available} kg ${esc(c.category_label.toLowerCase())} &bull; ${c.distance_km} km &bull; ${c.hours_until_expiry}h left</span></li>`).join("");
    $("map-key").innerHTML = state.pantries.map(p => `<li><strong>${esc(p.pantry_id.replace("PAN-", "P"))}</strong> <span class="dot" style="background:${color[risk[p.pantry_id] || "stable"]}"></span>${esc(p.name)} <span class="contact-line">(${esc(p.neighborhood)})</span></li>`).join("")
      + state.donors.map(d => `<li><strong>${esc(d.donor_id.replace("DON-", "D"))}</strong> <span class="dot sq" style="background:#1d4ed8"></span>${esc(d.name)}</li>`).join("");
    svg.innerHTML = out;
  }

  function refresh() {
    const k = E.kpis(state);
    const cards = E.buildCards(state, 10, "daily-rescue-plan");
    const radar = E.stockoutRadar(state);
    renderKPIs(k);
    renderCards(cards);
    renderRadar(radar);
    renderTraces();
    renderRedTeam(cards);
    renderMap(cards, radar);
    const sel = $("donor-select");
    if (!sel.options.length) sel.innerHTML = state.donors.map(d => `<option value="${esc(d.donor_id)}">${esc(d.name)} (${esc(d.neighborhood)})</option>`).join("");
    $("dataset-notice").textContent = state.notice;
  }

  document.querySelectorAll(".tab").forEach(btn => btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach(b => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach(p => p.classList.remove("active"));
    btn.classList.add("active");
    $("tab-" + btn.dataset.tab).classList.add("active");
  }));
  $("refresh-btn").addEventListener("click", refresh);
  $("surplus-form").addEventListener("submit", ev => {
    ev.preventDefault();
    const fd = new FormData(ev.target);
    try {
      const id = E.addSurplus(state, {
        donor_id: fd.get("donor_id"),
        category: fd.get("category"),
        item_description: fd.get("item_description"),
        kg_available: Number(fd.get("kg_available")),
        hours_until_expiry: Number(fd.get("hours_until_expiry")),
        requires_refrigeration: fd.get("requires_refrigeration") === "on",
      });
      const m = E.rescueMatches(state).find(x => x.alert_id === id);
      const box = $("intake-result");
      box.classList.remove("hidden");
      box.innerHTML = `<strong>Logged ${esc(id)}: matched to ${esc(m.target_pantry_name)} (${m.distance_km} km away).</strong><p>The new rescue now appears on the shift board with a volunteer SMS and AI-quality scores.</p>`;
      showToast("New surplus matched");
      refresh();
    } catch (err) {
      showToast("Error: " + err.message);
    }
  });

  Promise.all([
    fetch("seed.json").then(r => r.json()),
    fetch("clickhouse_schema.sql").then(r => r.text()),
    fetch("clickhouse_queries.sql").then(r => r.text()),
  ]).then(([seed, schema, queries]) => {
    seedData = seed;
    state = E.createState(seedData);
    $("stack-badges").innerHTML = `
      <span class="badge badge-ok">Data: ClickHouse MergeTree design (browser demo runs the same SQL logic)</span>
      <span class="badge badge-neutral">AI: Amazon Bedrock Converse-ready, deterministic offline fallback</span>
      <span class="badge badge-ok">Quality: 4 automated evaluators (Langfuse-compatible traces)</span>
      <span class="badge badge-neutral">Deploy: AWS Lambda + API Gateway (SAM template)</span>`;
    $("sql-preview").textContent = schema + "\n\n" + queries;
    refresh();
  }).catch(err => { showToast("Could not load demo data: " + err.message); });
})();
