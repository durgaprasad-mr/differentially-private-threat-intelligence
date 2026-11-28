"""Tests for aggregation functions."""

import math

import pytest

from dpti.analytics import (
    CountQuery,
    DPAggregations,
    HistogramQuery,
    MeanQuery,
    SumQuery,
)


class TestCountQuery:
    """Test CountQuery class."""

    def test_count_query_basic(self):
        """Test basic count query."""
        query = CountQuery(epsilon=1.0, delta=1e-6)
        data = [1, 2, 3, 4, 5]
        result = query.execute(data)
        assert isinstance(result, float)
        assert math.isfinite(result)

    def test_count_query_empty(self):
        """Test count query on empty data."""
        query = CountQuery(epsilon=1.0, delta=1e-6)
        result = query.execute([])
        assert isinstance(result, float)
        # Should add noise to 0


class TestSumQuery:
    """Test SumQuery class."""

    def test_sum_query_basic(self):
        """Test basic sum query."""
        query = SumQuery(epsilon=1.0, delta=1e-6, max_value=10.0)
        data = [1.0, 2.0, 3.0, 4.0, 5.0]
        result = query.execute(data)
        assert isinstance(result, float)
        assert math.isfinite(result)

    def test_sum_clips_rows_before_release(self, monkeypatch):
        def capture(value, sensitivity, epsilon, delta):
            assert value == 7.0
            assert sensitivity >= 5.0
            return value

        monkeypatch.setattr("dpti.analytics.aggregations._release", capture)
        assert DPAggregations.dp_sum([100.0, 2.0], 5.0, 1.0) == 7.0


class TestMeanQuery:
    """Test MeanQuery class."""

    def test_mean_query_basic(self):
        """Test basic mean query."""
        query = MeanQuery(epsilon=1.0, delta=1e-6, max_value=10.0)
        data = [2.0, 4.0, 6.0, 8.0, 10.0]
        result = query.execute(data)
        assert isinstance(result, float)
        # The released mean is clipped to the public signed bound.
        assert -10 <= result <= 10


class TestHistogramQuery:
    """Test HistogramQuery class."""

    def test_histogram_query_basic(self):
        """Test basic histogram query."""
        query = HistogramQuery(epsilon=1.0, delta=1e-6, bins=5, range_tuple=(0, 10))
        data = [1.0, 2.5, 3.0, 5.5, 7.0, 8.5, 9.0]
        result = query.execute(data)

        assert "bin_centers" in result
        assert "noisy_counts" in result
        assert len(result["bin_centers"]) == 5
        assert len(result["noisy_counts"]) == 5
        # All counts should be non-negative
        assert all(c >= 0 for c in result["noisy_counts"])

    def test_edges_independent_of_data(self):
        query = HistogramQuery(epsilon=1.0, bins=4, range_tuple=(0, 8))
        assert query.execute([42])["bin_centers"].tolist() == [1, 3, 5, 7]
        assert query.execute([])["bin_centers"].tolist() == [1, 3, 5, 7]
        with pytest.raises(ValueError, match="public"):
            HistogramQuery(epsilon=1.0).execute([42])


def test_mean_splits_budget_and_uses_noisy_denominator(monkeypatch):
    def noisy_sum(values, max_value, epsilon, delta):
        assert (values, max_value, epsilon, delta) == ([1.0, 2.0], 10, 0.5, 5e-7)
        return 12.0

    def noisy_count(count, epsilon, delta):
        assert (count, epsilon, delta) == (2, 0.5, 5e-7)
        return 4.0

    monkeypatch.setattr(DPAggregations, "dp_sum", noisy_sum)
    monkeypatch.setattr(DPAggregations, "dp_count", noisy_count)
    assert DPAggregations.dp_mean([1.0, 2.0], 10, 1.0, 1e-6) == 3.0


def test_empty_mean_and_quantile_release_are_bounded():
    assert -10 <= MeanQuery(1.0, max_value=10).execute([]) <= 10
    for rows in ([], [42.0], [float("nan")]):
        assert -10 <= DPAggregations.dp_quantile(rows, 0.5, 1.0, max_value=10) <= 10
