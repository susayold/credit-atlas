"""Contract-level checks for the public aggregate ABS surveillance release."""
from pathlib import Path

import pytest

from credit_atlas.absee_surveillance import report


ROOT = Path(__file__).resolve().parents[1]


def test_contract_aware_release_keeps_recovery_comparators_separate():
    result = report(ROOT)
    assert result["status"] == "PASS"
    assert result["period_count"] == 103
    assert result["deal_count"] == 3
    assert result["exception_period_count"] == 86
    assert result["recovery_exception_period_count"] == 83
    assert result["cross_deal_recovery_residual_total"] is None
    assert "differ by contract" in result["cross_deal_residual_note"]
    assert result["loan_level_rows_published"] is False
    assert result["forecast_or_imputation_used"] is False

    summaries = {item["deal_id"]: item for item in result["deal_summaries"]}
    assert summaries["TOYOTA-2022-B"]["recovery_comparator_id"] == "aggregate_net_liquidation_proceeds"
    assert summaries["TOYOTA-2022-B"]["recovery_tie_periods"] == 2
    assert summaries["TOYOTA-2022-B"]["recovery_exception_periods"] == 49
    assert summaries["TOYOTA-2024-B"]["recovery_tie_periods"] == 1
    assert summaries["TOYOTA-2024-B"]["recovery_exception_periods"] == 28
    assert summaries["NISSAN-2024-B"]["recovery_comparator_id"] == "recoveries_of_defaulted_receivables"
    assert summaries["NISSAN-2024-B"]["recovery_tie_periods"] == 17
    assert summaries["NISSAN-2024-B"]["recovery_exception_periods"] == 6


def test_july_chargeoff_and_june_dpd_exceptions_remain_source_linked():
    result = report(ROOT)
    rows = {row["deal_id"] + "/" + row["report_date"]: row for row in result["exceptions"]}
    july = rows["NISSAN-2024-B/2025-07-31"]
    assert july["asset_positive_chargeoff_event_count"] == "36"
    assert july["asset_chargeoff_amount_source_signed_usd"] == "655185.56000000"
    assert july["certificate_chargeoff_amount_source_signed_usd"] == "-59000.49"
    assert july["recovery_tie_status"] == "TIED"
    assert july["root_cause_resolved"] == "No"
    assert july["abs_ee_source_url"].startswith("https://www.sec.gov/Archives/edgar/data/")
    assert july["certificate_source_url"].startswith("https://www.sec.gov/Archives/edgar/data/")

    june = rows["NISSAN-2024-B/2025-06-30"]
    assert june["dpd_literal_exact_fields"] == "2"
    assert june["dpd_total_field_checks"] == "8"
    assert "literal_dpd_bucket" in june["exception_categories"]


def test_release_has_no_filter_contract_yet():
    with pytest.raises(ValueError, match="accepts no filters"):
        report(ROOT, {"deal_id": "NISSAN-2024-B"})


def test_receipt_accepts_only_exact_or_git_normalized_release(tmp_path):
    import hashlib
    from credit_atlas.absee_surveillance import _matches_release_text
    source = tmp_path / "ledger.csv"
    raw = b"deal,amount\r\nA,15\r\n"
    expected = hashlib.sha256(raw).hexdigest()
    for content in (raw, raw.replace(b"\r\n", b"\n")):
        source.write_bytes(content)
        assert _matches_release_text(source, expected)
    for content in (b"deal,amount\r\nA,15\n", b"deal,amount\nA,16\n", raw[:-2]):
        source.write_bytes(content)
        assert not _matches_release_text(source, expected)



def test_investigation_counts_only_covered_periods_and_preserves_discrepancies():
    from credit_atlas.absee_surveillance import investigation_queue

    unfiltered = investigation_queue(ROOT)
    assert unfiltered["counts"] == {
        "observed_periods": 103, "checked_periods": 103,
        "uncovered_periods": 0, "unresolved_periods": 86,
    }
    assert len(unfiltered["rows"]) == 86
    assert unfiltered["release_id"] == report(ROOT)["release_id"]
    assert unfiltered["cross_deal_recovery_residual_total"] is None
    assert not unfiltered["live_monitoring_qualified"]
    assert not unfiltered["amendment_detection_qualified"]
    assert not unfiltered["review_ownership_qualified"]
    assert all(row["root_cause_resolved"] == "No" for row in unfiltered["rows"])

    literal = investigation_queue(ROOT, {"category": "literal_dpd_bucket"})
    assert literal["counts"] == {
        "observed_periods": 103, "checked_periods": 23,
        "uncovered_periods": 80, "unresolved_periods": 1,
    }
    assert [
        (r["deal_id"], r["checked_periods"], r["uncovered_periods"])
        for r in literal["by_deal"]
    ] == [("TOYOTA-2022-B", 0, 51), ("TOYOTA-2024-B", 0, 29), ("NISSAN-2024-B", 23, 0)]
    assert literal["rows"][0]["report_date"] == "2025-06-30"
    assert literal["rows"][0]["dpd_literal_exact_fields"] == "2"

    july = investigation_queue(ROOT, {
        "deal_id": "NISSAN-2024-B", "category": "chargeoff_amount",
        "from_month": "2025-07", "to_month": "2025-07",
    })
    assert july["counts"]["checked_periods"] == july["counts"]["unresolved_periods"] == 1
    row = july["rows"][0]
    assert row["recovery_tie_status"] == "TIED"
    assert row["asset_chargeoff_amount_source_signed_usd"] == "655185.56000000"
    assert row["certificate_chargeoff_amount_source_signed_usd"] == "-59000.49"
    assert row["abs_ee_source_url"].startswith("https://www.sec.gov/")
    assert row["certificate_source_url"].startswith("https://www.sec.gov/")


def test_investigation_distinguishes_no_match_no_coverage_and_no_period():
    from credit_atlas.absee_surveillance import investigation_queue

    base = {"category": "chargeoff_amount", "from_month": "2025-08", "to_month": "2025-08"}
    for deal, covered, observed in (
        ("NISSAN-2024-B", 1, 1), ("TOYOTA-2024-B", 0, 1),
    ):
        result = investigation_queue(ROOT, {**base, "deal_id": deal})
        assert result["counts"] == {
            "observed_periods": observed, "checked_periods": covered,
            "uncovered_periods": observed - covered, "unresolved_periods": 0,
        }
        assert not result["rows"]
    outside = investigation_queue(ROOT, {**base, "from_month": "2028-01", "to_month": ""})
    assert outside["counts"]["observed_periods"] == 0


@pytest.mark.parametrize("query", [
    {"category": "missing"}, {"deal_id": "unknown"}, {"extra": "x"},
    {"from_month": "2025-1"}, {"to_month": "2025-13"},
    {"from_month": "2025-09", "to_month": "2025-08"},
])
def test_investigation_rejects_unrecognized_scopes(query):
    from credit_atlas.absee_surveillance import investigation_queue

    with pytest.raises(ValueError):
        investigation_queue(ROOT, query)
