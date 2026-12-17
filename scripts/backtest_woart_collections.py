"""Private gross principal and interest diagnostics for a pinned WOART panel."""

from __future__ import annotations

import gzip
import hashlib
import json
import sys
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

from scripts.audit_woart_uncoded_zero import HISTORY, cents, pinned, require

FIELDS = {
    "closing": "reportingPeriodActualEndBalanceAmount",
    "principal": "actualPrincipalCollectedAmount",
    "interest": "actualInterestCollectedAmount",
    "other": "actualOtherCollectedAmount",
    "paid": "totalActualAmountPaid",
}
FLOWS = ("principal", "interest")


def read_month(stream, day):
    keys = set()
    values = dict.fromkeys(FIELDS, 0)
    differences = 0
    for _, element in ET.iterparse(stream, events=["end"]):
        if element.tag.split("}")[-1] != "assets":
            continue
        fields = {}
        for node in element:
            name = node.tag.split("}")[-1]
            if name in FIELDS.values() or name in {
                "assetTypeNumber",
                "assetNumber",
                "reportingPeriodEndingDate",
            }:
                require(
                    name not in fields and node.text and node.text.strip() == node.text
                )
                fields[name] = node.text
        if not fields:
            require(
                len(element) and all(n.tag.split("}")[-1] == "assets" for n in element)
            )
            continue
        require(fields.get("reportingPeriodEndingDate") == day.strftime("%m-%d-%Y"))
        require(
            set(FIELDS.values()) <= fields.keys()
            and {"assetTypeNumber", "assetNumber"} <= fields.keys()
        )
        key = fields["assetTypeNumber"], fields["assetNumber"]
        require(key not in keys)
        keys.add(key)
        row = {k: cents(fields[v]) for k, v in FIELDS.items()}
        differences += row["paid"] != row["principal"] + row["interest"] + row["other"]
        for k in values:
            values[k] += row[k]
        element.clear()
    require(keys and values["closing"] > 0)
    return dict(
        period=day.isoformat(), rows=len(keys), split_differences=differences, **values
    )


def forecast(history, target):
    """Use six observable two-month pairs, never the unfiled prior month."""
    require(target.day == 1)
    known = [r for r in history if date.fromisoformat(r["filed"]) < target]
    require(len(known) >= 8)
    months = [date.fromisoformat(r["period"]) for r in known[-8:]]
    for lag, day in enumerate(reversed(months), 2):
        require((target.year - day.year) * 12 + target.month - day.month == lag)
        require((day + timedelta(days=1)).day == 1)
    for row, day in zip(known[-8:], months, strict=True):
        require(day < date.fromisoformat(row["filed"]) and row["closing"] > 0)
    exposure = sum(r["closing"] for r in known[-8:-2])
    return {
        "target": target.isoformat(),
        "last_period": known[-1]["period"],
        "latest_filing": max(r["filed"] for r in known[-8:]),
        "predicted": {
            k: round(
                Fraction(known[-1]["closing"] * sum(r[k] for r in known[-6:]), exposure)
            )
            for k in FLOWS
        },
        "last_observed": {k: known[-1][k] for k in FLOWS},
    }


def evaluate(months):
    require(len(months) == 20)
    for i, r in enumerate(months):
        day = date.fromisoformat(r["period"])
        require((day.year - 2025) * 12 + day.month == i + 1)
        require(
            (day + timedelta(days=1)).day == 1 and day < date.fromisoformat(r["filed"])
        )
    results = []
    for i in range(12, 20):
        row = forecast(months[:i], date(2026, i - 11, 1))
        row["actual"] = {k: months[i][k] for k in FLOWS}
        results.append(row)
    errors = {}
    for method in ("predicted", "last_observed"):
        errors[method] = {}
        for k in FLOWS:
            diffs = [r[method][k] - r["actual"][k] for r in results]
            denom = sum(abs(r["actual"][k]) for r in results)
            total = sum(map(abs, diffs))
            errors[method][k] = {
                "absolute_error_cents": total,
                "signed_error_cents": sum(diffs),
                "wape": total / denom if denom else None,
            }
    return {
        "months": results,
        "errors": errors,
        "rows": sum(r["rows"] for r in months),
        "split_differences": sum(r["split_differences"] for r in months),
        "visibility": "private",
        "public_release_approved": False,
        "units": "USD cents",
        "contractual_validation": False,
        "held_out_blind": False,
    }


def run(root):
    receipt = root / "acquisition-complete.json"
    pinned(receipt, HISTORY)
    months = []
    for report in json.loads(receipt.read_bytes())["reports"]:
        ref = report["xml"]
        path = root / ref["file"]
        pinned(path, ref["compressed_sha256"])
        with gzip.open(path) as stream:
            require(
                hashlib.file_digest(stream, "sha256").hexdigest()
                == ref["uncompressed_sha256"]
            )
        with gzip.open(path) as stream:
            row = read_month(stream, date.fromisoformat(report["report_date"]))
        months.append(dict(row, filed=report["filing_date"]))
    return dict(evaluate(months), source_sha256=HISTORY, observed=months)


if __name__ == "__main__":
    json.dump(run(Path(sys.argv[1])), sys.stdout, indent=2, allow_nan=False)
