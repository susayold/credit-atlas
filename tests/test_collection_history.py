import pytest
from credit_atlas.collection_history import history


def event(day, kind, **payload):
    at = f"2026-01-{day:02d}T00:00:00Z"
    return dict(
        ref=f"r{day}",
        kind=kind,
        occurred_at=at,
        available_at=at,
        source_ref="source",
        **payload,
    )


def case():
    return dict(
        case_ref="sample",
        currency="USD",
        as_of="2026-01-10T00:00:00Z",
        events=[
            event(1, "assigned", owner="team"),
            event(2, "delinquency", days_past_due=40),
            event(3, "contact", channel="phone", cost="1.5"),
            event(4, "treatment", action="plan", cost="0.5"),
            event(5, "promise", amount="100", due_at="2026-01-07T00:00:00Z"),
            event(7, "payment", amount="80", promise_ref="r5"),
            event(8, "payment", amount="20", promise_ref="r5"),
            event(9, "payment", amount="5", promise_ref=None),
            event(11, "assigned", owner="future"),
        ],
    )


def test_cash_and_late_payment():
    p = case()
    p["events"].reverse()
    r = history(p)
    assert r["owner"] == "team" and r["last_reported_dpd"] == 40
    assert r["promises"][0]["state"] == "past_due"
    assert r["promises"][0]["late"]["decimal50"] == "20"
    assert r["recorded_cash_less_cost"]["decimal50"] == "103"
    assert r["unallocated_cash"]["decimal50"] == "5"
    assert r["causal_uplift"] is None and r["customer_action"] is None


def test_as_of_delay_and_due_date():
    p = case()
    p["events"][5]["amount"] = "100"
    assert history(p)["promises"][0]["state"] == "met"
    p["events"][5]["available_at"] = "2026-01-11T00:00:00Z"
    assert history(p)["promises"][0]["state"] == "past_due"
    p["as_of"] = "2026-01-06T00:00:00Z"
    assert history(p)["promises"][0]["state"] == "pending"


def test_reject_ambiguous_or_double_counted_events():
    p = case()
    p["events"].append(p["events"][5])
    with pytest.raises(ValueError):
        history(p)
    p = case()
    p["events"][5]["promise_ref"] = "missing"
    with pytest.raises(ValueError):
        history(p)
