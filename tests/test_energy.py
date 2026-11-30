"""Tests for the calorie model."""

from __future__ import annotations

import pytest

from custom_components.kingsmith.energy import kcal_per_minute


def test_acsm_value_for_a_slow_walk():
    # 2 km/h = 33.3 m/min -> VO2 6.83 ml/kg/min -> 70 kg: 2.39 kcal/min
    assert kcal_per_minute(2.0, 70) == pytest.approx(2.392, abs=0.001)


def test_standing_still_costs_the_resting_rate():
    assert kcal_per_minute(0, 70) == pytest.approx(1.225)


def test_it_grows_with_speed_and_with_weight():
    assert kcal_per_minute(4.0, 70) > kcal_per_minute(2.0, 70)
    assert kcal_per_minute(2.0, 90) > kcal_per_minute(2.0, 70)


def test_it_is_proportional_to_weight():
    assert kcal_per_minute(3.0, 100) == pytest.approx(2 * kcal_per_minute(3.0, 50))


def test_running_uses_the_running_equation():
    # 10 km/h = 166.7 m/min -> VO2 36.83 ml/kg/min -> 70 kg: 12.89 kcal/min
    assert kcal_per_minute(10.0, 70) == pytest.approx(12.89, abs=0.01)
    # 12 km/h = 200 m/min -> VO2 43.5 ml/kg/min -> 15.225 kcal/min
    assert kcal_per_minute(12.0, 70) == pytest.approx(15.225, abs=0.001)


def test_walking_equation_is_kept_up_to_6_kmh():
    assert kcal_per_minute(6.0, 70) == pytest.approx((3.5 + 0.1 * 100) * 70 / 200)


def test_between_walking_and_running_it_blends_without_a_jump():
    below, middle, above = kcal_per_minute(6.0, 70), kcal_per_minute(7.0, 70), kcal_per_minute(8.0, 70)
    assert below < middle < above
    # no jump at either end of the blend
    assert kcal_per_minute(6.001, 70) - below < 0.01
    assert above - kcal_per_minute(7.999, 70) < 0.02


def test_the_estimate_never_decreases_with_speed():
    values = [kcal_per_minute(v / 10, 70) for v in range(10, 121)]
    assert values == sorted(values)
