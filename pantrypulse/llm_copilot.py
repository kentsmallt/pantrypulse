"""LLM Copilot supporting AWS Bedrock Converse API, OpenAI-compatible APIs, and offline mode."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from pantrypulse.config import Settings

PROMPT_NAME = "pantrypulse-coordinator-action-card"
PROMPT_VERSION = "v1.2"


@dataclass
class CopilotOutput:
    action_summary: str
    volunteer_sms: str
    why_this_pantry: str
    model_used: str
    duration_ms: float
    usage: dict[str, int]


def build_bedrock_converse_payload(match: dict[str, Any]) -> dict[str, Any]:
    """Construct a structured AWS Bedrock Converse API request body."""
    system_prompt = (
        "You assist community food bank shift coordinators who do not work in tech. "
        "Write clear, warm, plain-English pickup & delivery instructions. "
        "Never use technical jargon, SQL terms, or statistics jargon. "
        "Always mention exact kg, donor name, target pantry name, and cold-chain handling "
        "if refrigeration is required."
    )
    user_prompt = (
        f"Create a concise 2-sentence action summary and a 1-sentence volunteer driver SMS "
        f"for this surplus food rescue:\n"
        f"- Donor: {match['donor_name']} ({match['donor_contact_name']}, {match['donor_contact_phone']})\n"
        f"- Food: {match['kg_available']} kg of {match['item_description']}\n"
        f"- Refrigerated: {'YES' if match['requires_refrigeration'] else 'No'} | Expires in {match['hours_until_expiry']} hours\n"
        f"- Target Pantry: {match['target_pantry_name']} in {match['target_neighborhood']} "
        f"(Coordinator: {match['target_coordinator_name']}, {match['target_coordinator_phone']})\n"
        f"- Distance: {match['distance_km']} km | Pantry has {match['target_days_of_supply']} days of supply left.\n"
        f"Respond in JSON with keys: action_summary, volunteer_sms, why_this_pantry."
    )
    return {
        "system": [{"text": system_prompt}],
        "messages": [{"role": "user", "content": [{"text": user_prompt}]}],
        "inferenceConfig": {"maxTokens": 260, "temperature": 0.2},
    }


def _offline_generate(match: dict[str, Any]) -> tuple[str, str, str]:
    kg = int(match["kg_available"]) if float(match["kg_available"]).is_integer() else match["kg_available"]
    cold_note = (
        "Send a chilled van or insulated coolers immediately (urgent cold-chain pickup)."
        if match["requires_refrigeration"] and float(match["hours_until_expiry"]) <= 6.0
        else (
            "Use insulated cooler crates for chilled transport."
            if match["requires_refrigeration"]
            else "Standard volunteer van pickup is fine."
        )
    )
    action_summary = (
        f"Pick up {kg} kg of {match['item_description']} from {match['donor_name']} "
        f"within {match['hours_until_expiry']} hours and deliver to {match['target_pantry_name']} "
        f"({match['distance_km']} km away, feeding ~{match['estimated_families_fed']} families). "
        f"{cold_note}"
    )
    volunteer_sms = (
        f"PantryPulse Dispatch: Please pick up {kg} kg ({match['category_label']}) at "
        f"{match['donor_name']} (ask for {match['donor_contact_name']}, {match['donor_contact_phone']}) "
        f"and drop off at {match['target_pantry_name']} ({match['target_coordinator_name']}, "
        f"{match['target_coordinator_phone']}). "
        + ("URGENT COLD-CHAIN: bring coolers!" if match["requires_refrigeration"] else "No cooler needed.")
    )
    why_this_pantry = (
        f"{match['target_pantry_name']} in {match['target_neighborhood']} has only "
        f"{match['target_days_of_supply']} days of {match['category_label'].lower()} left "
        f"and serves a high-need neighborhood just {match['distance_km']} km from the donor."
    )
    return action_summary, volunteer_sms, why_this_pantry


class LLMCopilot:
    def __init__(self, settings: Settings):
        self.settings = settings

    def generate_action_card(self, match: dict[str, Any]) -> CopilotOutput:
        t0 = time.perf_counter()
        provider = self.settings.llm_provider

        if provider == "bedrock":
            try:
                import boto3  # type: ignore

                client = boto3.client("bedrock-runtime", region_name=self.settings.aws_region)
                payload = build_bedrock_converse_payload(match)
                resp = client.converse(
                    modelId=self.settings.bedrock_model_id,
                    system=payload["system"],
                    messages=payload["messages"],
                    inferenceConfig=payload["inferenceConfig"],
                )
                text = resp["output"]["message"]["content"][0]["text"]
                parsed = json.loads(text)
                usage = resp.get("usage", {})
                return CopilotOutput(
                    action_summary=parsed["action_summary"],
                    volunteer_sms=parsed["volunteer_sms"],
                    why_this_pantry=parsed["why_this_pantry"],
                    model_used=self.settings.bedrock_model_id,
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                    usage={
                        "input": int(usage.get("inputTokens", 0)),
                        "output": int(usage.get("outputTokens", 0)),
                        "total": int(usage.get("totalTokens", 0)),
                    },
                )
            except Exception:
                # Graceful fallback to deterministic engine if Bedrock creds/SDK unavailable
                pass

        if provider == "openai" and self.settings.openai_api_key:
            try:
                payload = build_bedrock_converse_payload(match)
                req_body = json.dumps(
                    {
                        "model": self.settings.openai_model,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": payload["system"][0]["text"]},
                            {"role": "user", "content": payload["messages"][0]["content"][0]["text"]},
                        ],
                        "temperature": 0.2,
                    }
                ).encode("utf-8")
                req = urllib.request.Request(
                    f"{self.settings.openai_api_base}/chat/completions",
                    data=req_body,
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {self.settings.openai_api_key}",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=12) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                parsed = json.loads(body["choices"][0]["message"]["content"])
                u = body.get("usage", {})
                return CopilotOutput(
                    action_summary=parsed["action_summary"],
                    volunteer_sms=parsed["volunteer_sms"],
                    why_this_pantry=parsed["why_this_pantry"],
                    model_used=self.settings.openai_model,
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                    usage={
                        "input": int(u.get("prompt_tokens", 0)),
                        "output": int(u.get("completion_tokens", 0)),
                        "total": int(u.get("total_tokens", 0)),
                    },
                )
            except Exception:
                pass

        action_summary, volunteer_sms, why_this_pantry = _offline_generate(match)
        est_out_tokens = len(action_summary.split()) + len(volunteer_sms.split())
        return CopilotOutput(
            action_summary=action_summary,
            volunteer_sms=volunteer_sms,
            why_this_pantry=why_this_pantry,
            model_used="pantrypulse-offline-deterministic-v1",
            duration_ms=(time.perf_counter() - t0) * 1000.0,
            usage={"input": 95, "output": est_out_tokens, "total": 95 + est_out_tokens},
        )
