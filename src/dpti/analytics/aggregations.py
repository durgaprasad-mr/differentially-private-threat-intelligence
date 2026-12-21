"""Bounded aggregate releases for one-row add/remove adjacency.

Accuracy notes:
- Counts are clipped at zero and histograms at zero (or projected onto a
  public total): post-processing a private release costs no budget and
  can only move the answer closer to a feasible truth.
- Quantiles use a noisy histogram over a public grid and read the
  quantile off the noisy CDF (post-processing). Adding Laplace noise
  directly to a quantile needs sensitivity equal to the whole public
  range, which is far noisier at the same epsilon.
- Means split the budget between sum and count by default. When the row
  count is public knowledge, pass ``public_count`` and the whole budget
  goes to the sum.
"""

import math
from operator import index

import numpy as np
import opendp.prelude as dp
from numpy.typing import NDArray

from ..privacy.calibration import _validate_bound, _validate_privacy
from ..privacy.mechanisms import _release, _round_privacy_down
from .bins import public_edges


def project_histogram(noisy_counts: NDArray, public_total: float) -> NDArray:
    """Euclidean projection of noisy counts onto {x >= 0, sum = public_total}.

    Consistency post-processing: when the total inside the public edges is
    public knowledge, the true histogram lies in this set, so projecting
    the noisy histogram onto it never increases the L2 error and usually
    reduces it. Costs no privacy budget.
    """
    counts = np.asarray(noisy_counts, dtype=float)
    if counts.ndim != 1 or counts.size == 0 or not np.isfinite(counts).all():
        raise ValueError("noisy_counts must be a non-empty finite vector")
    if not math.isfinite(public_total) or public_total < 0:
        raise ValueError("public_total must be finite and non-negative")
    if public_total == 0:
        return np.zeros_like(counts)
    ordered = np.sort(counts)[::-1]
    cumulative = np.cumsum(ordered)
    # Largest k with ordered[k-1] - (cumulative[k-1] - total) / k > 0.
    k = np.nonzero(ordered - (cumulative - public_total) / np.arange(1, len(counts) + 1) > 0)[0]
    rho = k[-1] + 1
    theta = (cumulative[rho - 1] - public_total) / rho
    return np.maximum(counts - theta, 0.0)


class DPAggregations:
    """Single-release aggregate functions. Account for repeated calls separately."""

    @staticmethod
    def dp_sum(
        values: list[float], max_value: float, epsilon: float, delta: float | None = None
    ) -> float:
        """Release a sum after clipping each value to the public interval ±max_value."""
        _validate_privacy(epsilon, delta)
        _validate_bound(max_value, "max_value")
        if max_value == 0:
            return 0.0
        # OpenDP's stability map accounts for floating-point summation error.
        metric = dp.symmetric_distance()
        raw_domain = dp.vector_domain(dp.atom_domain(T=float, nan=False))
        clamp = dp.t.make_clamp(raw_domain, metric, bounds=(-float(max_value), float(max_value)))
        bounded_sum = dp.t.make_sum(clamp.output_domain, metric)
        prepared = clamp(_finite_values(values))
        return _release(bounded_sum(prepared), bounded_sum.map(1), epsilon, delta)

    @staticmethod
    def dp_mean(
        values: list[float],
        max_value: float,
        epsilon: float,
        delta: float | None = None,
        *,
        public_count: int | None = None,
        count_share: float = 0.5,
    ) -> float:
        """Release a mean from noisy sum and count measurements.

        ``count_share`` is the fraction of epsilon spent on the count
        (the rest goes to the sum). With a public row count, pass
        ``public_count`` instead and all of epsilon goes to the sum,
        which is strictly more accurate when the count really is public.
        """
        _validate_privacy(epsilon, delta)
        _validate_bound(max_value, "max_value")
        if max_value == 0:
            return 0.0
        if public_count is not None:
            public_count = index(public_count)
            if public_count <= 0:
                raise ValueError("public_count must be positive")
            noisy_sum = DPAggregations.dp_sum(values, max_value, epsilon, delta)
            return float(np.clip(noisy_sum / public_count, -max_value, max_value))
        if not 0.0 < count_share < 1.0:
            raise ValueError("count_share must be in (0, 1)")
        total_epsilon = _round_privacy_down(epsilon)
        count_epsilon = total_epsilon * count_share
        sum_epsilon = total_epsilon - count_epsilon
        total_delta = None if delta is None else _round_privacy_down(delta)
        count_delta = None if total_delta is None else total_delta * count_share
        sum_delta = None if total_delta is None else total_delta - count_delta
        noisy_sum = DPAggregations.dp_sum(values, max_value, sum_epsilon, sum_delta)
        noisy_count = DPAggregations.dp_count(len(values), count_epsilon, count_delta)
        return float(np.clip(noisy_sum / max(1.0, noisy_count), -max_value, max_value))

    @staticmethod
    def dp_variance(
        values: list[float],
        max_value: float,
        epsilon: float,
        delta: float | None = None,
        *,
        public_count: int | None = None,
    ) -> float:
        """Release a population variance from noisy sum, sum of squares, count.

        The budget is split evenly across the measurements used. The
        result is clipped to [0, max_value**2]. Noise inflates the
        estimate at small n or epsilon; treat it as an upper-leaning
        estimate there.
        """
        _validate_privacy(epsilon, delta)
        _validate_bound(max_value, "max_value")
        if max_value == 0:
            return 0.0
        parts = 2 if public_count is not None else 3
        if public_count is not None:
            public_count = index(public_count)
            if public_count <= 0:
                raise ValueError("public_count must be positive")
        part_epsilon = _round_privacy_down(epsilon) / parts
        part_delta = None if delta is None else _round_privacy_down(delta) / parts
        clipped = np.clip(_finite_array(values), -max_value, max_value)
        noisy_sum = DPAggregations.dp_sum(values, max_value, part_epsilon, part_delta)
        # Scale squares into [0, 1] so dp_sum's clipping/sensitivity apply.
        scaled_squares = (clipped / max_value) ** 2
        noisy_sumsq = (
            DPAggregations.dp_sum(scaled_squares.tolist(), 1.0, part_epsilon, part_delta)
            * max_value**2
        )
        if public_count is not None:
            count = float(public_count)
        else:
            count = max(1.0, DPAggregations.dp_count(len(values), part_epsilon, part_delta))
        mean = noisy_sum / count
        variance = noisy_sumsq / count - mean**2
        return float(np.clip(variance, 0.0, max_value**2))

    @staticmethod
    def dp_count(count: int, epsilon: float, delta: float | None = None) -> float:
        """Release a count with sensitivity one, clipped at zero."""
        count = index(count)
        if not 0 <= count <= 2**53:
            raise ValueError("count must be between 0 and 2**53")
        return max(0.0, _release(float(count), 1.0, epsilon, delta))

    @staticmethod
    def dp_histogram(
        values: list[float],
        bins: NDArray,
        epsilon: float,
        delta: float | None = None,
        *,
        public_total: float | None = None,
    ) -> tuple[NDArray, NDArray]:
        """Release a histogram over strictly increasing public bin edges.

        With ``public_total`` (the public number of rows inside the
        edges), the noisy counts are projected onto that total instead
        of merely clipped at zero.
        """
        edges = public_edges(bins)
        true_counts, _ = np.histogram(_finite_array(values), bins=edges)
        centers = edges[:-1] / 2 + edges[1:] / 2
        noisy_counts = np.asarray(
            _release(true_counts.astype(float).tolist(), 1.0, epsilon, delta), dtype=float
        )
        if public_total is not None:
            return centers, project_histogram(noisy_counts, public_total)
        return centers, np.maximum(0, noisy_counts)

    @staticmethod
    def dp_quantile(
        values: list[float],
        q: float,
        epsilon: float,
        delta: float | None = None,
        *,
        max_value: float,
        lower_bound: float | None = None,
        grid_bins: int = 200,
    ) -> float:
        """Release a bounded quantile from a noisy public-grid histogram.

        Values are clipped to ±max_value, counted into ``grid_bins``
        public bins, released once (sensitivity one), and the quantile
        is read off the noisy CDF with linear interpolation inside the
        bin. Interior quantiles are far more accurate than noising the
        quantile directly; q=0 and q=1 return values near the public
        bounds and should not be read as private min/max.
        """
        if not 0 <= q <= 1:
            raise ValueError("q must be in [0, 1]")
        _validate_privacy(epsilon, delta)
        _validate_bound(max_value, "max_value")
        grid_bins = index(grid_bins)
        if grid_bins < 1:
            raise ValueError("grid_bins must be positive")
        low = -max_value if lower_bound is None else float(lower_bound)
        if not math.isfinite(low) or low > max_value:
            raise ValueError("lower_bound must be finite and <= max_value")
        if max_value == low:
            return float(max_value)
        edges = np.linspace(low, max_value, grid_bins + 1)
        clipped = np.clip(_finite_array(values), low, max_value)
        true_counts, _ = np.histogram(clipped, bins=edges)
        noisy_counts = np.maximum(
            0.0,
            np.asarray(
                _release(true_counts.astype(float).tolist(), 1.0, epsilon, delta),
                dtype=float,
            ),
        )
        total = noisy_counts.sum()
        if total <= 0:
            return float((low + max_value) / 2)
        cumulative = np.cumsum(noisy_counts)
        target = q * total
        bin_index = int(np.searchsorted(cumulative, target, side="left"))
        bin_index = min(bin_index, grid_bins - 1)
        before = cumulative[bin_index - 1] if bin_index else 0.0
        in_bin = noisy_counts[bin_index]
        fraction = 0.0 if in_bin <= 0 else min(1.0, max(0.0, (target - before) / in_bin))
        width = edges[1] - edges[0]
        return float(np.clip(edges[bin_index] + fraction * width, low, max_value))


def _finite_array(values) -> NDArray:
    """Values as a float array; missing/non-finite entries become zero.

    Zero keeps one row per value, so adjacency is preserved. Strings and
    nested sequences are rejected instead of silently coerced.
    """
    try:
        array = np.asarray(values, dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("values must be a flat sequence of numbers") from exc
    if array.ndim != 1:
        raise ValueError("values must be a flat sequence of numbers")
    return np.nan_to_num(array, nan=0.0, posinf=0.0, neginf=0.0)


def _finite_values(values: list[float]) -> list[float]:
    return _finite_array(values).tolist()
