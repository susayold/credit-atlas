"""Pinned BoC-BoE debt-in-default amounts and revision diagnostics."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from statistics import median

EDITIONS = {
    2025: "0d72824538b1e11a36ab4a768f9f07508a4d4d57abb0a7ac963d6b08f95cf8e8",
    2026: "a73b394ef40d19390cde5ba87dcf66c19741a71e51728dc5ae57dca098aca49d",
}


CREDITORS = (
    "IMF",
    "IBRD",
    "IDA",
    "IADB",
    "PARIS_CLUB",
    "CHINA",
    "OTHER_OFFICIAL_CREDITORS",
    "PRIVATE_CREDITORS",
    "FC_BANK_LOANS",
    "FC_BONDS",
    "LC_DEBT",
)


def component_bridge(rows):
    """Decompose the published WORLD gap without attributing a residual to any creditor."""
    periods = defaultdict(list)
    for row in rows.values():
        if not row["world"]:
            periods[row["year"]].append(row)
    result = []
    for coverage in annual(rows):
        year = coverage["year"]
        world = rows[f"WORLD_{year}"]
        group = periods[year]
        if coverage["unallocated_difference"] is None or not world["creditors"]:
            result.append({"year": year, "status": "not_comparable"})
            continue
        world_sum = sum(map(Decimal, world["creditors"].values()))
        country_sums = defaultdict(Decimal)
        counts = defaultdict(int)
        excluded = Decimal(0)
        discrepancies = []
        unmatched = []
        aligned = Decimal(0)
        for row in sorted(group, key=lambda r: r["code"]):
            items = row["creditors"]
            for key, value in items.items():
                country_sums[key] += Decimal(value)
                counts[key] += 1
            subtotal = sum(map(Decimal, items.values()), Decimal(0))
            if row["status"] != "reported":
                excluded += subtotal
                if items:
                    unmatched.append(
                        {
                            "code": row["code"],
                            "total_status": row["status"],
                            "observed_components": items,
                            "subtotal": str(subtotal),
                        }
                    )
                continue
            delta = subtotal - Decimal(row["raw"])
            aligned += delta
            if delta or not items:
                discrepancies.append(
                    {
                        "code": row["code"],
                        "total": row["raw"],
                        "observed_components": items,
                        "observed_subtotal": str(subtotal) if items else None,
                        "contribution": str(delta),
                    }
                )
        terms = {
            "world_less_observed_components": Decimal(world["raw"]) - world_sum,
            "world_components_less_all_country_components": world_sum
            - sum(country_sums.values()),
            "components_outside_country_total_scope": excluded,
            "in_scope_components_less_country_totals": aligned,
        }
        gap = Decimal(coverage["unallocated_difference"])
        if sum(terms.values()) != gap:
            raise ValueError("Component bridge does not reconcile")
        fields = {}
        for key in CREDITORS:
            global_value = world["creditors"].get(key)
            value = country_sums.get(key)
            fields[key] = {
                "world": global_value,
                "country_observations": counts[key],
                "observed_subtotal": str(value) if value is not None else None,
                "difference": str(Decimal(global_value) - value)
                if global_value is not None and value is not None
                else None,
            }
        result.append(
            {
                "year": year,
                "status": "arithmetic_reconciled",
                "world_gap": str(gap),
                "terms": {k: str(v) for k, v in terms.items()},
                "creditor_coverage": fields,
                "country_exceptions": discrepancies,
                "excluded_totals": unmatched,
            }
        )
    return result


def project(payload, edition):
    field = f"DEBT_TOTAL_{edition}"
    if (
        payload["groupDetail"]["label"] != f"Debt data {edition}"
        or payload["seriesDetail"][field]["label"] != f"TOTAL_{edition}"
    ):
        raise ValueError("Edition mismatch")
    result = {}
    for row in payload["observations"]:
        m = re.fullmatch(r"(WORLD|[A-Z]{3})_([0-9]{4})", row["k"])
        if not m or m[2] != row["DEBT_YEAR"]["v"] or row["k"] in result:
            raise ValueError("Invalid or duplicate country-year")
        year = int(m[2])
        world = m[1] == "WORLD"
        if world != (row["DEBT_COUNTRY_GROUP"]["v"] == "World"):
            raise ValueError("World scope mismatch")
        raw = None
        if field in row:
            raw = row[field]["v"]
            if (
                not re.fullmatch(r"-?[0-9]{1,12}(?:\.[0-9]{1,6})?", raw)
                or year >= edition
            ):
                raise ValueError("Unexpected annual amount")
        creditors = {}
        for key in CREDITORS:
            name = f"DEBT_{key}_{edition}"
            if name in row:
                value = row[name]["v"]
                if (
                    not re.fullmatch(r"-?[0-9]{1,12}(?:\.[0-9]{1,6})?", value)
                    or year >= edition
                ):
                    raise ValueError("Unexpected creditor observation")
                creditors[key] = value
        result[row["k"]] = {
            "creditors": creditors,
            "code": m[1],
            "year": year,
            "name": row["DEBT_COUNTRY"]["v"],
            "world": world,
            "raw": raw,
            "status": "outside_edition"
            if year >= edition
            else "missing"
            if raw is None
            else "negative_review"
            if Decimal(raw) < 0
            else "reported",
        }
    return result


def load(path, edition):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != EDITIONS[edition]:
        raise ValueError("New source revision requires a separate review")
    rows = project(json.loads(data), edition)
    if (
        len(rows) != 11022
        or len({r["code"] for r in rows.values()}) != 167
        or any(not 1960 <= r["year"] <= 2025 for r in rows.values())
    ):
        raise ValueError("Panel coverage changed")
    return rows


def annual(rows):
    years = defaultdict(list)
    for r in rows.values():
        if not r["world"]:
            years[r["year"]].append(r)
    result = []
    for y, group in sorted(years.items()):
        world = rows[f"WORLD_{y}"]
        valid = [Decimal(r["raw"]) for r in group if r["status"] == "reported"]
        subtotal = sum(valid) if valid else None
        gap = None
        if subtotal is not None and world["status"] == "reported":
            gap = str(Decimal(world["raw"]) - subtotal)
        result.append(
            {
                "year": y,
                "world_raw": world["raw"],
                "world_status": world["status"],
                "country_count": len(group),
                "reported_nonnegative": len(valid),
                "source_zeroes": valid.count(0),
                "negative_review": sum(r["status"] == "negative_review" for r in group),
                "observed_subtotal": str(subtotal) if valid else None,
                "unallocated_difference": gap,
            }
        )
    return result


def compare(left, right, code):
    if left.keys() != right.keys():
        raise ValueError("Release keys differ")
    timeline = []
    for key, a in sorted(left.items()):
        if a["code"] != code:
            continue
        b = right[key]
        change = None
        if a["status"] == b["status"] == "reported":
            change = str(Decimal(b["raw"]) - Decimal(a["raw"]))
        timeline.append(
            {
                "year": a["year"],
                "edition_2025": a,
                "edition_2026": b,
                "revision": change,
            }
        )
    if not timeline:
        raise ValueError("Unknown source code")
    return timeline


WDI_HASH = "919e8c164a8ae0bbbb770f2c0b5e6c3656a8221e0a1236bb7018daf6ea98c06f"
WDI_URL = (
    "https://api.worldbank.org/v2/en/indicator/DT.DOD.DECT.GN.ZS?downloadformat=csv"
)


def debt_context(path):
    import csv
    import io
    from zipfile import ZipFile

    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != WDI_HASH:
        raise ValueError("Review the new WDI vintage before use")
    with ZipFile(io.BytesIO(raw)) as z:

        def table(prefix):
            (name,) = [n for n in z.namelist() if n.startswith(prefix)]
            return list(csv.reader(io.StringIO(z.read(name).decode("utf-8-sig"))))

        meta = table("Metadata_Country_")
        indicators = table("Metadata_Indicator_")
        data = table("API_")
    series = "DT.DOD.DECT.GN.ZS"
    if (
        indicators[1][:2] != [series, "External debt stocks (% of GNI)"]
        or data[0][1] != "World Development Indicators"
    ):
        raise ValueError("Wrong economic definition")
    countries = {r[0] for r in meta[1:] if r[1].strip()}
    years = list(range(1960, 2026))
    if data[4][4:-1] != list(map(str, years)):
        raise ValueError("Wrong annual coverage")
    series_by_code = {}
    for row in data[5:]:
        code = row[1]
        if code not in countries:
            continue
        if row[3] != series or code in series_by_code:
            raise ValueError("Wrong indicator or duplicate WDI economy")
        series_by_code[code] = {
            year: value or None for year, value in zip(years, row[4:-1], strict=True)
        }
    return data[2][1], series_by_code


def overlay(timeline, context, gni_drop_bps):
    if type(gni_drop_bps) is not int or not 0 <= gni_drop_bps < 10000:
        raise ValueError("Explicit denominator shock in [0,10000) bps required")
    for row in timeline:
        code = row["edition_2026"]["code"]
        year = row["year"]
        value = context.get(code, {}).get(year)
        scenario = None
        if value is not None:
            ratio = Decimal(value)
            if not ratio.is_finite() or ratio < 0:
                raise ValueError("Invalid debt ratio")
            scenario = str(ratio * 10000 / (10000 - gni_drop_bps))
        row["external_debt_gni_pct"] = value
        row["external_debt_gni_pct_assumed"] = scenario
        row["wdi_status"] = (
            "unmatched_or_aggregate"
            if code not in context
            else "missing"
            if value is None
            else "reported"
        )
        peers = (
            [
                Decimal(values[year])
                for key, values in context.items()
                if key != code and values.get(year) is not None
            ]
            if code in context
            else []
        )
        if any(not v.is_finite() or v < 0 for v in peers):
            raise ValueError("Invalid peer ratio")
        row["same_year_peers_reported"] = len(peers)
        row["other_economies_median_pct"] = str(median(peers)) if peers else None
    return timeline


def report(directory, code, gni_drop_bps):
    release, context = debt_context(directory / "debt.zip")
    vintages = {y: load(directory / f"{y}.json", y) for y in EDITIONS}
    return {
        "units": "USD millions",
        "measure": "DEBT_TOTAL, stock of sovereign debt in default",
        "sources": [
            {
                "edition": y,
                "sha256": digest,
                "url": f"https://www.bankofcanada.ca/valet/observations/group/DEBT_{y}/json",
            }
            for y, digest in EDITIONS.items()
        ],
        "timeline": overlay(
            compare(vintages[2025], vintages[2026], code), context, gni_drop_bps
        ),
        "wdi": {
            "url": WDI_URL,
            "sha256": WDI_HASH,
            "last_updated": release,
            "gni_drop_bps": gni_drop_bps,
            "scenario": "Hold external debt fixed, reduce GNI denominator only. No default response estimated.",
        },
        "annual_coverage": {str(y): annual(r) for y, r in vintages.items()},
        "component_reconciliation": {
            "scope": "Observed creditor entries only. Domestic fiscal arrears, aggregates and rates excluded.",
            "interpretation": "Arithmetic decomposition only. Missing entries remain unknown. No correction or causal allocation.",
            "editions": {str(y): component_bridge(r) for y, r in vintages.items()},
        },
        "first_publication_verified": False,
        "borrower_default_label": None,
        "model_qualified": False,
        "public_release_approved": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("code")
    parser.add_argument("--gni-drop-bps", type=int, required=True)
    print(json.dumps(report(**vars(parser.parse_args())), allow_nan=False))
