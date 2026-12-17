from calendar import monthrange
from datetime import date, timedelta
from io import BytesIO

import pytest

from scripts.backtest_woart_collections import FIELDS, evaluate, forecast, read_month


def sample():
    months = []
    for i in range(20):
        year, month = 2025 + i // 12, i % 12 + 1
        day = date(year, month, monthrange(year, month)[1])
        months.append(
            {
                "period": str(day),
                "filed": str(day + timedelta(days=20)),
                "rows": 1,
                "closing": (i + 1) * 100,
                "principal": i * 10,
                "interest": i * 2,
                "split_differences": 0,
            }
        )
    return months


def test_use_two_month_exposure_pairs_and_skip_unfiled_reports():
    m = sample()
    target = date(2026, 1, 1)
    first = forecast(m, target)
    assert first["last_period"] == "2025-11-30"
    # June to November flows, divided by April to September closing balances.
    assert first["predicted"]["principal"] == round(1100 * 450 / 3900)
    assert first["last_observed"]["principal"] == 100
    for row in m[11:]:
        row.update(principal=999999, interest=999, closing=1)
    assert forecast(m, target) == first
    m[10]["filed"] = str(target)
    with pytest.raises(ValueError):
        forecast(m, target)


def test_eight_origins_zero_flow_and_bad_calendar():
    months = sample()
    for row in months:
        row["interest"] = 0
    r = evaluate(months)
    assert len(r["months"]) == 8
    assert r["errors"]["last_observed"]["principal"]["absolute_error_cents"] == 160
    assert r["errors"]["predicted"]["interest"]["wape"] is None
    months[15]["period"] = months[14]["period"]
    with pytest.raises(ValueError):
        evaluate(months)


def test_xml_reconciliation_signed_adjustments_and_bad_fields():
    def parse(*values):
        assets = "".join(
            "<assets><assetTypeNumber>01</assetTypeNumber>"
            f"<assetNumber>{i}</assetNumber>"
            "<reportingPeriodEndingDate>01-31-2025</reportingPeriodEndingDate>"
            + "".join(f"<{k}>{v}</{k}>" for k, v in zip(FIELDS.values(), row))
            + "</assets>"
            for i, row in values
        )
        return read_month(
            BytesIO(f"<assets>{assets}</assets>".encode()), date(2025, 1, 31)
        )

    good = (1, ["10", "3.05", "-0.01", "0.02", "3.06"])
    data = parse(good, (2, ["10", "1", "0", "0", "0.99"]))
    assert data["principal"] == 405 and data["interest"] == -1
    assert data["split_differences"] == 1 and data["rows"] == 2
    with pytest.raises(ValueError):
        parse(good, good)
    with pytest.raises(ValueError):
        parse((1, ["10", "1", "0", "0"]))
    with pytest.raises(ValueError):
        parse((1, ["10", "1", "0", "0", "0.001"]))
