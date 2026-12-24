"""Live HTTP integration tests for PantryPulse API and Coordinator Dashboard."""

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

from pantrypulse.config import Settings
from pantrypulse.server import PantryPulseHTTPServer
from pantrypulse.service import PantryPulseService


def _request_json(url: str, method: str = "GET", payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def test_live_http_endpoints_and_dashboard(tmp_path: Path) -> None:
    svc = PantryPulseService(Settings.from_env(tmp_path))
    server = PantryPulseHTTPServer(("127.0.0.1", 0), svc)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    try:
        html = urllib.request.urlopen(f"{base}/").read().decode("utf-8")
        assert "PantryPulse" in html
        assert "Coordinator Shift Board" in html

        st, health = _request_json(f"{base}/api/health")
        assert st == 200
        assert health["status"] == "ok"

        st, dash = _request_json(f"{base}/api/dashboard")
        assert st == 200
        assert len(dash["action_cards"]) == 8

        st, sql = _request_json(f"{base}/api/sql")
        assert st == 200
        assert "CREATE MATERIALIZED VIEW" in sql["schema_sql"]

        st, created = _request_json(
            f"{base}/api/surplus",
            method="POST",
            payload={
                "donor_id": "DON-03",
                "category": "infant_senior",
                "item_description": "Warm oat nutrition cups",
                "kg_available": 65,
                "hours_until_expiry": 5.0,
                "requires_refrigeration": True,
            },
        )
        assert st == 201
        assert created["status"] == "open"
        assert created["eval_scores"]["numeric_grounding"] == 1.0

        st, disp = _request_json(
            f"{base}/api/alerts/{created['alert_id']}/dispatch",
            method="POST",
            payload={"pantry_id": created["target_pantry_id"]},
        )
        assert st == 200
        assert disp["status"] == "dispatched"

        st, traces = _request_json(f"{base}/api/traces")
        assert st == 200
        assert len(traces["traces"]) >= 2

        try:
            _request_json(
                f"{base}/api/surplus",
                method="POST",
                payload={"donor_id": "DON-01", "item_description": "", "kg_available": -5},
            )
            assert False, "Expected HTTP 400"
        except urllib.error.HTTPError as err:
            assert err.code == 400
    finally:
        server.shutdown()
        server.server_close()


def test_aws_lambda_handler_routes(tmp_path: Path, monkeypatch) -> None:
    import pantrypulse.aws_lambda as lam
    from pantrypulse.service import PantryPulseService

    monkeypatch.setattr(lam, "_SERVICE", PantryPulseService(Settings.from_env(tmp_path)))
    res_health = lam.handler({"rawPath": "/api/health", "requestContext": {"http": {"method": "GET"}}})
    assert res_health["statusCode"] == 200
    assert json.loads(res_health["body"])["status"] == "ok"

    res_dash = lam.handler({"rawPath": "/api/dashboard", "requestContext": {"http": {"method": "GET"}}})
    assert res_dash["statusCode"] == 200
    assert len(json.loads(res_dash["body"])["action_cards"]) == 8


def test_clickhouse_http_backend_configuration() -> None:
    from pantrypulse.storage import ClickHouseHTTPBackend, create_backend

    cfg = Settings(
        clickhouse_url="https://example.clickhouse.cloud:8443",
        clickhouse_database="pantrypulse",
        clickhouse_user="default",
        clickhouse_password="secret",
        llm_provider="bedrock",
        aws_region="us-east-1",
        bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
        openai_api_base="https://api.openai.com/v1",
        openai_api_key="",
        openai_model="gpt-4o-mini",
        langfuse_host="https://cloud.langfuse.com",
        langfuse_public_key="",
        langfuse_secret_key="",
        clickstack_otlp_endpoint="",
        host="127.0.0.1",
        port=8080,
        data_dir=Path("data"),
    )
    backend = create_backend(cfg)
    assert isinstance(backend, ClickHouseHTTPBackend)
    assert backend.mode == "clickhouse-http"
    assert "Authorization" in backend._headers()
