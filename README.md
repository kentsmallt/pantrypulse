# PantryPulse — Surplus-to-Pantry Rescue & Demand Forecasting Copilot

> Built for the **Data for Good Work Hackathon** (ClickHouse × AWS × Langfuse) — MIT License

## Who It's For & The Problem It Solves

**Target users:** Community food bank shift coordinators, neighborhood pantry managers, and volunteer delivery drivers — people working on clipboards and spreadsheets in warehouses who do **not** work in tech.

Every day, grocery stores, farm co-ops, and bakeries call in perishable surplus food with **2–6 hours before spoilage**. Meanwhile, nearby neighborhood pantries experience sudden demand surges (month-end paygaps, school holidays, weather swings) and run out of fresh produce or dairy without warning. Coordinators lose hours cross-checking spreadsheets and phone trees — and good food spoils before reaching families.

**PantryPulse** turns real-time pantry demand and donor surplus alerts into **plain-language, one-click daily action cards** and **ready-to-send volunteer driver SMS messages** — with zero SQL or technical jargon exposed to the worker.

---

## Architecture (ClickHouse + AWS + Langfuse)

```mermaid
flowchart LR
    A[Grocery / Farm Surplus Call-In<br/>& Pantry Intake Logs] --> B[(ClickHouse<br/>MergeTree + Materialized Views)]
    B -->|7-day Z-score Surge,<br/>Days-of-Supply & geoDistance| C[PantryPulse Service<br/>AWS Lambda / ECS Fargate]
    C -->|Converse API| D[Amazon Bedrock<br/>Claude / Nova LLM]
    D -->|Plain-English Action Card<br/>& Volunteer SMS| E[Langfuse Observability<br/>Traces + 4 Auto-Evaluators]
    C -->|Optional OTLP| F[ClickStack Telemetry]
    E -->|Grounded & Safety-Verified| G[Coordinator Shift Board<br/>1-Click Dispatch + SMS]
```

### How Each Required Tool Is Core

1. **ClickHouse** (`sql/clickhouse/schema.sql`, `sql/clickhouse/queries.sql`, `pantrypulse/storage.py`)
   - `MergeTree` partitioned time-series table (`pantry_events`) storing daily household demand, kg distributed, stock on hand, and unmet requests.
   - `SummingMergeTree` + `CREATE MATERIALIZED VIEW mv_pantry_daily_velocity` for instant 7-day vs. 30-day demand velocity rollups.
   - `ReplacingMergeTree` operational tables (`pantries`, `donors`, `surplus_alerts`) with `geoDistance()` Haversine routing and `stddevPop()` z-score surge detection.
   - Native ClickHouse HTTP client (`ClickHouseHTTPBackend`) talks directly to ClickHouse Cloud or Docker ClickHouse, with a zero-setup local SQLite analytical fallback so evaluators can run it immediately with one command.

2. **AWS** (`infra/aws/template.yaml`, `pantrypulse/aws_lambda.py`, `pantrypulse/llm_copilot.py`)
   - Production **AWS SAM / CloudFormation** template deploying API Gateway + Lambda (Python 3.13), encrypted S3 archive bucket, SNS urgent cold-chain alert topic, and least-privilege IAM policy for **Amazon Bedrock** (`bedrock:Converse`).
   - `Dockerfile` included for AWS ECS Fargate / App Runner deployment.

3. **Langfuse** (`pantrypulse/langfuse_tracer.py`)
   - Full trace instrumentation (`trace-create`, `span-create`, `generation-create`, `score-create`) exported directly to Langfuse's `/api/public/ingestion` API (with deterministic offline JSONL recording when keys are unset).
   - **4 automated domain evaluators** scored on every action card:
     - `numeric_grounding` — verifies donor, target pantry, and exact kg match ClickHouse facts (prevents LLM hallucinations).
     - `cold_chain_safety` — verifies refrigerated loads expiring in <= 6h explicitly instruct chilled/cooler transport.
     - `plain_language_clarity` — verifies concise, jargon-free English for volunteer coordinators (zero SQL/tech terms).
     - `equity_coverage` — tracks priority routing to high-vulnerability neighborhoods.
   - Optional **ClickStack OTLP** hook (`CLICKSTACK_OTLP_ENDPOINT`) for bonus observability telemetry.

---

## Quick Start (One Command, Zero Paid Keys Required)

### Option A: Local Zero-Setup Run (Python 3.10+ stdlib only)
```bash
python3 -m pantrypulse.server
# Open http://127.0.0.1:8080
```

### Option B: Full Docker + Live ClickHouse 24.8 Server
```bash
docker compose up --build
# ClickHouse HTTP: http://localhost:8123
# PantryPulse UI:  http://localhost:8080
```

### Run Automated Tests & End-to-End Smoke Check
```bash
pytest -v
python3 scripts/verify_e2e.py
```

### Export Deterministic Synthetic Benchmark CSVs
```bash
python3 scripts/seed_data.py
```

---

## Dataset Transparency

All bundled data (`pantrypulse/seed.py`, `seed=20270104`) is a **clearly labeled synthetic public-interest benchmark dataset** (12 neighborhood pantries, 10 surplus food donors, 1,440 daily category-level distribution events, and 8 active cold-chain surplus alerts) modeled on urban community food bank logistics. All coordinator names and `555-xxxx` phone numbers are fictional.

## License

MIT License — see [LICENSE](LICENSE).

---

## Live Browser Demo (GitHub Pages)

**https://kentsmallt.github.io/pantrypulse/** — the coordinator shift board, surplus intake, dispatch, Taipei-area rescue map and AI-quality inspector run fully client-side. `docs/engine.js` is a dependency-free port of the Python analytics (stockout radar, composite rescue matching, deterministic copilot text and the 4 evaluators). `node --test` proves exact parity with the Python reference on the deterministic benchmark, including Python rounding and float formatting.

## Tests

```bash
python3 -m pytest -v -W error     # 16 Python tests
node --test tests/js/*.test.mjs   # 10 JS parity tests for the browser demo
PYTHONPATH=. python3 scripts/verify_e2e.py
```

## Media

- `media/demo-1080p.mp4` — 60 s, 1920x1080 H.264/AAC walkthrough (rebuild with `tools/build_demo_video.sh`)
- `media/01-shift-board.png` … `media/05-quality-inspector.png` — 1920x1080 screenshots
- Regenerate the static demo dataset: `PYTHONPATH=. python3 scripts/export_static_seed.py`

## Fixes in this revision

- Closed SQLite connections explicitly (previously leaked connections raised `ResourceWarning` under `-W error`).
- Fixed newly logged surplus alerts expiring on the wrong clock outside UTC hosts (`datetime.timestamp()` on a naive UTC datetime shifted expiry by the host timezone). Expiry now uses `timedelta` in both the SQLite and ClickHouse backends; regression test covers UTC, Asia/Taipei and America/Los_Angeles.

---

## Measured Verification & QA Results

| Verification Check | Measured Result |
| :--- | :--- |
| Python Unit & API Integration Tests (`pytest -v -W error`) | **19 / 19 PASS** (0 warnings, explicit SQLite cleanup) |
| Browser JS / Python Engine Parity (`node --test`) | **10 / 10 PASS** (exact rounding & Haversine parity) |
| Live GitHub Pages Desktop (1440×900) & Mobile (375×812) | **HTTP 200**, **0 px** horizontal overflow, **0** console errors |
| Langfuse Automated Evaluators | **4 / 4 active** (grounding, cold-chain, clarity, equity) |
| Synthetic Benchmark Dataset | **12 pantries**, **10 donors**, **1,440 daily events**, **8 cold-chain alerts** |

## Security & Reliability Highlights

- **Zero-Upload Static Demo**: The GitHub Pages demo runs 100% client-side with zero external data transmission.
- **Strict Input Validation**: Unknown donors, malformed JSON payloads, and non-positive surplus quantities fail cleanly with HTTP 400 / `ValueError`.
- **Timezone-Safe Expiry**: Surplus expiry uses UTC `timedelta` across both SQLite and ClickHouse backends (regression-tested across UTC, Asia/Taipei, and America/Los_Angeles).
- **Least-Privilege AWS IAM**: `infra/aws/template.yaml` scopes Bedrock access strictly to `bedrock:Converse` with encrypted S3 archival and zero hardcoded secrets.
