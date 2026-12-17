import hashlib
import json

import pytest

from credit_atlas.affordability_review import CONTEXT, GROUPS, reconcile


@pytest.fixture
def case():
    payload = {
        "case_ref": "c",
        "scope": "individual",
        "scope_ref": "one",
        "members": 1,
        "currency": "USD",
        "as_of": "2026-02-01",
        "coverage": dict.fromkeys(GROUPS, True),
        "policy": {
            "policy_ref": None,
            "max_total_dti_fraction": None,
            "min_monthly_residual": None,
        },
    }
    docs = {"statement": b"synthetic fixture"}
    review = {
        "context": {k: payload[k] for k in CONTEXT},
        "prepared_by": "maker",
        "reviewed_by": "reviewer",
        "reviewed_on": "2026-01-30",
        "documents": {
            "statement": {
                "sha256": hashlib.sha256(docs["statement"]).hexdigest(),
                "available_on": "2026-01-29",
                "valid_through": "2026-02-28",
            }
        },
        "groups": {},
    }
    for g, amount in zip(GROUPS, ["5000", "4000", "1200", "500", "800"], strict=True):
        item = {
            "amount": amount,
            "evidence_ref": "statement",
            "period": "monthly",
            "valid_through": "2026-02-28",
        }
        payload[g] = [dict(item, ref=g)]
        flow = "pay" if g.endswith("income") else g
        review["groups"][g] = {
            "complete": True,
            "coverage_document": "statement",
            "lines": {g: dict(item, locator=g, cashflow_id=flow)},
        }
    return payload, review, docs


def run(case):
    p, r, d = case
    raw = json.dumps(r).encode()
    return reconcile(p, raw, hashlib.sha256(raw).hexdigest(), d)


def test_matching_is_private_and_does_not_approve(case):
    result = run(case)
    assert not result["overlap_review_required"]
    assert not result["obligation_uniqueness_verified"]
    assert result["matched_lines"] == dict.fromkeys(GROUPS, 1)
    assessment = result["assessment"]
    assert assessment["baseline"]["total_dti_fraction"]["decimal50"] == "0.26"
    assert (
        assessment["baseline"]["monthly_residual_after_expenses_and_debt"]["decimal50"]
        == "1500"
    )
    assert (
        not assessment["income_verification_qualified"]
        and assessment["credit_decision"] is None
    )
    assert (
        not result["source_contents_verified"]
        and not result["reviewer_identity_authenticated"]
    )
    assert "synthetic fixture" not in json.dumps(result)


def test_zero_debt_requires_coverage(case):
    p, r, _ = case
    p["debt_payments"] = []
    group = r["groups"]["debt_payments"]
    group["lines"] = {}
    assert run(case)["matched_lines"]["debt_payments"] == 0
    group["coverage_document"] = "missing"
    with pytest.raises(ValueError, match="coverage"):
        run(case)


def test_aliasing_file_cannot_mask_duplicate_field(case):
    p, r, d = case
    d["alias"] = d["statement"]
    r["documents"]["alias"] = r["documents"]["statement"]
    p["debt_payments"][0]["evidence_ref"] = "alias"
    r["groups"]["debt_payments"]["lines"]["debt_payments"].update(
        evidence_ref="alias", locator="RECURRING_EXPENSES"
    )
    with pytest.raises(ValueError, match="reused"):
        run(case)


@pytest.mark.parametrize("field", ["cashflow_id", "locator"])
def test_overlap_with_different_labels(case, field):
    case[1]["groups"]["proposed_payments"]["lines"]["proposed_payments"][field] = (
        "Debt_payments"
    )
    with pytest.raises(ValueError, match="duplicate|reused"):
        run(case)


@pytest.mark.parametrize("key", ["amount", "period", "evidence_ref", "valid_through"])
def test_review_fields_bound(case, key):
    case[1]["groups"]["gross_income"]["lines"]["gross_income"][key] = "changed"
    with pytest.raises(ValueError, match="differs"):
        run(case)


@pytest.mark.parametrize(
    "key,value", [("available_on", "2026-01-31"), ("valid_through", "2026-01-31")]
)
def test_timing(case, key, value):
    case[1]["documents"]["statement"][key] = value
    with pytest.raises(ValueError, match="window"):
        run(case)


@pytest.mark.parametrize(
    "kind", ["scope", "identity", "review", "file", "coverage", "omission", "extra"]
)
def test_untrusted_inputs(case, kind):
    p, r, d = case
    if kind == "scope":
        r["context"]["members"] = True
    if kind == "identity":
        r["reviewed_by"] = "MAKER"
    if kind == "review":
        r["reviewed_on"] = "2026-02-02"
    if kind == "file":
        d["statement"] += b"!"
    if kind == "coverage":
        r["groups"]["net_income"]["complete"] = 1
    if kind == "omission":
        p["gross_income"] = []
    if kind == "extra":
        r["groups"]["debt_payments"]["lines"]["other"] = {}
    with pytest.raises(ValueError):
        run(case)


def test_pinned_digest_and_no_duplicate_review_keys(case):
    p, r, d = case
    with pytest.raises(ValueError, match="review digest"):
        reconcile(p, json.dumps(r).encode(), "0" * 64, d)
    raw = b'{"context":1,"context":2}'
    with pytest.raises(ValueError, match="duplicate"):
        reconcile(p, raw, hashlib.sha256(raw).hexdigest(), d)


@pytest.mark.parametrize(
    ("amount", "period", "expected"),
    [
        ("6000", "annual", True),
        ("1500", "quarterly", True),
        ("500", "monthly", True),
        ("6000.01", "annual", False),
    ],
)
def test_different_ids_across_documents_keep_both_obligations(
    case, amount, period, expected
):
    from credit_atlas.affordability import assess

    payload, review, docs = case
    docs["contract"] = b"second synthetic document"
    review["documents"]["contract"] = {
        **review["documents"]["statement"],
        "sha256": hashlib.sha256(docs["contract"]).hexdigest(),
    }
    group = "proposed_payments"
    for row in (payload[group][0], review["groups"][group]["lines"][group]):
        row.update(evidence_ref="contract", amount=amount, period=period)
    original = assess(payload)
    result = run(case)
    assert result["assessment"] == original
    assert result["overlap_review_required"] is expected
    assert not result["obligation_uniqueness_verified"]
    assert result["cross_document_amount_matches"] == (
        [
            [
                {
                    "group": "debt_payments",
                    "ref": "debt_payments",
                    "document": "statement",
                },
                {"group": group, "ref": group, "document": "contract"},
            ]
        ]
        if expected
        else []
    )
