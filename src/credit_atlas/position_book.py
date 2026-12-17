"""Private USD bond scenarios. Each source holding may appear exactly once."""

import csv
import io
import hashlib
import json
import math
import re
import sys
from decimal import Decimal

from .dated_bond import _date, price_dated


def parse_book(raw):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Repeated JSON field")
        return obj

    return json.loads(raw, object_pairs_hook=unique)


def _fields(obj, keys):
    if not isinstance(obj, dict) or set(obj) != set(keys.split()):
        raise ValueError("Expected fields: " + keys)


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(
        "[A-Z0-9][A-Z0-9_-]{0,47}", value
    ):
        raise ValueError("Use uppercase canonical identifiers")
    return value


def _rows(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
        raise ValueError("Require 1 to 100 entries")
    return rows


def _decimal(x, places):
    if (
        isinstance(x, bool)
        or not isinstance(x, (int, float, str))
        or not re.fullmatch(r"-?[0-9]{1,13}(?:\.[0-9]{1," + str(places) + "})?", str(x))
    ):
        raise ValueError("Expected plain decimal within supported precision")
    return Decimal(str(x))


def _summary(rows):
    return dict(
        gross_face_usd=math.fsum(abs(p["face_usd"]) for p in rows),
        net_face_usd=math.fsum(p["face_usd"] for p in rows),
        gross_dirty_usd=math.fsum(abs(p["dirty_usd"]) for p in rows),
        **{
            key: math.fsum(p[key] for p in rows)
            for key in ("clean_usd", "dirty_usd", "accrued_usd", "yield_dv01_usd")
        },
    )


def reconcile_statement(text, book):
    """Match signed cents to a separately supplied whole-book custody extract."""
    if text is None:
        return {"status": "not_supplied", "ownership_verified": False}
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Empty statement")
    source = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        if next(source, None) != [
            "as_of",
            "settlement",
            "currency",
            "holding_id",
            "security_id",
            "signed_face_usd",
        ]:
            raise ValueError("Statement columns")
        observed = {}
        for row in source:
            if len(row) != 6 or row[:3] != [
                book["as_of"],
                book["settlement"],
                book["currency"],
            ]:
                raise ValueError("Statement scope")
            key = _id(row[3])
            if key in observed:
                raise ValueError("Repeated statement lot")
            observed[key] = (_id(row[4]), _decimal(row[5], 2))
    except csv.Error as exc:
        raise ValueError("Malformed statement") from exc
    expected = {
        h["holding_id"]: (
            h["security_id"],
            _decimal(h["face_usd"], 2) * (1 if h["side"] == "long" else -1),
        )
        for h in book["holdings"]
    }
    if expected != observed or len(expected) != len(book["holdings"]):
        raise ValueError("Statement lot, security or signed amount mismatch")
    return dict(
        status="matched_supplied_rows",
        holding_count=len(expected),
        sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        ownership_verified=False,
    )


def compare(book, market=None, *, statement=None):
    _fields(book, "as_of settlement currency securities holdings shocks_bps")
    as_of = book["as_of"]
    if book["currency"] != "USD" or _date(as_of) > _date(book["settlement"]):
        raise ValueError("Require USD and trade date through settlement")
    shocks = book["shocks_bps"]
    if (
        not isinstance(shocks, list)
        or not 1 <= len(shocks) <= 15
        or any(type(x) is not int or not 0 < abs(x) <= 2000 for x in shocks)
        or len(set(shocks)) != len(shocks)
    ):
        raise ValueError("Use distinct nonzero integer shocks up to 2000 bp")
    terms = {}
    for s in _rows(book["securities"]):
        _fields(
            s,
            "security_id issuer_id kind maturity coupon_percent frequency yield_percent",
        )
        sid = _id(s["security_id"])
        _id(s["issuer_id"])
        if sid in terms or s["kind"] not in ("fixed_bullet", "zero_coupon"):
            raise ValueError("Duplicate instrument or unsupported cash flows")
        coupon = _decimal(s["coupon_percent"], 8)
        if (coupon == 0) != (s["kind"] == "zero_coupon") or type(
            s["frequency"]
        ) is not int:
            raise ValueError("Inconsistent coupon or frequency")
        _decimal(s["yield_percent"], 8)
        terms[sid] = s
    used = set()
    positions = []
    for h in _rows(book["holdings"]):
        _fields(h, "holding_id security_id side face_usd")
        key = _id(h["holding_id"])
        sid = _id(h["security_id"])
        if key in used or sid not in terms or h["side"] not in ("long", "short"):
            raise ValueError(
                "Duplicate source holding, unknown security or invalid side"
            )
        used.add(key)
        face = _decimal(h["face_usd"], 2)
        s = terms[sid]
        args = {
            k: s[k]
            for k in ("maturity", "coupon_percent", "yield_percent", "frequency")
        }
        args.update(trade=as_of, settlement=book["settlement"], face_usd=str(face))
        base = price_dated(args)
        sign = 1 if h["side"] == "long" else -1
        scenarios = []
        for bp in sorted(shocks):
            rate = Decimal(str(args["yield_percent"])) + Decimal(bp) / 100
            new = price_dated(dict(args, yield_percent=str(rate)))
            scenarios.append(
                dict(
                    shock_bps=bp,
                    yield_percent=str(rate),
                    dirty_usd=sign * new["dirty_usd"],
                    change_usd=sign * (new["dirty_usd"] - base["dirty_usd"]),
                )
            )
        positions.append(
            dict(
                holding_id=key,
                security_id=sid,
                issuer_id=s["issuer_id"],
                side=h["side"],
                face_usd=sign * float(face),
                scenarios=scenarios,
                **{
                    k: sign * base[k]
                    for k in ("clean_usd", "dirty_usd", "accrued_usd", "yield_dv01_usd")
                },
                cashflows=[
                    dict(
                        date=r["date"],
                        cash_usd=sign * r["cash_usd"],
                        pv_usd=sign * r["pv_usd"],
                    )
                    for r in base["schedule"]
                ],
            )
        )
    if set(terms) != {p["security_id"] for p in positions}:
        raise ValueError("Unmapped securities")
    positions.sort(key=lambda p: p["holding_id"])

    def totals(rows):
        return dict(
            **_summary(rows),
            scenarios=[
                dict(
                    shock_bps=bp,
                    **{
                        field: math.fsum(p["scenarios"][i][field] for p in rows)
                        for field in ("dirty_usd", "change_usd")
                    },
                )
                for i, bp in enumerate(sorted(shocks))
            ],
        )

    context = None
    if market is not None:
        service, view = market
        context = service.daily(view, {"view_id": view, "from": as_of, "to": as_of})
    return dict(
        visibility="private",
        public_release_approved=False,
        market_calibrated=False,
        source_market_series_used_for_pricing=False,
        market_context=context,
        statement=reconcile_statement(statement, book),
        mode="declared_usd_bond_positions",
        as_of=as_of,
        settlement=book["settlement"],
        currency="USD",
        securities=terms,
        positions=positions,
        portfolio=totals(positions),
        issuers={
            issuer: totals([p for p in positions if p["issuer_id"] == issuer])
            for issuer in sorted({p["issuer_id"] for p in positions})
        },
        convention="Regular unadjusted maturity-anchored periods. Flat assumed nominal yield at stated frequency. Actual/Actual coupon fraction.",
        limitations="Hypothetical direct holdings only. Source identity and ownership require independent verification. Issuer and portfolio totals are alternative views.",
    )


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--statement", type=Path)
    args = parser.parse_args()
    statement = args.statement.read_bytes().decode("utf-8") if args.statement else None
    print(
        json.dumps(
            compare(parse_book(sys.stdin.read()), statement=statement),
            indent=2,
            allow_nan=False,
        )
    )
