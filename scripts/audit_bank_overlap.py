"""Cross-check the 100 bp scenario against verified JSON with DuckDB."""

import argparse
from decimal import Decimal
from pathlib import Path

import duckdb
from credit_atlas.bank_overlap import report
from credit_atlas.bank_panel import verify_acquisition


def check(root, acquisition_id, as_of):
    result = report(root, acquisition_id, as_of, 100)
    folder, _ = verify_acquisition(root, acquisition_id)
    with duckdb.connect() as conn:
        for x in result["quarters"]:
            filename = str(folder / ("financials-" + x["report_date"] + ".json"))
            res = conn.execute(
                """with r as (select unnest(data) as line from read_json_auto(?)), b as
        (select line.data.CERTCONS::int parent_id,line.data.ASSET::bigint a,line.data.EQ::bigint e from r)
        select count(*), count(*) filter (where parent_id=0),count(*) filter(where parent_id=0 and a>0 and e is not null),
        sum(a) filter(where parent_id=0 and a>0 and e is not null),sum(e) filter(where parent_id=0 and a>0 and e is not null),
        count(*) filter(where parent_id=0 and a>0 and e*100<a and e>=0) from b""",
                [filename],
            ).fetchone()
            t = x["matched_sensitivity"]
            if res != (
                x["reported"],
                x["roots"],
                x["matched"],
                int(t["matched_assets"]),
                int(t["matched_equity"]),
                t["newly_negative"],
            ):
                raise ValueError("Quarter totals disagree")
            if Decimal(t["post_equity"]) != res[4] - Decimal(res[3]) / 100:
                raise ValueError("Post-shock equity mismatch")

    return len(result["quarters"]) * 7


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("acquisition_id")
    p.add_argument("--as-of", required=True)
    print(check(**vars(p.parse_args())), "comparisons passed")
