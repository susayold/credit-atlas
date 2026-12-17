"""Synthetic count exceptions, with no borrower identifiers in reports."""

import json
from datetime import date
from io import BytesIO
import pytest
from scripts.audit_woart_uncoded_zero import extract, compare_month, pinned, cents

DAY = date(2025, 1, 31)
ROW = """<assets><assetTypeNumber>A</assetTypeNumber><assetNumber>PRIVATE</assetNumber>
<reportingPeriodEndingDate>01-31-2025</reportingPeriodEndingDate>
<reportingPeriodBeginningLoanBalanceAmount>3.29</reportingPeriodBeginningLoanBalanceAmount>
<reportingPeriodActualEndBalanceAmount>0</reportingPeriodActualEndBalanceAmount></assets>"""


def test_retrospective_only():
    rows = extract(BytesIO(ROW.encode()), DAY)
    key = ("A", "PRIVATE")
    assert rows[key] == (329, 0, ())
    known = compare_month(DAY.isoformat(), rows, [1, 0, 0, 0, 1], {key: (0, 0, ("1",))})
    assert "PRIVATE" not in json.dumps(known)
    assert known["retrospective_delta"] == 0
    assert known["raw_delta"] == -1 and known["hypothetical_delta"] == 0
    assert known["following_month_states"] == {"zero_code_1": 1}
    end = compare_month(DAY.isoformat(), rows, [1, 1, 0, 0, 0], None)
    assert end["raw_delta"] == 0 and end["hypothetical_delta"] == 1
    assert end["retrospective_delta"] is None
    assert end["following_month_states"] is None


def test_states_do_not_infer_causality():
    rows = {i: (100, 0, ()) for i in range(5)}
    rows.update({5: (3, -1, ()), 6: (0, 0, ()), 7: (2, 0, ("1",))})
    later = {0: (0, 0, ()), 1: (0, 1, ()), 2: (0, 0, ("4",)), 3: (0, 0, ("1", "4"))}
    report = compare_month("2025-02-28", rows, [8, 7, 0, 0, 1], later)
    assert report["negative"] == report["nonzero"] == 1
    assert report["newly_zero_uncoded"] == 5
    assert report["following_month_states"] == {
        "missing": 1,
        "other_codes": 2,
        "nonzero": 1,
        "zero_uncoded": 1,
    }


@pytest.mark.parametrize(
    "bad",
    [
        ROW.replace("01-31", "01-30"),
        ROW.replace("PRIVATE", ""),
        "<items>" + ROW + ROW + "</items>",
        ROW.replace("3.29", "3.291"),
        "<items/>",
    ],
)
def test_reject_bad_panel(bad):
    with pytest.raises(ValueError):
        extract(BytesIO(bad.encode()), DAY)


def test_integrity_and_issuer_identity(tmp_path):
    file = tmp_path / "sample"
    file.write_text("changed")
    with pytest.raises(ValueError):
        pinned(file, "0" * 64)
    with pytest.raises(ValueError):
        compare_month("2025-02-28", {}, [1, 0, 0, 0, 0], None)
    assert cents("-2.20") == -220
