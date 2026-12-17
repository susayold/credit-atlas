"""Offline P3.08 review of Apple notes issued on 9 November 2026."""

import argparse
from datetime import date
from decimal import Decimal
import json

ISSUE = "2026-11-09"
FY_FILED = "2026-11-03"
SEC = "https://www.sec.gov/Archives/edgar/data/320193/000114036126042798/"
FY_URL = "https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/aapl-20260926.htm"
# Certificate section, series ID, original face USD, stated maturity year,
# fixed annual coupon % (if any), compounded SOFR spread bp (if any).
TERMS = (
    (1, "2028-float", 500_000_000, 2028, None, 33),
    (2, "2029-float", 750_000_000, 2029, None, 45),
    (3, "2028-fixed", 1_000_000_000, 2028, "4.650", None),
    (4, "2029-fixed", 1_000_000_000, 2029, "4.750", None),
    (5, "2031-fixed", 1_000_000_000, 2031, "4.900", None),
    (6, "2033-fixed", 1_250_000_000, 2033, "5.100", None),
    (7, "2036-fixed", 2_000_000_000, 2036, "5.350", None),
)
SERIES = ("all", *(r[1] for r in TERMS))


def _iso(value):
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("Use YYYY-MM-DD dates")
    return value


def _money(value):
    return None if value is None else format(value.quantize(Decimal("0.01")), "f")


def _totals(rows):
    principal = sum(r["principal_usd"] for r in rows)
    interest = sum(
        (Decimal(r["interest_usd"]) for r in rows if r["interest_usd"] is not None),
        Decimal(0),
    )
    unknown = sum(r["interest_usd"] is None for r in rows)
    return {
        "rows": len(rows),
        "scheduled_principal_usd": principal,
        "known_fixed_interest_subtotal_usd": _money(interest),
        "unknown_floating_coupon_rows": unknown,
        "total_interest_usd": None if unknown else _money(interest),
        "total_cash_flow_usd": None if unknown else _money(interest + principal),
    }


def report(as_of, through, series="all"):
    cutoff, end = _iso(as_of), _iso(through)
    if end < cutoff or series not in SERIES:
        raise ValueError("Invalid date range or Apple note series")
    visible = ISSUE <= cutoff
    notes, cash = [], []
    for section, name, face, year, fixed_rate, spread in TERMS if visible else ():
        if series not in {"all", name}:
            continue
        maturity = f"{year}-11-09"
        fixed = fixed_rate is not None
        notes.append({
            "series": name,
            "certificate_section": section,
            "original_face_usd": face,
            "nominal_stated_maturity": maturity,
            "fixed_annual_coupon_percent": fixed_rate,
            "compounded_sofr_spread_bps": spread,
            "contract_day_count": "30/360" if fixed else "Actual/360",
            "issuer_callable_before_maturity": fixed,
            "initial_interest_determination_date": None if fixed else "2027-02-05",
        })
        months = (5, 11) if fixed else (2, 5, 8, 11)
        interest = Decimal(face) * Decimal(fixed_rate) / 200 if fixed else None
        for due_year in range(2027, year + 1):
            for month in months:
                due = f"{due_year}-{month:02d}-09"
                if not cutoff < due <= min(end, maturity):
                    continue
                at_maturity = due == maturity
                principal = face if at_maturity else 0
                cash.append({
                    "series": name, "nominal_coupon_date": due,
                    "adjusted_payment_date": None,
                    "payment_convention": "following" if fixed or at_maturity else "modified_following",
                    "principal_usd": principal, "interest_usd": _money(interest),
                    "cash_usd": _money(interest + principal) if fixed else None,
                    "interest_status": "REGULAR_FIXED_TERM" if fixed else "COMPOUNDED_SOFR_NOT_ASSUMED",
                })
    cash.sort(key=lambda r: (r["nominal_coupon_date"], r["series"]))
    annual = {}
    for row in cash:
        annual.setdefault(row["nominal_coupon_date"][:4], []).append(row)
    return {
        "requirement": "P3.08",
        "status": "ORIGINAL_ISSUE_SCENARIO" if visible else "NOT_YET_FILED",
        "as_of_date": cutoff, "through_nominal_date": end, "series_filter": series,
        "currency": "USD",
        "source": {
            "accession": "0001140361-26-042798",
            "earliest_event_date": "2026-11-05",
            "filing_and_close_date": ISSUE,
            "closing_8k": SEC + "ef20085077_8k.htm",
            "officer_certificate": SEC + "ef20085077_ex4-1.htm",
        } if visible else None,
        "prior_yend_disclosure": {
            "as_of": "2026-09-26", "filed_on": FY_FILED, "source": FY_URL,
            "principal_usd": 78_678_000_000, "carrying_amount_usd": 78_114_000_000,
            "source_locator": "Note 10 / Term Debt",
        } if cutoff >= FY_FILED else None,
        "original_face_usd": sum(r["original_face_usd"] for r in notes) if visible else None,
        "terms": notes,
        "cash_flow_rows": cash,
        "calendar_years": {year: _totals(rows) for year, rows in annual.items()},
        "selected_window": _totals(cash) if visible else None,
        "current_outstanding_usd": None,
        "actual_paid_qualified": False,
        "adjusted_calendar_qualified": False,
        "dscr_qualified": False,
        "limits": [
            "Original full face; assumes no early calls, default or additional issuance.",
            "Date-grained filing cutoff; not intraday availability. Nominal dates strictly after as-of, through inclusive.",
            "Floating coupon cash and exact settlement dates unavailable; no imputation.",
            "The separate fiscal year-end stock and later issuance do not determine current issuer debt.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", default=ISSUE)
    parser.add_argument("--through", default="2036-11-09")
    parser.add_argument("--series", default="all", choices=SERIES)
    args = parser.parse_args(argv)
    try:
        result = report(args.as_of, args.through, args.series)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
