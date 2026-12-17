from math import exp
import pytest
from credit_atlas.application_replay import TARGET, replay


def application(i, year, late=False, reject=False):
    at = f"{year}-01-01T00:00:00Z"
    end = f"{year + 1}-01-01T00:00:00Z"
    return dict(
        application=str(i),
        borrower=f"b{i}",
        applied_at=at,
        decision_at=at,
        features={
            k: dict(value=v, available_at=at, evidence_sha256="a" * 64)
            for k, v in dict(
                requested_amount=2000, monthly_income=1000 + i, bureau_score=600 + i
            ).items()
        },
        outcome="rejected" if reject else "booked",
        booking_at=None if reject else at,
        observed_through=None if reject else end,
        first_90plus_at=f"{year}-06-01T00:00:00Z" if late else None,
        label_available_at=None if reject else end,
    )


def sample():
    return dict(
        target=TARGET,
        currency="USD",
        oot_start="2022-01-01T00:00:00Z",
        as_of="2024-01-01T00:00:00Z",
        cutoff=0.00001,
        capacity=1,
        applications=[
            application(1, 2020, True),
            application(2, 2020),
            application(3, 2021, True),
            application(4, 2022),
            application(5, 2022, True),
            application(6, 2022, reject=True),
            application(7, 2022) | {"borrower": "b1"},
        ],
    )


def test_purge_support_capacity_and_attribution():
    p = sample()
    out = replay(p)
    assert out["fit_rows"] == 2 and out["counts"]["purged_or_immature"] == 1
    assert out["counts"]["returning_excluded"] == 1
    assert out["test_rows"] == 3 and out["observed_booked"] == 2
    assert out["review_count"] == 1 and out["overflow"] == 2
    for r in out["scores"]:
        z = out["intercept"] + sum(r["log_odds_contributions"].values())
        assert r["probability"] == pytest.approx(1 / (1 + exp(-z)))
    p["applications"][4]["first_90plus_at"] = None
    modified = replay(p)
    assert modified["scores"] == out["scores"]
    assert modified["auc"] is None


def test_reject_never_counts_as_a_good():
    p = sample()
    p["applications"][1] = application(2, 2020, reject=True)
    assert replay(p)["status"] == "insufficient_support"
    p["applications"][1]["first_90plus_at"] = "2020-04-01T00:00:00Z"
    with pytest.raises(ValueError):
        replay(p)


def test_unknown_feature_late_snapshot_and_duplicate():
    p = sample()
    f = p["applications"][0]["features"]
    f["post_booking_bill"] = 1
    with pytest.raises(ValueError):
        replay(p)
    del f["post_booking_bill"]
    f["monthly_income"]["available_at"] = "2021-01-01T00:00:00Z"
    with pytest.raises(ValueError):
        replay(p)
    p = sample()
    p["applications"].append(p["applications"][0])
    with pytest.raises(ValueError):
        replay(p)


def test_immature_positive_stays_unlabelled():
    p = sample()
    p["applications"][4]["observed_through"] = "2022-08-01T00:00:00Z"
    out = replay(p)
    assert out["observed_booked"] == 1 and out["observed_events"] == 0
    assert out["public_release_approved"] is False and out["credit_decision"] is None
