"""Static GitHub Pages integrity, metadata, and API input-boundary regression tests."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from pantrypulse.config import Settings
from pantrypulse.server import PantryPulseHTTPServer
from pantrypulse.service import PantryPulseService

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_github_pages_assets_and_metadata() -> None:
    docs = REPO_ROOT / "docs"
    assert (docs / ".nojekyll").is_file(), "docs/.nojekyll must exist for GitHub Pages"
    assert (docs / "favicon.svg").is_file(), "docs/favicon.svg must exist"
    html = (docs / "index.html").read_text(encoding="utf-8")
    for required in (
        'property="og:title"',
        'property="og:description"',
        'property="og:url"',
        'name="twitter:card"',
        'rel="icon"',
        'class="eco-bar"',
    ):
        assert required in html, f"Missing {required} in docs/index.html"
    # Ensure private 6th Apify actor is never linked in public footer
    assert "apify-seo-technical-auditor" not in html


def test_api_rejects_malformed_json_and_invalid_surplus(tmp_path: Path) -> None:
    svc = PantryPulseService(Settings.from_env(tmp_path))
    server = PantryPulseHTTPServer(("127.0.0.1", 0), svc)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        # Malformed JSON body -> 400
        req_bad = urllib.request.Request(
            f"{base}/api/surplus",
            data=b"{not-valid-json",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_bad:
            urllib.request.urlopen(req_bad, timeout=5)
        assert exc_bad.value.code == 400
        exc_bad.value.close()

        # Unknown donor -> 400
        req_donor = urllib.request.Request(
            f"{base}/api/surplus",
            data=json.dumps({
                "donor_id": "nonexistent_donor",
                "category": "produce",
                "quantity_kg": 50,
                "expires_in_hours": 4,
                "requires_cold_chain": True,
                "description": "Test produce",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_donor:
            urllib.request.urlopen(req_donor, timeout=5)
        assert exc_donor.value.code == 400
        exc_donor.value.close()
    finally:
        server.shutdown()
        server.server_close()


def test_service_rejects_empty_description_and_invalid_quantity(tmp_path: Path) -> None:
    svc = PantryPulseService(Settings.from_env(tmp_path))
    donors = svc.get_dashboard_payload()["donors"]
    with pytest.raises(ValueError):
        svc.intake_surplus_alert({
            "donor_id": donors[0]["donor_id"],
            "category": "produce",
            "quantity_kg": 0,
            "expires_in_hours": 4,
            "requires_cold_chain": True,
            "description": "Zero kg load",
        })
    with pytest.raises(ValueError):
        svc.intake_surplus_alert({
            "donor_id": donors[0]["donor_id"],
            "category": "produce",
            "quantity_kg": 25,
            "expires_in_hours": 4,
            "requires_cold_chain": True,
            "description": "   ",
        })
