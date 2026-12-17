"""Regular USD bullets with explicit settlement and optional dated discount factors."""

import calendar
import json
import math
import sys
from datetime import date
from decimal import Decimal

from .bond_scenario import _number, terms_from


def _date(value):
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("ISO dates required")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Noncanonical date")
    return parsed


def _coupon(maturity, months):
    year, month = divmod(maturity.year * 12 + maturity.month - 1 - months, 12)
    last = calendar.monthrange(year, month + 1)[1]
    eom = maturity.day == calendar.monthrange(maturity.year, maturity.month)[1]
    return date(year, month + 1, last if eom else min(maturity.day, last))


def price_dated(value):
    required = {
        "trade",
        "settlement",
        "maturity",
        "face_usd",
        "coupon_percent",
        "yield_percent",
        "frequency",
    }
    if not isinstance(value, dict) or set(value) not in (
        required,
        required | {"discount_factors"},
    ):
        raise ValueError("Unexpected dated bond terms")
    trade, settle, end = [_date(value[k]) for k in ("trade", "settlement", "maturity")]
    if not 1900 <= trade.year or not trade <= settle < end:
        raise ValueError("Require trade <= settlement < maturity")
    terms = terms_from(
        {
            k: value[k]
            for k in ("face_usd", "coupon_percent", "yield_percent", "frequency")
        }
        | {"years": 1}
    )
    freq = terms["frequency"]
    face = float(terms["face_usd"])
    coupon = face * float(terms["coupon_percent"]) / 100 / freq
    y = float(terms["yield_percent"]) / 100
    dates = []
    previous = end
    while previous > settle:
        dates.append(previous)
        if len(dates) > 60 * freq:
            raise ValueError("Maximum tenor is 60 years")
        previous = _coupon(end, len(dates) * 12 // freq)
    dates.reverse()
    elapsed = (settle - previous).days / (dates[0] - previous).days
    accrued = coupon * elapsed
    factors = value.get("discount_factors", {})
    if "discount_factors" in value and (
        not isinstance(factors, dict) or set(factors) != {d.isoformat() for d in dates}
    ):
        raise ValueError("One settlement discount factor per future payment required")
    rows = []
    for i, d in enumerate(dates, 1):
        n = i - elapsed
        cash = coupon + (face if d == end else 0)
        df = (1 + y / freq) ** (-n)
        curve = (
            float(
                _number(
                    factors[d.isoformat()], "factor", Decimal("1e-12"), Decimal("1e6")
                )
            )
            if factors
            else None
        )
        rows.append(
            dict(
                date=d.isoformat(),
                periods=n,
                cash_usd=cash,
                yield_df=df,
                pv_usd=cash * df,
                curve_df=curve,
                curve_pv_usd=cash * curve if curve is not None else None,
            )
        )
    dirty = math.fsum(r["pv_usd"] for r in rows)
    benchmark = math.fsum(r["curve_pv_usd"] for r in rows) if factors else None

    def reprice(shift):
        return math.fsum(
            r["cash_usd"] * (1 + (y + shift) / freq) ** (-r["periods"]) for r in rows
        )

    return dict(
        mode="dated_regular_bullet",
        terms=value,
        previous_coupon=previous.isoformat(),
        convention="Actual/Actual coupon fraction, maturity anchored EOM, unadjusted, no ex-coupon or stubs",
        schedule=rows,
        accrued_usd=accrued,
        clean_usd=dirty - accrued,
        dirty_usd=dirty,
        yield_dv01_usd=(reprice(-0.0001) - reprice(0.0001)) / 2,
        curve_dirty_usd=benchmark,
        curve_clean_usd=benchmark - accrued if factors else None,
        curve_minus_yield_usd=benchmark - dirty if factors else None,
        market_calibrated=False,
        public_release_approved=False,
    )


if __name__ == "__main__":
    print(json.dumps(price_dated(json.load(sys.stdin)), indent=2, allow_nan=False))
