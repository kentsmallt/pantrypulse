let latestData = null;

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 2800);
}

function escapeHtml(str) {
  return String(str ?? "").replace(/[&<>"']/g, s => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[s]));
}

function renderKPIs(kpis) {
  const strip = document.getElementById("kpi-strip");
  strip.innerHTML = `
    <div class="kpi-card kpi-urgent">
      <div class="kpi-label">Urgent Cold-Chain Pickups</div>
      <div class="kpi-value">${kpis.urgent_cold_chain_count}</div>
      <div class="kpi-sub">Expiring within 6 hours</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Food Ready to Rescue</div>
      <div class="kpi-value">${kpis.kg_ready_to_rescue} kg</div>
      <div class="kpi-sub">~${kpis.estimated_families_impacted} families fed</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Pantries Near Stockout</div>
      <div class="kpi-value">${kpis.critical_stockout_pantries}</div>
      <div class="kpi-sub">Under 1.2 days supply or +30% surge</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">High-Need Equity Share</div>
      <div class="kpi-value">${kpis.high_need_neighborhood_share_pct}%</div>
      <div class="kpi-sub">${kpis.dispatched_today_count} dispatched (${kpis.kg_dispatched_today} kg)</div>
    </div>
  `;
}

function renderActionCards(cards) {
  const el = document.getElementById("action-cards");
  el.innerHTML = cards.map(c => {
    const isUrgent = c.urgency_tier === "urgent_cold_chain" && c.status === "open";
    const isDisp = c.status === "dispatched";
    const tierBadge = isDisp
      ? '<span class="badge badge-ok">Dispatched</span>'
      : isUrgent
        ? '<span class="badge badge-urgent">Urgent Cold-Chain (' + c.hours_until_expiry + 'h left)</span>'
        : '<span class="badge badge-watch">' + c.hours_until_expiry + 'h window</span>';

    return `
      <article class="action-card ${isUrgent ? "urgent" : ""} ${isDisp ? "dispatched" : ""}">
        <div class="badge-row">
          ${tierBadge}
          <span class="badge badge-neutral">${escapeHtml(c.category_label)}</span>
          <span class="badge badge-neutral">${c.kg_available} kg</span>
        </div>
        <h3 class="card-title">${escapeHtml(c.donor_name)} &rarr; ${escapeHtml(c.target_pantry_name)}</h3>
        <p class="card-summary">${escapeHtml(c.action_summary)}</p>
        <div class="why-box"><strong>Why this pantry:</strong> ${escapeHtml(c.why_this_pantry)}</div>
        <div class="contact-line">
          Pickup: ${escapeHtml(c.donor_contact_name)} (${escapeHtml(c.donor_contact_phone)}) &bull;
          Drop-off: ${escapeHtml(c.target_coordinator_name)} (${escapeHtml(c.target_coordinator_phone)})
        </div>
        <div class="card-actions">
          <button class="btn btn-primary" data-dispatch="${escapeHtml(c.alert_id)}" data-pantry="${escapeHtml(c.target_pantry_id)}" ${isDisp ? "disabled" : ""}>
            ${isDisp ? "Dispatched" : "Mark Dispatched"}
          </button>
          <button class="btn btn-secondary" data-sms="${escapeHtml(c.volunteer_sms)}">Copy Volunteer SMS</button>
        </div>
      </article>
    `;
  }).join("");

  el.querySelectorAll("[data-dispatch]").forEach(btn => {
    btn.addEventListener("click", async () => {
      const alertId = btn.getAttribute("data-dispatch");
      const pantryId = btn.getAttribute("data-pantry");
      const resp = await fetch(`/api/alerts/${alertId}/dispatch`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pantry_id: pantryId })
      });
      if (resp.ok) {
        showToast(`Dispatched ${alertId} to ${pantryId}`);
        await loadDashboard();
      }
    });
  });

  el.querySelectorAll("[data-sms]").forEach(btn => {
    btn.addEventListener("click", async () => {
      const sms = btn.getAttribute("data-sms");
      try {
        await navigator.clipboard.writeText(sms);
        showToast("Volunteer SMS copied to clipboard!");
      } catch {
        showToast(sms.slice(0, 80) + "...");
      }
    });
  });
}

function renderRadar(radar) {
  const el = document.getElementById("radar-grid");
  el.innerHTML = radar.map(r => `
    <div class="radar-card ${escapeHtml(r.risk_level)}">
      <div class="badge-row">
        <span class="badge ${r.risk_level === "critical" ? "badge-urgent" : r.risk_level === "watch" ? "badge-watch" : "badge-ok"}">${escapeHtml(r.risk_level)}</span>
        <span class="badge badge-neutral">${escapeHtml(r.category_label)}</span>
      </div>
      <h4 style="margin:8px 0 4px">${escapeHtml(r.pantry_name)}</h4>
      <div class="contact-line">${escapeHtml(r.neighborhood)} &bull; ${r.days_of_supply} days supply left</div>
      <div class="contact-line">7d surge: ${r.demand_surge_pct >= 0 ? "+" : ""}${r.demand_surge_pct}% &bull; Unmet requests: ${r.unmet_7d}</div>
    </div>
  `).join("");
}

function renderInspector(data) {
  const badges = document.getElementById("stack-badges");
  const st = data.stack_status;
  badges.innerHTML = `
    <span class="badge badge-ok">Data: ${escapeHtml(st.data_backend)}</span>
    <span class="badge badge-neutral">LLM: ${escapeHtml(st.llm_provider)} (${escapeHtml(st.bedrock_model_id)})</span>
    <span class="badge badge-ok">Langfuse: ${escapeHtml(st.langfuse_mode)}</span>
    <span class="badge badge-neutral">ClickStack OTLP: ${st.clickstack_otlp_configured ? "enabled" : "ready (set CLICKSTACK_OTLP_ENDPOINT)"}</span>
  `;

  const tracesEl = document.getElementById("traces-list");
  tracesEl.innerHTML = (data.recent_traces || []).map(t => `
    <div class="trace-item">
      <div><strong>${escapeHtml(t.name)}</strong> &bull; avg eval: <strong>${t.avg_eval_score}</strong></div>
      <div class="contact-line">Trace ID: ${escapeHtml(t.trace_id)} &bull; Spans: ${t.spans.length} &bull; Generations: ${t.generations.length} &bull; Scores: ${t.scores.length}</div>
    </div>
  `).join("");
}

function populateDonors(donors) {
  const sel = document.getElementById("donor-select");
  if (!sel.options.length) {
    sel.innerHTML = donors.map(d => `<option value="${escapeHtml(d.donor_id)}">${escapeHtml(d.name)} (${escapeHtml(d.neighborhood)})</option>`).join("");
  }
}

async function loadDashboard() {
  const resp = await fetch("/api/dashboard");
  latestData = await resp.json();
  renderKPIs(latestData.kpis);
  renderActionCards(latestData.action_cards);
  renderRadar(latestData.stockout_radar);
  renderInspector(latestData);
  populateDonors(latestData.donors);
  document.getElementById("dataset-notice").textContent = latestData.dataset_notice;
}

async function loadSqlPreview() {
  const resp = await fetch("/api/sql");
  const sql = await resp.json();
  document.getElementById("sql-preview").textContent = sql.schema_sql + "\n\n" + sql.queries_sql;
}

document.querySelectorAll(".tab").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach(b => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach(p => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("tab-" + btn.dataset.tab).classList.add("active");
  });
});

document.getElementById("refresh-btn").addEventListener("click", loadDashboard);

document.getElementById("surplus-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const payload = {
    donor_id: fd.get("donor_id"),
    category: fd.get("category"),
    item_description: fd.get("item_description"),
    kg_available: Number(fd.get("kg_available")),
    hours_until_expiry: Number(fd.get("hours_until_expiry")),
    requires_refrigeration: fd.get("requires_refrigeration") === "on"
  };
  const resp = await fetch("/api/surplus", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  const data = await resp.json();
  const resBox = document.getElementById("intake-result");
  if (resp.ok) {
    resBox.classList.remove("hidden");
    resBox.innerHTML = `
      <strong>Matched to ${escapeHtml(data.target_pantry_name)} (${data.distance_km} km away)!</strong>
      <p>${escapeHtml(data.action_summary)}</p>
      <p class="contact-line">Langfuse Trace: ${escapeHtml(data.trace_id)} &bull; Grounding: ${data.eval_scores.numeric_grounding} &bull; Cold-Chain Safety: ${data.eval_scores.cold_chain_safety}</p>
    `;
    showToast("New surplus rescue card created!");
    await loadDashboard();
  } else {
    showToast("Error: " + (data.error || "Failed to log surplus"));
  }
});

loadDashboard();
loadSqlPreview();
