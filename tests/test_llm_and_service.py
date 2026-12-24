"""Tests for AWS Bedrock payload builder, offline copilot, and full service orchestration."""

from pathlib import Path

from pantrypulse.config import Settings
from pantrypulse.llm_copilot import build_bedrock_converse_payload
from pantrypulse.service import PantryPulseService


def test_bedrock_converse_payload_shape(tmp_path: Path) -> None:
    svc = PantryPulseService(Settings.from_env(tmp_path))
    match = svc.backend.get_rescue_matches()[0]
    payload = build_bedrock_converse_payload(match)
    assert "system" in payload
    assert "messages" in payload
    assert "inferenceConfig" in payload
    assert match["donor_name"] in payload["messages"][0]["content"][0]["text"]
    assert match["target_pantry_name"] in payload["messages"][0]["content"][0]["text"]


def test_service_dashboard_generates_traced_evaluated_cards(tmp_path: Path) -> None:
    svc = PantryPulseService(Settings.from_env(tmp_path))
    dash = svc.get_dashboard_payload()
    assert dash["kpis"]["open_rescue_alerts"] == 8
    assert dash["kpis"]["urgent_cold_chain_count"] >= 3
    assert len(dash["action_cards"]) == 8
    for card in dash["action_cards"]:
        assert card["eval_scores"]["numeric_grounding"] == 1.0
        assert card["eval_scores"]["cold_chain_safety"] == 1.0
        assert card["eval_scores"]["plain_language_clarity"] == 1.0
        assert card["trace_id"]
    assert len(dash["recent_traces"]) >= 1


def test_service_intake_and_dispatch_workflow(tmp_path: Path) -> None:
    svc = PantryPulseService(Settings.from_env(tmp_path))
    card = svc.intake_surplus_alert(
        {
            "donor_id": "DON-02",
            "category": "protein_dairy",
            "item_description": "Chilled farm eggs (20 trays)",
            "kg_available": 90,
            "hours_until_expiry": 4.0,
            "requires_refrigeration": True,
        }
    )
    assert card["eval_scores"]["numeric_grounding"] == 1.0
    assert card["eval_scores"]["cold_chain_safety"] == 1.0

    dispatched = svc.dispatch_alert(card["alert_id"], card["target_pantry_id"])
    assert dispatched is not None
    assert dispatched["status"] == "dispatched"
