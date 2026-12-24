#!/usr/bin/env python3
"""End-to-end smoke verifier for PantryPulse."""

from __future__ import annotations

import json
import tempfile
import threading
import urllib.request
from pathlib import Path

from pantrypulse.config import Settings
from pantrypulse.server import PantryPulseHTTPServer
from pantrypulse.service import PantryPulseService


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        cfg = Settings.from_env(Path(tmp))
        svc = PantryPulseService(cfg)
        server = PantryPulseHTTPServer(("127.0.0.1", 0), svc)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            base = f"http://127.0.0.1:{port}"
            health = json.loads(urllib.request.urlopen(f"{base}/api/health").read().decode())
            dash = json.loads(urllib.request.urlopen(f"{base}/api/dashboard").read().decode())
            traces = json.loads(urllib.request.urlopen(f"{base}/api/traces").read().decode())
            assert health["status"] == "ok"
            assert len(dash["action_cards"]) >= 8
            assert len(dash["stockout_radar"]) >= 10
            assert len(traces["traces"]) >= 1
            print(
                f"E2E PASS: health={health['status']}, cards={len(dash['action_cards'])}, "
                f"radar={len(dash['stockout_radar'])}, traces={len(traces['traces'])}, "
                f"avg_eval={traces['traces'][0]['avg_eval_score']}"
            )
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
