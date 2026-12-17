"""Public, contract-aware ABS exception surveillance release."""
from __future__ import annotations

import csv
from decimal import Decimal
import hashlib
import json
import re
from pathlib import Path


CONTRACTS_FILE = "docs/data/abs-surveillance-contracts-2026-10-17.json"
CSV_FILE = "docs/data/abs-surveillance-exceptions-103-periods.csv"
RECEIPT_FILE = "docs/data/abs-surveillance-exceptions-103-periods-receipt.json"
EXPECTED_RELEASE = "abs-surveillance-2026-10-17"
EXPECTED_PERIODS = 103


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _matches_release_text(path: Path, expected: str) -> bool:
    """Verify exact bytes or recover a uniform CRLF original from a Git LF checkout."""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() == expected:
        return True
    if b"\r" in raw or b"\n" not in raw or b"\0" in raw:
        return False
    return hashlib.sha256(raw.replace(b"\n", b"\r\n")).hexdigest() == expected


def _within(root: Path, relative: str) -> Path:
    base = root.resolve()
    path = (base / relative).resolve()
    if not path.is_relative_to(base):
        raise ValueError("ABS surveillance release path escaped its public root")
    return path


def report(root: Path, query: dict | None = None) -> dict:
    """Read and integrity-check the public aggregate release; reject filters for now."""
    if query:
        raise ValueError("ABS surveillance release accepts no filters")
    result, _ = _validated_release(root)
    return result


def _validated_release(root: Path) -> tuple[dict, list[dict[str, str]]]:
    root = Path(root).resolve()
    contracts_path = _within(root, CONTRACTS_FILE)
    csv_path = _within(root, CSV_FILE)
    receipt_path = _within(root, RECEIPT_FILE)
    contracts_doc = _read_json(contracts_path)
    receipt = _read_json(receipt_path)
    if contracts_doc.get("release_id") != EXPECTED_RELEASE or receipt.get("release_id") != EXPECTED_RELEASE:
        raise ValueError("Unexpected ABS surveillance release identifier")
    if receipt.get("status") != "PASS" or not _matches_release_text(contracts_path, receipt.get("contracts_sha256")):
        raise ValueError("ABS surveillance contract receipt failed integrity check")
    if not _matches_release_text(csv_path, receipt.get("csv_sha256")):
        raise ValueError("ABS surveillance ledger receipt failed integrity check")
    if receipt.get("loan_level_rows_published") is not False or receipt.get("forecast_or_imputation_used") is not False:
        raise ValueError("ABS surveillance release visibility/method controls changed")

    for deal_id, source in receipt.get("source_receipts", {}).items():
        source_path = _within(root, "docs/data/" + source["source_csv"])
        source_receipt_path = _within(root, "docs/data/" + source["source_receipt"])
        if not _matches_release_text(source_path, source.get("source_csv_sha256")):
            raise ValueError(f"ABS surveillance source CSV changed for {deal_id}")
        if not _matches_release_text(source_receipt_path, source.get("source_receipt_sha256")):
            raise ValueError(f"ABS surveillance source receipt changed for {deal_id}")

    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != EXPECTED_PERIODS or receipt.get("period_count") != EXPECTED_PERIODS:
        raise ValueError("ABS surveillance period count changed")
    keys = [(row["contract_id"], row["report_date"]) for row in rows]
    if len(set(keys)) != len(keys):
        raise ValueError("ABS surveillance ledger contains duplicate contract/report-date keys")
    if any(row["root_cause_resolved"] != "No" for row in rows):
        raise ValueError("ABS surveillance root-cause state changed without review")

    contracts_by_id = {contract["contract_id"]: contract for contract in contracts_doc["contracts"]}
    if set(row["contract_id"] for row in rows) != set(contracts_by_id):
        raise ValueError("ABS surveillance ledger/contract coverage mismatch")

    deal_summaries = []
    safe_contracts = []
    for contract in contracts_doc["contracts"]:
        selected = [row for row in rows if row["contract_id"] == contract["contract_id"]]
        if len(selected) != contract["expected_period_count"]:
            raise ValueError(f"ABS surveillance expected period count changed for {contract['deal_id']}")
        deltas = [Decimal(row["recovery_delta_asset_minus_certificate_usd"]) for row in selected]
        summary = {
            "contract_id": contract["contract_id"],
            "deal_id": contract["deal_id"],
            "trust_name": contract["trust_name"],
            "issuer_family": contract["issuer_family"],
            "period_count": len(selected),
            "report_start": min(row["report_date"] for row in selected),
            "report_end": max(row["report_date"] for row in selected),
            "recovery_comparator_id": contract["certificate_recovery_comparator_id"],
            "recovery_comparator_label": contract["certificate_recovery_comparator_label"],
            "recovery_comparator_definition": contract["certificate_recovery_definition"],
            "native_dpd_definition_id": contract["native_dpd_definition_id"],
            "native_dpd_definition": contract["native_dpd_definition"],
            "recovery_tie_periods": sum(row["recovery_tie_status"] == "TIED" for row in selected),
            "recovery_exception_periods": sum(row["recovery_tie_status"] == "UNRESOLVED" for row in selected),
            "recovery_residual_total_usd_within_contract_only": format(sum(deltas, Decimal("0")), "f"),
            "exception_periods": sum(row["exception_status"] == "UNRESOLVED" for row in selected),
            "exception_category_counts": _category_counts(selected),
        }
        expected_summary = next((x for x in receipt["deal_contract_summaries"] if x["contract_id"] == contract["contract_id"]), None)
        if not expected_summary:
            raise ValueError(f"ABS surveillance summary receipt missing for {contract['deal_id']}")
        for field in ("period_count", "recovery_tie_periods", "recovery_exception_periods", "exception_periods"):
            if summary[field] != expected_summary[field]:
                raise ValueError(f"ABS surveillance summary count changed for {contract['deal_id']}: {field}")
        if summary["recovery_residual_total_usd_within_contract_only"] != expected_summary["recovery_residual_total_usd_within_contract_only"]:
            raise ValueError(f"ABS surveillance residual changed for {contract['deal_id']}")
        deal_summaries.append(summary)
        safe_contracts.append({
            "contract_id": contract["contract_id"],
            "deal_id": contract["deal_id"],
            "trust_name": contract["trust_name"],
            "issuer_family": contract["issuer_family"],
            "certificate_recovery_comparator_id": contract["certificate_recovery_comparator_id"],
            "certificate_recovery_comparator_label": contract["certificate_recovery_comparator_label"],
            "certificate_recovery_definition": contract["certificate_recovery_definition"],
            "native_dpd_definition_id": contract["native_dpd_definition_id"],
            "native_dpd_definition": contract["native_dpd_definition"],
            "evidence_note": contract["evidence_note"],
        })

    exceptions = [row for row in rows if row["exception_status"] == "UNRESOLVED"]
    recovery_exceptions = [row for row in rows if row["recovery_tie_status"] == "UNRESOLVED"]
    return {
        "status": "PASS",
        "release_id": EXPECTED_RELEASE,
        "as_of": contracts_doc["as_of"],
        "row_grain": contracts_doc["row_grain"],
        "period_count": len(rows),
        "deal_count": len(safe_contracts),
        "deal_contracts": safe_contracts,
        "deal_summaries": deal_summaries,
        "exception_period_count": len(exceptions),
        "recovery_exception_period_count": len(recovery_exceptions),
        "cross_deal_recovery_residual_total": None,
        "cross_deal_residual_note": receipt["cross_deal_residual_note"],
        "analyst_finding": contracts_doc["analyst_finding"],
        "exceptions": exceptions,
        "recovery_exceptions": recovery_exceptions,
        "source_receipts": receipt["source_receipts"],
        "csv_sha256": receipt["csv_sha256"],
        "visibility": receipt["visibility"],
        "loan_level_rows_published": False,
        "forecast_or_imputation_used": False,
    }, rows


def _category_counts(rows: list[dict[str, str]]) -> dict[str, int]:
    categories = sorted({category for row in rows for category in row["exception_categories"].split(";") if category})
    return {category: sum(category in row["exception_categories"].split(";") for row in rows) for category in categories}


# Nonblank source fields indicate that a check was actually covered.
# In particular, Toyota blank DPD/charge-off fields are not passing checks.
CHECK_FIELDS = {
    "recovery_comparator_delta": "recovery_tie_status",
    "chargeoff_event_count": "chargeoff_count_tie",
    "chargeoff_amount": "chargeoff_amount_tie",
    "first_code4_event_count": "first_code4_count_tie",
    "first_code4_amount": "first_code4_amount_tie",
    "literal_dpd_bucket": "dpd_total_field_checks",
}
MONTH = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])")


def investigation_queue(root: Path, query: dict[str, str] | None = None) -> dict:
    """Draw a historical work queue from the unchanged, verified public release."""
    query = query or {}
    if set(query) - {"deal_id", "category", "from_month", "to_month"}:
        raise ValueError("Unknown ABS investigation filter")
    deal = query.get("deal_id", "all")
    category = query.get("category", "all")
    first = query.get("from_month", "")
    last = query.get("to_month", "")
    if category not in {"all", *CHECK_FIELDS}:
        raise ValueError("Unknown ABS exception category")
    if any(month and not MONTH.fullmatch(month) for month in (first, last)) or (
        first and last and first > last
    ):
        raise ValueError("Invalid ABS report month range")

    release, rows = _validated_release(root)
    deals = [contract["deal_id"] for contract in release["deal_contracts"]]
    if deal not in {"all", *deals}:
        raise ValueError("Unknown ABS deal")
    field = CHECK_FIELDS.get(category)

    def summarize(scope):
        observed = len(scope)
        checked = [row for row in scope if field is None or row[field]]
        matches = [
            row for row in checked
            if row["exception_status"] == "UNRESOLVED"
            and (category == "all" or category in row["exception_categories"].split(";"))
        ]
        return {
            "observed_periods": observed,
            "checked_periods": len(checked),
            "uncovered_periods": observed - len(checked),
            "unresolved_periods": len(matches),
        }, matches

    scope = [
        row for row in rows
        if (deal == "all" or row["deal_id"] == deal)
        and (not first or row["report_month"] >= first)
        and (not last or row["report_month"] <= last)
    ]
    counts, matches = summarize(scope)
    matches.sort(key=lambda row: row["deal_id"])
    matches.sort(key=lambda row: row["report_date"], reverse=True)
    by_deal = []
    for contract in release["deal_contracts"]:
        key = contract["deal_id"]
        if deal not in {"all", key}:
            continue
        per_deal, _ = summarize([row for row in scope if row["deal_id"] == key])
        by_deal.append({
            "deal_id": key,
            "recovery_comparator_id": contract["certificate_recovery_comparator_id"],
            "recovery_comparator_label": contract["certificate_recovery_comparator_label"],
            **per_deal,
        })
    return {
        "requirement": "P5.10",
        "scope": "historical_public_aggregate_investigation",
        "release_id": release["release_id"],
        "csv_sha256": release["csv_sha256"],
        "row_grain": release["row_grain"],
        "filters": {"deal_id": deal, "category": category, "from_month": first, "to_month": last},
        "options": {"deals": deals, "categories": list(CHECK_FIELDS)},
        "counts": counts,
        "by_deal": by_deal,
        "rows": matches,
        "cross_deal_recovery_residual_total": None,
        "live_monitoring_qualified": False,
        "amendment_detection_qualified": False,
        "review_ownership_qualified": False,
        "loan_level_rows_published": False,
    }
