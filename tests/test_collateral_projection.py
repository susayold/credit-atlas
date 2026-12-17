import copy
import json
import random
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

from credit_atlas.collateral_projection import project

EXAMPLE = Path(__file__).resolve().parents[1] / "docs/data/p5-pool-example.json"


@pytest.fixture
def pool():
    return json.loads(EXAMPLE.read_bytes())


def test_cash_timing_and_fee(pool):
    r = project(pool)
    first, second, third, last = r["periods"]
    assert first["date"] == "2024-02-29"
    assert first["opening"] == 100000
    assert first["default"] == 10000
    assert first["scheduled"] == 45000
    assert first["interest"] == 900
    assert first["prepayment"] == 9000
    assert first["closing"] == 36000
    assert first["fee"] == 100 and first["available"] == 54800
    assert second["default"] == 3600
    assert second["scheduled"] == 32400
    assert second["interest"] == 324
    assert second["prepayment"] == 0 and second["closing"] == 0
    assert second["available"] == 32688
    assert [m["recovery"] for m in r["periods"]] == [0, 0, 4000, 1440]
    assert third["pending_recovery"] == 1440 and last["pending_recovery"] == 0
    assert r["totals"]["loss"] == 8160
    assert r["totals"]["available"] == 92928
    assert not r["waterfall_transfer_authorized"] and not r["calibrated"]


def test_100_percent_default_terminal_carry_and_lag(pool):
    pool["assumptions"].update(monthly_default_bp=10000, recovery_bp=0)
    r = project(pool)
    assert r["terminal_unpaid_fee"] == 100 and r["totals"]["available"] == 0
    pool["assumptions"].update(recovery_bp=10000, recovery_lag_months=5)
    r = project(pool)
    assert len(r["periods"]) == 6
    assert [m["unpaid_fee"] for m in r["periods"]] == [100] * 5 + [0]
    assert r["periods"][-1]["available"] == 99900
    pool["assumptions"].update(recovery_lag_months=0)
    assert project(pool)["periods"][0]["available"] == 99900


def test_resets_and_early_payment(pool):
    contract = pool["assets"][0]
    contract["rate_type"] = "declared_resets"
    contract["schedule"][1]["annual_rate_bp"] = 2400
    assert project(pool)["periods"][1]["interest"] == 648
    pool["assumptions"].update(monthly_default_bp=0, monthly_prepay_bp=10000)
    assert project(pool)["periods"][0]["available"] == 100900
    assert project(pool)["periods"][1]["gross_cash"] == 0


@pytest.mark.parametrize(
    "path,bad",
    [
        (("currency",), "VND"),
        (("as_of",), "2024-01-30"),
        (("assets",), []),
        (("assumptions", "recovery_lag_months"), -1),
        (("assumptions", "monthly_prepay_bp"), 10001),
        (("assumptions", "monthly_default_bp"), True),
        (("assumptions", "recovery_bp"), 0.4),
        (("assets", 0, "schedule", 0, "date"), "2024-01-31"),
        (("assets", 0, "schedule", 0, "date"), "2024-03-31"),
        (("assets", 0, "schedule", 1, "principal_cents"), 49999),
        (("assets", 0, "schedule", 1, "principal_cents"), 50001),
        (("assets", 0, "schedule", 1, "annual_rate_bp"), 0),
        (("assets", 0, "reported_cash"), 1000),
        (("assets", 0, "opening_cents"), 100000.0),
        (("assets", 0, "schedule", 0, "principal_cents"), -1),
    ],
)
def test_fail_closed(pool, path, bad):
    obj = pool
    for key in path[:-1]:
        obj = obj[key]
    obj[path[-1]] = bad
    with pytest.raises(ValueError):
        project(pool)


def test_duplicate(pool):
    pool["assets"] *= 2
    with pytest.raises(ValueError, match="Repeated"):
        project(pool)


def test_independent_pool_reconciliation(pool, tmp_path):
    rng = random.Random(177)
    template = pool["assets"][0]
    for i in range(40):
        loan = copy.deepcopy(template)
        loan["asset_id"] = f"LOAN-{i}"
        face = loan["opening_cents"] = rng.randint(1, 10**9)
        scheduled = rng.randrange(face)
        loan["schedule"][0]["principal_cents"] = scheduled
        loan["schedule"][1]["principal_cents"] = face - scheduled
        pool["assets"].append(loan)
    r = project(pool)
    path = tmp_path / "flows.json"
    path.write_text(json.dumps(r["asset_flows"]))
    with duckdb.connect() as db:
        rows = db.execute(
            """SELECT date, SUM(opening), SUM(closing), SUM(interest+scheduled+prepayment+recovery),
        SUM("default"+prepayment+scheduled+closing-opening),SUM(loss+recoverable-"default")
        FROM read_json_auto(?,auto_detect=true) GROUP BY date ORDER BY date""",
            [str(path)],
        ).fetchall()
    assert len(rows) == len(r["periods"])
    for x, m in zip(rows, r["periods"], strict=True):
        assert (str(x[0]), *x[1:]) == (
            m["date"],
            m["opening"],
            m["closing"],
            m["gross_cash"],
            0,
            0,
        )
    assert r["totals"]["default"] == r["totals"]["loss"] + r["totals"]["recovery"]


def test_cli_and_duplicate_keys(pool):
    def invoke(raw):
        return subprocess.run(
            [sys.executable, "-m", "credit_atlas.collateral_projection"],
            input=raw,
            capture_output=True,
            text=True,
        )

    assert json.loads(invoke(json.dumps(pool)).stdout) == project(pool)
    assert invoke('{"as_of":0,' + json.dumps(pool)[1:]).returncode != 0


def test_browser_projection_without_reported_history(tmp_path, pool):
    import threading
    from http.server import ThreadingHTTPServer
    from types import SimpleNamespace
    from playwright.sync_api import sync_playwright, expect
    from credit_atlas.server import handler_for

    service = SimpleNamespace(
        root=tmp_path, abs_views=SimpleNamespace(catalog=lambda: {"views": []})
    )
    ui = EXAMPLE.parents[2] / "apps/web"
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), handler_for(service, web_root=ui)
    ) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    channel=None
                    if Path(pw.chromium.executable_path).exists()
                    else "msedge",
                    headless=True,
                )
                page = browser.new_page(accept_downloads=True)
                page.set_default_timeout(12000)
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.goto(
                    f"http://127.0.0.1:{server.server_port}/?view=abs",
                    wait_until="networkidle",
                )
                editor = page.get_by_label("Lịch tài sản JSON")
                assert json.loads(editor.input_value()) == pool
                submit = page.get_by_text("Dự phóng theo tháng", exact=True)
                submit.click()
                export = page.get_by_text("Xuất dự phóng riêng tư", exact=True)
                expect(export).to_be_visible()
                expect(page.locator("#content")).to_contain_text("$929.28")
                with page.expect_download() as download:
                    export.click()
                assert json.loads(download.value.path().read_bytes()) == project(pool)
                for w in [390, 1024, 1440]:
                    page.set_viewport_size({"width": w, "height": 900})
                    assert page.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth+1"
                    )
                pool["assets"] *= 2
                editor.fill(json.dumps(pool))
                expect(export).to_have_count(0)
                submit.click()
                expect(page.locator("#content")).to_contain_text("Check USD cents")
                assert not errors
                browser.close()
        finally:
            server.shutdown()
            worker.join(5)
