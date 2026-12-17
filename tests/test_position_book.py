import json
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import pytest
from credit_atlas.position_book import compare, parse_book
from credit_atlas.server import handler_for
from tests.test_market_views import (
    market_view as market_view,
    market_acquisition as market_acquisition,
)


@pytest.fixture
def book():
    return dict(
        as_of="2026-01-03",
        settlement="2026-01-05",
        currency="USD",
        shocks_bps=[100, -100],
        securities=[
            dict(
                security_id="A",
                issuer_id="I",
                kind="fixed_bullet",
                maturity="2028-01-05",
                coupon_percent=6,
                frequency=2,
                yield_percent=6,
            ),
            dict(
                security_id="B",
                issuer_id="J",
                kind="zero_coupon",
                maturity="2027-01-05",
                coupon_percent=0,
                frequency=1,
                yield_percent=5,
            ),
        ],
        holdings=[
            dict(holding_id="ONE", security_id="A", side="long", face_usd=1000),
            dict(holding_id="TWO", security_id="A", side="short", face_usd=100),
            dict(holding_id="THREE", security_id="B", side="short", face_usd=105),
        ],
    )


def test_independent_annuity_and_zero_price(book):
    report = compare(book)
    p = report["portfolio"]
    assert p["dirty_usd"] == pytest.approx(800)
    assert p["gross_dirty_usd"] == pytest.approx(1200)
    assert p["gross_face_usd"] == 1205 and p["net_face_usd"] == 795
    assert report["issuers"]["I"]["dirty_usd"] == pytest.approx(900)
    for row in p["scenarios"]:
        bump = row["shock_bps"] / 10000
        y = (0.06 + bump) / 2
        pv = 27 * (1 - (1 + y) ** -4) / y + 900 / (1 + y) ** 4 - 105 / (1.05 + bump)
        assert row["dirty_usd"] == pytest.approx(pv)
        assert row["change_usd"] == pytest.approx(pv - 800)
    assert sum(
        f["pv_usd"] for h in report["positions"] for f in h["cashflows"]
    ) == pytest.approx(800)
    json.dumps(report, allow_nan=False)


def test_offsetting_same_issuer_and_accrual(book):
    book["settlement"] = "2026-04-05"
    book["securities"].pop()
    book["holdings"].pop()
    book["holdings"][1]["face_usd"] = 1000
    result = compare(book)
    assert result["positions"][0]["accrued_usd"] == pytest.approx(30 * 90 / 181)
    assert result["portfolio"]["gross_dirty_usd"] > 2000
    assert result["portfolio"]["yield_dv01_usd"] == 0
    assert all(row["change_usd"] == 0 for row in result["portfolio"]["scenarios"])


@pytest.mark.parametrize(
    "field,value",
    [
        ("currency", "EUR"),
        ("settlement", "2025-01-01"),
        ("shocks_bps", [True]),
        ("shocks_bps", [0]),
        ("shocks_bps", [1, 1]),
        ("shocks_bps", [2001]),
        ("holdings", []),
        ("quote", 99),
    ],
)
def test_scope(book, field, value):
    with pytest.raises(ValueError):
        compare(dict(book, **{field: value}))


@pytest.mark.parametrize(
    "table,field,value",
    [
        ("holdings", "holding_id", "TWO"),
        ("holdings", "holding_id", "two"),
        ("holdings", "security_id", "X"),
        ("holdings", "side", "net"),
        ("holdings", "face_usd", 0),
        ("holdings", "face_usd", "1.234"),
        ("holdings", "face_usd", True),
        ("holdings", "representation", "lookthrough"),
        ("securities", "kind", "index"),
        ("securities", "kind", "zero_coupon"),
        ("securities", "yield_percent", "NaN"),
        ("securities", "yield_percent", 100),
        ("securities", "frequency", True),
        ("securities", "security_id", "B"),
        ("securities", "quote", 90),
    ],
)
def test_invalid_identity_or_terms(book, table, field, value):
    book[table][0][field] = value
    with pytest.raises(ValueError):
        compare(book)


def test_duplicate_fields():
    with pytest.raises(ValueError):
        parse_book('{"a":{"side":"long","side":"short"}}')


def test_http_market_context_and_scope(book, market_view):
    root, view, service = market_view
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), handler_for(SimpleNamespace(root=root, market_views=service))
    ) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        base = f"http://127.0.0.1:{server.server_port}"

        def request(raw, origin=base):
            body = json.dumps(dict(view_id=view["view_id"], book_json=raw)).encode()
            req = Request(
                base + "/api/position-book",
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "Origin": origin,
                    "X-CreditAtlas-Client": "local",
                },
            )
            with urlopen(req) as res:
                return json.load(res)

        try:
            result = request(json.dumps(book))
            context = result["market_context"]["rows"][0]
            assert (
                context["bamlc0a0cm_percent"] == "1.200000"
                and context["dgs2_percent"] is None
            )
            assert result["source_market_series_used_for_pricing"] is False
            assert result["portfolio"] == compare(book)["portfolio"]
            assert (
                request(json.dumps(dict(book, as_of="2026-01-04")))["market_context"][
                    "rows"
                ]
                == []
            )
            with pytest.raises(HTTPError) as denied:
                request(json.dumps(book), "https://example.org")
            assert denied.value.code == 403
            with pytest.raises(HTTPError) as invalid:
                request('{"duplicate":1,"duplicate":2}')
            assert invalid.value.code == 400
        finally:
            server.shutdown()
            worker.join(5)


def test_position_workflow(market_acquisition):
    from pathlib import Path
    from credit_atlas.market_data import prepare_market
    from credit_atlas.market_views import build_market_view
    from credit_atlas.market_views import MarketViews
    from credit_atlas.workspace import sha256
    from credit_atlas.public_sources import profile
    from playwright.sync_api import sync_playwright, expect

    root, identifier, source = market_acquisition
    receipt = source / "acquisition-complete.json"
    acquisition = json.loads(receipt.read_bytes())
    entry = next(
        row for row in acquisition["sources"] if row["source_id"] == "fred-bamlc0a0cm"
    )
    path = source / entry["file"]
    path.write_bytes(path.read_bytes().replace(b"2026-01-03", b"2026-01-04"))
    entry.update(sha256=sha256(path), profile=profile(path, entry))
    receipt.write_text(json.dumps(acquisition))
    (source / "fred-bamlc0a0cm-receipt.json").write_text(json.dumps(entry))
    case = prepare_market(root, identifier)
    view = build_market_view(root, case["case_id"])
    service = SimpleNamespace(root=root, market_views=MarketViews(root))
    ui = Path(__file__).resolve().parents[1] / "apps/web"
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), handler_for(service, web_root=ui)
    ) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    channel=None
                    if Path(pw.chromium.executable_path).exists()
                    else "msedge",
                    headless=True,
                )
                page = browser.new_page(accept_downloads=True)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(12000)
                page.goto(
                    f"http://127.0.0.1:{server.server_port}/?view=market&market_view_id="
                    + view["view_id"],
                    wait_until="networkidle",
                )
                page.get_by_role("tab", name="Bond scenarios").click()
                box = page.get_by_label("Danh mục JSON")
                source_book = json.loads(box.input_value())
                page.get_by_text("So sánh danh mục", exact=True).click()
                export = page.get_by_text("Xuất danh mục riêng tư", exact=True)
                expect(export).to_be_visible(timeout=15000)
                expect(page.locator("#content")).to_contain_text("OAS 1.200000%")
                with page.expect_download() as dl:
                    export.click()
                result = json.loads(dl.value.path().read_bytes())
                assert result["portfolio"] == compare(source_book)["portfolio"]
                assert result["market_context"]["rows"][0]["dgs10_percent"] is None
                for width in [390, 1024, 1440]:
                    page.set_viewport_size({"width": width, "height": 950})
                    assert page.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth+1"
                    )
                statement = page.get_by_label("Sổ nguồn CSV")
                statement.fill(
                    HEADER
                    + "2026-01-04,2026-01-05,USD,LOT-1,A1,10000\n2026-01-04,2026-01-05,USD,LOT-2,B1,-2000"
                )
                expect(export).to_have_count(0)
                page.get_by_text("So sánh danh mục", exact=True).click()
                expect(page.locator("#content")).to_contain_text("Đã khớp từng dòng")
                source_book["holdings"] *= 2
                box.fill(json.dumps(source_book))
                expect(export).to_have_count(0)
                page.get_by_text("So sánh danh mục", exact=True).click()
                expect(page.locator("#content")).to_contain_text(
                    "Check unique holding IDs"
                )
                assert "LOT-1" not in page.url
                assert not errors
                browser.close()
        finally:
            server.shutdown()
            thread.join(5)


HEADER = "as_of,settlement,currency,holding_id,security_id,signed_face_usd\n"
BASE = "2026-01-03,2026-01-05,USD,"
STATEMENT = HEADER + "\n".join(
    BASE + row for row in ("ONE,A,1000", "THREE,B,-105", "TWO,A,-100.00")
)


def test_signed_statement_reconciles_independent_of_order(book):
    assert compare(book)["statement"]["status"] == "not_supplied"
    checked = compare(book, statement=STATEMENT)["statement"]
    assert checked["holding_count"] == 3 and checked["ownership_verified"] is False


@pytest.mark.parametrize(
    "bad",
    [
        STATEMENT.replace("-105", "105"),
        STATEMENT.replace("-105", "-105.01"),
        STATEMENT.replace("THREE,B", "THREE,A"),
        STATEMENT.replace("THREE", "ONE"),
        STATEMENT.replace("USD", "EUR"),
        STATEMENT.replace("01-03", "01-02"),
        STATEMENT.splitlines()[0],
        STATEMENT + "\n" + BASE + "FOUR,A,10",
        "",
    ],
)
def test_reject_unequal_statement(book, bad):
    with pytest.raises(ValueError):
        compare(book, statement=bad)
