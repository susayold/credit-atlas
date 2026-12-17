from datetime import timedelta
import pytest

from credit_atlas.bank_overlap import instant, population, report
from tests.test_bank_panel import acquired


def row(cert, parent=0, assets=100, equity=1, day="20250331"):
    return dict(
        cert=cert,
        consolidating_parent_cert=parent,
        assets_usd_thousands=assets,
        equity_usd_thousands=equity,
        report_date=day,
    )


def test_chain_is_removed_before_shock():
    result = population([row(1), row(2, 1), row(3, 2), row(4, equity=-2)], 150)
    assert result["reported_assets"] == "400" and result["root_assets"] == "200"
    assert result["excluded_subsidiaries"][-1] == {"cert": 3, "parent": 2, "root": 1}
    stress = result["matched_sensitivity"]
    assert stress["newly_negative"] == 1 and stress["negative_equity_after"] == 2
    assert stress["post_equity"] == "-4.0" and stress["assumed_loss"] == "3.0"


def test_unresolved_are_not_counted_as_independent():
    result = population(
        [row(1, None), row(2, 1), row(3, 42), row(4, assets=None), row(5, equity=None)],
        100,
    )
    assert result["unmatched_roots"] == [
        dict(cert=4, reasons=["missing_assets"]),
        dict(cert=5, reasons=["missing_equity"]),
    ]
    assert result["roots"] == 2 and len(result["unresolved"]) == 3
    assert result["root_assets"] is None and result["matched_sensitivity"] is None
    assert (
        not result["complete_root_coverage"]
        and result["excluded_from_sensitivity"] == 5
    )


@pytest.mark.parametrize(
    "rows",
    [
        [row(1, 2), row(2, 1)],
        [row(1, 1)],
        [row(1), row(1)],
        [row(1), row(2, day="20250630")],
        [],
    ],
)
def test_inconsistent_scope(rows):
    with pytest.raises(ValueError):
        population(rows, 100)


@pytest.mark.parametrize("shock", [True, -1, 10001, 1.2, None])
def test_invalid_haircut(shock):
    with pytest.raises(ValueError):
        population([row(1)], shock)


def test_vintage_receipts(acquired):
    root, receipt = acquired
    when = instant(receipt["completed_at"])
    with pytest.raises(ValueError, match="not complete"):
        report(
            root,
            receipt["acquisition_id"],
            (when - timedelta(seconds=1)).isoformat(),
            10,
        )
    result = report(root, receipt["acquisition_id"], when.isoformat(), 10)
    assert result["quarters"][0]["certificate_bridge"] is None
    assert result["quarters"][1]["certificate_bridge"]["continuing"] == 1
    assert len(result["quarters"]) == 42
    assert all(
        x["published_at"] is None and x["retrieval_lag_days"] >= 0
        for x in result["quarters"]
    )
    assert result["quarters"][0]["matched_sensitivity"]["post_equity"] == "9900"
    assert not result["publication_history_verified"]
    with pytest.raises(ValueError, match="time zone"):
        instant("2024-01-01")
