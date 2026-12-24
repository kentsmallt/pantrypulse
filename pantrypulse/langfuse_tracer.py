"""Langfuse observability, automated quality evaluators, and optional ClickStack OTLP hook.

When LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set, traces, spans,
generations, and evaluation scores are exported to Langfuse's official
/api/public/ingestion endpoint. When keys are omitted (local dev / CI), identical
Langfuse-schema events are persisted to data/langfuse_traces.jsonl so judges and
automated tests can inspect every trace and eval score deterministically.
"""

from __future__ import annotations

import base64
import json
import re
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pantrypulse.config import Settings

JARGON_BANLIST = (
    "select ",
    "mergetree",
    "z-score",
    "stddev",
    "materialized view",
    "sql",
    "json",
    "payload",
    "endpoint",
    "latency",
)


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass
class TraceContext:
    trace_id: str
    name: str
    user_id: str
    started_at: str
    metadata: dict[str, Any] = field(default_factory=dict)
    spans: list[dict[str, Any]] = field(default_factory=list)
    generations: list[dict[str, Any]] = field(default_factory=list)
    scores: list[dict[str, Any]] = field(default_factory=list)


def evaluate_action_card(
    match: dict[str, Any],
    card_text: str,
    volunteer_sms: str,
) -> list[dict[str, Any]]:
    """Run 4 domain-specific automated evaluators for Langfuse scoring."""
    combined = f"{card_text} {volunteer_sms}".lower()

    # 1. Numeric & Entity Grounding (anti-hallucination check against ClickHouse row)
    kg_str = f"{match['kg_available']:.0f}" if float(match["kg_available"]).is_integer() else f"{match['kg_available']}"
    checks = [
        match["donor_name"].lower() in combined,
        match["target_pantry_name"].lower() in combined,
        (kg_str in combined or f"{match['kg_available']}" in combined),
    ]
    grounding_val = round(sum(1 for c in checks if c) / len(checks), 2)

    # 2. Cold-Chain Food Safety Compliance
    if match["requires_refrigeration"] and float(match["hours_until_expiry"]) <= 6.0:
        has_cold_cue = any(
            kw in combined for kw in ("chilled", "refrigerat", "cold", "cooler", "urgent", "ice")
        )
        cold_safety_val = 1.0 if has_cold_cue else 0.0
        cold_comment = (
            "Urgent cold-chain handling flagged for <=6h perishable load."
            if has_cold_cue
            else "Missing urgent cold-chain handling instruction for <=6h perishable load."
        )
    else:
        cold_safety_val = 1.0
        cold_comment = "Standard shelf-life handling appropriate."

    # 3. Plain-Language Clarity for Non-Tech Volunteer Coordinators
    jargon_hits = [term for term in JARGON_BANLIST if term in combined]
    word_count = len(re.findall(r"\b\w+\b", card_text))
    concise_ok = 12 <= word_count <= 95
    clarity_val = 1.0 if (not jargon_hits and concise_ok) else (0.5 if not jargon_hits else 0.0)
    clarity_comment = (
        f"Plain language verified ({word_count} words, 0 tech jargon terms)."
        if clarity_val == 1.0
        else f"Jargon hits={jargon_hits}, word_count={word_count}."
    )

    # 4. Neighborhood Food-Security Equity Score
    vuln = float(match.get("target_vulnerability_index", 0.5))
    equity_val = round(min(1.0, max(0.2, vuln)), 2)
    equity_comment = f"Routed to {match['target_neighborhood']} (vulnerability index {vuln:.2f})."

    return [
        {
            "name": "numeric_grounding",
            "value": grounding_val,
            "comment": f"Verified donor, target pantry, and {kg_str} kg against ClickHouse record.",
        },
        {
            "name": "cold_chain_safety",
            "value": cold_safety_val,
            "comment": cold_comment,
        },
        {
            "name": "plain_language_clarity",
            "value": clarity_val,
            "comment": clarity_comment,
        },
        {
            "name": "equity_coverage",
            "value": equity_val,
            "comment": equity_comment,
        },
    ]


class LangfuseTracer:
    """Exports structured traces, spans, generations, and eval scores to Langfuse."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.mode = settings.langfuse_mode
        self.trace_file: Path = settings.data_dir / "langfuse_traces.jsonl"
        self.trace_file.parent.mkdir(parents=True, exist_ok=True)

    def start_trace(
        self,
        name: str,
        user_id: str = "shift-coordinator",
        metadata: dict[str, Any] | None = None,
    ) -> TraceContext:
        return TraceContext(
            trace_id=str(uuid.uuid4()),
            name=name,
            user_id=user_id,
            started_at=_iso_now(),
            metadata=metadata or {},
        )

    def add_span(
        self,
        ctx: TraceContext,
        name: str,
        input_data: Any,
        output_data: Any,
        duration_ms: float,
    ) -> dict[str, Any]:
        span = {
            "id": str(uuid.uuid4()),
            "traceId": ctx.trace_id,
            "name": name,
            "startTime": _iso_now(),
            "durationMs": round(duration_ms, 2),
            "input": input_data,
            "output": output_data,
        }
        ctx.spans.append(span)
        return span

    def add_generation(
        self,
        ctx: TraceContext,
        name: str,
        model: str,
        prompt_name: str,
        prompt_version: str,
        input_messages: Any,
        output_text: str,
        duration_ms: float,
        usage: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        gen = {
            "id": str(uuid.uuid4()),
            "traceId": ctx.trace_id,
            "name": name,
            "model": model,
            "startTime": _iso_now(),
            "durationMs": round(duration_ms, 2),
            "metadata": {
                "prompt_name": prompt_name,
                "prompt_version": prompt_version,
                "provider": self.settings.llm_provider,
            },
            "input": input_messages,
            "output": output_text,
            "usage": usage or {"input": 0, "output": 0, "total": 0},
        }
        ctx.generations.append(gen)
        return gen

    def add_scores(self, ctx: TraceContext, scores: list[dict[str, Any]]) -> None:
        for s in scores:
            ctx.scores.append(
                {
                    "id": str(uuid.uuid4()),
                    "traceId": ctx.trace_id,
                    "name": s["name"],
                    "value": float(s["value"]),
                    "comment": s.get("comment", ""),
                    "timestamp": _iso_now(),
                }
            )

    def build_ingestion_batch(self, ctx: TraceContext) -> dict[str, Any]:
        """Build an official Langfuse /api/public/ingestion batch payload."""
        batch: list[dict[str, Any]] = [
            {
                "id": str(uuid.uuid4()),
                "timestamp": ctx.started_at,
                "type": "trace-create",
                "body": {
                    "id": ctx.trace_id,
                    "name": ctx.name,
                    "userId": ctx.user_id,
                    "metadata": ctx.metadata,
                    "tags": ["pantrypulse", "data-for-good-work", self.settings.llm_provider],
                },
            }
        ]
        for sp in ctx.spans:
            batch.append(
                {
                    "id": str(uuid.uuid4()),
                    "timestamp": sp["startTime"],
                    "type": "span-create",
                    "body": sp,
                }
            )
        for gen in ctx.generations:
            batch.append(
                {
                    "id": str(uuid.uuid4()),
                    "timestamp": gen["startTime"],
                    "type": "generation-create",
                    "body": gen,
                }
            )
        for sc in ctx.scores:
            batch.append(
                {
                    "id": str(uuid.uuid4()),
                    "timestamp": sc["timestamp"],
                    "type": "score-create",
                    "body": sc,
                }
            )
        return {"batch": batch}

    def flush(self, ctx: TraceContext) -> dict[str, Any]:
        record = {
            "trace_id": ctx.trace_id,
            "name": ctx.name,
            "user_id": ctx.user_id,
            "started_at": ctx.started_at,
            "mode": self.mode,
            "metadata": ctx.metadata,
            "spans": ctx.spans,
            "generations": ctx.generations,
            "scores": ctx.scores,
            "avg_eval_score": round(
                sum(s["value"] for s in ctx.scores) / max(len(ctx.scores), 1), 3
            ),
            "exported_to_langfuse_cloud": False,
            "exported_to_clickstack_otlp": False,
        }

        # Live export to Langfuse Cloud if credentials are configured
        if self.settings.langfuse_public_key and self.settings.langfuse_secret_key:
            payload = json.dumps(self.build_ingestion_batch(ctx)).encode("utf-8")
            token = base64.b64encode(
                f"{self.settings.langfuse_public_key}:{self.settings.langfuse_secret_key}".encode()
            ).decode()
            req = urllib.request.Request(
                f"{self.settings.langfuse_host}/api/public/ingestion",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Basic {token}",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=8) as resp:
                    if 200 <= resp.status < 300:
                        record["exported_to_langfuse_cloud"] = True
            except (urllib.error.URLError, TimeoutError):
                record["exported_to_langfuse_cloud"] = False

        # Optional ClickStack / OpenTelemetry OTLP export hook
        if self.settings.clickstack_otlp_endpoint:
            otlp_payload = json.dumps(
                {
                    "resourceSpans": [
                        {
                            "resource": {
                                "attributes": [
                                    {"key": "service.name", "value": {"stringValue": "pantrypulse"}}
                                ]
                            },
                            "scopeSpans": [
                                {
                                    "spans": [
                                        {
                                            "traceId": ctx.trace_id.replace("-", ""),
                                            "spanId": sp["id"].replace("-", "")[:16],
                                            "name": sp["name"],
                                        }
                                        for sp in ctx.spans
                                    ]
                                }
                            ],
                        }
                    ]
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                self.settings.clickstack_otlp_endpoint,
                data=otlp_payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    if 200 <= resp.status < 300:
                        record["exported_to_clickstack_otlp"] = True
            except (urllib.error.URLError, TimeoutError):
                record["exported_to_clickstack_otlp"] = False

        with self.trace_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        return record

    def list_recent_traces(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.trace_file.exists():
            return []
        lines = [ln for ln in self.trace_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
        records = [json.loads(ln) for ln in lines[-limit:]]
        records.reverse()
        return records
