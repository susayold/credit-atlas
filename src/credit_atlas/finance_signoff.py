"""Verify detached portfolio review signatures against an independently pinned role policy."""

import argparse
import hashlib
import io
import json
import math
import re
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from openpyxl import load_workbook

from .workspace import app_root

SCHEME = "CreditAtlas/finance-review/v1"


def require(condition, error):
    if not condition:
        raise ValueError(error)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    fields = dict(pairs)
    require(len(fields) == len(pairs), "Duplicate JSON key")
    return fields


def encode(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()


def policy_for(raw, pin, today):
    require(digest(raw) == pin, "Role policy digest mismatch")
    policy = json.loads(raw, object_pairs_hook=unique)
    require(
        isinstance(policy, dict)
        and set(policy)
        == {
            "scheme",
            "source_import_id",
            "currency",
            "valid_from",
            "valid_until",
            "maker",
            "reviewer",
            "required_evidence",
        }
        and policy["scheme"] == SCHEME,
        "Invalid finance policy",
    )
    require(
        date.fromisoformat(policy["valid_from"])
        <= today
        <= date.fromisoformat(policy["valid_until"]),
        "Inactive role policy",
    )
    kinds = policy["required_evidence"]
    require(
        isinstance(kinds, list)
        and kinds
        and all(k in ("ecl", "scenario", "tail") for k in kinds)
        and len(kinds) == len(set(kinds)),
        "Specify distinct required evidence kinds",
    )
    ids = set()
    keys = set()
    for role in ("maker", "reviewer"):
        actor = policy[role]
        require(
            isinstance(actor, dict)
            and set(actor) == {"principal", "public_key_hex", "enabled"}
            and actor["enabled"] is True,
            "Inactive or invalid role",
        )
        name = actor["principal"]
        key = actor["public_key_hex"]
        require(
            isinstance(name, str)
            and re.fullmatch("[A-Za-z0-9][A-Za-z0-9._-]{0,79}", name)
            and isinstance(key, str)
            and re.fullmatch("[0-9a-f]{64}", key),
            "Invalid principal or key",
        )
        require(
            name.lower() not in ids and key not in keys,
            "Independent principals and keys required",
        )
        ids.add(name.lower())
        keys.add(key)
    return policy


def result_rows(review):
    """Recreate the complete worksheet row contract from the immutable studies."""
    from .excel_workbench import review_studies

    scenario, ecl, tail = review_studies(review)
    currency = review["currency"]
    if scenario:
        for case in scenario["scenarios"]:
            (total,) = [r for r in case["aggregates"] if r["dimension"] == "total"]
            yield (
                "Factorized EL",
                case["id"],
                currency,
                None,
                float(total["research_el"]["decimal_50"]),
                scenario["scenario_id"],
            )
    if ecl:
        for row in ecl["probability_weighted_aggregates"]:
            if row["dimension"] == "total":
                yield (
                    "Weighted research ECL",
                    "Declared weighted scenarios",
                    currency,
                    None,
                    float(row["research_ecl"]["decimal_50"]),
                    ecl["ecl_id"],
                )
    if tail:
        for row in tail["results"]:
            for level in row["tails"]:
                for name in ("VaR", "ES"):
                    yield (
                        name,
                        row["id"],
                        currency,
                        float(level["alpha"]),
                        float(level[name.lower()]),
                        tail["tail_id"],
                    )


def verify_rows(rows, review):
    expected = list(result_rows(review))
    require(
        len(rows) == len(expected)
        and {row[5] for row in rows} == {ref["id"] for ref in review["evidence_refs"]},
        "Workbook study scope mismatch",
    )
    for row, target in zip(rows, expected, strict=True):
        require(
            row[:4] == target[:4]
            and row[5] == target[5]
            and type(row[4]) in (int, float)
            and math.isfinite(row[4])
            and math.isclose(row[4], target[4], rel_tol=1e-14, abs_tol=0),
            "Workbook study value mismatch",
        )


def check_cells(blob, review):
    book = load_workbook(
        io.BytesIO(blob), read_only=True, data_only=True, keep_links=False
    )
    try:
        sheet = book["Review"]
        require(
            [sheet["B" + str(i)].value for i in range(6, 11)]
            == [
                review["id"],
                review["revision"],
                review["status"],
                review["owner"],
                review["expires_on"],
            ]
            and book["Summary"]["B10"].value == review["source_import_id"],
            "Workbook review identity mismatch",
        )
        require(
            all(book["Audit"][cell].value == 0 for cell in ("D6", "D7")),
            "Workbook control mismatch",
        )
        rows = [
            row
            for row in book["ResearchResults"].iter_rows(
                min_row=6, max_col=6, values_only=True
            )
            if row[5] is not None
        ]
        verify_rows(rows, review)
    finally:
        book.close()


def snapshot(service, export, policy):
    require(re.fullmatch("excel-export-[a-f0-9]{12}", export), "Invalid export ID")
    root = (service.root / "artifacts/private").resolve()
    folder = root / export
    require(folder.resolve() == folder, "Redirected export")

    def read(name):
        path = folder / name
        require(path.resolve() == path, "Redirected export file")
        return path.read_bytes()

    raw = read("excel-complete.json")
    receipt = json.loads(raw, object_pairs_hook=unique)
    payload = read("input.json")
    book = read("portfolio.xlsx")
    workbench = service.excel_workbench
    workbench.guard()
    require(
        receipt.get("status") == "VERIFIED_PRIVATE_XLSX_EXPORT"
        and receipt.get("visibility") == "private"
        and receipt.get("public_release_approved") is False
        and receipt.get("methods") == workbench.methods
        and receipt["input_sha256"] == digest(payload)
        and receipt["workbook_sha256"] == digest(book),
        "Export integrity mismatch",
    )
    data = json.loads(payload, object_pairs_hook=unique)
    review = data.get("review")
    require(
        isinstance(review, dict)
        and review.get("status") == "reviewed"
        and review.get("assumptions_acknowledged") is True
        and review.get("owner") == policy["maker"]["principal"],
        "Reviewed owner package required",
    )
    require(
        receipt["import_id"] == review["source_import_id"] == policy["source_import_id"]
        and policy["currency"] == review["currency"] == receipt["filters"]["currency"]
        and receipt["filters"] == data["inventory"]["filters"],
        "Policy scope mismatch",
    )
    require(
        set(policy["required_evidence"])
        <= {r["kind"] for r in review["evidence_refs"]},
        "Missing required evidence",
    )
    check_cells(book, review)
    query = dict(
        import_id=receipt["import_id"], review_id=review["id"], **receipt["filters"]
    )
    current = workbench.payload(query)
    require(encode(current) == encode(data), "Stale export or revision")
    return {
        "export": export,
        "source_import_id": receipt["import_id"],
        "currency": review["currency"],
        "review_id": review["id"],
        "revision": review["revision"],
        "expires_on": review["expires_on"],
        "input_sha256": digest(payload),
        "workbook_sha256": digest(book),
        "receipt_sha256": digest(raw),
    }


def authenticate(actor, signature, message):
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(actor["public_key_hex"]))
    try:
        key.verify(signature, message)
    except InvalidSignature as exc:
        raise ValueError("Invalid detached signature") from exc


def process(
    service,
    export,
    raw_policy,
    policy_sha256,
    maker_signature=None,
    reviewer_signature=None,
):
    """Return exact bytes for external signing, or a current verification receipt."""
    today = datetime.now(UTC).date()
    policy = policy_for(raw_policy, policy_sha256, today)
    package = snapshot(service, export, policy)
    common = {"scheme": SCHEME, "policy_sha256": policy_sha256, "package": package}
    maker = encode(dict(**common, role="maker", principal=policy["maker"]["principal"]))
    if maker_signature is None:
        require(reviewer_signature is None, "Maker must sign first")
        return maker
    authenticate(policy["maker"], maker_signature, maker)
    reviewer = encode(
        dict(
            **common,
            role="reviewer",
            principal=policy["reviewer"]["principal"],
            maker_signature_sha256=digest(maker_signature),
        )
    )
    if reviewer_signature is None:
        return reviewer
    authenticate(policy["reviewer"], reviewer_signature, reviewer)
    now = datetime.now(UTC)
    require(today == now.date(), "UTC date changed during verification")
    return dict(
        **common,
        status="RESEARCH_SIGNATURES_VERIFIED",
        checked_at=now.isoformat(),
        maker=policy["maker"]["principal"],
        reviewer=policy["reviewer"]["principal"],
        maker_signature_sha256=digest(maker_signature),
        reviewer_signature_sha256=digest(reviewer_signature),
        accounting_approved=False,
        capital_approved=False,
        public_release_approved=False,
        visibility="private",
    )


def private_service(root):
    """Use only the local portfolio stores. Never initialize or update a review database."""
    from types import SimpleNamespace

    from .excel_workbench import ExcelWorkbench
    from .exposure_ecl_views import ExposureEclViews
    from .exposure_scenario_views import ExposureScenarioViews
    from .exposure_tail_views import ExposureTailViews
    from .exposure_views import ExposureViews
    from .portfolio_reviews import PortfolioReviews

    class Reader(PortfolioReviews):
        def __init__(self, service, path):
            self.service = service
            self.path = path

        def connect(self):
            return sqlite3.connect(
                self.path.as_uri() + "?mode=ro", uri=True, timeout=10
            )

    root = root.resolve(strict=True)
    path = root / "artifacts/private/reviews-portfolio.sqlite3"
    require(path.resolve(strict=True) == path, "Redirected review store")
    service = SimpleNamespace(
        root=root,
        exposure_views=ExposureViews(root),
        exposure_scenario_views=ExposureScenarioViews(root),
        exposure_ecl_views=ExposureEclViews(root),
        exposure_tail_views=ExposureTailViews(root),
    )
    service.portfolio_reviews = Reader(service, path)
    service.excel_workbench = ExcelWorkbench(service)
    return service


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["maker", "reviewer", "verify"])
    parser.add_argument("export")
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--policy-sha256", required=True)
    parser.add_argument("--maker-signature", type=Path)
    parser.add_argument("--reviewer-signature", type=Path)
    parser.add_argument("--root", type=Path, default=app_root())
    args = parser.parse_args()
    if (bool(args.maker_signature), bool(args.reviewer_signature)) != (
        args.stage != "maker",
        args.stage == "verify",
    ):
        parser.error("Signature inputs do not match the requested stage")
    service = private_service(args.root)
    response = process(
        service,
        args.export,
        args.policy.read_bytes(),
        args.policy_sha256,
        args.maker_signature.read_bytes() if args.maker_signature else None,
        args.reviewer_signature.read_bytes() if args.reviewer_signature else None,
    )
    if args.stage == "verify":
        print(json.dumps(response, indent=2))
    else:
        target = (
            service.root
            / "artifacts/private"
            / args.export
            / (args.stage + "-" + args.policy_sha256 + ".json")
        )
        with target.open("xb") as stream:
            stream.write(response)
        print(target)


if __name__ == "__main__":
    main()
