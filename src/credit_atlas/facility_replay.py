"""Private single-facility contractual debt service and minimum DSCR replay."""

from datetime import date
from fractions import Fraction
import json
import re
import sys
from .affordability import ID, exact, number


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _fields(row, names):
    _check(
        isinstance(row, dict) and set(row) == set(names.split()),
        "Closed schema required",
    )
    for key, value in row.items():
        if key.endswith("_ref"):
            _check(isinstance(value, str) and ID.fullmatch(value), "Missing reference")


def _day(value):
    _check(
        isinstance(value, str) and date.fromisoformat(value).isoformat() == value,
        "ISO date required",
    )
    return value


def _rows(items):
    _check(isinstance(items, list) and len(items) <= 10000, "Bounded array required")
    return items


def replay(case):
    _fields(
        case,
        "facility_ref currency as_of terms cash_flows adjustments schedule payments",
    )
    cutoff = _day(case["as_of"])
    _check(
        isinstance(case["currency"], str)
        and re.fullmatch("[A-Z]{3}", case["currency"]),
        "Single currency required",
    )
    terms = case["terms"]
    _fields(
        terms,
        "signed_ref clause_ref definition effective period_start test_date maturity opening_principal minimum permitted",
    )
    start, end = _day(terms["period_start"]), _day(terms["test_date"])
    _check(
        _day(terms["effective"]) <= start <= end <= cutoff
        and end <= _day(terms["maturity"]),
        "Invalid test period",
    )
    _check(
        terms["definition"] == "adjusted_cfads_over_scheduled_principal_interest",
        "Unsupported covenant",
    )
    threshold = number(terms["minimum"])
    _check(threshold > 0, "Positive minimum required")
    limits = {}
    for item in _rows(terms["permitted"]):
        _fields(item, "category_ref cap direction clause_ref")
        key = item["category_ref"]
        _check(
            key not in limits and item["direction"] in ("add", "subtract"),
            "Invalid adjustment rules",
        )
        limits[key] = number(item["cap"])
    rules = {item["category_ref"]: item for item in terms["permitted"]}
    used = set()

    def record(item):
        ref = item["item_ref"]
        _check(
            ref not in used and _day(item["known_on"]) <= cutoff,
            "Duplicate or unavailable item",
        )
        used.add(ref)

    _check(_rows(case["cash_flows"]), "Missing cash evidence")
    cash = Fraction(0)
    adjustments = Fraction(0)
    trail = []
    for group in ("cash_flows", "adjustments"):
        for item in _rows(case[group]):
            adjustment = group == "adjustments"
            _fields(
                item,
                "item_ref source_ref date known_on amount"
                + (" category_ref" if adjustment else ""),
            )
            record(item)
            _check(
                start <= _day(item["date"]) <= end and item["date"] <= item["known_on"],
                "Outside cash period",
            )
            value = number(item["amount"], signed=not adjustment)
            if adjustment:
                key = item["category_ref"]
                _check(
                    key in rules and value <= limits[key],
                    "Not permitted or cumulative cap exceeded",
                )
                limits[key] -= value
                if rules[key]["direction"] == "subtract":
                    value = -value
                adjustments += value
            else:
                cash += value
            trail.append({**item, "signed_amount": exact(value)})

    balance = number(terms["opening_principal"])
    _check(balance > 0, "Positive opening principal required")
    due = {}
    service = Fraction(0)
    previous = None
    for row in _rows(case["schedule"]):
        _fields(row, "item_ref source_ref known_on due_date principal interest")
        record(row)
        day = _day(row["due_date"])
        _check(
            start <= day <= terms["maturity"] and (previous is None or previous < day),
            "One ordered row per due date",
        )
        previous = day
        principal, interest = number(row["principal"]), number(row["interest"])
        balance -= principal
        _check(balance >= 0 and principal + interest > 0, "Invalid amortisation")
        if day <= end:
            service += principal + interest
        due[row["item_ref"]] = {
            **row,
            "closing_principal": exact(balance),
            "payments": [],
            "remaining": [principal, interest],
        }
    _check(previous == terms["maturity"] and balance == 0, "Incomplete schedule")
    for row in _rows(case["payments"]):
        _fields(row, "item_ref source_ref known_on paid_on due_ref principal interest")
        record(row)
        _check(
            start <= _day(row["paid_on"]) <= row["known_on"] and row["due_ref"] in due,
            "Invalid payment",
        )
        bucket = due[row["due_ref"]]
        values = [number(row["principal"]), number(row["interest"])]
        _check(sum(values) > 0, "Empty payment")
        for i, value in enumerate(values):
            bucket["remaining"][i] -= value
            _check(bucket["remaining"][i] >= 0, "Payment exceeds scheduled component")
        bucket["payments"].append(row)
    for bucket in due.values():
        p, i = bucket.pop("remaining")
        bucket.update(
            unpaid_principal=exact(p),
            unpaid_interest=exact(i),
            past_due_as_of=exact(p + i if bucket["due_date"] < cutoff else Fraction(0)),
        )
    ratio = (cash + adjustments) / service if service else None
    margin = ratio - threshold if service else None
    return {
        "facility_ref": case["facility_ref"],
        "currency": case["currency"],
        "as_of": cutoff,
        "terms": terms,
        "cash_ledger": trail,
        "cash": exact(cash),
        "adjustments": exact(adjustments),
        "schedule": list(due.values()),
        "scheduled_service": exact(service),
        "dscr": exact(ratio),
        "headroom": exact(margin),
        "below_minimum": margin < 0 if service else None,
        "actual_breach": None,
        "source_verified": False,
    }


if __name__ == "__main__":
    json.dump(replay(json.load(sys.stdin)), sys.stdout, allow_nan=False)
