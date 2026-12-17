from decimal import Decimal as D
import pytest
from credit_atlas.offer_experiment import compare
from credit_atlas.affordability import GROUPS


def example():
    a = dict(
        case_ref="example",
        as_of="2026-01-01",
        currency="USD",
        scope="individual",
        scope_ref="person",
        members=1,
        coverage={k: True for k in GROUPS},
        policy=dict(
            policy_ref="illustrative",
            max_total_dti_fraction="0.4",
            min_monthly_residual="300",
        ),
    )
    for k, v in zip(GROUPS, ["5000", "4000", "1500", "1000", None], strict=True):
        a[k] = (
            [
                dict(
                    ref=k,
                    amount=v,
                    period="monthly",
                    evidence_ref=None,
                    valid_through=None,
                )
            ]
            if v
            else []
        )
    offer = dict(
        ref="loan",
        annual_rate="0",
        monthly_fee="10",
        term_pd="0",
        lgd="0.4",
        funding_rate="0",
        capital_rate="0",
        servicing_cost_monthly="2",
        take_up="0.5",
        risk_term_months=12,
        evidence_ref="hypothetical",
    )
    return dict(
        affordability=a,
        principal="1200",
        term_months=12,
        offers=[offer],
        target="first_default_over_contract_term",
    )


def test_zero_rate_fees_and_capacity():
    p = example()
    r = compare(p)
    x = r["offers"][0]
    assert D(x["margin_per_offer"]) == 48
    assert x["affordability"]["total_dti_fraction"]["decimal50"] == "0.222"
    assert x["schedule"][-1]["closing_balance"] == "0"
    assert not p["affordability"]["proposed_payments"]
    assert r["credit_decision"] is None and r["optimal_price"] is None


def test_certain_default_excludes_income():
    p = example()
    p["offers"][0].update(term_pd="1", annual_rate="0.12")
    x = compare(p)["offers"][0]
    assert D(x["expected_loss"]) == 480
    assert D(x["margin_if_booked"]) == -482
    assert all(D(m["income"]) == 0 for m in x["schedule"])


def test_horizon_and_missing_cost_fail_closed():
    p = example()
    p["offers"][0]["risk_term_months"] = 6
    with pytest.raises(ValueError):
        compare(p)
    p = example()
    del p["offers"][0]["capital_rate"]
    with pytest.raises(ValueError):
        compare(p)


def test_declared_stress_and_hazard_mass():
    p = example()
    p["affordability"]["stress"] = dict(
        gross_income_reduction_fraction="0.5",
        net_income_reduction_fraction="0.5",
        extra_monthly_expense="100",
    )
    p["offers"][0].update(term_pd="0.06", annual_rate="0.12", funding_rate="0.04")
    x = compare(p)["offers"][0]
    assert x["stress"]["results"]["dti_policy_comparison"] == "EXCEEDS_DECLARED_LIMIT"
    assert abs(sum(D(m["default_mass"]) for m in x["schedule"]) - D("0.06")) < D(
        "1e-24"
    )
    assert D(x["schedule"][-1]["closing_balance"]) == 0
