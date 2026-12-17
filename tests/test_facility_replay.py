"""Synthetic contract, never issuer evidence."""

import pytest
from credit_atlas.facility_replay import replay


@pytest.fixture
def case():
    start, end, last = "2025-01-01", "2025-03-31", "2025-06-30"
    return dict(
        facility_ref="loan",
        currency="USD",
        as_of="2025-04-15",
        terms=dict(
            signed_ref="doc",
            clause_ref="c1",
            effective=start,
            period_start=start,
            test_date=end,
            maturity=last,
            opening_principal="100",
            minimum="1.2",
            definition="adjusted_cfads_over_scheduled_principal_interest",
            permitted=[
                dict(
                    category_ref="exception", cap="10", direction="add", clause_ref="c2"
                )
            ],
        ),
        cash_flows=[
            dict(
                item_ref="cash",
                date=end,
                known_on=end,
                source_ref="ledger",
                amount="62",
            )
        ],
        adjustments=[
            dict(
                item_ref="extra",
                date=end,
                known_on=end,
                source_ref="audit",
                amount="10",
                category_ref="exception",
            )
        ],
        schedule=[
            dict(
                item_ref="p1",
                due_date=end,
                known_on=start,
                source_ref="annex",
                principal="50",
                interest="10",
            ),
            dict(
                item_ref="p2",
                due_date=last,
                known_on=start,
                source_ref="annex",
                principal="50",
                interest="5",
            ),
        ],
        payments=[
            dict(
                item_ref="pay",
                due_ref="p1",
                paid_on="2025-04-01",
                known_on="2025-04-02",
                source_ref="bank",
                principal="20",
                interest="9",
            )
        ],
    )


def test_partial_late_payment_does_not_rewrite_denominator(case):
    result = replay(case)
    assert result["dscr"]["decimal50"] == "1.2"
    assert result["headroom"]["numerator"] == "0"
    assert result["below_minimum"] is False
    assert result["schedule"][0]["past_due_as_of"]["numerator"] == "31"
    assert result["schedule"][1]["past_due_as_of"]["numerator"] == "0"
    assert result["schedule"][1]["closing_principal"]["numerator"] == "0"


def test_deduction(case):
    case["terms"]["permitted"][0]["direction"] = "subtract"
    result = replay(case)
    assert result["below_minimum"] and result["actual_breach"] is None
    assert result["headroom"]["numerator"] == "-1"
    assert result["headroom"]["denominator"] == "3"


def test_no_service(case):
    case["schedule"][0]["due_date"] = "2025-04-01"
    result = replay(case)
    assert result["dscr"] is result["below_minimum"] is None


def test_split_adjustment(case):
    case["adjustments"].append(
        dict(case["adjustments"][0], item_ref="second", amount="0.01")
    )
    with pytest.raises(ValueError, match="cap"):
        replay(case)


@pytest.mark.parametrize(
    ("group", "key", "value"),
    [
        ("cash_flows", "known_on", "2025-04-16"),
        ("adjustments", "item_ref", "cash"),
        ("adjustments", "category_ref", "unknown"),
        ("schedule", "principal", "49"),
        ("payments", "interest", "11"),
        ("payments", "paid_on", "2025-04-03"),
        ("payments", "due_ref", "missing"),
        ("terms", "definition", "generic"),
        ("terms", "signed_ref", ""),
        ("terms", "test_date", "2025-05-01"),
    ],
)
def test_reject(case, group, key, value):
    row = case[group] if group == "terms" else case[group][0]
    row[key] = value
    with pytest.raises(ValueError):
        replay(case)
