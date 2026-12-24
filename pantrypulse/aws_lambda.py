"""AWS Lambda HTTP API v2 handler for PantryPulse (used by infra/aws/template.yaml)."""

from __future__ import annotations

import json
from typing import Any

from pantrypulse.config import Settings
from pantrypulse.service import PantryPulseService

_SERVICE: PantryPulseService | None = None


def _get_service() -> PantryPulseService:
    global _SERVICE
    if _SERVICE is None:
        _SERVICE = PantryPulseService(Settings.from_env("/tmp/pantrypulse-data"))
    return _SERVICE


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    svc = _get_service()
    http = event.get("requestContext", {}).get("http", {})
    method = http.get("method", "GET").upper()
    path = event.get("rawPath", "/")

    if method == "GET" and path == "/api/health":
        return {"statusCode": 200, "headers": {"Content-Type": "application/json"}, "body": json.dumps({"status": "ok", "backend": svc.backend.mode})}
    if method == "GET" and path == "/api/dashboard":
        return {"statusCode": 200, "headers": {"Content-Type": "application/json"}, "body": json.dumps(svc.get_dashboard_payload())}
    if method == "GET" and path == "/api/traces":
        return {"statusCode": 200, "headers": {"Content-Type": "application/json"}, "body": json.dumps({"traces": svc.tracer.list_recent_traces(20)})}
    if method == "POST" and path == "/api/surplus":
        body = json.loads(event.get("body") or "{}")
        card = svc.intake_surplus_alert(body)
        return {"statusCode": 201, "headers": {"Content-Type": "application/json"}, "body": json.dumps(card)}

    return {"statusCode": 404, "headers": {"Content-Type": "application/json"}, "body": json.dumps({"error": "Not found"})}
