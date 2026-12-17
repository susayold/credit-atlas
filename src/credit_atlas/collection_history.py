"""Reconstruct collections cases from recorded, time-available events only."""

from collections import Counter
from fractions import Fraction
import json
import sys

from .affordability import ID, number, exact
from .application_replay import _instant

FIELDS = {
    "assigned": {"owner"},
    "delinquency": {"days_past_due"},
    "contact": {"channel", "cost"},
    "treatment": {"action", "cost"},
    "promise": {"amount", "due_at"},
    "payment": {"amount", "promise_ref"},
}


def _id(key):
    if not isinstance(key, str) or not ID.fullmatch(key):
        raise ValueError("Opaque reference required")
    return key


def history(payload):
    if not isinstance(payload, dict) or set(payload) != {
        "as_of",
        "currency",
        "case_ref",
        "events",
    }:
        raise ValueError("Expected one collection case")
    import re

    if not isinstance(payload["currency"], str) or not re.fullmatch(
        "[A-Z]{3}", payload["currency"]
    ):
        raise ValueError("Common currency required")
    cutoff = _instant(payload["as_of"])
    case = _id(payload["case_ref"])
    if not isinstance(payload["events"], list) or not payload["events"]:
        raise ValueError("A recorded event history is required")
    seen = set()
    ordered = []
    for e in payload["events"]:
        if (
            not isinstance(e, dict)
            or not isinstance(e.get("kind"), str)
            or e["kind"] not in FIELDS
        ):
            raise ValueError("Unknown collection event")
        if (
            set(e)
            != {"kind", "ref", "occurred_at", "available_at", "source_ref"}
            | FIELDS[e["kind"]]
        ):
            raise ValueError("Event fields do not match event type")
        key = _id(e["ref"])
        _id(e["source_ref"])
        at = _instant(e["occurred_at"])
        available = _instant(e["available_at"])
        if at > available or key in seen:
            raise ValueError("Invalid event time or duplicate")
        seen.add(key)
        if available <= cutoff:
            ordered.append((at, available, key, e))
    owner = dpd = None
    costs = paid = unallocated = Fraction(0)
    promises = {}
    counts = Counter()
    timeline = []
    if not ordered:
        raise ValueError("No available events")
    last = {}
    for at, available, key, e in sorted(ordered):
        kind = e["kind"]
        counts[kind] += 1
        if kind in ("assigned", "delinquency"):
            if last.get(kind) == at:
                raise ValueError("Ambiguous state changes at the same time")
            last[kind] = at
        if kind == "assigned":
            owner = _id(e["owner"])
        elif kind == "delinquency":
            dpd = e["days_past_due"]
            if type(dpd) is not int or dpd < 0:
                raise ValueError("Invalid DPD")
        elif kind in ("contact", "treatment"):
            _id(e["channel"] if kind == "contact" else e["action"])
            costs += number(e["cost"])
        elif kind == "promise":
            due = _instant(e["due_at"])
            amount = number(e["amount"])
            if due <= at or amount <= 0:
                raise ValueError("Invalid promise")
            promises[key] = dict(
                due=due, at=at, amount=amount, on_time=Fraction(0), late=Fraction(0)
            )
        elif kind == "payment":
            cash = number(e["amount"])
            if cash <= 0:
                raise ValueError("Invalid cash receipt")
            paid += cash
            if e["promise_ref"] is None:
                unallocated += cash
            else:
                ref = _id(e["promise_ref"])
                if ref not in promises or promises[ref]["at"] >= at:
                    raise ValueError("Payment must reference an earlier known promise")
                p = promises[ref]
                p["on_time" if at <= p["due"] else "late"] += cash
        timeline.append(e)
    results = []
    for key, p in promises.items():
        state = (
            "met"
            if p["on_time"] >= p["amount"]
            else ("past_due" if cutoff > p["due"] else "pending")
        )
        results.append(
            dict(
                ref=key,
                state=state,
                amount=exact(p["amount"]),
                on_time=exact(p["on_time"]),
                late=exact(p["late"]),
            )
        )
    return dict(
        case_ref=case,
        currency=payload["currency"],
        as_of=payload["as_of"],
        counts=dict(counts),
        timeline=timeline,
        owner=owner,
        last_reported_dpd=dpd,
        promises=results,
        recorded_cost=exact(costs),
        recorded_cash=exact(paid),
        unallocated_cash=exact(unallocated),
        recorded_cash_less_cost=exact(paid - costs),
        causal_uplift=None,
        visibility="private",
        public_release_approved=False,
        customer_action=None,
        limitation="Recorded amounts only. Missing payment history may change promise status.",
    )


if __name__ == "__main__":
    print(json.dumps(history(json.load(sys.stdin)), allow_nan=False))
