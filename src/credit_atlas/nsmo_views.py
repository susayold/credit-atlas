"""Verified aggregate-only serving contract for the separate NSMO D02 case."""

from __future__ import annotations

import csv
import hashlib
import math
from collections import Counter
from pathlib import Path

from .drive_storage import RcloneDriveRoot
from .nsmo import _PERFORMANCE_CODES
from .workspace import contained, read_json, sha256


_ROOT = "data/private/mortgage/nsmo-2026-05-27"
_RECEIPTS = "artifacts/private/nsmo-puf-20261015"
_STATE_AUDIT = "artifacts/private/nsmo-performance-state-audit-20261015/receipt.json"
_DOMAIN_AUDIT = "artifacts/private/nsmo-domain-aggregate-audit-20261015/receipt.json"
_TARGET_FEASIBILITY_AUDIT = "artifacts/private/nsmo-target-anchor-vintage-20261016/receipt.json"
_ORIGINATION_FEASIBILITY_AUDIT = "artifacts/private/nsmo-origination-feasibility-20261016/receipt.json"
_FIRST_OBSERVED_TRANSITION_AUDIT = "artifacts/private/nsmo-first-observed-transition-support-20261016/receipt.json"
_FIRST_ENTRY_RISK_SET_AUDIT = "artifacts/private/nsmo-first-entry-risk-set-20261016/receipt.json"
_HORIZON_SENSITIVITY_AUDIT = "artifacts/private/nsmo-horizon-sensitivity-20261016/receipt.json"
_SURVEY_RETURNS_CSV = "docs/data/nsmo-v70-survey-returns.csv"
_SURVEY_RETURNS_SHA256 = "71ff9ec9206e88db8a0fc677f749047bacbff458ac21d3d409d21f0d96e59423"
_USABLE_RESPONSES_CSV = "docs/data/nsmo-v70-usable-responses.csv"
_USABLE_RESPONSES_SHA256 = "2c1d1a20249cbd9f2833c79a058754ceb45d1d0658bcceb3a29c7f1138246e67"
_FIELD_DICTIONARY_SHA256 = "b1e2aac1a04e12ce2b027af4fc3851df6196502a9f886c0d1f0cc9c253e64cf5"
_FIELD_DICTIONARY_RECEIPT_SHA256 = "64270fb12719b16ee9a5ab140656be4d92545eaad0753edcc237c0f54cd49f37"


def _canonical_text_sha256(path: Path) -> str:
    """Hash reviewed text independent of CRLF/LF checkout normalization."""
    content = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(content).hexdigest()


_FHFA_DISCLAIMER = (
    "The opinions and analyses contained herein are solely of the users/authors "
    "of any data analyses or papers, and the FHFA cannot and does not attest to "
    "nor vouch for the quality, accuracy, or timeliness of the data, or analyses "
    "derived from these data after the data has been retrieved from FHFA.gov."
)
_STATUS_LABELS = {
    "1": "Delinquent: 30–59 days",
    "2": "Delinquent: 60–89 days",
    "3": "Delinquent: 90–119 days",
    "4": "Delinquent: 120–149 days",
    "5": "Delinquent: 150–179 days",
    "6": "Delinquent: 180+ days",
    "7": "Chapter 13 bankruptcy",
    "8": "Foreclosure / distressed disposition",
    "9": "Other adverse / charge-off",
    "A": "History no longer reported",
    "B": "Potentially closed",
    "C": "Current",
    "K": "Opened; performance not yet reported",
    "M": "Missing archive gap",
    "P": "Pre-open",
    "Q": "Opened during quarter",
    "S": "Servicer-suppressed",
}


class NsmoViews:
    """Read the private, hash-bound aggregate receipt and expose no row data."""

    def __init__(self, root: Path | RcloneDriveRoot):
        self.root = root.resolve()
        self._cached: tuple[tuple[int, int, int, int], dict] | None = None
        self._dictionary_cache: tuple[tuple[int, ...], dict] | None = None

    def dictionary(self) -> dict:
        """Return only the sanitized, public v7.0 codebook/label crosswalk."""
        field_path = contained(self.root, "docs/data/nsmo-v70-field-dictionary.csv")
        labels_path = contained(self.root, "docs/data/nsmo-v70-value-labels.csv")
        coverage_path = contained(self.root, "docs/data/nsmo-v70-wave-coverage.csv")
        item_review_path = contained(self.root, "docs/data/nsmo-v70-wave-item-comparability.csv")
        gates_path = contained(self.root, "docs/data/nsmo-v70-predictor-gates.csv")
        if not all(path.is_file() for path in (field_path, labels_path, coverage_path, item_review_path, gates_path)):
            raise ValueError("NSMO public field dictionary failed its v7.0 schema check")
        stats = [path.stat() for path in (field_path, labels_path, coverage_path, item_review_path, gates_path)]
        identity = tuple(value for stat in stats for value in (stat.st_mtime_ns, stat.st_size))
        if self._dictionary_cache and self._dictionary_cache[0] == identity:
            return self._dictionary_cache[1]
        with field_path.open(encoding="utf-8-sig", newline="") as stream:
            fields = list(csv.DictReader(stream))
        with labels_path.open(encoding="utf-8-sig", newline="") as stream:
            value_labels = list(csv.DictReader(stream))
        with coverage_path.open(encoding="utf-8-sig", newline="") as stream:
            wave_coverage = list(csv.DictReader(stream))
        with item_review_path.open(encoding="utf-8-sig", newline="") as stream:
            item_comparability = list(csv.DictReader(stream))
        with gates_path.open(encoding="utf-8-sig", newline="") as stream:
            predictor_gates = list(csv.DictReader(stream))
        required_fields = {"csv_column", "codebook_name", "codebook_part", "field_family",
                           "timing_class", "predictor_use", "sas_format", "sas_label"}
        required_labels = {"format_name", "format_value", "format_label"}
        required_coverage = {"csv_column", "puf_nonmissing_value_waves", "entirely_not_asked_waves",
                             "partially_not_asked_waves", "not_applicable_waves"}
        required_item_review = {"field", "assessment"}
        required_gates = {"codebook_order", "csv_column", "codebook_name", "field_family", "timing_class",
                          "publisher_predictor_gate", "eligibility_bucket", "intended_scope", "decision_status",
                          "required_review", "sas_label"}
        if (len(fields) != 587 or any(not required_fields.issubset(row) for row in fields)
                or len({row["csv_column"].casefold() for row in fields}) != 587
                or any(not required_labels.issubset(row) for row in value_labels)
                or any(not required_coverage.issubset(row) for row in wave_coverage)
                or not item_comparability
                or any(not required_item_review.issubset(row) for row in item_comparability)
                or len(predictor_gates) != 587
                or any(not required_gates.issubset(row) for row in predictor_gates)
                or len({row["csv_column"].casefold() for row in predictor_gates}) != 587
                or {row["csv_column"] for row in predictor_gates} != {row["csv_column"] for row in fields}
                or any(row["decision_status"].startswith("APPROVED") for row in predictor_gates)
                or len({row["field"].casefold() for row in item_comparability}) != len(item_comparability)
                or not {row["field"] for row in item_comparability}.issubset(
                    {row["csv_column"] for row in fields})
                or len(wave_coverage) != sum(row.get("field_family") == "survey_response" for row in fields)
                or {row["csv_column"] for row in wave_coverage}
                    != {row["csv_column"] for row in fields if row.get("field_family") == "survey_response"}):
            raise ValueError("NSMO public field dictionary failed its v7.0 schema check")
        report = {"schema_version": "nsmo-dictionary-v1", "field_count": len(fields),
                  "value_label_count": len(value_labels), "fields": fields,
                  "wave_coverage_count": len(wave_coverage), "wave_coverage": wave_coverage,
                  "item_comparability_count": len(item_comparability),
                  "item_comparability": item_comparability,
                  "predictor_gate_count": len(predictor_gates), "approved_feature_count": 0,
                  "predictor_gates": predictor_gates,
                  "value_labels": value_labels}
        self._dictionary_cache = (identity, report)
        return report

    def survey_returns(self) -> dict:
        """Return FHFA's public, wave-level survey return counts, never loan rows."""
        path = contained(self.root, _SURVEY_RETURNS_CSV)
        if not path.is_file() or _canonical_text_sha256(path) != _SURVEY_RETURNS_SHA256:
            raise ValueError("NSMO survey-return table does not match the reviewed FHFA v7.0 extraction")
        with path.open(encoding="utf-8-sig", newline="") as stream:
            source_rows = list(csv.DictReader(stream))
        required = {
            "survey_wave", "average_sampling_weight", "surveys_mailed", "postal_nondelivery",
            "surveys_delivered", "surveys_completed_total", "completed_by_mail", "online_english",
            "online_spanish", "opt_out", "completion_pct_of_mailed", "completion_pct_of_delivered",
            "mail_share_pct_of_completed", "online_share_pct_of_completed",
            "included_in_nsmo_v70_puf", "source_note", "source_pdf_page",
        }
        if len(source_rows) != 48 or not required.issubset(source_rows[0] if source_rows else set()):
            raise ValueError("NSMO survey-return table failed its 48-wave schema check")
        count_fields = (
            "surveys_mailed", "postal_nondelivery", "surveys_delivered", "surveys_completed_total",
            "completed_by_mail", "online_english", "online_spanish", "opt_out",
        )
        rows = []
        for expected_wave, source in enumerate(source_rows, start=1):
            if int(source["survey_wave"]) != expected_wave:
                raise ValueError("NSMO survey-return waves are missing, duplicated, or out of order")
            row = {
                "survey_wave": expected_wave,
                "average_sampling_weight": float(source["average_sampling_weight"]),
                **{field: int(source[field]) for field in count_fields},
                "completion_pct_of_mailed": float(source["completion_pct_of_mailed"]),
                "completion_pct_of_delivered": float(source["completion_pct_of_delivered"]),
                "mail_share_pct_of_completed": float(source["mail_share_pct_of_completed"]),
                "online_share_pct_of_completed": float(source["online_share_pct_of_completed"]),
                "online_english_share_pct_of_completed": float(source["online_english_share_pct_of_completed"]),
                "online_spanish_share_pct_of_completed": float(source["online_spanish_share_pct_of_completed"]),
                "included_in_nsmo_v70_puf": source["included_in_nsmo_v70_puf"].casefold() == "true",
                "source_note": source["source_note"],
                "source_pdf_page": int(source["source_pdf_page"]),
            }
            if row["included_in_nsmo_v70_puf"] != (expected_wave <= 46):
                raise ValueError("NSMO PUF wave coverage does not match the v7.0 release")
            if (row["surveys_mailed"] != row["postal_nondelivery"] + row["surveys_delivered"]
                    or row["surveys_completed_total"] != row["completed_by_mail"] + row["online_english"] + row["online_spanish"]
                    or row["surveys_completed_total"] > row["surveys_delivered"]):
                raise ValueError(f"NSMO survey-return counts do not reconcile for wave {expected_wave}")
            rows.append(row)

        def aggregate(selected: list[dict]) -> dict:
            totals = {field: sum(row[field] for row in selected) for field in count_fields}
            complete = totals["surveys_completed_total"]
            mailed = totals["surveys_mailed"]
            delivered = totals["surveys_delivered"]
            return {
                **totals,
                "waves": len(selected),
                "completion_pct_of_mailed": round(100 * complete / mailed, 2),
                "completion_pct_of_delivered": round(100 * complete / delivered, 2),
                "mail_share_pct_of_completed": round(100 * totals["completed_by_mail"] / complete, 2),
                "online_share_pct_of_completed": round(100 * (totals["online_english"] + totals["online_spanish"]) / complete, 2),
            }

        report_totals = aggregate(rows)
        expected_totals = {
            "surveys_mailed": 281942, "postal_nondelivery": 9494, "surveys_delivered": 272448,
            "surveys_completed_total": 76405, "completed_by_mail": 41254,
            "online_english": 34529, "online_spanish": 622, "opt_out": 1259,
        }
        if any(report_totals[field] != value for field, value in expected_totals.items()):
            raise ValueError("NSMO survey-return counts do not match FHFA Table 3 totals")
        puf_returns = aggregate(rows[:46])
        usability_path = contained(self.root, _USABLE_RESPONSES_CSV)
        if not usability_path.is_file() or _canonical_text_sha256(usability_path) != _USABLE_RESPONSES_SHA256:
            raise ValueError("NSMO usable-response table does not match the reviewed FHFA v7.0 extraction")
        with usability_path.open(encoding="utf-8-sig", newline="") as stream:
            usability_source = list(csv.DictReader(stream))
        usability_fields = (
            "surveys_completed_total", "duplicate_or_ineligible", "answered_no_to_q1",
            "did_not_finish_survey", "wrong_loan", "usable_responses_table4",
            "usable_responses_origination_2013_2024_tables5_6", "gap_to_usable_table4",
        )
        if len(usability_source) != 46:
            raise ValueError("NSMO usable-response table must contain waves 1–46")
        usability_rows = []
        for expected_wave, source in enumerate(usability_source, start=1):
            row = {"survey_wave": expected_wave, **{field: int(source[field]) for field in usability_fields},
                   "source_pdf_page_table4": int(source["source_pdf_page_table4"]),
                   "source_pdf_pages_tables5_6": source["source_pdf_pages_tables5_6"],
                   "source_note": source["source_note"]}
            if int(source["survey_wave"]) != expected_wave:
                raise ValueError("NSMO usable-response waves are missing, duplicated, or out of order")
            if row["surveys_completed_total"] != rows[expected_wave - 1]["surveys_completed_total"]:
                raise ValueError(f"Table 3 and Table 4 returned counts disagree in wave {expected_wave}")
            if row["surveys_completed_total"] != (
                    row["duplicate_or_ineligible"] + row["answered_no_to_q1"]
                    + row["did_not_finish_survey"] + row["wrong_loan"] + row["usable_responses_table4"]):
                raise ValueError(f"Table 4 dispositions do not reconcile in wave {expected_wave}")
            if row["gap_to_usable_table4"] != (
                    row["usable_responses_table4"] - row["usable_responses_origination_2013_2024_tables5_6"]):
                raise ValueError(f"Table 4 to Tables 5/6 scope gap does not reconcile in wave {expected_wave}")
            usability_rows.append(row)
        usability_totals = {field: sum(row[field] for row in usability_rows) for field in usability_fields}
        expected_usability_totals = {
            "surveys_completed_total": 74193, "duplicate_or_ineligible": 2009,
            "answered_no_to_q1": 4102, "did_not_finish_survey": 2592,
            "wrong_loan": 2339, "usable_responses_table4": 63151,
            "usable_responses_origination_2013_2024_tables5_6": 62359, "gap_to_usable_table4": 792,
        }
        if usability_totals != expected_usability_totals:
            raise ValueError("NSMO usable-response totals do not match FHFA Tables 4–6")
        gap_wave7 = usability_rows[6]["gap_to_usable_table4"]
        gap_waves45_46 = sum(row["gap_to_usable_table4"] for row in usability_rows[44:46])
        if (gap_wave7, gap_waves45_46, sum(row["gap_to_usable_table4"] for row in usability_rows)) != (295, 497, 792):
            raise ValueError("NSMO release-scope gap does not match the reviewed wave-7 and wave-45/46 breakdown")
        usability = {
            "completed_returns": usability_totals["surveys_completed_total"],
            "usable_responses_table4": usability_totals["usable_responses_table4"],
            "usable_share_of_returned_pct": round(100 * 63151 / 74193, 2),
            "usable_share_of_mailed_pct": 23.33,
            "puf_v70_rows_and_tables5_6_2013_2024": usability_totals["usable_responses_origination_2013_2024_tables5_6"],
            "usable_table4_minus_puf_scope": usability_totals["gap_to_usable_table4"],
            "wave_7_remote_rural_scope_gap": gap_wave7,
            "wave_45_46_origination_scope_gap": gap_waves45_46,
            "exclusions_by_disposition": {
                "duplicate_or_ineligible": usability_totals["duplicate_or_ineligible"],
                "answered_no_to_q1": usability_totals["answered_no_to_q1"],
                "did_not_finish_survey": usability_totals["did_not_finish_survey"],
                "wrong_loan": usability_totals["wrong_loan"],
            },
            "waves": usability_rows,
            "limitation": "Table 4–6 scope reconciliation is aggregate-only; no respondent-level reason, response mode, or row linkage is exposed.",
        }
        return {
            "status": "AVAILABLE",
            "source": "https://www.fhfa.gov/document/d/nsmo/nsmo-technical-report-v70.pdf",
            "source_table": "Table 3 · printed pages 10–11",
            "table_sha256": _SURVEY_RETURNS_SHA256,
            "puf_v70": puf_returns,
            "usability": usability,
            "all_reported_waves": report_totals,
            "mode_shift": {
                "wave_1_online_share_pct": rows[0]["online_share_pct_of_completed"],
                "wave_46_online_share_pct": rows[45]["online_share_pct_of_completed"],
                "change_percentage_points": round(rows[45]["online_share_pct_of_completed"] - rows[0]["online_share_pct_of_completed"], 2),
            },
            "waves": rows,
            "limitations": [
                "FHFA publishes mail/online return counts by wave only; the v7.0 PUF has no respondent-level response-mode field.",
                "Wave-level response-mode mix cannot be linked to a mortgage row or its performance outcome.",
                "These are completed-survey composition and response counts, not mode-adjusted estimates or credit-risk rates.",
                "Waves 47–48 appear in the report but are outside the v7.0 PUF, which covers waves 1–46.",
            ],
        }

    def report(self) -> dict:
        audit_path = contained(self.root, f"{_RECEIPTS}/data-audit.json")
        stat = audit_path.stat()
        receipt_path = contained(self.root, f"{_RECEIPTS}/download-receipt.json")
        audit = read_json(audit_path)
        receipt = read_json(receipt_path)
        if audit.get("status") != "PASS":
            raise ValueError("NSMO aggregate profile is not verified")
        if receipt.get("dataset_release") != "NSMO Public Use File v7.0, page updated 2026-05-27":
            raise ValueError("NSMO release receipt is not the reviewed v7.0 release")
        expected_path = contained(self.root, f"{_ROOT}/puf/nsmo_v70_1324_puf.csv")
        source_stat = expected_path.stat()
        identity = (stat.st_mtime_ns, stat.st_size, source_stat.st_mtime_ns, source_stat.st_size)
        if self._cached and self._cached[0] == identity:
            return self._cached[1]
        expected_sha = receipt.get("csv_sha256")
        if (
            audit.get("csv_sha256") != expected_sha
            or audit.get("csv_bytes") != receipt.get("csv_bytes")
            or source_stat.st_size != receipt.get("csv_bytes")
            or sha256(expected_path) != expected_sha
        ):
            raise ValueError("NSMO PUF no longer matches its acquisition and audit receipts")

        rows = int(audit["row_count"])
        perf = audit["performance"]
        quarters = perf["quarterly_counts"]
        expected_cells = rows * int(perf["column_count"])
        if (
            audit.get("unique_nonblank_nsmoid") != rows
            or audit.get("duplicate_nsmoid_rows") != 0
            or audit.get("blank_nsmoid_rows") != 0
            or audit.get("bad_width_rows") != 0
            or int(perf.get("cell_count", -1)) != expected_cells
            or perf.get("unknown_status_counts")
            or len(quarters) != int(perf["column_count"])
        ):
            raise ValueError("NSMO aggregate audit invariants do not reconcile")

        public_quarters = []
        allowed_codes = set(_PERFORMANCE_CODES)
        for quarter in quarters:
            counts = quarter["status_counts_unweighted"]
            weights = quarter["status_weight_sums_descriptive_only"]
            if (not isinstance(counts, dict) or set(counts) - allowed_codes
                    or any(type(v) is not int or v < 0 for v in counts.values())
                    or sum(counts.values()) != rows):
                raise ValueError("NSMO quarter status counts do not reconcile to the source sample")
            # The audit rounds each status sum and the full sample independently to cents.
            total_weight = audit["analysis_weight"]["sum"]
            if (not isinstance(weights, dict) or set(weights) - set(counts)
                    or any(type(v) not in (float, int) or not math.isfinite(v) or v < 0
                           for v in [total_weight, *weights.values()])
                    or any(weights[k] > 0 and not counts[k] for k in weights)
                    or abs(math.fsum(weights.values()) - total_weight) >
                    0.005 * (len(weights) + 1) + 1e-7):
                raise ValueError("NSMO quarterly weights do not reconcile to the source sample")
            observed = {"C", *"123456789"}
            denominator = {
                "rows": sum(counts.get(code, 0) for code in observed),
                "available_weight": round(math.fsum(weights.get(code, 0) for code in observed), 2),
            }
            public_quarters.append({
                "quarter_end": quarter["quarter_end"],
                "status_counts": dict(counts),
                "observed_denominator": denominator,
                "status_weight_sums_descriptive_only": {
                    code: float(value) for code, value in weights.items()
                },
            })

        weights = audit["analysis_weight"]
        report = {
            "schema_version": "nsmo-profile-v1",
            "status": "AVAILABLE",
            "visibility": "local_private_research",
            "source": {
                "title": "FHFA/CFPB NSMO Public Use File v7.0",
                "release_date": "2026-05-27",
                "source_url": "https://www.fhfa.gov/data/nsmo",
                "notice_and_terms_url": "https://www.fhfa.gov/data/nsmo/puf",
                "source_sha256": expected_sha,
            },
            "sample": {
                "mortgages": rows,
                "columns": int(audit["column_count"]),
                "unique_nonblank_ids": int(audit["unique_nonblank_nsmoid"]),
                "origination_year_counts": audit["origination_year_counts"],
                "origination_month_counts": audit["origination_month_counts"],
                "survey_wave_counts": audit["survey_wave_counts"],
                "bad_width_rows": int(audit["bad_width_rows"]),
            },
            "analysis_weight": {
                "definition": "FHFA analysis weight (sampling weight × non-response adjustment)",
                "valid_n": int(weights["valid_n"]),
                "missing": int(weights["missing"]),
                "invalid": int(weights["invalid"]),
                "nonpositive": int(weights["nonpositive"]),
                "min": float(weights["min"]),
                "median": float(weights["median"]),
                "max": float(weights["max"]),
                "sum": float(weights["sum"]),
            },
            "performance": {
                "column_count": int(perf["column_count"]),
                "first_quarter_end": perf["first_quarter_end"],
                "last_quarter_end": perf["last_quarter_end"],
                "cell_count": int(perf["cell_count"]),
                "status_codes": [
                    {
                        "code": code,
                        "label": _STATUS_LABELS[code],
                        "family": _PERFORMANCE_CODES[code][0],
                    }
                    for code in sorted(allowed_codes)
                ],
                "quarterly_counts": public_quarters,
            },
            "limitations": [
                "Quarterly status counts use the fixed PUF row count as a descriptive reference, not an at-risk denominator or PD rate.",
                "Weighted status sums are descriptive only and are not event rates, incidence estimates, or PD.",
                "Quarterly snapshots do not establish exact event dates and may miss events between observations.",
                "Status codes for non-observation, pre-open, reporting gaps, history end, and suppression remain distinct from current and delinquent states.",
                "This source has its own sample/response process and is not pooled with Freddie D01 or counted as a Freddie vintage.",
                "No target, model, score, or credit decision is produced.",
            ],
            "required_fhfa_analysis_disclaimer": _FHFA_DISCLAIMER,
        }
        self._cached = (identity, report)
        return report

    def domains(self) -> dict:
        """Serve hash-bound private domain aggregates without any loan rows or IDs."""
        profile = self.report()
        source_sha = profile["source"]["source_sha256"]
        state = read_json(contained(self.root, _STATE_AUDIT))
        domains = read_json(contained(self.root, _DOMAIN_AUDIT))
        rows = int(profile["sample"]["mortgages"])
        for receipt, schema_name in ((state, "schema"), (domains, "schema")):
            if (receipt.get("status") != "PASS"
                    or receipt.get("sources", {}).get("puf_csv", {}).get("sha256") != source_sha
                    or int(receipt.get(schema_name, {}).get("rows", receipt.get(schema_name, {}).get("row_count", -1))) != rows):
                raise ValueError("NSMO domain audit is stale or does not match the verified PUF")
        field_dictionary = contained(self.root, "docs/data/nsmo-v70-field-dictionary.csv")
        if (domains.get("sources", {}).get("field_dictionary_sha256") != _FIELD_DICTIONARY_RECEIPT_SHA256
                or not field_dictionary.is_file()
                or _canonical_text_sha256(field_dictionary) != _FIELD_DICTIONARY_SHA256):
            raise ValueError("NSMO domain audit does not match the public field dictionary")
        source_docs = "data/private/mortgage/nsmo-2026-05-27/source_docs"
        if (domains.get("sources", {}).get("sas_labels_sha256") != sha256(
                    contained(self.root, f"{source_docs}/nsmo_v70_labels.sas"))
                or domains.get("sources", {}).get("sas_formats_sha256") != sha256(
                    contained(self.root, f"{source_docs}/nsmo_v70_formats.sas"))):
            raise ValueError("NSMO domain audit does not match official SAS labels/formats")

        state_rows = state.get("quarterly_state_matrix", [])
        scores = domains.get("quarterly_respondent_scores", [])
        forbearance = domains.get("quarterly_forbearance", [])
        if (len(state_rows) != 51 or len(scores) != 51 or len(forbearance) != 23
                or len(domains.get("origination_attributes", [])) != 30
                or len(domains.get("origination_scores", [])) != 5):
            raise ValueError("NSMO domain series have unexpected v7.0 quarter coverage")
        transitions = []
        for quarter in state_rows[:-1]:
            paired = quarter.get("paired_transition_to_next_quarter")
            if not paired:
                raise ValueError("NSMO transition matrix is incomplete")
            pairs = paired.get("observed_state_transitions", [])
            total = sum(int(item["n"]) for item in pairs)
            from_totals: dict[str, int] = {}
            for item in pairs:
                from_totals[item["from"]] = from_totals.get(item["from"], 0) + int(item["n"])
            transitions.append({
                "from_quarter_end": quarter["quarter_end"],
                "to_quarter_end": paired["next_quarter_end"],
                "all_pair_observation_classes": {
                    key: int(value) for key, value in paired.get("observation_classes", {}).items()
                },
                "observed_to_observed_n": total,
                "transitions": [
                    {"from": item["from"], "to": item["to"], "n": int(item["n"]),
                     "share_of_observed_from_state": int(item["n"]) / from_totals[item["from"]],
                     "weight_sum_descriptive_only": float(item["weight_sum_descriptive_only"])}
                    for item in pairs
                ],
            })

        return {
            "schema_version": "nsmo-domain-profile-v1",
            "status": "AVAILABLE",
            "source_sha256": source_sha,
            "termination": {
                "mortgages": rows,
                "status_labels": state["termination"]["code_labels_from_official_sas_formats"],
                "status_counts": state["termination"]["close_status_counts"],
                "date_consistency": state["termination"]["close_date_consistency"],
                "final_quarter_performance_by_termination": state["termination"]["final_2025q3_performance_by_close_status"],
                "codebook_note_issue": state["termination"]["codebook_note_issue"],
            },
            "origination_scores": domains["origination_scores"],
            "origination_attributes": domains["origination_attributes"],
            "quarterly_respondent_scores": scores,
            "quarterly_forbearance": forbearance,
            "observed_state_transitions": transitions,
            "limitations": domains["limitations"] + state["limitations"],
        }

    def target_feasibility(self) -> dict:
        """Serve source-bound exploratory target-support aggregates, never labels."""
        profile = self.report()
        receipt = read_json(contained(self.root, _TARGET_FEASIBILITY_AUDIT))
        source_sha = profile["source"]["source_sha256"]
        row_count = int(profile["sample"]["mortgages"])
        schema = receipt.get("schema", {})
        if (receipt.get("status") != "PASS"
                or receipt.get("target_created") is not False
                or receipt.get("source", {}).get("sha256") != source_sha
                or int(schema.get("rows", -1)) != row_count
                or int(schema.get("columns", -1)) != 587
                or int(schema.get("quarterly_status_columns", -1)) != 51):
            raise ValueError("NSMO target feasibility receipt is stale or does not match the verified PUF")

        quarter_source = receipt.get("baseline_quarter_state_aggregates", [])
        vintage_source = receipt.get("origination_vintage_baseline_aggregates", [])
        anchor = receipt.get("one_landmark_per_mortgage_support", {})
        anchor_vintages_source = anchor.get("outcomes_by_origination_vintage", [])
        anchor_quarters_source = anchor.get("outcomes_by_landmark_quarter_and_vintage", [])
        if not quarter_source or not vintage_source or not anchor_vintages_source:
            raise ValueError("NSMO target feasibility aggregates are incomplete")
        allowed_results = {
            "four_quarters_observed_no_event", "observed_90plus_event",
            "observed_other_adverse_state_7", "observed_other_adverse_state_8",
            "observed_other_adverse_state_9", "termination_competing_censor",
            "termination_same_month_ambiguous", "observation_censor_M",
            "observation_censor_S", "administratively_short_followup",
            "not_open_at_baseline",
        }

        def safe_counts(values: dict) -> dict[str, int]:
            if not isinstance(values, dict) or set(values) - allowed_results:
                raise ValueError("NSMO target feasibility result codes are invalid")
            result = {str(key): int(value) for key, value in values.items()}
            if any(value < 0 for value in result.values()):
                raise ValueError("NSMO target feasibility counts cannot be negative")
            return result

        quarter_rows = []
        quarter_totals: dict[str, dict[str, int]] = {}
        for item in quarter_source:
            state = str(item.get("baseline_state", ""))
            quarter = str(item.get("baseline_quarter", ""))
            if state not in {"C", "1", "2"} or not quarter:
                raise ValueError("NSMO target feasibility quarter group is invalid")
            raw_counts = dict(item.get("outcomes_unweighted", {}))
            baseline_snapshot_count = int(raw_counts.pop("eligible_snapshot", -1))
            if baseline_snapshot_count < 0:
                raise ValueError("NSMO target feasibility baseline denominator is invalid")
            counts = safe_counts(raw_counts)
            quarter_rows.append({
                "baseline_quarter": quarter,
                "baseline_state": state,
                "full_12m_snapshot_horizon_available": bool(item.get("full_12m_snapshot_horizon_available")),
                "baseline_snapshot_count": baseline_snapshot_count,
                "outcomes_unweighted": counts,
            })
            if item.get("full_12m_snapshot_horizon_available"):
                totals = quarter_totals.setdefault(state, {})
                for code, count in counts.items():
                    totals[code] = totals.get(code, 0) + count

        vintage_rows = []
        vintage_totals: dict[str, dict[str, int]] = {}
        c_unique = 0
        c_unique_outcomes: dict[str, int] = {}
        for item in vintage_source:
            state = str(item.get("baseline_state", ""))
            year = str(item.get("origination_year", ""))
            if state not in {"C", "1", "2"} or not year:
                raise ValueError("NSMO target feasibility vintage group is invalid")
            counts = safe_counts(item.get("full_horizon_baseline_snapshots_unweighted", {}))
            support = safe_counts(item.get("unique_mortgages_by_snapshot_outcome_class_nonexclusive", {}))
            unique_n = int(item.get("unique_mortgages_with_at_least_one_full_horizon_baseline", -1))
            if unique_n < 0 or unique_n > row_count or any(value > unique_n for value in support.values()):
                raise ValueError("NSMO target feasibility unique-loan support is invalid")
            vintage_rows.append({
                "origination_year": year,
                "baseline_state": state,
                "full_horizon_baseline_snapshots_unweighted": counts,
                "unique_mortgages_with_at_least_one_full_horizon_baseline": unique_n,
                "unique_mortgages_by_snapshot_outcome_class_nonexclusive": support,
            })
            totals = vintage_totals.setdefault(state, {})
            for code, count in counts.items():
                totals[code] = totals.get(code, 0) + count
            if state == "C":
                c_unique += unique_n
                for code, count in support.items():
                    c_unique_outcomes[code] = c_unique_outcomes.get(code, 0) + count
        if quarter_totals != vintage_totals:
            raise ValueError("NSMO target feasibility quarter and vintage totals do not reconcile")

        allowed_statuses = set("C123456789ABKMPSQ") | {"<BLANK>"}
        same_month_source = receipt.get("same_month_ambiguous_snapshot_status_counts_by_baseline_state", {})
        if not isinstance(same_month_source, dict):
            raise ValueError("NSMO same-month ambiguity aggregates are invalid")
        same_month_by_state: dict[str, dict[str, int]] = {}
        for state in ("C", "1", "2"):
            raw = same_month_source.get(state, {})
            if not isinstance(raw, dict) or set(raw) - allowed_statuses:
                raise ValueError("NSMO same-month snapshot status codes are invalid")
            counts = {str(code): int(value) for code, value in raw.items()}
            if any(value < 0 for value in counts.values()) or sum(counts.values()) != quarter_totals.get(state, {}).get("termination_same_month_ambiguous", 0):
                raise ValueError("NSMO same-month state totals do not reconcile to ambiguous closures")
            same_month_by_state[state] = counts

        same_month_vintage_source = receipt.get("same_month_ambiguous_snapshot_status_counts_by_vintage_and_baseline_state")
        if not isinstance(same_month_vintage_source, list):
            raise ValueError("NSMO same-month vintage aggregates are missing")
        same_month_vintage_rows = []
        same_month_vintage_totals: dict[tuple[str, str], int] = {}
        same_month_status_totals: dict[str, dict[str, int]] = {}
        seen_same_month_keys: set[tuple[str, str]] = set()
        for item in same_month_vintage_source:
            year, state = str(item.get("origination_year", "")), str(item.get("baseline_state", ""))
            key = (year, state)
            raw = item.get("snapshot_status_counts_unweighted", {})
            if (not year.isdigit() or state not in {"C", "1", "2"} or key in seen_same_month_keys
                    or not isinstance(raw, dict) or set(raw) - allowed_statuses):
                raise ValueError("NSMO same-month vintage key or status is invalid")
            seen_same_month_keys.add(key)
            counts = {str(code): int(value) for code, value in raw.items()}
            if any(value < 0 for value in counts.values()):
                raise ValueError("NSMO same-month vintage count cannot be negative")
            same_month_vintage_rows.append({"origination_year": year, "baseline_state": state,
                                            "snapshot_status_counts_unweighted": counts})
            same_month_vintage_totals[key] = sum(counts.values())
            state_total = same_month_status_totals.setdefault(state, {})
            for code, value in counts.items():
                state_total[code] = state_total.get(code, 0) + value
        for row in vintage_rows:
            key = (row["origination_year"], row["baseline_state"])
            expected = row["full_horizon_baseline_snapshots_unweighted"].get("termination_same_month_ambiguous", 0)
            if same_month_vintage_totals.get(key, 0) != expected:
                raise ValueError("NSMO same-month vintage statuses do not reconcile to ambiguous closures")
        if any(same_month_status_totals.get(state, {}) != same_month_by_state[state]
               for state in ("C", "1", "2")):
            raise ValueError("NSMO same-month status totals do not reconcile by baseline state")

        anchor_vintages = []
        anchor_totals: dict[str, int] = {}
        anchor_loan_count = 0
        for item in anchor_vintages_source:
            year = str(item.get("origination_year", ""))
            count = int(item.get("unique_mortgage_count", -1))
            outcomes = safe_counts(item.get("first_eligible_c_landmark_outcomes_unweighted", {}))
            if not year or count < 0 or sum(outcomes.values()) != count or count > row_count:
                raise ValueError("NSMO one-landmark support is invalid")
            anchor_vintages.append({"origination_year": year, "unique_mortgage_count": count,
                                    "outcomes_unweighted": outcomes})
            anchor_loan_count += count
            for code, value in outcomes.items():
                anchor_totals[code] = anchor_totals.get(code, 0) + value
        if anchor_loan_count != c_unique:
            raise ValueError("NSMO one-landmark cohort does not reconcile to unique C-landmark support")

        anchor_quarters = []
        anchor_quarter_totals: dict[str, int] = {}
        for item in anchor_quarters_source:
            year = str(item.get("origination_year", ""))
            quarter = str(item.get("landmark_quarter", ""))
            count = int(item.get("unique_mortgage_count", -1))
            outcomes = safe_counts(item.get("outcomes_unweighted", {}))
            if not year or not quarter or count < 0 or sum(outcomes.values()) != count:
                raise ValueError("NSMO one-landmark quarter group is invalid")
            anchor_quarters.append({"origination_year": year, "landmark_quarter": quarter,
                                    "unique_mortgage_count": count, "outcomes_unweighted": outcomes})
            for code, value in outcomes.items():
                anchor_quarter_totals[code] = anchor_quarter_totals.get(code, 0) + value
        if anchor_quarter_totals != anchor_totals:
            raise ValueError("NSMO one-landmark quarter and vintage totals do not reconcile")

        return {
            "schema_version": "nsmo-target-feasibility-v1",
            "status": "AVAILABLE",
            "source_sha256": source_sha,
            "target_created": False,
            "candidate_definition": receipt.get("candidate_definition_for_feasibility_only", {}),
            "repeated_landmarks": {
                "quarter_state_rows": quarter_rows,
                "origination_vintage_rows": vintage_rows,
                "c_state_summary": {
                    "unique_mortgages_with_at_least_one_full_horizon_baseline": c_unique,
                    "unique_mortgages_by_snapshot_outcome_class_nonexclusive": c_unique_outcomes,
                },
            },
            "one_landmark_per_mortgage": {
                "selection_rule": anchor.get("selection_rule", ""),
                "origination_vintage_rows": anchor_vintages,
                "landmark_quarter_vintage_rows": anchor_quarters,
                "summary": {"unique_mortgages": anchor_loan_count, "outcomes_unweighted": anchor_totals},
            },
            "same_month_ambiguity": {
                "snapshot_status_counts_by_baseline_state": same_month_by_state,
                "snapshot_status_counts_by_vintage_and_baseline_state": same_month_vintage_rows,
            },
            "limitations": [
                "Exploratory feasibility counts only; this API creates no target labels, rates, PD, or model matrix.",
                "Repeated quarterly landmarks are not independent; unique-outcome supports may overlap between classes.",
                "Code 3–6 means 90+ days past due observed at a quarterly snapshot, not a dated default event.",
                "Same-month closure ordering is unknown; termination and M/S gaps are retained as distinct outcomes/censoring.",
                "Analysis weights are not used to compute rates or uncertainty; no survey variance method is specified.",
            ],
        }

    def origination_feasibility(self) -> dict:
        """Serve source-bound origination-window support aggregates only."""
        profile = self.report()
        receipt = read_json(contained(self.root, _ORIGINATION_FEASIBILITY_AUDIT))
        source_sha = profile["source"]["source_sha256"]
        row_count = int(profile["sample"]["mortgages"])
        schema = receipt.get("schema", {})
        reconciliation = receipt.get("reconciliation", {})
        if (receipt.get("status") != "PASS"
                or receipt.get("target_created") is not False
                or receipt.get("source", {}).get("sha256") != source_sha
                or int(schema.get("rows", -1)) != row_count
                or int(schema.get("columns", -1)) != 587
                or int(schema.get("quarterly_status_columns", -1)) != 51
                or reconciliation.get("reconciles") is not True
                or int(reconciliation.get("classified_rows", -1)) != row_count
                or int(reconciliation.get("origination_vintage_rows", -1)) != row_count):
            raise ValueError("NSMO origination feasibility receipt is stale or does not match the verified PUF")

        allowed_results = {
            "observed_90plus", "all_in_window_snapshots_observed_no_90plus",
            "observed_other_adverse_state_7", "observed_other_adverse_state_8",
            "observed_other_adverse_state_9", "termination_competing_censor",
            "termination_same_month_ambiguous", "observation_censor_K",
            "observation_censor_M", "observation_censor_S",
            "administratively_short_followup",
        }

        def checked_counts(value: object) -> dict[str, int]:
            if not isinstance(value, dict) or set(value) - allowed_results:
                raise ValueError("NSMO origination feasibility result codes are invalid")
            counts = {str(code): int(count) for code, count in value.items()}
            if any(count < 0 for count in counts.values()):
                raise ValueError("NSMO origination feasibility counts cannot be negative")
            return counts

        overall = checked_counts(receipt.get("outcomes_unweighted"))
        vintage_source = receipt.get("outcomes_by_origination_year_unweighted")
        quarter_source = receipt.get("available_snapshot_count_by_origination_year_unweighted")
        if not isinstance(vintage_source, dict) or not isinstance(quarter_source, dict):
            raise ValueError("NSMO origination feasibility vintage aggregates are incomplete")
        if sum(overall.values()) != row_count or set(vintage_source) != set(quarter_source):
            raise ValueError("NSMO origination feasibility aggregates do not reconcile to the PUF")

        vintage_rows = []
        vintage_totals: dict[str, int] = {}
        for year, values in sorted(vintage_source.items()):
            if not str(year).isdigit() or not isinstance(values, dict):
                raise ValueError("NSMO origination feasibility vintage key is invalid")
            counts = checked_counts(values)
            if sum(counts.values()) != sum(int(v) for v in quarter_source[year].values()):
                raise ValueError("NSMO origination feasibility vintage snapshot support does not reconcile")
            for code, count in counts.items():
                vintage_totals[code] = vintage_totals.get(code, 0) + count
            vintage_rows.append({"origination_year": str(year), "outcomes_unweighted": counts})
        if vintage_totals != overall:
            raise ValueError("NSMO origination feasibility vintage totals do not reconcile")

        return {
            "schema_version": "nsmo-origination-feasibility-v1",
            "status": "AVAILABLE",
            "source_sha256": source_sha,
            "target_created": False,
            "candidate_definition": receipt.get("candidate_definition_for_feasibility_only", {}),
            "outcomes_unweighted": overall,
            "outcomes_by_origination_year": vintage_rows,
            "limitations": [
                "Exploratory support counts only; no target labels, rates, PD, or model matrix are created.",
                "The opening quarter is excluded because code Q means the mortgage opened during that quarter.",
                "Origination month has no day; quarterly snapshots can miss events between reports.",
                "No observed 90+ snapshot is not proof that no delinquency event occurred.",
                "Termination cause is unknown and same-month snapshot ordering is ambiguous.",
                "Counts are unweighted; no design-based variance or population rate is available.",
            ],
        }

    def first_observed_transition_support(self) -> dict:
        """Serve identity-free transition support bound to the verified PUF."""
        profile = self.report()
        receipt = read_json(contained(self.root, _FIRST_OBSERVED_TRANSITION_AUDIT))
        source_sha = profile["source"]["source_sha256"]
        row_count = int(profile["sample"]["mortgages"])
        schema = receipt.get("schema", {})
        checks = receipt.get("checks", {})
        summary = receipt.get("all_vintages", {})
        if (receipt.get("status") != "PASS"
                or receipt.get("definition", {}).get("target_or_label_created") is not False
                or receipt.get("definition", {}).get("risk_set_or_event_incidence") is not False
                or receipt.get("source", {}).get("sha256") != source_sha
                or int(schema.get("rows", -1)) != row_count
                or int(schema.get("columns", -1)) != 587
                or int(schema.get("quarterly_status_columns", -1)) != 51
                or int(checks.get("unique_mortgage_ids", -1)) != row_count
                or any(int(checks.get(key, -1)) != 0 for key in
                       ("width_errors", "empty_mortgage_ids", "duplicate_mortgage_ids"))
                or summary.get("first_event_partition_reconciles") is not True):
            raise ValueError("NSMO first-observed transition receipt is stale or does not match the verified PUF")

        def state_counts(name: str, *, unique: bool = False) -> dict[str, int]:
            value = summary.get(name)
            if not isinstance(value, dict) or set(value) - {"C", "1", "2"}:
                raise ValueError("NSMO transition source-state aggregates are invalid")
            counts = {str(state): int(count) for state, count in value.items()}
            if any(count < 0 or count > row_count for count in counts.values()):
                raise ValueError("NSMO transition support count is out of range")
            return counts

        repeated = state_counts("repeated_90plus_transition_count_by_source_state")
        unique = state_counts("unique_mortgages_with_any_90plus_transition_by_source_state", unique=True)
        first_by_state = state_counts("first_observed_90plus_event_by_prior_baseline_state", unique=True)
        if set(repeated) != set(unique) or set(unique) != set(first_by_state):
            raise ValueError("NSMO transition support states do not reconcile")

        rows = receipt.get("by_origination_vintage_and_source_state")
        if not isinstance(rows, list) or not rows:
            raise ValueError("NSMO transition support vintage groups are missing")
        clean_rows = []
        seen: set[tuple[str, str]] = set()
        repeated_totals: dict[str, int] = {}
        unique_totals: dict[str, int] = {}
        first_totals: dict[str, int] = {}
        for item in rows:
            year, state = str(item.get("origination_year", "")), str(item.get("source_state", ""))
            key = (year, state)
            if not year.isdigit() or state not in {"C", "1", "2"} or key in seen:
                raise ValueError("NSMO transition support vintage key is invalid")
            seen.add(key)
            repeated_n = int(item.get("repeated_90plus_transition_count", -1))
            unique_n = int(item.get("unique_mortgages_with_any_90plus_transition", -1))
            first_n = int(item.get("first_observed_90plus_event_count", -1))
            if min(repeated_n, unique_n, first_n) < 0 or unique_n > repeated_n or first_n > unique_n:
                raise ValueError("NSMO transition support vintage counts are invalid")
            clean_rows.append({"origination_year": year, "source_state": state,
                               "repeated_90plus_transition_count": repeated_n,
                               "unique_mortgages_with_any_90plus_transition": unique_n,
                               "first_observed_90plus_event_count": first_n})
            repeated_totals[state] = repeated_totals.get(state, 0) + repeated_n
            unique_totals[state] = unique_totals.get(state, 0) + unique_n
            first_totals[state] = first_totals.get(state, 0) + first_n

        if (repeated_totals != repeated or unique_totals != unique or first_totals != first_by_state
                or sum(first_by_state.values()) != int(summary.get("first_observed_90plus_event_with_baseline_source_state", -1))
                or (int(summary.get("first_observed_90plus_event_count", -1)) !=
                    int(summary.get("first_observed_90plus_event_with_baseline_source_state", -1))
                    + int(summary.get("first_observed_90plus_event_without_observed_prior", -1))
                    + int(summary.get("first_observed_90plus_event_after_other_adverse_state", -1)))):
            raise ValueError("NSMO transition support totals do not reconcile")

        return {
            "schema_version": "nsmo-first-observed-transition-support-v1",
            "status": "AVAILABLE",
            "source_sha256": source_sha,
            "target_created": False,
            "definition": receipt["definition"],
            "all_vintages": {
                "repeated_90plus_transition_count_by_source_state": repeated,
                "unique_mortgages_with_any_90plus_transition_by_source_state": unique,
                "first_observed_90plus_event_count": int(summary["first_observed_90plus_event_count"]),
                "first_observed_90plus_event_with_baseline_source_state": int(summary["first_observed_90plus_event_with_baseline_source_state"]),
                "first_observed_90plus_event_without_observed_prior": int(summary["first_observed_90plus_event_without_observed_prior"]),
                "first_observed_90plus_event_after_other_adverse_state": int(summary["first_observed_90plus_event_after_other_adverse_state"]),
                "first_observed_90plus_event_by_prior_baseline_state": first_by_state,
            },
            "by_origination_vintage_and_source_state": clean_rows,
            "limitations": receipt.get("limitations", []),
        }

    def first_entry_risk_set_feasibility(self) -> dict:
        """Serve identity-free, source-bound first-entry risk-set support only."""
        profile = self.report()
        receipt = read_json(contained(self.root, _FIRST_ENTRY_RISK_SET_AUDIT))
        source_sha = profile["source"]["source_sha256"]
        row_count = int(profile["sample"]["mortgages"])
        schema, checks, definition = receipt.get("schema", {}), receipt.get("checks", {}), receipt.get("definition", {})
        if (receipt.get("status") != "PASS" or receipt.get("source", {}).get("sha256") != source_sha
                or int(schema.get("rows", -1)) != row_count or int(schema.get("columns", -1)) != 587
                or int(schema.get("quarterly_status_columns", -1)) != 51
                or int(checks.get("partitioned_rows", -1)) != row_count
                or any(int(checks.get(key, -1)) != 0 for key in ("row_width_errors", "empty_ids", "duplicate_ids"))
                or definition.get("target_created") is not False
                or definition.get("risk_set_is_model_ready") is not False
                or definition.get("rates_or_weights_used") is not False):
            raise ValueError("NSMO first-entry risk-set receipt is stale or does not match the verified PUF")

        def counts(value: object, allowed: set[str], maximum: int | None = None) -> dict[str, int]:
            if not isinstance(value, dict) or set(value) - allowed:
                raise ValueError("NSMO first-entry risk-set codes are invalid")
            result = {str(key): int(number) for key, number in value.items()}
            if any(number < 0 or (maximum is not None and number > maximum) for number in result.values()):
                raise ValueError("NSMO first-entry risk-set count is out of range")
            return result

        partition = counts(receipt.get("population_partition_unweighted"), {
            "entered_risk_set", "pre_entry_competing_7", "pre_entry_competing_8", "pre_entry_competing_9",
            "pre_entry_nonobservation_A", "pre_entry_nonobservation_B", "pre_entry_nonobservation_K",
            "pre_entry_nonobservation_M", "pre_entry_nonobservation_P", "pre_entry_nonobservation_Q",
            "pre_entry_nonobservation_S", "pre_entry_nonobservation_blank", "pre_entry_unknown_unknown",
            "pre_entry_observed_90plus", "termination_before_entry", "termination_same_month_before_entry",
            "administratively_no_post_open_quarter", "administratively_no_baseline", "invalid_origination_month",
        }, row_count)
        entries = counts(receipt.get("risk_set_entry_by_state_unweighted"), {"C", "1", "2"}, row_count)
        exits = counts(receipt.get("first_exit_after_entry_unweighted"), {
            "observed_90plus", "competing_adverse_7", "competing_adverse_8", "competing_adverse_9",
            "termination_competing", "termination_same_month_ambiguous", "observation_censor_A",
            "observation_censor_B", "observation_censor_K", "observation_censor_M", "observation_censor_P",
            "observation_censor_Q", "observation_censor_S", "observation_censor_blank",
            "observation_censor_unknown", "administrative_end",
        }, row_count)
        interval_totals = counts(receipt.get("at_risk_quarter_intervals_by_start_state_unweighted"), {"C", "1", "2"})
        if (sum(partition.values()) != row_count or partition.get("entered_risk_set") != sum(entries.values())
                or sum(exits.values()) != sum(entries.values()) or set(interval_totals) - set(entries)):
            raise ValueError("NSMO first-entry risk-set summary does not reconcile")

        population_source = receipt.get("population_and_entry_by_origination_vintage_unweighted")
        if not isinstance(population_source, list) or not population_source:
            raise ValueError("NSMO first-entry vintage population groups are missing")
        population_rows, population_years = [], set()
        population_total = entered_total = 0
        exclusion_totals: Counter[str] = Counter()
        population_exit_totals: Counter[str] = Counter()
        for item in population_source:
            year = str(item.get("origination_year", ""))
            if (year != "unknown" and (not year.isdigit() or not 2013 <= int(year) <= 2024)) or year in population_years:
                raise ValueError("NSMO first-entry vintage population key is invalid")
            population_years.add(year)
            population_n = int(item.get("puf_mortgages", -1))
            entered_n = int(item.get("entered_risk_set", -1))
            exclusions = counts(item.get("pre_entry_exclusions"), set(partition) - {"entered_risk_set"}, row_count)
            vintage_exits = counts(item.get("first_exit_after_entry"), set(exits), row_count)
            if (population_n < 1 or entered_n < 0 or entered_n > population_n
                    or entered_n + sum(exclusions.values()) != population_n
                    or sum(vintage_exits.values()) != entered_n):
                raise ValueError("NSMO first-entry vintage population counts do not reconcile")
            population_total += population_n
            entered_total += entered_n
            exclusion_totals.update(exclusions)
            population_exit_totals.update(vintage_exits)
            population_rows.append({"origination_year": year, "puf_mortgages": population_n,
                                    "entered_risk_set": entered_n,
                                    "pre_entry_exclusions": exclusions,
                                    "first_exit_after_entry": vintage_exits})
        if (population_total != row_count or entered_total != partition.get("entered_risk_set")
                or dict(exclusion_totals) != {key: value for key, value in partition.items()
                                             if key != "entered_risk_set"}
                or dict(population_exit_totals) != exits):
            raise ValueError("NSMO first-entry vintage population totals do not reconcile")

        source_rows = receipt.get("by_origination_vintage_and_entry_state_unweighted")
        if not isinstance(source_rows, list) or not source_rows:
            raise ValueError("NSMO first-entry risk-set vintage rows are missing")
        clean_rows, seen = [], set()
        entry_sums: Counter[str] = Counter()
        interval_sums: Counter[str] = Counter()
        exit_sums: Counter[str] = Counter()
        for item in source_rows:
            year, state = str(item.get("origination_year", "")), str(item.get("entry_state", ""))
            key = year, state
            if not year.isdigit() or state not in {"C", "1", "2"} or key in seen:
                raise ValueError("NSMO first-entry risk-set vintage key is invalid")
            seen.add(key)
            loans = int(item.get("mortgages_entered", -1))
            intervals = int(item.get("at_risk_quarter_intervals", -1))
            if loans < 0 or intervals < loans:
                raise ValueError("NSMO first-entry risk-set vintage counts are invalid")
            interval_classes = counts(item.get("intervals_by_class"), {"C", "1", "2"})
            exit_classes = counts(item.get("first_exit_by_class"), set(exits), row_count)
            if sum(interval_classes.values()) != intervals or sum(exit_classes.values()) != loans:
                raise ValueError("NSMO first-entry risk-set vintage groups do not reconcile")
            entry_sums[state] += loans
            interval_sums.update(interval_classes)
            exit_sums.update(exit_classes)
            clean_rows.append({"origination_year": year, "entry_state": state,
                               "mortgages_entered": loans, "at_risk_quarter_intervals": intervals,
                               "intervals_by_class": interval_classes, "first_exit_by_class": exit_classes})
        if (dict(entry_sums) != entries or dict(interval_sums) != interval_totals
                or dict(exit_sums) != exits):
            raise ValueError("NSMO first-entry risk-set vintage totals do not reconcile")
        return {
            "schema_version": "nsmo-first-entry-risk-set-feasibility-v1",
            "status": "AVAILABLE", "source_sha256": source_sha, "target_created": False,
            "definition": definition, "population_partition_unweighted": partition,
            "risk_set_entry_by_state_unweighted": entries, "first_exit_after_entry_unweighted": exits,
            "at_risk_quarter_intervals_by_start_state_unweighted": interval_totals,
            "population_and_entry_by_origination_vintage_unweighted": population_rows,
            "by_origination_vintage_and_entry_state_unweighted": clean_rows,
            "limitations": receipt.get("limitations", []),
        }

    def horizon_sensitivity(self) -> dict:
        """Serve aggregate-only C-state support across verified follow-up horizons."""
        profile = self.report()
        receipt = read_json(contained(self.root, _HORIZON_SENSITIVITY_AUDIT))
        source_sha = profile["source"]["source_sha256"]
        row_count = int(profile["sample"]["mortgages"])
        schema = receipt.get("schema", {})
        integrity = receipt.get("integrity", {})
        definition = receipt.get("candidate_definition_for_feasibility_only", {})
        if (receipt.get("status") != "PASS" or receipt.get("target_created") is not False
                or receipt.get("source", {}).get("sha256") != source_sha
                or int(schema.get("rows", -1)) != row_count
                or int(schema.get("columns", -1)) != 587
                or int(schema.get("quarterly_status_columns", -1)) != 51
                or any(int(integrity.get(key, -1)) != 0 for key in
                       ("width_errors", "missing_ids", "duplicate_ids"))
                or definition.get("baseline_state") != "C"):
            raise ValueError("NSMO horizon-sensitivity receipt is stale or does not match the verified PUF")

        source_rows = receipt.get("horizon_results")
        if not isinstance(source_rows, list) or [item.get("horizon_quarters") for item in source_rows] != [2, 4, 8]:
            raise ValueError("NSMO horizon-sensitivity results must contain horizons 2, 4, and 8 quarters")
        clean_rows = []
        all_codes = {"observed_90plus_event", "observed_other_adverse_state_7",
                     "observed_other_adverse_state_8", "observed_other_adverse_state_9",
                     "termination_competing_censor", "termination_same_month_ambiguous",
                     "not_open_at_baseline"}
        for quarters, item in zip((2, 4, 8), source_rows, strict=True):
            months = int(item.get("approx_months", -1))
            baseline_count = int(item.get("c_baseline_snapshots_with_full_horizon_unweighted", -1))
            mortgage_count = int(item.get("unique_mortgages_with_at_least_one_c_baseline", -1))
            counts_source = item.get("snapshot_outcomes_unweighted", {})
            unique_source = item.get("unique_mortgages_by_outcome_nonexclusive", {})
            if (months != quarters * 3 or baseline_count < 0 or mortgage_count < 0
                    or mortgage_count > row_count or not isinstance(counts_source, dict)
                    or not isinstance(unique_source, dict)):
                raise ValueError("NSMO horizon-sensitivity denominator is invalid")
            counts: dict[str, int] = {}
            unique_counts: dict[str, int] = {}
            for code, value in counts_source.items():
                allowed = code in all_codes or code == f"observed_no_90plus_within_{quarters}_quarters" or code.startswith("observation_censor_")
                if not allowed:
                    raise ValueError("NSMO horizon-sensitivity outcome code is invalid")
                if code.startswith("observation_censor_") and code not in {
                        "observation_censor_A", "observation_censor_B", "observation_censor_K",
                        "observation_censor_M", "observation_censor_P", "observation_censor_Q",
                        "observation_censor_S", "observation_censor_blank"}:
                    raise ValueError("NSMO horizon-sensitivity censor code is invalid")
                count = int(value)
                if count < 0:
                    raise ValueError("NSMO horizon-sensitivity counts cannot be negative")
                counts[code] = count
            for code, value in unique_source.items():
                if code not in counts:
                    raise ValueError("NSMO unique-loan outcome lacks a matching snapshot outcome")
                count = int(value)
                if count < 0 or count > mortgage_count:
                    raise ValueError("NSMO horizon-sensitivity unique-loan support is invalid")
                unique_counts[code] = count
            if sum(counts.values()) != baseline_count:
                raise ValueError("NSMO horizon-sensitivity outcomes do not reconcile to baseline support")
            if set(unique_counts) != set(counts):
                raise ValueError("NSMO horizon-sensitivity unique support is incomplete")
            vintage_source = item.get("by_origination_year")
            if not isinstance(vintage_source, list) or not vintage_source:
                raise ValueError("NSMO horizon-sensitivity vintage support is missing")
            vintage_rows = []
            vintage_snapshot_totals: dict[str, int] = {}
            vintage_unique_totals: dict[str, int] = {}
            prior_year = None
            for vintage in vintage_source:
                year = str(vintage.get("origination_year", ""))
                if year != "unknown" and (not year.isdigit() or len(year) != 4):
                    raise ValueError("NSMO horizon-sensitivity vintage year is invalid")
                if prior_year is not None and year <= prior_year:
                    raise ValueError("NSMO horizon-sensitivity vintage years must be unique and sorted")
                prior_year = year
                vintage_baseline = int(vintage.get("c_baseline_snapshots_with_full_horizon_unweighted", -1))
                vintage_mortgages = int(vintage.get("unique_mortgages_with_at_least_one_c_baseline", -1))
                vintage_counts_source = vintage.get("snapshot_outcomes_unweighted", {})
                vintage_unique_source = vintage.get("unique_mortgages_by_outcome_nonexclusive", {})
                if (vintage_baseline < 0 or vintage_mortgages < 0 or vintage_mortgages > vintage_baseline
                        or not isinstance(vintage_counts_source, dict)
                        or not isinstance(vintage_unique_source, dict)):
                    raise ValueError("NSMO horizon-sensitivity vintage denominator is invalid")
                vintage_counts_clean: dict[str, int] = {}
                vintage_unique_clean: dict[str, int] = {}
                for code, value in vintage_counts_source.items():
                    if code not in counts:
                        raise ValueError("NSMO horizon-sensitivity vintage outcome is invalid")
                    count = int(value)
                    if count < 0:
                        raise ValueError("NSMO horizon-sensitivity vintage counts cannot be negative")
                    vintage_counts_clean[code] = count
                    vintage_snapshot_totals[code] = vintage_snapshot_totals.get(code, 0) + count
                for code, value in vintage_unique_source.items():
                    if code not in vintage_counts_clean:
                        raise ValueError("NSMO vintage unique support lacks a matching snapshot outcome")
                    count = int(value)
                    if count < 0 or count > vintage_mortgages:
                        raise ValueError("NSMO horizon-sensitivity vintage unique support is invalid")
                    vintage_unique_clean[code] = count
                    vintage_unique_totals[code] = vintage_unique_totals.get(code, 0) + count
                if (sum(vintage_counts_clean.values()) != vintage_baseline
                        or set(vintage_unique_clean) != set(vintage_counts_clean)):
                    raise ValueError("NSMO horizon-sensitivity vintage outcomes do not reconcile")
                vintage_rows.append({
                    "origination_year": year,
                    "c_baseline_snapshots_with_full_horizon_unweighted": vintage_baseline,
                    "unique_mortgages_with_at_least_one_c_baseline": vintage_mortgages,
                    "snapshot_outcomes_unweighted": vintage_counts_clean,
                    "unique_mortgages_by_outcome_nonexclusive": vintage_unique_clean,
                })
            if (sum(int(row["c_baseline_snapshots_with_full_horizon_unweighted"]) for row in vintage_rows) != baseline_count
                    or vintage_snapshot_totals != counts
                    or sum(int(row["unique_mortgages_with_at_least_one_c_baseline"]) for row in vintage_rows) != mortgage_count
                    or vintage_unique_totals != unique_counts):
                raise ValueError("NSMO horizon-sensitivity vintage totals do not reconcile")
            anchor_source = item.get("one_landmark_per_mortgage")
            if not isinstance(anchor_source, dict):
                raise ValueError("NSMO single-landmark horizon support is missing")
            anchor_total = int(anchor_source.get("mortgages_with_eligible_landmark", -1))
            anchor_counts_source = anchor_source.get("outcomes_unweighted", {})
            anchor_unique_source = anchor_source.get("unique_mortgages_by_outcome", {})
            anchor_vintage_source = anchor_source.get("by_origination_year")
            if (anchor_total < 0 or anchor_total > row_count
                    or not isinstance(anchor_counts_source, dict)
                    or not isinstance(anchor_unique_source, dict)
                    or not isinstance(anchor_vintage_source, list) or not anchor_vintage_source):
                raise ValueError("NSMO single-landmark horizon denominator is invalid")
            anchor_counts: dict[str, int] = {}
            for code, value in anchor_counts_source.items():
                if (code not in counts or code == "not_open_at_baseline"):
                    raise ValueError("NSMO single-landmark outcome code is invalid")
                count = int(value)
                if count < 0:
                    raise ValueError("NSMO single-landmark counts cannot be negative")
                anchor_counts[code] = count
            anchor_unique = {str(code): int(value) for code, value in anchor_unique_source.items()}
            if sum(anchor_counts.values()) != anchor_total or anchor_unique != anchor_counts:
                raise ValueError("NSMO single-landmark outcomes do not reconcile to mortgage support")
            anchor_vintage_rows = []
            anchor_vintage_totals: dict[str, int] = {}
            anchor_year_total = 0
            prior_year = None
            for vintage in anchor_vintage_source:
                year = str(vintage.get("origination_year", ""))
                if year != "unknown" and (not year.isdigit() or len(year) != 4):
                    raise ValueError("NSMO single-landmark vintage year is invalid")
                if prior_year is not None and year <= prior_year:
                    raise ValueError("NSMO single-landmark vintage years must be unique and sorted")
                prior_year = year
                year_total = int(vintage.get("mortgages_with_eligible_landmark", -1))
                year_counts_source = vintage.get("outcomes_unweighted", {})
                year_unique_source = vintage.get("unique_mortgages_by_outcome", {})
                if (year_total < 0 or not isinstance(year_counts_source, dict)
                        or not isinstance(year_unique_source, dict)):
                    raise ValueError("NSMO single-landmark vintage support is invalid")
                year_counts = {str(code): int(value) for code, value in year_counts_source.items()}
                year_unique = {str(code): int(value) for code, value in year_unique_source.items()}
                if (any(code not in anchor_counts or value < 0 for code, value in year_counts.items())
                        or year_unique != year_counts or sum(year_counts.values()) != year_total):
                    raise ValueError("NSMO single-landmark vintage outcomes do not reconcile")
                anchor_year_total += year_total
                for code, value in year_counts.items():
                    anchor_vintage_totals[code] = anchor_vintage_totals.get(code, 0) + value
                anchor_vintage_rows.append({
                    "origination_year": year,
                    "mortgages_with_eligible_landmark": year_total,
                    "outcomes_unweighted": year_counts,
                    "unique_mortgages_by_outcome": year_unique,
                })
            if anchor_year_total != anchor_total or anchor_vintage_totals != anchor_counts:
                raise ValueError("NSMO single-landmark vintage totals do not reconcile")
            clean_anchor = {
                "selection_rule": str(anchor_source.get("selection_rule", "")),
                "mortgages_with_eligible_landmark": anchor_total,
                "outcomes_unweighted": anchor_counts,
                "unique_mortgages_by_outcome": anchor_unique,
                "by_origination_year": anchor_vintage_rows,
            }
            clean_rows.append({
                "horizon_quarters": quarters,
                "approx_months": months,
                "c_baseline_snapshots_with_full_horizon_unweighted": baseline_count,
                "unique_mortgages_with_at_least_one_c_baseline": mortgage_count,
                "snapshot_outcomes_unweighted": counts,
                "unique_mortgages_by_outcome_nonexclusive": unique_counts,
                "by_origination_year": vintage_rows,
                "one_landmark_per_mortgage": clean_anchor,
            })
        return {
            "schema_version": "nsmo-horizon-sensitivity-v1",
            "status": "AVAILABLE",
            "source_sha256": source_sha,
            "target_created": False,
            "candidate_definition_for_feasibility_only": definition,
            "horizon_results": clean_rows,
            "limitations": receipt.get("limitations", []),
        }
