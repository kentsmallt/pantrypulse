"""Core application service orchestrating ClickHouse, AWS Bedrock/LLM, and Langfuse."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from pantrypulse.config import Settings
from pantrypulse.langfuse_tracer import LangfuseTracer, evaluate_action_card
from pantrypulse.llm_copilot import LLMCopilot, PROMPT_NAME, PROMPT_VERSION
from pantrypulse.seed import DATASET_NOTICE
from pantrypulse.storage import DataBackend, create_backend


class PantryPulseService:
    def __init__(self, settings: Settings, backend: DataBackend | None = None):
        self.settings = settings
        self.backend = backend or create_backend(settings)
        self.tracer = LangfuseTracer(settings)
        self.copilot = LLMCopilot(settings)
        self.backend.ensure_seeded()

    def build_daily_action_cards(self, limit: int = 8, record_trace: bool = True) -> list[dict[str, Any]]:
        ctx = self.tracer.start_trace(
            name="daily-surplus-rescue-plan",
            metadata={
                "data_backend": self.backend.mode,
                "llm_provider": self.settings.llm_provider,
                "langfuse_mode": self.tracer.mode,
            },
        )

        t0 = time.perf_counter()
        matches = self.backend.get_rescue_matches()[:limit]
        query_ms = (time.perf_counter() - t0) * 1000.0
        self.tracer.add_span(
            ctx,
            name="clickhouse-rescue-matching-query",
            input_data={"limit": limit, "backend": self.backend.mode},
            output_data={"matched_alerts": len(matches)},
            duration_ms=query_ms,
        )

        cards: list[dict[str, Any]] = []
        for match in matches:
            out = self.copilot.generate_action_card(match)
            scores = evaluate_action_card(match, out.action_summary, out.volunteer_sms)
            self.tracer.add_generation(
                ctx,
                name=f"action-card-{match['alert_id']}",
                model=out.model_used,
                prompt_name=PROMPT_NAME,
                prompt_version=PROMPT_VERSION,
                input_messages={"alert_id": match["alert_id"], "donor": match["donor_name"], "pantry": match["target_pantry_name"]},
                output_text=out.action_summary,
                duration_ms=out.duration_ms,
                usage=out.usage,
            )
            self.tracer.add_scores(ctx, scores)
            cards.append(
                {
                    **match,
                    "action_summary": out.action_summary,
                    "volunteer_sms": out.volunteer_sms,
                    "why_this_pantry": out.why_this_pantry,
                    "model_used": out.model_used,
                    "eval_scores": {s["name"]: s["value"] for s in scores},
                    "trace_id": ctx.trace_id,
                }
            )

        if record_trace:
            self.tracer.flush(ctx)
        return cards

    def get_dashboard_payload(self) -> dict[str, Any]:
        kpis = self.backend.get_kpis()
        cards = self.build_daily_action_cards(limit=10, record_trace=True)
        radar = self.backend.get_stockout_radar()
        donors = self.backend.get_donors()
        traces = self.tracer.list_recent_traces(limit=10)
        return {
            "dataset_notice": DATASET_NOTICE,
            "stack_status": {
                "data_backend": self.backend.mode,
                "llm_provider": self.settings.llm_provider,
                "bedrock_model_id": self.settings.bedrock_model_id,
                "langfuse_mode": self.tracer.mode,
                "clickstack_otlp_configured": bool(self.settings.clickstack_otlp_endpoint),
            },
            "kpis": kpis,
            "action_cards": cards,
            "stockout_radar": radar[:12],
            "donors": donors,
            "recent_traces": traces,
        }

    def intake_surplus_alert(self, payload: dict[str, Any]) -> dict[str, Any]:
        ctx = self.tracer.start_trace(
            name="surplus-intake-and-match",
            metadata={"donor_id": payload.get("donor_id"), "category": payload.get("category")},
        )
        t0 = time.perf_counter()
        match = self.backend.add_surplus_alert(payload)
        self.tracer.add_span(
            ctx,
            name="clickhouse-insert-and-match",
            input_data=payload,
            output_data={"alert_id": match["alert_id"], "target_pantry_id": match["target_pantry_id"]},
            duration_ms=(time.perf_counter() - t0) * 1000.0,
        )
        out = self.copilot.generate_action_card(match)
        scores = evaluate_action_card(match, out.action_summary, out.volunteer_sms)
        self.tracer.add_generation(
            ctx,
            name=f"intake-card-{match['alert_id']}",
            model=out.model_used,
            prompt_name=PROMPT_NAME,
            prompt_version=PROMPT_VERSION,
            input_messages=payload,
            output_text=out.action_summary,
            duration_ms=out.duration_ms,
            usage=out.usage,
        )
        self.tracer.add_scores(ctx, scores)
        trace_record = self.tracer.flush(ctx)
        return {
            **match,
            "action_summary": out.action_summary,
            "volunteer_sms": out.volunteer_sms,
            "why_this_pantry": out.why_this_pantry,
            "model_used": out.model_used,
            "eval_scores": {s["name"]: s["value"] for s in scores},
            "trace_id": trace_record["trace_id"],
        }

    def dispatch_alert(self, alert_id: str, pantry_id: str) -> dict[str, Any] | None:
        return self.backend.mark_alert_dispatched(alert_id, pantry_id)

    def get_sql_artifacts(self) -> dict[str, str]:
        root = Path(__file__).resolve().parent.parent
        schema_sql = (root / "sql" / "clickhouse" / "schema.sql").read_text(encoding="utf-8")
        queries_sql = (root / "sql" / "clickhouse" / "queries.sql").read_text(encoding="utf-8")
        return {"schema_sql": schema_sql, "queries_sql": queries_sql}
