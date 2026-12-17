"""FDIC certificate overlap bridge and fixed balance-sheet haircut, by quarter."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from .bank_panel import normalize, verify_acquisition
from .workspace import sha256


def population(rows, haircut_bps):
    if type(haircut_bps) is not int or not 0 <= haircut_bps <= 10000:
        raise ValueError(
            "An explicit integer asset haircut in basis points is required"
        )
    parents = {r["cert"]: r["consolidating_parent_cert"] for r in rows}
    if (
        not rows
        or len(parents) != len(rows)
        or len({r["report_date"] for r in rows}) != 1
    ):
        raise ValueError(
            "Expected one nonempty reporting date with unique certificates"
        )
    roots = []
    excluded = []
    uncertain = []
    for row in rows:
        node = row["cert"]
        visited = set()
        while node in parents and parents[node] is not None:
            if node in visited:
                raise ValueError("Circular CERTCONS chain")
            visited.add(node)
            if parents[node] == 0:
                if row["cert"] == node:
                    roots.append(row)
                else:
                    excluded.append(
                        {
                            "cert": row["cert"],
                            "parent": parents[row["cert"]],
                            "root": node,
                        }
                    )
                break
            node = parents[node]
        else:
            uncertain.append({"cert": row["cert"], "unresolved_at": node})
    assets = "assets_usd_thousands"
    equity = "equity_usd_thousands"

    def total(records, field):
        if not records or any(x[field] is None for x in records):
            return None
        return str(sum(x[field] for x in records))

    valid = [
        x
        for x in roots
        if x[assets] is not None and x[assets] > 0 and x[equity] is not None
    ]
    missing = []
    for x in roots:
        reasons = []
        if x[assets] is None:
            reasons.append("missing_assets")
        elif x[assets] <= 0:
            reasons.append("nonpositive_assets")
        if x[equity] is None:
            reasons.append("missing_equity")
        if reasons:
            missing.append({"cert": x["cert"], "reasons": reasons})
    losses = [Decimal(x[assets]) * haircut_bps / 10000 for x in valid]
    post = [x[equity] - loss for x, loss in zip(valid, losses, strict=True)]
    stress = None
    if valid:
        stress = {
            "matched_assets": total(valid, assets),
            "matched_equity": total(valid, equity),
            "assumed_loss": str(sum(losses)),
            "post_equity": str(sum(post)),
            "negative_equity_before": sum(x[equity] < 0 for x in valid),
            "negative_equity_after": sum(x < 0 for x in post),
            "newly_negative": sum(
                r[equity] >= 0 and v < 0 for r, v in zip(valid, post, strict=True)
            ),
        }
    return {
        "reported": len(rows),
        "reported_assets": total(rows, assets),
        "roots": len(roots),
        "root_assets": total(roots, assets),
        "root_equity": total(roots, equity),
        "excluded_subsidiaries": excluded,
        "unresolved": uncertain,
        "matched": len(valid),
        "unmatched_roots": missing,
        "excluded_from_sensitivity": len(rows) - len(valid),
        "complete_root_coverage": not uncertain and len(valid) == len(roots),
        "haircut_bps": haircut_bps,
        "matched_sensitivity": stress,
    }


def instant(value):
    ts = datetime.fromisoformat(value)
    if ts.utcoffset() is None:
        raise ValueError("Explicit time zone required")
    return ts.astimezone(timezone.utc)


def report(root, acquisition_id, as_of, haircut_bps):
    folder, receipt = verify_acquisition(root, acquisition_id)
    cutoff = instant(as_of)
    complete = instant(receipt["completed_at"])
    if complete > cutoff:
        raise ValueError("Acquisition not complete at requested cutoff")
    output = []
    previous = None
    for item in receipt["quarters"]:
        day = item["report_date"]
        retrieved = instant(item["retrieved_at"])
        lag = (retrieved.date() - datetime.strptime(day, "%Y%m%d").date()).days
        if lag < 0 or retrieved > complete:
            raise ValueError("Impossible retrieval chronology")
        data = (folder / item["file"]).read_bytes()
        rows = normalize(json.loads(data, parse_float=Decimal), day)
        if len(rows) != item["rows"]:
            raise ValueError("Quarter denominator changed")
        current = {x["cert"]: x["consolidating_parent_cert"] for x in rows}
        bridge = None
        if previous is not None:
            shared = current.keys() & previous.keys()
            bridge = {
                "continuing": len(shared),
                "entered": len(current) - len(shared),
                "left": len(previous) - len(shared),
                "unknown_link_comparisons": sum(
                    None in (previous[c], current[c]) for c in shared
                ),
                "changed_links": [
                    {"cert": c, "prior": previous[c], "current": current[c]}
                    for c in sorted(shared)
                    if None not in (previous[c], current[c])
                    and previous[c] != current[c]
                ],
            }
        previous = current
        output.append(
            dict(
                report_date=day,
                certificate_bridge=bridge,
                observed_at=item["retrieved_at"],
                retrieval_lag_days=lag,
                published_at=None,
                source_sha256=item["sha256"],
                **population(rows, haircut_bps),
            )
        )
    return {
        "acquisition_id": acquisition_id,
        "as_of": cutoff.isoformat(),
        "acquisition_sha256": sha256(folder / "acquisition-complete.json"),
        "method_sha256": sha256(Path(__file__)),
        "units": "USD thousands",
        "scope": "CERTCONS roots within each reported quarter",
        "scenario": "Assumed asset write-down reduces book equity dollar for dollar. No tax or liability response.",
        "publication_history_verified": False,
        "model_qualified": False,
        "public_release_approved": False,
        "quarters": output,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("acquisition_id")
    p.add_argument("--as-of", required=True)
    p.add_argument("--haircut-bps", type=int, required=True)
    print(json.dumps(report(**vars(p.parse_args())), allow_nan=False))
