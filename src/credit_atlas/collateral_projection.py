"""Forward-only USD collateral scenarios on declared level monthly periods."""

import calendar
import hashlib
import json
import sys
from collections import Counter
from datetime import date
import re


FLOW_KEYS = (
    "opening",
    "default",
    "scheduled",
    "interest",
    "prepayment",
    "closing",
    "recoverable",
    "loss",
    "recovery",
    "fee",
)


def fields(obj, required):
    if not isinstance(obj, dict) or set(obj) != set(required.split()):
        raise ValueError("Required fields: " + required)


def integer(x, high=10_000):
    if type(x) is not int or not 0 <= x <= high:
        raise ValueError("Expected nonnegative integer within range")
    return x


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(
        "[A-Z0-9][A-Z0-9_-]{0,63}", value
    ):
        raise ValueError("Invalid identifier")
    return value


def end(start, offset):
    year, month = divmod(start.year * 12 + start.month - 1 + offset, 12)
    return date(year, month + 1, calendar.monthrange(year, month + 1)[1]).isoformat()


def share(cents, n, d):
    """Round a nonnegative fraction to nearest cent, half up."""
    return (2 * cents * n + d) // (2 * d)


def validate(book):
    fields(book, "deal_id as_of currency assets assumptions")
    identifier(book["deal_id"])
    if not isinstance(book["as_of"], str):
        raise ValueError("ISO cutoff")
    start = date.fromisoformat(book["as_of"])
    if book["as_of"] != end(start, 0) or book["currency"] != "USD":
        raise ValueError("USD month-end cutoff required")
    a = book["assumptions"]
    fields(
        a,
        "monthly_default_bp monthly_prepay_bp recovery_bp recovery_lag_months annual_servicing_bp",
    )
    for k, v in a.items():
        integer(v, 120 if k == "recovery_lag_months" else 10000)
    assets = book["assets"]
    if not isinstance(assets, list) or not 1 <= len(assets) <= 1000:
        raise ValueError("Expected 1 to 1000 direct assets")
    seen = set()
    for asset in assets:
        fields(asset, "asset_id opening_cents rate_type schedule")
        name = identifier(asset["asset_id"])
        if name in seen:
            raise ValueError("Repeated collateral")
        seen.add(name)
        if asset["rate_type"] not in ("fixed", "declared_resets"):
            raise ValueError("Unknown rate type")
        contract = integer(asset["opening_cents"], 10**14)
        schedule = asset["schedule"]
        if not isinstance(schedule, list) or not 1 <= len(schedule) <= 360:
            raise ValueError("Require full remaining monthly schedule")
        for n, r in enumerate(schedule, 1):
            fields(r, "date principal_cents annual_rate_bp")
            if not contract or r["date"] != end(start, n):
                raise ValueError("Schedule gap, overlap or post-maturity payment")
            rate = integer(r["annual_rate_bp"])
            if asset["rate_type"] == "fixed" and rate != schedule[0]["annual_rate_bp"]:
                raise ValueError("Unexpected reset on fixed contract")
            contract -= integer(r["principal_cents"], contract)
        if contract:
            raise ValueError("Unscheduled terminal balance")
    return start, a


def project(book):
    start, a = validate(book)
    pool = {}
    detail = []
    for asset in sorted(book["assets"], key=lambda x: x["asset_id"]):
        balance = contract = asset["opening_cents"]
        pending = Counter()
        schedule = asset["schedule"]
        for n, r in enumerate(schedule, 1):
            default = share(balance, a["monthly_default_bp"], 10000)
            current = balance - default
            due = share(current, r["principal_cents"], contract)
            interest = share(current, r["annual_rate_bp"], 120000)
            prepay = share(current - due, a["monthly_prepay_bp"], 10000)
            closing = current - due - prepay
            recovery = share(default, a["recovery_bp"], 10000)
            if recovery:
                pending[n + a["recovery_lag_months"]] += recovery
            row = dict(
                opening=balance,
                default=default,
                scheduled=due,
                interest=interest,
                prepayment=prepay,
                closing=closing,
                recoverable=recovery,
                loss=default - recovery,
                recovery=pending.pop(n, 0),
                fee=share(balance, a["annual_servicing_bp"], 120000),
            )
            detail.append(dict(asset_id=asset["asset_id"], date=r["date"], **row))
            pool.setdefault(n, Counter()).update(row)
            balance = closing
            contract -= r["principal_cents"]
        if balance:
            raise ArithmeticError("Principal survived maturity")
        for n, value in sorted(pending.items()):
            detail.append(
                dict(
                    asset_id=asset["asset_id"],
                    date=end(start, n),
                    **{k: (value if k == "recovery" else 0) for k in FLOW_KEYS},
                )
            )
            pool.setdefault(n, Counter())["recovery"] += value
    previous = sum(x["opening_cents"] for x in book["assets"])
    carry = outstanding = 0
    months = []
    for n in range(1, max(pool) + 1):
        x = pool.get(n, Counter())
        if (
            previous != x["opening"]
            or previous
            != x["scheduled"] + x["prepayment"] + x["default"] + x["closing"]
        ):
            raise ArithmeticError("Principal bridge")
        previous = x["closing"]
        outstanding += x["recoverable"] - x["recovery"]
        gross = x["scheduled"] + x["prepayment"] + x["interest"] + x["recovery"]
        fee_due = x["fee"] + carry
        paid = min(gross, fee_due)
        carry = fee_due - paid
        months.append(
            dict(
                date=end(start, n),
                **{k: x[k] for k in FLOW_KEYS},
                pending_recovery=outstanding,
                gross_cash=gross,
                fee_paid=paid,
                unpaid_fee=carry,
                available=gross - paid,
            )
        )
    if previous or outstanding:
        raise ArithmeticError("Unsettled terminal balance")
    principal = sum(r["opening_cents"] for r in book["assets"])
    totals = {
        k: sum(r[k] for r in months)
        for k in (
            "scheduled",
            "prepayment",
            "default",
            "interest",
            "loss",
            "recovery",
            "fee",
            "fee_paid",
            "available",
        )
    }
    if (
        principal + totals["interest"]
        != totals["loss"] + totals["fee_paid"] + totals["available"]
        or totals["fee"] != totals["fee_paid"] + carry
    ):
        raise ArithmeticError("Lifetime reconciliation")
    canonical = json.dumps(book, sort_keys=True, separators=(",", ":")).encode()
    return dict(
        mode="declared_forward_scenario",
        private=True,
        calibrated=False,
        public_release_approved=False,
        deal_id=book["deal_id"],
        as_of=book["as_of"],
        input_sha256=hashlib.sha256(canonical).hexdigest(),
        unit="USD cents",
        assumptions=a,
        opening_principal=principal,
        periods=months,
        asset_flows=detail,
        totals=totals,
        terminal_unpaid_fee=carry,
        waterfall_transfer_authorized=False,
    )


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Repeated JSON field")
    return result


if __name__ == "__main__":
    json.dump(
        project(json.load(sys.stdin, object_pairs_hook=unique)), sys.stdout, indent=2
    )
