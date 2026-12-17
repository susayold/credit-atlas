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


def _single(case):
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


def _versions(case):
    """Prospective amendments replace only unpaid future schedule rows."""
    if not isinstance(case, dict) or "amendments" not in case:
        return _single(case)
    case = dict(case)
    changes = _rows(case.pop("amendments"))
    _check(1 <= len(changes) <= 100, "Require one to 100 amendments")
    _fields(
        case,
        "facility_ref currency as_of terms cash_flows adjustments schedule payments",
    )
    payments = _rows(case["payments"])
    base = _single(dict(case, payments=[]))
    terms = case["terms"]
    last = terms["period_start"]
    parent = terms["signed_ref"]
    docs = {parent}
    schedule = case["schedule"]
    refs = {r["item_ref"] for r in schedule}
    activated = {r["item_ref"]: last for r in schedule}
    ledger = []
    for change in changes:
        _fields(
            change,
            "signed_ref parent_ref clause_ref signed_on known_on effective maturity schedule",
        )
        effective = _day(change["effective"])
        _check(
            parent == change["parent_ref"] and change["signed_ref"] not in docs,
            "Broken amendment chain",
        )
        _check(
            last < effective <= min(terms["maturity"], case["as_of"])
            and last
            <= _day(change["signed_on"])
            <= _day(change["known_on"])
            <= effective,
            "Unsupported amendment dates",
        )
        _check(
            all(r["known_on"] <= change["known_on"] for r in schedule),
            "Prior schedule unavailable",
        )
        retained = [r for r in schedule if r["due_date"] < effective]
        replaced = schedule[len(retained) :]
        incoming = _rows(change["schedule"])
        _check(incoming, "Missing replacement schedule")
        for r in incoming:
            _fields(r, "item_ref source_ref known_on due_date principal interest")
            _check(
                r["item_ref"] not in refs
                and _day(r["due_date"]) >= effective
                and _day(r["known_on"]) == change["known_on"],
                "Conflicting replacement row",
            )
            refs.add(r["item_ref"])
            activated[r["item_ref"]] = effective
        schedule = retained + incoming
        terms = dict(terms, maturity=change["maturity"])
        revised = _single(dict(case, terms=terms, schedule=schedule, payments=[]))

        def total(rows, component):
            return sum((number(r[component]) for r in rows), Fraction(0))

        _check(
            total(replaced, "principal") == total(incoming, "principal"),
            "Principal change",
        )
        ledger.append(
            {
                **{k: v for k, v in change.items() if k != "schedule"},
                "replaced": replaced,
                "replacement": incoming,
                "rolled_principal": exact(total(replaced, "principal")),
                "interest_delta": exact(
                    total(incoming, "interest") - total(replaced, "interest")
                ),
                "scheduled_service": revised["scheduled_service"],
                "dscr": revised["dscr"],
            }
        )
        last = effective
        parent = change["signed_ref"]
        docs.add(parent)
    result = _single(dict(case, terms=terms, schedule=schedule))
    for payment in payments:
        _check(
            payment["item_ref"] not in refs
            and payment["paid_on"] >= activated[payment["due_ref"]],
            "Payment predates schedule version or reuses retired ID",
        )
    result.update(
        original_terms=case["terms"],
        original_service=base["scheduled_service"],
        original_dscr=base["dscr"],
        amendment_ledger=ledger,
        active_schedule_ref=parent,
    )
    return result


def replay(case):
    if not isinstance(case, dict) or "relief" not in case:
        return _versions(case)
    case = dict(case)
    relief = case.pop("relief")
    result = _versions(case)
    _fields(relief, "facility_ref covenant_ref test_date schedule_ref waiver cure")
    terms = case["terms"]
    test = terms["test_date"]
    cutoff = case["as_of"]
    _check(
        relief["facility_ref"] == case["facility_ref"]
        and relief["covenant_ref"] == terms["clause_ref"]
        and relief["test_date"] == test
        and relief["schedule_ref"]
        == result.get("active_schedule_ref", terms["signed_ref"]),
        "Relief scope mismatch",
    )
    _check(relief["waiver"] is not None or relief["cure"] is not None, "Empty relief")
    documents = {
        terms["signed_ref"],
        *(item["signed_ref"] for item in case.get("amendments", [])),
    }
    status = {}
    for name in ("waiver", "cure"):
        entry = relief[name]
        if entry is None:
            continue
        _fields(
            entry,
            "signed_ref clause_ref signed_on known_on effective through"
            + (" definition cap receipts" if name == "cure" else ""),
        )
        _check(entry["signed_ref"] not in documents, "Duplicate relief evidence")
        documents.add(entry["signed_ref"])
        _check(
            _day(entry["signed_on"]) <= _day(entry["known_on"]) <= cutoff
            and entry["signed_on"] <= _day(entry["effective"]) <= _day(entry["through"])
            and test <= entry["through"],
            "Relief timing",
        )
        status[name] = (
            "pending"
            if cutoff < entry["effective"]
            else "expired"
            if cutoff > entry["through"]
            else "in_window"
        )
    cure = relief["cure"]
    if cure is not None:
        _check(
            cure["definition"] == "post_test_cash_addition_to_cfads"
            and cure["effective"] > test,
            "Unsupported cure",
        )
        cap = number(cure["cap"])
        _check(cap > 0, "Positive cure cap required")
        used = {
            r["item_ref"]
            for group in ("cash_flows", "adjustments", "payments", "schedule")
            for r in case[group]
        }
        used.update(
            r["item_ref"]
            for change in case.get("amendments", [])
            for r in change["schedule"]
        )
        source_refs = {
            r["source_ref"]
            for group in ("cash_flows", "adjustments", "payments")
            for r in case[group]
        }
        added = Fraction(0)
        for receipt in _rows(cure["receipts"]):
            _fields(receipt, "item_ref source_ref received_on known_on amount")
            _check(
                receipt["item_ref"] not in used
                and receipt["source_ref"] not in source_refs,
                "Duplicate cure cash",
            )
            used.add(receipt["item_ref"])
            source_refs.add(receipt["source_ref"])
            _check(
                cure["effective"] <= _day(receipt["received_on"]) <= cure["through"]
                and receipt["received_on"] <= _day(receipt["known_on"]) <= cutoff,
                "Ineligible receipt date",
            )
            amount = number(receipt["amount"])
            _check(amount > 0 and added + amount <= cap, "Invalid or over-cap cure")
            added += amount

        def ratio(key):
            x = result[key]
            return Fraction(int(x["numerator"]), int(x["denominator"]))

        service = ratio("scheduled_service")
        hypothetical = (
            (ratio("cash") + ratio("adjustments") + added) / service
            if service
            else None
        )
        status.update(
            reported_cure_cash=exact(added),
            illustrative_dscr=exact(hypothetical),
            illustrative_headroom=exact(
                hypothetical - number(terms["minimum"]) if service else None
            ),
        )
    result.update(
        declared_relief=relief, relief_review=status, legal_effect_verified=False
    )
    return result


def _unique(pairs):
    values = dict(pairs)
    _check(len(values) == len(pairs), "Repeated JSON field")
    return values


if __name__ == "__main__":
    json.dump(
        replay(json.load(sys.stdin, object_pairs_hook=_unique)),
        sys.stdout,
        allow_nan=False,
    )
