"""Retrospective WOART 2025-A count diagnostics. Never export borrower identifiers."""

import hashlib
import gzip
import json
import sys
from collections import Counter
from decimal import Decimal
from datetime import date
from pathlib import Path
import xml.etree.ElementTree as ET

import pyarrow.parquet as pq

HISTORY = "d4558be9a777d99badc5f9a9316249127c44ea67946a68413f42e8cbb7926702"
CERTIFICATES = "5c0e6c04a47e764bf3de694f8064eb7c47427cd8d8c86b572215a9e267766e4f"
METRICS = (
    "beginning_receivables_accounts",
    "principal_payments_accounts",
    "defaulted_receivables_accounts",
    "repurchased_receivables_accounts",
    "ending_pool_accounts",
)


def require(value):
    if not value:
        raise ValueError("WOART source, key or reconciliation mismatch")


def pinned(path, digest):
    with path.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == digest)


def cents(text):
    n = Decimal(text) * 100
    require(n.is_finite() and n == int(n))
    return int(n)


def extract(doc, day):
    panel = {}
    for _, node in ET.iterparse(doc, events=["end"]):
        if node.tag.split("}")[-1] != "assets":
            continue
        values = {}
        for child in node:
            name = child.tag.split("}")[-1]
            values.setdefault(name, []).append(child.text)
        if "assets" in values:
            require(len(values) == 1)
            continue

        def one(k):
            v = values.get(k, [])
            require(len(v) == 1 and v[0] and v[0].strip() == v[0])
            return v[0]

        key = one("assetTypeNumber"), one("assetNumber")
        require(
            key not in panel
            and one("reportingPeriodEndingDate") == day.strftime("%m-%d-%Y")
        )
        codes = tuple(values.get("zeroBalanceCode", []))
        require(all(c and c.strip() for c in codes))
        panel[key] = (
            cents(one("reportingPeriodBeginningLoanBalanceAmount")),
            cents(one("reportingPeriodActualEndBalanceAmount")),
            codes,
        )
        node.clear()
    require(panel)
    return panel


def compare_month(day, assets, issuer, following):
    opening, paid, default, bought, closing = issuer
    require(opening - paid - default - bought == closing and min(issuer) >= 0)
    counted = sum(end != 0 for _, end, _ in assets.values())
    candidates = {
        k
        for k, (start, end, codes) in assets.items()
        if start != 0 and end == 0 and not codes
    }
    events = None
    if following is not None:
        states = Counter()
        for k in candidates:
            if k not in following:
                states["missing"] += 1
                continue
            _, end, codes = following[k]
            if end != 0:
                states["nonzero"] += 1
            elif codes == ("1",):
                states["zero_code_1"] += 1
            elif codes:
                states["other_codes"] += 1
            else:
                states["zero_uncoded"] += 1
        events = dict(states)
    return dict(
        period=day,
        rows=len(assets),
        issuer_count=closing,
        nonzero=counted,
        negative=sum(end < 0 for _, end, _ in assets.values()),
        raw_delta=counted - closing,
        newly_zero_uncoded=len(candidates),
        hypothetical_delta=counted + len(candidates) - closing,
        following_month_states=events,
        retrospective_delta=(
            counted + events.get("zero_code_1", 0) - closing
            if events is not None
            else None
        ),
    )


def run(history, metrics):
    receipt = history / "acquisition-complete.json"
    pinned(receipt, HISTORY)
    pinned(metrics, CERTIFICATES)
    records = json.loads(receipt.read_bytes())["reports"]
    issuer = {}
    for r in pq.read_table(metrics).to_pylist():
        key = r["collection_end"], r["metric"]
        if key[1] not in METRICS:
            continue
        require(
            key not in issuer and r["status"] == "VALUE" and r["unit"] == "accounts"
        )
        issuer[key] = int(r["value"])
    require(len(records) == 20 and len(issuer) == 20 * len(METRICS))
    series = []
    prior = None
    for i, r in enumerate(records):
        day = date.fromisoformat(r["report_date"])
        require((day.year - 2025) * 12 + day.month == i + 1)
        item = r["xml"]
        path = history / item["file"]
        pinned(path, item["compressed_sha256"])
        with gzip.open(path) as f:
            require(
                hashlib.file_digest(f, "sha256").hexdigest()
                == item["uncompressed_sha256"]
            )
        with gzip.open(path) as f:
            current = extract(f, day)
        if prior:
            series.append(compare_month(*prior, current))
        prior = (
            day.isoformat(),
            current,
            [issuer[(day.isoformat(), name)] for name in METRICS],
        )
    series.append(compare_month(*prior, None))
    return dict(
        visibility="private",
        public_release_approved=False,
        causal_classification=False,
        source_sha256=HISTORY,
        metrics_sha256=CERTIFICATES,
        months=series,
        rows=sum(r["rows"] for r in series),
        original_matches=sum(r["raw_delta"] == 0 for r in series),
        hypothetical_matches=sum(r["hypothetical_delta"] == 0 for r in series),
        newly_broken_matches=sum(
            r["raw_delta"] == 0 and r["hypothetical_delta"] != 0 for r in series
        ),
        retrospective_matches=sum(r["retrospective_delta"] == 0 for r in series),
        retrospective_observed=sum(
            r["retrospective_delta"] is not None for r in series
        ),
        next_month_is_retrospective_only=True,
    )


if __name__ == "__main__":
    json.dump(run(Path(sys.argv[1]), Path(sys.argv[2])), sys.stdout, indent=2)
