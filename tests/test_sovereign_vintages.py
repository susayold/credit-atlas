import pytest

from credit_atlas.sovereign_vintages import (
    annual,
    compare,
    debt_context,
    load,
    overlay,
    project,
)


def series(edition, rows):
    key = f"DEBT_TOTAL_{edition}"
    result = []
    for code, year, amount in rows:
        r = {
            "k": f"{code}_{year}",
            "DEBT_YEAR": {"v": str(year)},
            "DEBT_COUNTRY": {"v": code},
            "DEBT_COUNTRY_GROUP": {"v": "World" if code == "WORLD" else "Example"},
        }
        if amount is not None:
            r[key] = {"v": amount}
        result.append(r)
    return project(
        {
            "groupDetail": {"label": f"Debt data {edition}"},
            "seriesDetail": {key: {"label": f"TOTAL_{edition}"}},
            "observations": result,
        },
        edition,
    )


def test_global_difference_and_missing():
    table = series(
        2026,
        [
            ("WORLD", 2024, "8.05"),
            ("ABC", 2024, "7"),
            ("DEF", 2024, None),
            ("GHI", 2024, "0"),
            ("JKL", 2024, "-1.2"),
        ],
    )
    r = annual(table)[0]
    assert r["unallocated_difference"] == "1.05"
    assert r["reported_nonnegative"] == 2 and r["source_zeroes"] == 1
    assert r["negative_review"] == 1
    assert table["DEF_2024"]["status"] == "missing"


def test_no_imputation_and_same_year_only():
    a = series(2025, [("ABC", 2023, "2.2"), ("ABC", 2024, "0"), ("ABC", 2025, None)])
    b = series(2026, [("ABC", 2023, "2.0"), ("ABC", 2024, None), ("ABC", 2025, "8")])
    t = overlay(
        compare(a, b, "ABC"), {"ABC": {2023: "18", 2024: None, 2025: "7"}}, 1000
    )
    assert t[0]["revision"] == "-0.2" and t[0]["external_debt_gni_pct_assumed"] == "20"
    assert (
        t[1]["wdi_status"] == "missing"
        and t[1]["external_debt_gni_pct_assumed"] is None
    )
    assert t[1]["revision"] is None and t[2]["revision"] is None
    assert t[2]["edition_2025"]["status"] == "outside_edition"
    with pytest.raises(ValueError):
        compare(a, {}, "ABC")
    with pytest.raises(ValueError):
        compare(a, b, "DEF")


def test_world_does_not_inherit_country_debt():
    r = series(2025, [("WORLD", 2023, "1")])
    result = overlay(compare(r, r, "WORLD"), {"ABC": {2023: "5"}}, 0)[0]
    assert result["wdi_status"] == "unmatched_or_aggregate"
    assert result["external_debt_gni_pct"] is None


@pytest.mark.parametrize("shock", [-1, 10000, True, 0.1])
def test_shock(shock):
    with pytest.raises(ValueError):
        overlay([], {}, shock)


@pytest.mark.parametrize(
    "rows",
    [
        [("ABC", 2025, "0")],
        [("ABC", 2020, "inf")],
        [("AC", 2020, "5")],
        [("ABC", 2022, "1"), ("ABC", 2022, "1")],
    ],
)
def test_schema(rows):
    with pytest.raises(ValueError):
        series(2025, rows)


def test_changed_vintage_rejected(tmp_path):
    path = tmp_path / "data"
    path.write_bytes(b"unreviewed revision")
    with pytest.raises(ValueError):
        load(path, 2026)
    with pytest.raises(ValueError):
        debt_context(path)


def test_peer_excludes_selected_and_ignores_other_years():
    r = series(2025, [("ABC", 2023, "1")])
    obs = {
        "ABC": {2023: "2"},
        "DEF": {2023: "10"},
        "GHI": {2023: "14"},
        "JKL": {2024: "200"},
    }
    result = overlay(compare(r, r, "ABC"), obs, 0)[0]
    assert result["same_year_peers_reported"] == 2
    assert result["other_economies_median_pct"] == "12"


def test_creditor_gap_decomposition_keeps_absent_and_negative_totals_separate():
    from credit_atlas.sovereign_vintages import component_bridge

    table = series(
        2026,
        [
            ("WORLD", 2025, "100.00"),
            ("ABC", 2025, "88.00"),
            ("DEF", 2025, None),
            ("GHI", 2025, "-1"),
            ("JKL", 2025, "0.00"),
        ],
    )
    for code, creditors in {
        "WORLD": {"IDA": "50.00", "IBRD": "49.99"},
        "ABC": {"IDA": "45", "IBRD": "49"},
        "DEF": {"IDA": "2.00"},
        "GHI": {"IDA": "3.00"},
        "JKL": {"IDA": "0.00"},
    }.items():
        table[code + "_2025"]["creditors"] = creditors
    (row,) = component_bridge(table)
    assert row["world_gap"] == "12.00"
    assert row["terms"] == {
        "world_less_observed_components": "0.01",
        "world_components_less_all_country_components": "0.99",
        "components_outside_country_total_scope": "5.00",
        "in_scope_components_less_country_totals": "6.00",
    }
    assert [item["total_status"] for item in row["excluded_totals"]] == [
        "missing",
        "negative_review",
    ]
    assert row["creditor_coverage"]["IDA"]["country_observations"] == 4
    assert row["creditor_coverage"]["IMF"]["observed_subtotal"] is None
    assert [item["code"] for item in row["country_exceptions"]] == ["ABC"]
    assert table["ABC_2025"]["raw"] == "88.00"


def test_creditor_fields_exclude_fiscal_arrears_rates_and_repeated_totals():
    from credit_atlas.sovereign_vintages import component_bridge

    rows = []
    for code, total in [("WORLD", "50.00"), ("NER", "44.00")]:
        row = {
            "k": code + "_2025",
            "DEBT_YEAR": {"v": "2025"},
            "DEBT_COUNTRY": {"v": code},
            "DEBT_COUNTRY_GROUP": {"v": "World" if code == "WORLD" else "Example"},
            "DEBT_TOTAL_2026": {"v": total},
            "DEBT_TOTAL_DEBT_2026": {"v": total},
            "DEBT_FISCAL_ARREARS_2026": {"v": "123.00"},
            "DEBT_IDA_2026": {"v": "6.00"},
            "DEBT_PARIS_CLUB_2026": {"v": "11.00"},
            "DEBT_CHINA_2026": {"v": "11.00"},
            "DEBT_OTHER_OFFICIAL_CREDITORS_2026": {"v": "22.00"},
            "DEBT_DEFRATE_WORLD_GDP_2026": {"v": "0.37"},
        }
        rows.append(row)
    payload = {
        "groupDetail": {"label": "Debt data 2026"},
        "seriesDetail": {"DEBT_TOTAL_2026": {"label": "TOTAL_2026"}},
        "observations": rows,
    }
    (row,) = component_bridge(project(payload, 2026))
    assert row["world_gap"] == "6.00"
    (detail,) = row["country_exceptions"]
    assert detail["observed_subtotal"] == "50.00" and detail["total"] == "44.00"
    assert detail["contribution"] == "6.00" and len(detail["observed_components"]) == 4
    rows[1]["DEBT_IDA_2026"]["v"] = "NaN"
    with pytest.raises(ValueError, match="creditor"):
        project(payload, 2026)


def test_no_world_components_or_edition_observations():
    from credit_atlas.sovereign_vintages import component_bridge

    result = component_bridge(
        series(
            2025,
            [
                ("WORLD", 2024, "10"),
                ("ABC", 2024, "10"),
                ("WORLD", 2025, None),
                ("ABC", 2025, None),
            ],
        )
    )
    assert result == [{"year": y, "status": "not_comparable"} for y in (2024, 2025)]
