"""Unit tests verifying Python reference parity with OilPriceAPI score.ts (v0.4)."""

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import build_dataset as bd  # noqa: E402


def test_series_catalog_has_26_official_eia_series():
    assert len(bd.SERIES) == 26
    regions = {s.region for s in bd.SERIES}
    assert regions == {"us", "padd1", "padd2", "padd3", "padd4", "padd5"}
    us_components = {s.component for s in bd.SERIES if s.region == "us"}
    assert us_components == set(bd.NATIONAL_COMPONENTS)
    for padd in ("padd1", "padd2", "padd3", "padd4", "padd5"):
        assert {s.component for s in bd.SERIES if s.region == padd} == set(bd.PADD_COMPONENTS)


def test_weights_sum_to_one_and_spr_is_zero():
    assert bd.region_weight("us", "spr") == 0.0
    us_sum = sum(bd.region_weight("us", c) for c in bd.NATIONAL_COMPONENTS)
    assert us_sum == pytest.approx(1.0, abs=1e-9)
    assert bd.region_weight("us", "distillate") == pytest.approx(1.0 / 3.0, abs=1e-9)
    assert bd.region_weight("us", "utilization") == pytest.approx(5.0 / 18.0, abs=1e-9)
    for padd in ("padd1", "padd2", "padd3", "padd4", "padd5"):
        padd_sum = sum(bd.region_weight(padd, c) for c in bd.PADD_COMPONENTS)
        assert padd_sum == pytest.approx(1.0, abs=1e-9)
        assert bd.region_weight(padd, "distillate") == pytest.approx(0.30 / 0.85, abs=1e-9)


def test_v04_band_pressure_anchors_and_clamping():
    # Median -> 50.0, tight edge (min for low_is_tight) -> 75.0, loose edge (max) -> 25.0
    assert bd.pressure_from_band(100.0, 90.0, 120.0, 100.0, "low_is_tight") == 50.0
    assert bd.pressure_from_band(90.0, 90.0, 120.0, 100.0, "low_is_tight") == 75.0
    assert bd.pressure_from_band(120.0, 90.0, 120.0, 100.0, "low_is_tight") == 25.0
    # One full half-band below min -> 100.0; further below stays clamped at 100.0
    assert bd.pressure_from_band(80.0, 90.0, 120.0, 100.0, "low_is_tight") == 100.0
    assert bd.pressure_from_band(60.0, 90.0, 120.0, 100.0, "low_is_tight") == 100.0
    # One full upper half-band above max -> 0.0
    assert bd.pressure_from_band(140.0, 90.0, 120.0, 100.0, "low_is_tight") == 0.0


def test_v04_eliminates_rank_saturation_and_two_sided_utilization_artifact():
    # Slightly under 5-yr min (89.7 vs min 90, median 100) scores 75.8 under v0.4, NOT 100
    p_slight = bd.pressure_from_band(89.7, 90.0, 110.0, 100.0, "low_is_tight")
    p_severe = bd.pressure_from_band(80.0, 90.0, 110.0, 100.0, "low_is_tight")
    assert 75.0 < p_slight < 77.0
    assert p_severe == 100.0
    assert p_severe > p_slight

    # High refinery utilization (above 5-yr max) is LOOSE under v0.4 one-sided, not tight!
    p_high_util_v04 = bd.pressure_from_band(94.0, 84.0, 92.0, 88.0, bd.DIRECTION_V04["utilization"])
    assert p_high_util_v04 < 25.0


def test_degenerate_half_band_uses_full_band_fallback():
    # When median == min, low_span == 0 -> borrows (max - min) / 2 = 5.0
    assert bd.pressure_from_band(95.0, 100.0, 110.0, 100.0, "low_is_tight") == 75.0
    # When min == median == max -> returns 50.0
    assert bd.pressure_from_band(105.0, 100.0, 100.0, 100.0, "low_is_tight") == 50.0


def test_circular_day_of_year_window_wraps_new_year():
    obs = [
        ("2021-12-29", 10.0),
        ("2022-01-05", 11.0),
        ("2022-07-01", 99.0),
        ("2026-01-02", 12.0),  # same year as target -> excluded
    ]
    sample = bd.seasonal_window(obs, "2026-01-02")
    assert sample == [10.0, 11.0]


def test_condition_bands():
    assert bd.condition_for(85.0) == "critical"
    assert bd.condition_for(84.9) == "tight"
    assert bd.condition_for(70.0) == "tight"
    assert bd.condition_for(69.9) == "watch"
    assert bd.condition_for(60.0) == "watch"
    assert bd.condition_for(59.9) == "normal"
    assert bd.condition_for(30.0) == "normal"
    assert bd.condition_for(29.9) == "loose"
