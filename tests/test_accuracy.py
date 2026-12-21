"""Accuracy features: grid quantile, public-count mean, histogram
projection, variance, confidence intervals, zCDP accounting, validation."""

import math

import numpy as np
import pytest

from dpti.analytics import (
    DPAggregations,
    HistogramQuery,
    MeanQuery,
    QuantileQuery,
    SumQuery,
    VarianceQuery,
    project_histogram,
)
from dpti.privacy import ZCDPAccountant, count_interval, gaussian_interval, laplace_interval


def _identity_release(monkeypatch):
    monkeypatch.setattr(
        "dpti.analytics.aggregations._release",
        lambda value, sensitivity, epsilon, delta=None: value,
    )


def test_quantile_reads_noisy_cdf(monkeypatch):
    _identity_release(monkeypatch)
    values = [float(v) for v in range(101)]  # 0..100, median 50
    estimate = DPAggregations.dp_quantile(
        values, 0.5, 1.0, max_value=100.0, lower_bound=0.0, grid_bins=100
    )
    assert estimate == pytest.approx(50.0, abs=1.0)
    q90 = DPAggregations.dp_quantile(
        values, 0.9, 1.0, max_value=100.0, lower_bound=0.0, grid_bins=100
    )
    assert q90 == pytest.approx(90.0, abs=1.0)


def test_quantile_validation():
    with pytest.raises(ValueError, match="lower_bound"):
        DPAggregations.dp_quantile([1.0], 0.5, 1.0, max_value=10.0, lower_bound=11.0)
    with pytest.raises(ValueError, match="grid_bins"):
        DPAggregations.dp_quantile([1.0], 0.5, 1.0, max_value=10.0, grid_bins=0)
    with pytest.raises(ValueError, match="q must"):
        QuantileQuery(1.0, q=1.5, max_value=10.0)


def test_mean_public_count_spends_all_epsilon_on_sum(monkeypatch):
    seen = {}

    def fake_sum(values, max_value, epsilon, delta):
        seen["epsilon"] = epsilon
        return 30.0

    monkeypatch.setattr(DPAggregations, "dp_sum", fake_sum)
    assert DPAggregations.dp_mean([1.0, 2.0], 10.0, 1.0, public_count=10) == 3.0
    assert seen["epsilon"] == 1.0
    with pytest.raises(ValueError, match="public_count"):
        DPAggregations.dp_mean([1.0], 10.0, 1.0, public_count=0)
    with pytest.raises(ValueError, match="count_share"):
        DPAggregations.dp_mean([1.0], 10.0, 1.0, count_share=1.0)


def test_project_histogram_onto_public_total():
    projected = project_histogram(np.array([10.0, -2.0, 5.0]), 13.0)
    assert projected.sum() == pytest.approx(13.0)
    assert (projected >= 0).all()
    assert projected.tolist() == [9.0, 0.0, 4.0]
    # Already-consistent input is unchanged; zero total zeroes everything.
    assert project_histogram(np.array([3.0, 4.0]), 7.0).tolist() == [3.0, 4.0]
    assert project_histogram(np.array([3.0, 4.0]), 0.0).tolist() == [0.0, 0.0]
    with pytest.raises(ValueError, match="public_total"):
        project_histogram(np.array([1.0]), -1.0)


def test_histogram_public_total_sums_exactly():
    _, counts = DPAggregations.dp_histogram(
        [1.0, 2.0, 3.0, 9.0], np.linspace(0, 10, 6), 1.0, public_total=4.0
    )
    assert counts.sum() == pytest.approx(4.0)
    assert (counts >= 0).all()


def test_count_clipped_at_zero(monkeypatch):
    monkeypatch.setattr(
        "dpti.analytics.aggregations._release",
        lambda value, sensitivity, epsilon, delta=None: -5.0,
    )
    assert DPAggregations.dp_count(0, 1.0) == 0.0


def test_variance_exact_without_noise(monkeypatch):
    _identity_release(monkeypatch)
    values = [2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0]  # population var = 4
    estimate = DPAggregations.dp_variance(values, 10.0, 1.0, public_count=8)
    assert estimate == pytest.approx(4.0, abs=1e-9)
    assert 0.0 <= VarianceQuery(1.0, max_value=10.0).execute(values) <= 100.0


def test_laplace_interval_exact_half_width():
    low, high = laplace_interval(100.0, sensitivity=1.0, epsilon=1.0, alpha=0.05)
    assert high - 100.0 == pytest.approx(math.log(20.0))
    assert low == pytest.approx(100.0 - math.log(20.0))
    # Smaller epsilon -> wider interval; count interval clips at zero.
    assert laplace_interval(100.0, 1.0, 0.1)[1] > high
    assert count_interval(1.0, 0.1)[0] == 0.0
    with pytest.raises(ValueError, match="alpha"):
        laplace_interval(0.0, 1.0, 1.0, alpha=1.0)


def test_gaussian_interval_widens_with_smaller_delta():
    narrow = gaussian_interval(0.0, 1.0, epsilon=1.0, delta=1e-3)
    wide = gaussian_interval(0.0, 1.0, epsilon=1.0, delta=1e-9)
    assert wide[1] > narrow[1] > 0


def test_zcdp_accountant():
    accountant = ZCDPAccountant()
    assert accountant.epsilon(1e-6) == 0.0
    cost = accountant.add_gaussian(sensitivity=1.0, sigma=2.0)
    assert cost == pytest.approx(1.0 / 8.0)
    accountant.add_gaussian(sensitivity=1.0, sigma=2.0)
    assert accountant.rho == pytest.approx(0.25)
    expected = 0.25 + 2 * math.sqrt(0.25 * math.log(1e6))
    assert accountant.epsilon(1e-6) == pytest.approx(expected)
    # Tighter than basic composition of the same two releases would suggest
    # at very small delta is not guaranteed; monotonicity is.
    assert accountant.epsilon(1e-9) > accountant.epsilon(1e-6)
    with pytest.raises(ValueError, match="sigma"):
        accountant.add_gaussian(1.0, sigma=0.0)
    with pytest.raises(ValueError, match="delta"):
        accountant.epsilon(1.0)


def test_queries_validate_at_construction():
    with pytest.raises(ValueError, match="max_value"):
        SumQuery(1.0, max_value=-1.0)
    with pytest.raises(ValueError, match="max_value"):
        MeanQuery(1.0, max_value=float("inf"))
    with pytest.raises(ValueError, match="bins"):
        HistogramQuery(1.0, bins=0, range_tuple=(0, 10))
    with pytest.raises(ValueError, match="range_tuple"):
        HistogramQuery(1.0, bins=5, range_tuple=(10, 0))
    with pytest.raises(ValueError, match="public_count"):
        MeanQuery(1.0, max_value=10.0, public_count=0)


def test_non_numeric_values_rejected():
    with pytest.raises(ValueError, match="flat sequence"):
        DPAggregations.dp_sum(["not-a-number"], 10.0, 1.0)
    with pytest.raises(ValueError, match="flat sequence"):
        DPAggregations.dp_sum([[1.0, 2.0]], 10.0, 1.0)
    # Non-finite entries still count as a row valued zero.
    assert DPAggregations.dp_histogram([float("nan"), 5.0], np.linspace(0, 10, 3), 100.0)[
        1
    ].shape == (2,)
