"""Independent role and live evidence checks. All signing keys are ephemeral test data."""

from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from credit_atlas import finance_signoff as sign
from credit_atlas.excel_workbench import review_studies
from tests import test_portfolio_reviews as reviews_tests

portfolio_fixture = reviews_tests.fixture


@pytest.fixture
def actors():
    maker = Ed25519PrivateKey.generate()
    checker = Ed25519PrivateKey.generate()

    def entry(key, name):
        return {
            "principal": name,
            "public_key_hex": key.public_key().public_bytes_raw().hex(),
            "enabled": True,
        }

    today = datetime.now(UTC).date()
    policy = {
        "scheme": sign.SCHEME,
        "valid_from": today.isoformat(),
        "valid_until": today.isoformat(),
        "source_import_id": "import",
        "currency": "USD",
        "required_evidence": ["tail"],
        "maker": entry(maker, "analyst"),
        "reviewer": entry(checker, "independent"),
    }
    return maker, checker, policy


@pytest.mark.parametrize(
    "change",
    [
        "same_key",
        "same_person",
        "disabled",
        "future",
        "expired",
        "unbound",
        "bad_key",
        "extra",
        "empty",
        "duplicate",
    ],
)
def test_role_policy_denials(actors, change):
    _, _, policy = actors
    today = datetime.now(UTC).date()
    if change == "same_key":
        policy["reviewer"]["public_key_hex"] = policy["maker"]["public_key_hex"]
    if change == "same_person":
        policy["reviewer"]["principal"] = "ANALYST"
    if change == "disabled":
        policy["maker"]["enabled"] = 1
    if change == "future":
        policy["valid_from"] = (today + timedelta(days=1)).isoformat()
    if change == "expired":
        policy["valid_until"] = (today - timedelta(days=1)).isoformat()
    if change == "bad_key":
        policy["maker"]["public_key_hex"] = "zz"
    if change == "extra":
        policy["approval"] = True
    if change == "empty":
        policy["required_evidence"] = []
    raw = sign.encode(policy)
    if change == "duplicate":
        raw = b'{"currency":"EUR",' + raw[1:]
    with pytest.raises(ValueError):
        sign.policy_for(
            raw, sign.digest(raw) if change != "unbound" else "0" * 64, today
        )


def test_signature_order_replay_and_scope(monkeypatch, actors):
    maker, checker, policy = actors
    package = {"revision": 1, "workbook_sha256": "a" * 64}
    monkeypatch.setattr(sign, "snapshot", lambda *_: package)
    raw = sign.encode(policy)
    args = None, "export", raw, sign.digest(raw)
    first = maker.sign(sign.process(*args))
    second = checker.sign(sign.process(*args, first))
    receipt = sign.process(*args, first, second)
    assert receipt["status"] == "RESEARCH_SIGNATURES_VERIFIED"
    assert not any(
        receipt[k]
        for k in ("capital_approved", "accounting_approved", "public_release_approved")
    )
    for left, right in [
        (None, second),
        (first, first),
        (second, first),
        (first, second[:-1]),
        (first, maker.sign(sign.process(*args, first))),
    ]:
        with pytest.raises(ValueError):
            sign.process(*args, left, right)
    updated = sign.encode({**policy, "required_evidence": ["tail", "scenario"]})
    with pytest.raises(ValueError, match="signature"):
        sign.process(None, "export", updated, sign.digest(updated), first, second)
    for field, value in [("revision", 2), ("workbook_sha256", "b" * 64)]:
        prior = package[field]
        package[field] = value
        with pytest.raises(ValueError, match="signature"):
            sign.process(*args, first, second)
        package[field] = prior


def test_study_selection_rejects_ambiguous_workbook():
    ref = {"kind": "ecl", "id": "x"}
    review = {"evidence_refs": [ref], "snapshots": {"ecl:x": {"ecl_id": "x"}}}
    assert review_studies(review) == (None, {"ecl_id": "x"}, None)
    with pytest.raises(ValueError, match="one reviewed"):
        review_studies({**review, "evidence_refs": [ref, {"kind": "ecl", "id": "y"}]})


def test_real_review_history_and_export_freshness(
    portfolio_fixture, actors, monkeypatch
):
    service, payload = portfolio_fixture
    maker, checker, policy = actors
    source = payload["source_import_id"]
    policy["source_import_id"] = source
    p = {
        **payload,
        "owner": "analyst",
        "status": "reviewed",
        "assumptions_acknowledged": True,
    }
    saved = service.portfolio_reviews.save(p)
    query = {
        "import_id": source,
        "currency": "USD",
        "dimension": "region",
        "review_id": saved["id"],
    }
    engine = service.excel_workbench
    data = engine.payload(query)
    assert engine.payload({**query, "review_revision": "1"}) == data
    with pytest.raises(ValueError, match="revision changed"):
        engine.payload({**query, "review_revision": "2"})
    rows = list(sign.result_rows(data["review"]))
    sign.verify_rows(rows, data["review"])
    with pytest.raises(ValueError, match="value mismatch"):
        sign.verify_rows(
            [(*rows[0][:4], rows[0][4] + 1, rows[0][5]), *rows[1:]], data["review"]
        )
    with pytest.raises(ValueError, match="scope mismatch"):
        sign.verify_rows(rows[:-1], data["review"])
    assert data["scenario"] is None and data["ecl"] is None
    assert data["tail"]["tail_id"] == p["evidence_refs"][0]["id"]
    # This unit covers the database and receipt layers independently of the JS runtime.
    monkeypatch.setattr(engine, "guard", lambda: None)
    monkeypatch.setattr(sign, "check_cells", lambda *_: None)
    folder = service.root / "artifacts/private/excel-export-0123456789ab"
    folder.mkdir()
    file = folder / "portfolio.xlsx"
    file.write_bytes(b"fixture")
    encoded = sign.encode(data)
    (folder / "input.json").write_bytes(encoded)
    receipt = {
        "status": "VERIFIED_PRIVATE_XLSX_EXPORT",
        "visibility": "private",
        "public_release_approved": False,
        "import_id": source,
        "filters": data["inventory"]["filters"],
        "input_sha256": sign.digest(encoded),
        "workbook_sha256": sign.digest(file.read_bytes()),
        "methods": engine.methods,
    }
    (folder / "excel-complete.json").write_bytes(sign.encode(receipt))
    raw = sign.encode(policy)
    args = service, folder.name, raw, sign.digest(raw)
    a = maker.sign(sign.process(*args))
    b = checker.sign(sign.process(*args, a))
    assert sign.process(*args, a, b)["package"]["revision"] == 1
    for update in [
        {"currency": "JPY"},
        {"required_evidence": ["scenario"]},
        {"maker": {**policy["maker"], "principal": "other"}},
    ]:
        with pytest.raises(ValueError):
            sign.snapshot(service, folder.name, policy | update)
    file.write_bytes(b"edit")
    with pytest.raises(ValueError, match="integrity"):
        sign.process(*args, a, b)
    file.write_bytes(b"fixture")
    service.portfolio_reviews.save(
        {**p, "title": "revised", "id": saved["id"], "revision": 1}
    )
    with pytest.raises(ValueError, match="Stale"):
        sign.process(*args, a, b)
    service.portfolio_reviews.save(
        {**p, "status": "archived", "id": saved["id"], "revision": 2}
    )
    with pytest.raises(ValueError, match="active"):
        sign.process(*args, a, b)
    with pytest.raises(ValueError, match="export ID"):
        sign.process(service, "../outside", raw, sign.digest(raw))


def test_readonly_service_cannot_create_missing_store(tmp_path):
    with pytest.raises(FileNotFoundError):
        sign.private_service(tmp_path)
    assert not (tmp_path / "artifacts").exists()
