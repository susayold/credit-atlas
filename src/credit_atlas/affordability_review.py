"""Private reconciliation of declared cash flows to a separately pinned review register."""

import hashlib
import json
from datetime import date

from .affordability import FACTORS, GROUPS, ID, assess, number

CONTEXT = ("case_ref", "scope", "scope_ref", "members", "as_of", "currency")
COSTS = {"recurring_expenses", "debt_payments", "proposed_payments"}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _object(pairs):
    result = dict(pairs)
    _require(len(pairs) == len(result), "duplicate review field")
    return result


def _ref(value):
    _require(isinstance(value, str) and ID.fullmatch(value), "invalid review reference")
    return value.casefold()


def _day(value):
    _require(isinstance(value, str), "missing evidence date")
    return date.fromisoformat(value)


def reconcile(payload, register_bytes, pinned_sha256, documents):
    """Caller supplies a trusted, independent digest and a private mapping of refs to bytes."""
    result = assess(payload)
    _require(
        isinstance(register_bytes, bytes)
        and hashlib.sha256(register_bytes).hexdigest() == pinned_sha256,
        "review digest mismatch",
    )
    review = json.loads(register_bytes, object_pairs_hook=_object)
    _require(
        type(review) is dict
        and set(review)
        == {
            "context",
            "prepared_by",
            "reviewed_by",
            "reviewed_on",
            "groups",
            "documents",
        },
        "invalid review schema",
    )
    ctx = {key: payload[key] for key in CONTEXT}
    _require(
        review["context"] == ctx and type(review["context"]["members"]) is int,
        "scope mismatch",
    )
    _require(
        _ref(review["prepared_by"]) != _ref(review["reviewed_by"]),
        "independent review required",
    )
    as_of = _day(ctx["as_of"])
    reviewed = _day(review["reviewed_on"])
    _require(reviewed <= as_of, "future review")
    files = review["documents"]
    _require(
        type(files) is dict and files and set(files) == set(documents),
        "document inventory mismatch",
    )
    hashes = {}
    for key, source in files.items():
        _ref(key)
        _require(
            type(source) is dict
            and set(source) == {"sha256", "available_on", "valid_through"},
            "invalid document metadata",
        )
        _require(
            _day(source["available_on"])
            <= reviewed
            <= as_of
            <= _day(source["valid_through"]),
            "document outside review window",
        )
        raw = documents[key]
        _require(
            isinstance(raw, bytes)
            and raw
            and hashlib.sha256(raw).hexdigest() == source["sha256"],
            "document digest mismatch",
        )
        hashes[key] = source["sha256"]
    groups = review["groups"]
    _require(
        type(groups) is dict and set(groups) == set(GROUPS), "incomplete review groups"
    )
    physical = set()
    economic = set()
    obligation_groups = {}
    used = set()
    counts = {}
    for group in GROUPS:
        record = groups[group]
        _require(
            type(record) is dict
            and set(record) == {"complete", "coverage_document", "lines"}
            and record["complete"] is True
            and payload["coverage"][group]
            and not result["groups"][group]["issues"],
            "incomplete or unusable group",
        )
        evidence = record["coverage_document"]
        _ref(evidence)
        _require(evidence in files, "missing coverage document")
        used.add(evidence)
        lines = record["lines"]
        expected = {item["ref"]: item for item in payload[group]}
        _require(
            type(lines) is dict and set(lines) == set(expected), "review line mismatch"
        )
        counts[group] = len(lines)
        for ref, item in expected.items():
            line = lines[ref]
            _require(
                type(line) is dict
                and set(line)
                == {
                    "cashflow_id",
                    "locator",
                    "amount",
                    "period",
                    "evidence_ref",
                    "valid_through",
                }
                and all(
                    line[k] == item[k]
                    for k in ("amount", "period", "evidence_ref", "valid_through")
                ),
                "declaration differs from reviewed line",
            )
            key = item["evidence_ref"]
            _ref(key)
            _require(
                key in files
                and as_of
                <= _day(item["valid_through"])
                <= _day(files[key]["valid_through"]),
                "missing or expired line evidence",
            )
            used.add(key)
            # A locator is one field, not an entire payslip or statement.
            source_cell = (hashes[key], _ref(line["locator"]))
            scope = "obligation" if group in COSTS else group
            flow = (scope, _ref(line["cashflow_id"]))
            _require(source_cell not in physical, "reused document field")
            _require(flow not in economic, "duplicate economic flow")
            physical.add(source_cell)
            economic.add(flow)
            if group in COSTS:
                monthly = number(item["amount"]) * FACTORS[item["period"]]
                if monthly > 0:
                    obligation_groups.setdefault(monthly, []).append(
                        {"group": group, "ref": ref, "document": key}
                    )
    _require(used == set(files), "unlinked document")
    # Equal monthly amounts are a review cue only. Never deduct a line automatically.
    candidates = [
        lines
        for lines in obligation_groups.values()
        if len({hashes[line["document"]] for line in lines}) > 1
    ]
    return {
        "visibility": "private",
        "status": "REGISTER_MATCHED",
        "cross_document_amount_matches": candidates,
        "overlap_review_required": bool(candidates),
        "obligation_uniqueness_verified": False,
        "review_sha256": pinned_sha256,
        "matched_lines": counts,
        "unique_documents": len(set(hashes.values())),
        "reviewer_identity_authenticated": False,
        "source_contents_verified": False,
        "assessment": result,
    }
