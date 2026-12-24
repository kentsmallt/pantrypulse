"""Tests for Langfuse tracing, ingestion batch format, and all 4 automated evaluators."""

from pathlib import Path

from pantrypulse.config import Settings
from pantrypulse.langfuse_tracer import LangfuseTracer, evaluate_action_card


def _sample_match() -> dict:
    return {
        "alert_id": "ALT-101",
        "donor_name": "Metro Wholesale Produce",
        "target_pantry_name": "Wanhua Community Kitchen",
        "target_neighborhood": "Wanhua South",
        "target_vulnerability_index": 0.91,
        "kg_available": 185.0,
        "requires_refrigeration": True,
        "hours_until_expiry": 3.5,
    }


def test_evaluators_pass_clean_grounded_cold_chain_card() -> None:
    match = _sample_match()
    card = (
        "Pick up 185 kg of chilled leafy greens from Metro Wholesale Produce within 3.5 hours "
        "and deliver to Wanhua Community Kitchen. Send a chilled van immediately for urgent cold-chain safety."
    )
    sms = "Pick up 185 kg at Metro Wholesale Produce and drop off at Wanhua Community Kitchen. Bring coolers!"
    scores = {s["name"]: s["value"] for s in evaluate_action_card(match, card, sms)}
    assert scores["numeric_grounding"] == 1.0
    assert scores["cold_chain_safety"] == 1.0
    assert scores["plain_language_clarity"] == 1.0
    assert scores["equity_coverage"] == 0.91


def test_evaluators_catch_hallucination_jargon_and_missing_cold_chain() -> None:
    match = _sample_match()
    bad_card = "Run SQL SELECT MergeTree z-score query on unknown donor for 999 kg."
    bad_sms = "Deliver boxes."
    scores = {s["name"]: s["value"] for s in evaluate_action_card(match, bad_card, bad_sms)}
    assert scores["numeric_grounding"] == 0.0
    assert scores["cold_chain_safety"] == 0.0
    assert scores["plain_language_clarity"] == 0.0


def test_langfuse_tracer_persists_jsonl_and_builds_valid_ingestion_batch(tmp_path: Path) -> None:
    cfg = Settings.from_env(tmp_path)
    tracer = LangfuseTracer(cfg)
    assert tracer.mode == "langfuse-offline-jsonl"

    ctx = tracer.start_trace("unit-test-trace", metadata={"env": "test"})
    tracer.add_span(ctx, "clickhouse-query", {"q": 1}, {"rows": 8}, 4.2)
    tracer.add_generation(
        ctx,
        name="bedrock-gen",
        model="anthropic.claude-3-5-sonnet-20241022-v2:0",
        prompt_name="pantrypulse-coordinator-action-card",
        prompt_version="v1.2",
        input_messages={"donor": "Metro"},
        output_text="Pick up 185 kg...",
        duration_ms=12.5,
        usage={"input": 90, "output": 45, "total": 135},
    )
    tracer.add_scores(ctx, [{"name": "numeric_grounding", "value": 1.0, "comment": "ok"}])

    batch = tracer.build_ingestion_batch(ctx)
    types = [ev["type"] for ev in batch["batch"]]
    assert types == ["trace-create", "span-create", "generation-create", "score-create"]

    saved = tracer.flush(ctx)
    assert saved["avg_eval_score"] == 1.0
    recent = tracer.list_recent_traces(limit=5)
    assert len(recent) == 1
    assert recent[0]["trace_id"] == ctx.trace_id
