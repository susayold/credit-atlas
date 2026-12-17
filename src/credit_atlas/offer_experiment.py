"""Bounded private offer experiment. Each input represents one declared offer."""

from decimal import Decimal, localcontext
import json
import sys
from .affordability import assess, number, ID


def _amount(value):
    q = number(value)
    return Decimal(q.numerator) / Decimal(q.denominator)


def _rate(value):
    r = _amount(value)
    if r > 1:
        raise ValueError("Fractions must be within [0,1]")
    return r


def compare(payload):
    with localcontext() as ctx:
        ctx.prec = 48
        return _compare(payload)


def _compare(payload):
    if not isinstance(payload, dict) or set(payload) != {
        "affordability",
        "principal",
        "term_months",
        "offers",
        "target",
    }:
        raise ValueError("Closed offer schema required")
    base = payload["affordability"]
    if not isinstance(base, dict) or base.get("proposed_payments") != []:
        raise ValueError("Supply existing obligations without a proposed instalment")
    term = payload["term_months"]
    amount = _amount(payload["principal"])
    if type(term) is not int or not 1 <= term <= 360 or amount <= 0:
        raise ValueError("Invalid loan term or principal")
    if payload["target"] != "first_default_over_contract_term":
        raise ValueError("Risk target mismatch")
    offers = payload["offers"]
    if not isinstance(offers, list) or not 1 <= len(offers) <= 100:
        raise ValueError("One to 100 offers required")
    output = []
    seen = set()
    for o in offers:
        keys = {
            "ref",
            "annual_rate",
            "monthly_fee",
            "term_pd",
            "lgd",
            "funding_rate",
            "capital_rate",
            "servicing_cost_monthly",
            "take_up",
            "risk_term_months",
            "evidence_ref",
        }
        if not isinstance(o, dict) or set(o) != keys:
            raise ValueError("Explicit economics, take-up and target horizon required")
        if type(o["risk_term_months"]) is not int or o["risk_term_months"] != term:
            raise ValueError("PD horizon mismatch")
        for k in ("ref", "evidence_ref"):
            if not isinstance(o[k], str) or not ID.fullmatch(o[k]):
                raise ValueError("Private offer and assumption references required")
        if o["ref"] in seen:
            raise ValueError("Duplicate offer")
        seen.add(o["ref"])
        rate = _rate(o["annual_rate"]) / 12
        fee = _amount(o["monthly_fee"])
        payment = (
            amount / term if rate == 0 else amount * rate / (1 - (1 + rate) ** (-term))
        )
        # Round the affordability charge upward to the supported input precision.
        burden = (payment + fee).quantize(Decimal(".000001"), rounding="ROUND_CEILING")
        assessment = assess(
            base
            | {
                "proposed_payments": [
                    dict(
                        ref=o["ref"],
                        amount=format(burden, "f"),
                        period="monthly",
                        evidence_ref=o["evidence_ref"],
                        valid_through=None,
                    )
                ]
            }
        )
        hazard = 1 - (1 - _rate(o["term_pd"])) ** (Decimal(1) / term)
        lgd = _rate(o["lgd"])
        funding = _rate(o["funding_rate"]) / 12
        capital = _rate(o["capital_rate"]) / 12
        service = _amount(o["servicing_cost_monthly"])
        takeup = _rate(o["take_up"])
        balance = amount
        survival = Decimal(1)
        total = Decimal(0)
        loss = Decimal(0)
        schedule = []
        for i in range(1, term + 1):
            default = survival * hazard
            surviving = survival - default
            interest = balance * rate
            expected_loss = default * balance * lgd
            costs = survival * (balance * (funding + capital) + service)
            income = surviving * (interest + fee)
            net = income - costs - expected_loss
            closing = balance + interest - payment
            if i == term:
                if abs(closing) > Decimal(".000001"):
                    raise ValueError("Unreconciled amortisation")
                closing = Decimal(0)
            schedule.append(
                dict(
                    month=i,
                    opening_balance=str(balance),
                    closing_balance=str(closing),
                    default_mass=str(default),
                    expected_loss=str(expected_loss),
                    costs=str(costs),
                    income=str(income),
                    margin=str(net),
                )
            )
            balance = closing
            survival = surviving
            loss += expected_loss
            total += net
        output.append(
            dict(
                ref=o["ref"],
                assumptions=o,
                monthly_payment_with_fee=str(burden),
                affordability=assessment["baseline"],
                stress=assessment["stress"],
                expected_loss=str(loss),
                margin_if_booked=str(total),
                margin_per_offer=str(total * takeup),
                schedule=schedule,
            )
        )
    return dict(
        case_ref=base["case_ref"],
        currency=base["currency"],
        as_of=base["as_of"],
        offers=output,
        visibility="private",
        credit_decision=None,
        optimal_price=None,
        public_release_approved=False,
        verified_income=False,
        limitations=[
            "Declared inputs only",
            "Constant monthly hazard, default before payment",
            "Undiscounted margin, no prepayment or recovery timing",
            "No causal take-up estimate",
        ],
    )


if __name__ == "__main__":
    print(json.dumps(compare(json.load(sys.stdin)), allow_nan=False))
