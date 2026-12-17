"""Private P1.02 application-time replay with explicit booked-only outcome support."""

import hashlib
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

FEATURES = ("monthly_income", "requested_amount", "bureau_score")
IDENTIFIER = re.compile(r"[A-Za-z0-9_.-]{1,96}")
TARGET = "first_90plus_within_365_days_of_booking"


def _instant(value):
    if not isinstance(value, str) or not value.endswith("Z") or "T" not in value:
        raise ValueError("UTC date-time ending in Z required")
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() != timedelta(0):
        raise ValueError("UTC required")
    return parsed.astimezone(timezone.utc)


def _positive(value):
    if (
        type(value) not in (float, int)
        or not 0 < value <= 1e15
        or not math.isfinite(value)
    ):
        raise ValueError("Positive finite numeric feature required")
    return float(value)


def _validate(row, asof):
    if not isinstance(row, dict) or set(row) != {
        "application",
        "borrower",
        "applied_at",
        "decision_at",
        "features",
        "outcome",
        "booking_at",
        "observed_through",
        "first_90plus_at",
        "label_available_at",
    }:
        raise ValueError("Application fields must match the closed schema")
    for key in ("application", "borrower"):
        if not isinstance(row[key], str) or not IDENTIFIER.fullmatch(row[key]):
            raise ValueError("Opaque application and borrower keys required")
    decision = _instant(row["decision_at"])
    if not _instant(row["applied_at"]) <= decision <= asof:
        raise ValueError("Invalid application chronology")
    f = row["features"]
    if not isinstance(f, dict) or set(f) != set(FEATURES):
        raise ValueError("Only application-time features are eligible")
    x = []
    for key in FEATURES:
        item = f[key]
        if not isinstance(item, dict) or set(item) != {
            "value",
            "available_at",
            "evidence_sha256",
        }:
            raise ValueError("Feature snapshot required")
        if not isinstance(item["evidence_sha256"], str) or not re.fullmatch(
            "[a-f0-9]{64}", item["evidence_sha256"]
        ):
            raise ValueError("Missing source digest")
        if _instant(item["available_at"]) > decision:
            raise ValueError("Future feature")
        x.append(_positive(item["value"]))
    fields = ("booking_at", "observed_through", "first_90plus_at", "label_available_at")
    if row["outcome"] == "rejected":
        if any(row[k] is not None for k in fields):
            raise ValueError("Reject must not carry a loan outcome")
        return decision, x, None, None
    if row["outcome"] != "booked":
        raise ValueError("Unknown outcome")
    start, through, available = map(
        _instant,
        (row["booking_at"], row["observed_through"], row["label_available_at"]),
    )
    if not decision <= start <= through <= available <= asof:
        raise ValueError("Invalid outcome chronology")
    hit = (
        _instant(row["first_90plus_at"]) if row["first_90plus_at"] is not None else None
    )
    if hit and not start <= hit <= through:
        raise ValueError("Event outside tracked history")
    end = start + timedelta(days=365)
    # Require identical follow-up eligibility for positive and negative outcomes.
    return (
        decision,
        x,
        int(hit is not None and hit <= end) if through >= end else None,
        available,
    )


def replay(payload):
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import brier_score_loss, roc_auc_score
    from sklearn.preprocessing import StandardScaler

    if (
        not isinstance(payload, dict)
        or set(payload)
        != {
            "target",
            "currency",
            "oot_start",
            "as_of",
            "capacity",
            "cutoff",
            "applications",
        }
        or payload["target"] != TARGET
    ):
        raise ValueError("Unsupported protocol")
    if not isinstance(payload["currency"], str) or not re.fullmatch(
        "[A-Z]{3}", payload["currency"]
    ):
        raise ValueError("Common currency required")
    cutoff = payload["cutoff"]
    capacity = payload["capacity"]
    if (
        type(capacity) is not int
        or capacity < 0
        or type(cutoff) not in (float, int)
        or not 0 < cutoff < 1
    ):
        raise ValueError("Invalid review rule")
    split, asof = map(_instant, (payload["oot_start"], payload["as_of"]))
    rows = payload["applications"]
    if split >= asof or not isinstance(rows, list) or not rows:
        raise ValueError("No temporal sample")
    train, test = [], []
    counts = Counter()
    seen = set()
    earlier = set()
    for row in rows:
        at, x, label, available = _validate(row, asof)
        key = row["application"]
        if key in seen:
            raise ValueError("Duplicate application")
        seen.add(key)
        if at < split:
            earlier.add(row["borrower"])
        counts[("before_" if at < split else "oot_") + row["outcome"]] += 1
        if at >= split:
            test.append((key, row["borrower"], x, label))
        elif label is not None and available < split:
            train.append((x, label))
        elif available is not None:
            counts["purged_or_immature"] += 1
    counts["returning_excluded"] = sum(b in earlier for _, b, _, _ in test)
    test = [r for r in test if r[1] not in earlier]
    report = dict(
        protocol={k: v for k, v in payload.items() if k != "applications"},
        counts=dict(counts),
        fit_rows=len(train),
        test_rows=len(test),
        visibility="private",
        credit_decision=None,
        public_release_approved=False,
        intended_use="Synthetic or authorised booked-loan research only",
        qualifications=[
            "Source digests supplied, independent document review required",
            "Reject outcomes unknown; no inference of approval benefit or causal effect",
            "No independent validation, calibration approval or affordability determination",
        ],
    )
    if not test or {y for _, y in train} != {0, 1}:
        return report | {"status": "insufficient_support", "scores": []}
    scaler = StandardScaler().fit([x for x, _ in train])
    model = LogisticRegression(max_iter=1000).fit(
        scaler.transform([x for x, _ in train]), [y for _, y in train]
    )
    if model.n_iter_[0] >= model.max_iter:
        raise ValueError("Fit failed to converge")
    z = scaler.transform([x for _, _, x, _ in test])
    scores = model.predict_proba(z)[:, 1]
    reasons = z * model.coef_[0]
    ranked = sorted(range(len(test)), key=lambda i: (-scores[i], test[i][0]))
    flagged = [i for i in ranked if scores[i] >= cutoff]
    selected = set(flagged[:capacity])
    valid = [i for i in ranked if test[i][3] is not None]
    labels = [test[i][3] for i in valid]
    probs = [scores[i] for i in valid]
    return report | dict(
        status="research_only",
        intercept=float(model.intercept_[0]),
        fit_means=dict(zip(FEATURES, scaler.mean_.tolist(), strict=True)),
        fit_scales=dict(zip(FEATURES, scaler.scale_.tolist(), strict=True)),
        coefficients=dict(zip(FEATURES, model.coef_[0].tolist(), strict=True)),
        eligible_for_review=len(flagged),
        review_count=len(selected),
        overflow=len(flagged) - len(selected),
        observed_booked=len(valid),
        observed_events=sum(labels),
        auc=float(roc_auc_score(labels, probs)) if len(set(labels)) == 2 else None,
        brier=float(brier_score_loss(labels, probs)) if labels else None,
        scores=[
            dict(
                application=test[i][0],
                probability=float(scores[i]),
                log_odds_contributions=dict(
                    zip(FEATURES, reasons[i].tolist(), strict=True)
                ),
                simulated_review=i in selected,
            )
            for i in ranked
        ],
    )


if __name__ == "__main__":
    raw = sys.stdin.buffer.read()
    result = replay(json.loads(raw))
    print(
        json.dumps(
            result | {"input_sha256": hashlib.sha256(raw).hexdigest()}, allow_nan=False
        )
    )
