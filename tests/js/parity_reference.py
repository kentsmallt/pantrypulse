"""Emit Python reference outputs (fixed reference time) for the JS engine parity test."""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from pantrypulse import storage  # noqa: E402
from pantrypulse.langfuse_tracer import evaluate_action_card  # noqa: E402
from pantrypulse.llm_copilot import _offline_generate  # noqa: E402
from pantrypulse.seed import generate_seed_bundle  # noqa: E402
from pantrypulse.storage import LocalSQLiteBackend  # noqa: E402

REF = datetime(2027, 1, 10, 9, 0, 0, tzinfo=timezone.utc)


class FrozenDateTime(datetime):
    @classmethod
    def now(cls, tz=None):  # noqa: D102
        return REF if tz else REF.replace(tzinfo=None)


def snapshot(backend: LocalSQLiteBackend) -> dict:
    matches = backend.get_rescue_matches()
    cards = []
    for m in matches:
        a, s, w = _offline_generate(m)
        scores = {x["name"]: x["value"] for x in evaluate_action_card(m, a, s)}
        cards.append({**m, "action_summary": a, "volunteer_sms": s, "why_this_pantry": w, "eval_scores": scores})
    return {"radar": backend.get_stockout_radar(), "matches": cards, "kpis": backend.get_kpis()}


def main() -> None:
    with tempfile.TemporaryDirectory() as td, mock.patch.object(storage, "datetime", FrozenDateTime):
        backend = LocalSQLiteBackend(Path(td) / "ref.db")
        backend.seed(generate_seed_bundle(now=REF, seed=20270104), reset=True)
        out = {"initial": snapshot(backend)}
        created = backend.add_surplus_alert({
            "donor_id": "DON-09", "category": "fresh_produce",
            "item_description": "Chilled spinach and guava crates", "kg_available": 160,
            "hours_until_expiry": 3.0, "requires_refrigeration": True,
        })
        out["after_intake"] = {"created_alert_id": created["alert_id"], **snapshot(backend)}
        backend.mark_alert_dispatched("ALT-106", "PAN-01")
        out["after_dispatch"] = snapshot(backend)
    json.dump(out, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
