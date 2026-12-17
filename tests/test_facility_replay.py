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


@pytest.fixture
def revised(case):
    case["amendments"] = [
        dict(
            signed_ref="rev",
            parent_ref="doc",
            clause_ref="rev1",
            signed_on="2025-04-02",
            known_on="2025-04-03",
            effective="2025-04-04",
            maturity="2025-09-30",
            schedule=[
                dict(
                    item_ref="p3",
                    source_ref="signedAnnex",
                    known_on="2025-04-03",
                    due_date="2025-09-30",
                    principal="50",
                    interest="8",
                )
            ],
        )
    ]
    return case


def test_previous_installments_and_cash_unchanged(revised):
    from copy import deepcopy

    backup = deepcopy(revised)
    result = replay(revised)
    assert revised == backup
    assert result["dscr"] == result["original_dscr"]
    assert result["schedule"][0]["past_due_as_of"]["numerator"] == "31"
    assert result["schedule"][1]["item_ref"] == "p3"
    assert result["amendment_ledger"][0]["interest_delta"]["numerator"] == "3"
    assert result["amendment_ledger"][0]["replaced"][0]["item_ref"] == "p2"
    assert result["source_verified"] is False and result["actual_breach"] is None


def test_in_period_restructure_keeps_original_denominator(revised):
    change = revised["amendments"][0]
    change.update(signed_on="2025-02-01", known_on="2025-02-02", effective="2025-03-01")
    change["schedule"][0].update(known_on="2025-02-02", principal="70")
    change["schedule"].insert(
        0,
        dict(
            revised["schedule"][0], item_ref="p4", principal="30", known_on="2025-02-02"
        ),
    )
    revised["payments"][0]["due_ref"] = "p4"
    result = replay(revised)
    assert result["original_service"]["decimal50"] == "60"
    assert result["scheduled_service"]["decimal50"] == "40"
    assert result["dscr"]["decimal50"] == "1.8"
    assert result["schedule"][0]["past_due_as_of"]["numerator"] == "11"


def test_multiple_amendments_and_payment(revised):
    first = revised["amendments"][0]
    revised["amendments"].append(
        dict(
            first,
            signed_ref="next",
            parent_ref="rev",
            signed_on="2025-04-05",
            known_on="2025-04-05",
            effective="2025-04-06",
            schedule=[
                dict(
                    first["schedule"][0],
                    item_ref="p4",
                    known_on="2025-04-05",
                    interest="9",
                )
            ],
        )
    )
    result = replay(revised)
    assert len(result["amendment_ledger"]) == 2
    assert result["active_schedule_ref"] == "next"
    assert result["amendment_ledger"][1]["interest_delta"]["decimal50"] == "1"
    revised["payments"][0].update(due_ref="p4", interest="0")
    with pytest.raises(ValueError, match="predates"):
        replay(revised)


@pytest.mark.parametrize(
    "group,key,value",
    [
        ("change", "signed_ref", "doc"),
        ("change", "parent_ref", "unknown"),
        ("change", "effective", "2025-04-16"),
        ("change", "known_on", "2025-04-05"),
        ("change", "signed_on", "2025-04-04"),
        ("change", "schedule", []),
        ("change", "minimum", "1.5"),
        ("replacement", "principal", "49"),
        ("replacement", "item_ref", "p2"),
        ("replacement", "due_date", "2025-01-31"),
        ("replacement", "known_on", "2025-01-01"),
        ("payment", "due_ref", "p2"),
        ("payment", "item_ref", "p2"),
    ],
)
def test_amendment_rejections(revised, group, key, value):
    change = revised["amendments"][0]
    row = {
        "change": change,
        "replacement": change["schedule"][0],
        "payment": revised["payments"][0],
    }[group]
    row[key] = value
    with pytest.raises(ValueError):
        replay(revised)


@pytest.fixture
def relief(revised):
    revised["cash_flows"][0]["amount"] = "50"
    revised["relief"] = dict(
        facility_ref="loan",
        covenant_ref="c1",
        test_date="2025-03-31",
        schedule_ref="rev",
        waiver=dict(
            signed_ref="waiver",
            clause_ref="w1",
            signed_on="2025-04-05",
            known_on="2025-04-05",
            effective="2025-04-05",
            through="2025-04-15",
        ),
        cure=dict(
            signed_ref="cure",
            clause_ref="c1",
            signed_on="2025-04-04",
            known_on="2025-04-05",
            effective="2025-04-05",
            through="2025-04-14",
            definition="post_test_cash_addition_to_cfads",
            cap="12",
            receipts=[
                dict(
                    item_ref="fresh",
                    source_ref="new",
                    received_on="2025-04-14",
                    known_on="2025-04-15",
                    amount="12",
                )
            ],
        ),
    )
    return revised


def test_signed_waiver_and_cure_preserve_arithmetic(relief):
    r = replay(relief)
    assert r["below_minimum"] is True and r["actual_breach"] is None
    assert r["dscr"]["decimal50"] == "1"
    review = r["relief_review"]
    assert review["waiver"] == "in_window" and review["cure"] == "expired"
    assert review["illustrative_dscr"]["decimal50"] == "1.2"
    assert review["illustrative_headroom"]["decimal50"] == "0"
    assert r["legal_effect_verified"] is False
    relief["as_of"] = "2025-04-16"
    assert replay(relief)["relief_review"]["waiver"] == "expired"


@pytest.mark.parametrize(
    "key,value",
    [
        ("facility_ref", "other"),
        ("covenant_ref", "x"),
        ("schedule_ref", "doc"),
        ("test_date", "2025-03-30"),
    ],
)
def test_unrelated_relief_unusable(relief, key, value):
    relief["relief"][key] = value
    with pytest.raises(ValueError, match="scope"):
        replay(relief)


@pytest.mark.parametrize(
    "key,value",
    [
        ("received_on", "2025-04-15"),
        ("received_on", "2025-04-04"),
        ("known_on", "2025-04-16"),
        ("source_ref", "ledger"),
        ("item_ref", "p2"),
        ("item_ref", "p3"),
        ("amount", "12.01"),
        ("amount", "0"),
    ],
)
def test_reject_ineligible_cure_cash(relief, key, value):
    relief["relief"]["cure"]["receipts"][0][key] = value
    with pytest.raises(ValueError):
        replay(relief)


def test_cure_cap_aggregate(relief):
    rows = relief["relief"]["cure"]["receipts"]
    rows.append(dict(rows[0], item_ref="other", source_ref="bank2", amount="0.01"))
    with pytest.raises(ValueError, match="cap"):
        replay(relief)


def test_cli_relief_preserves_original_and_detects_duplicate_keys(relief):
    import json
    import subprocess
    import sys

    def run(raw):
        return subprocess.run(
            [sys.executable, "-m", "credit_atlas.facility_replay"],
            input=raw,
            text=True,
            capture_output=True,
        )

    data = json.dumps(relief)
    assert json.loads(run(data).stdout) == replay(relief)
    assert run('{"currency":"USD",' + data[1:]).returncode != 0
