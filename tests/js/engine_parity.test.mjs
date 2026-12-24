// Parity tests: the browser engine (docs/engine.js) must reproduce the Python/ClickHouse-mirror
// reference implementation exactly on the deterministic benchmark dataset.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import path from "node:path";

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const E = require(path.join(ROOT, "docs", "engine.js"));
const seed = JSON.parse(readFileSync(path.join(ROOT, "docs", "seed.json"), "utf8"));
const ref = JSON.parse(execFileSync("python3", [path.join(ROOT, "tests", "js", "parity_reference.py")], { cwd: ROOT, encoding: "utf8" }));

const MATCH_KEYS = [
  "alert_id", "status", "donor_id", "donor_name", "category", "category_label", "kg_available",
  "requires_refrigeration", "hours_until_expiry", "urgency_tier", "estimated_families_fed",
  "target_pantry_id", "target_pantry_name", "target_days_of_supply", "target_demand_surge_pct",
  "distance_km", "match_score", "action_summary", "volunteer_sms", "why_this_pantry", "eval_scores",
];
const pick = (o, ks) => Object.fromEntries(ks.map(k => [k, o[k]]));

function jsCards(state) {
  return E.rescueMatches(state, state.startedAt).map(m => {
    const out = E.offlineCopilot(m);
    return { ...m, ...out, eval_scores: E.evaluate(m, out.action_summary, out.volunteer_sms) };
  });
}

function compareSnapshot(state, expected, label) {
  assert.deepEqual(E.stockoutRadar(state), expected.radar, `${label}: stockout radar differs`);
  const got = jsCards(state).map(m => pick(m, MATCH_KEYS));
  const want = expected.matches.map(m => pick(m, MATCH_KEYS));
  assert.deepEqual(got, want, `${label}: rescue matches / action cards differ`);
  const k = E.kpis(state, state.startedAt);
  for (const key of Object.keys(expected.kpis)) {
    if (key === "backend_mode") continue;
    assert.equal(k[key], expected.kpis[key], `${label}: KPI ${key}`);
  }
}

test("Python round semantics (half-to-even) are reproduced", () => {
  assert.equal(E.pyRound(0.125, 2), 0.12);
  assert.equal(E.pyRound(0.375, 2), 0.38);
  assert.equal(E.pyRound(2.5, 0), 2);
  assert.equal(E.pyRound(3.5, 0), 4);
  assert.equal(E.pyRound(1.005, 2), 1.0);
  assert.equal(E.pyRound(-0.125, 2), -0.12);
});

test("haversine matches ClickHouse geoDistance scale", () => {
  assert.equal(E.haversineKm(25.026, 121.497, 25.0634, 121.513), 4.46);
  assert.equal(E.haversineKm(25, 121.5, 25, 121.5), 0);
});

test("initial shift board matches the Python reference", () => {
  compareSnapshot(E.createState(seed), ref.initial, "initial");
});

test("urgent cold-chain rescues are ranked first", () => {
  const m = E.rescueMatches(E.createState(seed));
  assert.equal(m[0].urgency_tier, "urgent_cold_chain");
  assert.ok(m.filter(x => x.urgency_tier === "urgent_cold_chain").length >= 3);
});

const intake = {
  donor_id: "DON-09", category: "fresh_produce", item_description: "Chilled spinach and guava crates",
  kg_available: 160, hours_until_expiry: 3.0, requires_refrigeration: true,
};

test("new surplus intake is matched exactly like the Python backend", () => {
  const state = E.createState(seed);
  const id = E.addSurplus(state, intake, state.startedAt);
  assert.equal(id, ref.after_intake.created_alert_id);
  compareSnapshot(state, ref.after_intake, "after_intake");
});

test("dispatch updates status and KPIs like the Python backend", () => {
  const state = E.createState(seed);
  E.addSurplus(state, intake, state.startedAt);
  assert.ok(E.dispatch(state, "ALT-106", "PAN-01"));
  compareSnapshot(state, ref.after_dispatch, "after_dispatch");
  assert.equal(E.dispatch(state, "ALT-999", "PAN-01"), null);
});

test("intake rejects unknown donors and empty descriptions", () => {
  const state = E.createState(seed);
  assert.throws(() => E.addSurplus(state, { ...intake, donor_id: "DON-404" }), /Unknown donor/);
  assert.throws(() => E.addSurplus(state, { ...intake, item_description: "  " }), /describe/);
});

test("evaluators catch hallucinated, unsafe and jargon-laden drafts", () => {
  const state = E.createState(seed);
  const top = jsCards(state)[0];
  const good = E.evaluate(top, top.action_summary, top.volunteer_sms);
  assert.equal(good.numeric_grounding, 1);
  assert.equal(good.cold_chain_safety, 1);
  const badKg = String(Math.round(top.kg_available * 2 + 15));
  const halluc = E.evaluate(top, top.action_summary.split(`${top.kg_available} kg`).join(`${badKg} kg`), top.volunteer_sms.split(`${top.kg_available} kg`).join(`${badKg} kg`));
  assert.ok(halluc.numeric_grounding < 1);
  const unsafe = E.evaluate(top, `Pick up ${top.kg_available} kg from ${top.donor_name} and take it to ${top.target_pantry_name} sometime today before it goes bad.`, "Drive it over.");
  assert.equal(unsafe.cold_chain_safety, 0);
  const jargon = E.evaluate(top, `${top.action_summary} Check the endpoint latency and z-score.`, top.volunteer_sms);
  assert.equal(jargon.plain_language_clarity, 0);
});

test("trace builder records one generation and four scores per card", () => {
  const state = E.createState(seed);
  const cards = E.buildCards(state, 10, "daily-rescue-plan");
  assert.equal(cards.length, 8);
  const t = state.traces[0];
  assert.equal(t.generations.length, 8);
  assert.equal(t.scores.length, 32);
  assert.ok(t.avg_eval_score > 0.9 && t.avg_eval_score <= 1);
});

test("static demo files reference only relative assets (GitHub Pages safe)", () => {
  const html = readFileSync(path.join(ROOT, "docs", "index.html"), "utf8");
  assert.ok(!/(src|href)="\//.test(html), "absolute asset path found");
  for (const f of ["engine.js", "app.js", "styles.css"]) assert.ok(html.includes(f), `${f} not referenced`);
  assert.ok(readFileSync(path.join(ROOT, "docs", "app.js"), "utf8").includes('"seed.json"'));
});
