# Data for Good Work Hackathon — Submission Guide

## Official Event Facts (Verified from globalhackathon.clickhouse.com)

- **Event:** Data for Good Work Hackathon (ClickHouse × AWS × Langfuse)
- **Registration Portal:** https://cerebralvalley.ai/events/~/e/goodwork-hackathon
- **Eligibility:** 18+, current customer of at least ONE of ClickHouse, AWS, or Langfuse (provide account ID on application; Taiwan is eligible under **APAC** region).
- **Build Window:** January 4, 2027 – February 5, 2027 (11:59 PM AoE = **Feb 6, 2027 19:59 Taipei**).
- **Prizes:** APAC Grand Prize = AWS Summit trip for up to 4 OR **$5,000 cash**; Overall 2nd = $2,500; Overall 3rd = $1,500; Bonus prizes stackable (ClickStack $1,000, Postgres $1,000, LibreChat $1,000, First-Time Builder $500, Most Valuable Feedback 5 × $100).
- **License Requirement:** Public GitHub repository under MIT or Apache 2.0 (this repo includes MIT `LICENSE`).

## Single Remaining Step Before Kickoff

1. **Apply on Cerebral Valley** (`https://cerebralvalley.ai/events/~/e/goodwork-hackathon`) using `0xnut6@mail.grokbot.com` and supply **one** free account ID:
   - Easiest zero-card option: **Langfuse Cloud free account** (Organization / Project ID from https://cloud.langfuse.com) OR **ClickHouse Cloud free trial** Organization ID.
   - Approval takes up to 72 hours and unlocks official **AWS event credits**.

## During the Build Window (Jan 4 – Feb 5, 2027)

> Note: Official rules state submissions must be original work created during the build window (Jan 4 – Feb 5, 2027). Before final submission, complete live cloud deployment, connect your real ClickHouse Cloud + AWS Bedrock + Langfuse Cloud keys, and commit your live integration updates during the build window.

1. **Connect Live ClickHouse Cloud:**
   - Run `sql/clickhouse/schema.sql` in ClickHouse Cloud console.
   - Set `CLICKHOUSE_URL`, `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD` and run `python3 scripts/seed_data.py`.
2. **Deploy to AWS (with Event Credits):**
   - `sam build -t infra/aws/template.yaml && sam deploy --guided`
   - Enable Amazon Bedrock model access (`anthropic.claude-3-5-sonnet-20241022-v2:0` or Amazon Nova) and set `LLM_PROVIDER=bedrock`.
3. **Connect Live Langfuse Cloud:**
   - Set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`.
   - Trigger 10–15 surplus rescue matches and capture a screenshot of Langfuse Traces + the 4 automated eval scores (`numeric_grounding`, `cold_chain_safety`, `plain_language_clarity`, `equity_coverage`).
4. **Record 3–5 Minute Demo Video (Required Format):**
   - **0:00–2:00 (Live Demo First):** Open Coordinator Shift Board, show urgent cold-chain action cards, log a new grocery surplus donation, show instant pantry match + Copy Volunteer SMS + Mark Dispatched.
   - **2:00–4:30 (Technical Walkthrough):** Open Judge Inspector tab -> show ClickHouse `MergeTree` & `Materialized View` SQL -> show AWS SAM / Bedrock setup -> show live Langfuse traces & 4 automated evaluators catching hallucinations and enforcing cold-chain safety.
5. **Submit Form + Product Feedback Form** (for the $100 Most Valuable Feedback bonus!) before Feb 5, 2027 11:59 PM AoE.
