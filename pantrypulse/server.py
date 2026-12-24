"""Threaded HTTP server for PantryPulse API and non-tech Coordinator Dashboard."""

from __future__ import annotations

import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pantrypulse.config import Settings
from pantrypulse.service import PantryPulseService

STATIC_DIR = Path(__file__).resolve().parent / "static"


class PantryPulseHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], service: PantryPulseService):
        self.service = service
        super().__init__(server_address, PantryPulseHandler)


class PantryPulseHandler(BaseHTTPRequestHandler):
    server: PantryPulseHTTPServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: Any) -> None:
        # Keep stdout/stderr clean during tests and normal ops
        return

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            return
        raw = path.read_bytes()
        ctype, _ = mimetypes.guess_type(str(path))
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            self._send_json(
                {
                    "status": "ok",
                    "backend": self.server.service.backend.mode,
                    "llm_provider": self.server.service.settings.llm_provider,
                    "langfuse_mode": self.server.service.tracer.mode,
                }
            )
            return
        if path == "/api/dashboard":
            self._send_json(self.server.service.get_dashboard_payload())
            return
        if path == "/api/traces":
            self._send_json({"traces": self.server.service.tracer.list_recent_traces(limit=25)})
            return
        if path == "/api/sql":
            self._send_json(self.server.service.get_sql_artifacts())
            return
        if path == "/" or path == "/index.html":
            self._send_file(STATIC_DIR / "index.html")
            return
        if path.startswith("/static/"):
            rel = path.removeprefix("/static/")
            safe_path = (STATIC_DIR / rel).resolve()
            if str(safe_path).startswith(str(STATIC_DIR.resolve())):
                self._send_file(safe_path)
                return

        self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            if path == "/api/surplus":
                body = self._read_json_body()
                created = self.server.service.intake_surplus_alert(body)
                self._send_json(created, status=HTTPStatus.CREATED)
                return

            if path.startswith("/api/alerts/") and path.endswith("/dispatch"):
                parts = path.strip("/").split("/")
                if len(parts) == 4:
                    alert_id = parts[2]
                    body = self._read_json_body()
                    pantry_id = str(body.get("pantry_id", "")).strip()
                    if not pantry_id:
                        self._send_json({"error": "pantry_id is required"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    updated = self.server.service.dispatch_alert(alert_id, pantry_id)
                    if not updated:
                        self._send_json({"error": f"Alert {alert_id} not found"}, status=HTTPStatus.NOT_FOUND)
                        return
                    self._send_json(updated)
                    return

            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
        except json.JSONDecodeError:
            self._send_json({"error": "Invalid JSON body"}, status=HTTPStatus.BAD_REQUEST)


def run_server(settings: Settings | None = None) -> None:
    cfg = settings or Settings.from_env()
    svc = PantryPulseService(cfg)
    httpd = PantryPulseHTTPServer((cfg.host, cfg.port), svc)
    print(
        f"PantryPulse running at http://{cfg.host}:{cfg.port} "
        f"[data={svc.backend.mode}, llm={cfg.llm_provider}, langfuse={svc.tracer.mode}]"
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    run_server()
