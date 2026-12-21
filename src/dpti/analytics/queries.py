"""Differentially private queries."""

import math
from operator import index
from typing import Any, Dict, List, Optional

import numpy as np

from ..privacy.calibration import _validate_bound, _validate_privacy
from .aggregations import DPAggregations


class DPQuery:
    """Base class for differentially private queries."""

    def __init__(self, epsilon: float, delta: Optional[float] = None):
        """Initialize query with privacy parameters.

        Args:
            epsilon: Privacy parameter.
            delta: Failure probability (optional).
        """
        _validate_privacy(epsilon, delta)

        self.epsilon = epsilon
        self.delta = delta

    def execute(self, data: Any) -> Any:
        """Execute the query on data.

        Args:
            data: Input data.

        Returns:
            Query result.
        """
        raise NotImplementedError("Subclasses must implement execute()")


class CountQuery(DPQuery):
    """Differentially private count query."""

    def execute(self, data: List[Any]) -> float:
        """Execute count query.

        Args:
            data: List of items to count.

        Returns:
            Noisy count.
        """
        true_count = len(data)
        return DPAggregations.dp_count(true_count, self.epsilon, self.delta)


class SumQuery(DPQuery):
    """Differentially private sum query."""

    def __init__(self, epsilon: float, delta: Optional[float] = None, max_value: float = 1.0):
        """Initialize sum query.

        Args:
            epsilon: Privacy parameter.
            delta: Failure probability (optional).
            max_value: Maximum absolute value any record can have.
        """
        super().__init__(epsilon, delta)
        _validate_bound(max_value, "max_value")
        self.max_value = max_value

    def execute(self, data: List[float]) -> float:
        """Execute sum query.

        Args:
            data: List of numerical values.

        Returns:
            Noisy sum.
        """
        return DPAggregations.dp_sum(data, self.max_value, self.epsilon, self.delta)


class MeanQuery(DPQuery):
    """Differentially private mean query."""

    def __init__(
        self,
        epsilon: float,
        delta: Optional[float] = None,
        max_value: float = 1.0,
        public_count: Optional[int] = None,
        count_share: float = 0.5,
    ):
        """Initialize mean query.

        Args:
            epsilon: Privacy parameter.
            delta: Failure probability (optional).
            max_value: Maximum absolute value any record can have.
        """
        super().__init__(epsilon, delta)
        _validate_bound(max_value, "max_value")
        if public_count is not None and index(public_count) <= 0:
            raise ValueError("public_count must be positive")
        if not 0.0 < count_share < 1.0:
            raise ValueError("count_share must be in (0, 1)")
        self.max_value = max_value
        self.public_count = public_count
        self.count_share = count_share

    def execute(self, data: List[float]) -> float:
        """Execute mean query.

        Args:
            data: List of numerical values.

        Returns:
            Noisy mean.
        """
        return DPAggregations.dp_mean(
            data,
            self.max_value,
            self.epsilon,
            self.delta,
            public_count=self.public_count,
            count_share=self.count_share,
        )


class HistogramQuery(DPQuery):
    """Differentially private histogram query."""

    def __init__(
        self,
        epsilon: float,
        delta: Optional[float] = None,
        bins: int = 10,
        range_tuple: Optional[tuple[float, float]] = None,
    ):
        """Initialize histogram query.

        Args:
            epsilon: Privacy parameter.
            delta: Failure probability (optional).
            bins: Number of histogram bins.
            range_tuple: (min, max) range for binning.
        """
        super().__init__(epsilon, delta)
        if isinstance(bins, bool) or index(bins) < 1:
            raise ValueError("bins must be a positive integer")
        if range_tuple is not None:
            low, high = range_tuple
            if not (math.isfinite(low) and math.isfinite(high)) or not low < high:
                raise ValueError("range_tuple must be finite with low < high")
        self.bins = bins
        self.range_tuple = range_tuple

    def execute(self, data: List[float]) -> Dict[str, Any]:
        """Execute histogram query.

        Args:
            data: List of values to bin.

        Returns:
            Dictionary with bin_centers and noisy_counts.
        """
        if self.range_tuple is None:
            raise ValueError("range_tuple is required and must be set from public information")
        bin_edges = np.linspace(self.range_tuple[0], self.range_tuple[1], self.bins + 1)

        bin_centers, noisy_counts = DPAggregations.dp_histogram(
            data, bin_edges, self.epsilon, self.delta
        )

        return {"bin_centers": bin_centers, "noisy_counts": noisy_counts}


class QuantileQuery(DPQuery):
    """Differentially private quantile via a noisy public-grid histogram."""

    def __init__(
        self,
        epsilon: float,
        delta: Optional[float] = None,
        q: float = 0.5,
        max_value: float = 1.0,
        grid_bins: int = 200,
    ):
        super().__init__(epsilon, delta)
        if not 0 <= q <= 1:
            raise ValueError("q must be in [0, 1]")
        _validate_bound(max_value, "max_value")
        if index(grid_bins) < 1:
            raise ValueError("grid_bins must be positive")
        self.q = q
        self.max_value = max_value
        self.grid_bins = grid_bins

    def execute(self, data: List[float]) -> float:
        return DPAggregations.dp_quantile(
            data,
            self.q,
            self.epsilon,
            self.delta,
            max_value=self.max_value,
            grid_bins=self.grid_bins,
        )


class VarianceQuery(DPQuery):
    """Differentially private population variance."""

    def __init__(
        self,
        epsilon: float,
        delta: Optional[float] = None,
        max_value: float = 1.0,
        public_count: Optional[int] = None,
    ):
        super().__init__(epsilon, delta)
        _validate_bound(max_value, "max_value")
        if public_count is not None and index(public_count) <= 0:
            raise ValueError("public_count must be positive")
        self.max_value = max_value
        self.public_count = public_count

    def execute(self, data: List[float]) -> float:
        return DPAggregations.dp_variance(
            data,
            self.max_value,
            self.epsilon,
            self.delta,
            public_count=self.public_count,
        )
