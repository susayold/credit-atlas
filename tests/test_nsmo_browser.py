"""Run the public NSMO page against an isolated, two-row test receipt."""
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import sync_playwright

from credit_atlas.nsmo_views import NsmoViews
from .test_nsmo_views import _workspace


def test_nsmo_quarterly_population_in_browser(tmp_path):
    _workspace(tmp_path)
    report = NsmoViews(tmp_path).report()
    root = Path(__file__).resolve().parents[1] / "apps/web"

    def serve(route):
        path = urlsplit(route.request.url).path
        if path in ("/nsmo.html", "/nsmo.css", "/nsmo.js"):
            return route.fulfill(path=root / path[1:])
        if path == "/api/nsmo-profile":
            return route.fulfill(json=report)
        return route.fulfill(status=404, json={"error": "unavailable in test fixture"})

    with sync_playwright() as pw:
        executable = os.environ.get("ATLAS_CHROMIUM", pw.chromium.executable_path)
        if not Path(executable).is_file():
            pytest.skip("Install Chromium or configure ATLAS_CHROMIUM")
        browser = pw.chromium.launch(executable_path=executable)
        try:
            page = browser.new_page()
            page.route("**/*", serve)
            page.goto("http://127.0.0.1/nsmo.html")
            page.wait_for_selector('#quarter-table tbody tr')
            meta = page.locator("#quarter-state-meta")
            assert "2 of 2" in meta.inner_text()
            assert "states: 30" in meta.inner_text()
            def cells(code):
                return next(row for row in page.locator("#quarter-table tbody tr").evaluate_all(
                    "rows => rows.map(row => [...row.cells].map(cell => cell.textContent))"
                ) if row[0] == code)
            assert cells("C")[2:] == ["1", "50%", "50%", "10", "33.33%"]
            page.select_option("#quarter-choice", "0")
            assert "1 of 2" in meta.inner_text()
            assert "states: 20" in meta.inner_text()
            assert cells("C")[2:] == ["1", "50%", "100%", "20", "100%"]
            assert cells("P")[2:] == ["1", "50%", "—", "10", "—"]
            page.select_option("#quarter-choice", "1")
            assert cells("1")[-1] == "66.67%"
        finally:
            browser.close()
