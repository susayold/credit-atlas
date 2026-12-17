import pytest
from credit_atlas.dated_bond import price_dated
from credit_atlas.bond_scenario import bond_scenario

BASE = dict(face_usd=100, coupon_percent=6, yield_percent=6, frequency=2)
DATES = dict(trade="2024-02-27", settlement="2024-02-29", maturity="2025-02-28")


def test_coupon_date_matches_legacy_and_flat_curve():
    x = price_dated(
        BASE
        | DATES
        | dict(discount_factors={"2024-08-31": 1 / 1.03, "2025-02-28": 1 / 1.03**2})
    )
    assert x["previous_coupon"] == "2024-02-29"
    assert x["accrued_usd"] == 0
    assert x["dirty_usd"] == pytest.approx(
        bond_scenario(BASE | dict(years=1))["price_usd"]
    )
    assert x["curve_clean_usd"] == pytest.approx(100)
    assert x["yield_dv01_usd"] > 0


def test_mid_period_nonflat_curve():
    x = price_dated(
        BASE
        | DATES
        | dict(
            settlement="2024-05-31",
            discount_factors={"2024-08-31": 0.99, "2025-02-28": 0.96},
        )
    )
    assert x["accrued_usd"] == 1.5
    assert x["dirty_usd"] == pytest.approx(100 * 1.03**0.5)
    assert x["curve_clean_usd"] == pytest.approx(3 * 0.99 + 103 * 0.96 - 1.5)
    assert x["dirty_usd"] - x["clean_usd"] == pytest.approx(1.5)


@pytest.mark.parametrize(
    "change",
    [
        dict(settlement="2025-02-28"),
        dict(trade="2024-03-01"),
        dict(discount_factors={}),
        dict(frequency=3),
        dict(discount_factors={"2024-08-31": 0, "2025-02-28": 1}),
    ],
)
def test_incomplete_or_invalid_dates_and_curve(change):
    with pytest.raises(ValueError):
        price_dated(BASE | DATES | change)
