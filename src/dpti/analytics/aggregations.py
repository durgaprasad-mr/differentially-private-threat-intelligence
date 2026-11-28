"""Bounded aggregate releases for one-row add/remove adjacency."""

import math
from operator import index

import numpy as np
import opendp.prelude as dp
from numpy.typing import NDArray

from ..privacy.calibration import _validate_bound, _validate_privacy
from ..privacy.mechanisms import _release, _round_privacy_down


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
        values: list[float], max_value: float, epsilon: float, delta: float | None = None
    ) -> float:
        """Release a mean using separate noisy sum and count measurements."""
        _validate_privacy(epsilon, delta)
        _validate_bound(max_value, "max_value")
        if max_value == 0:
            return 0.0
        part_epsilon = _round_privacy_down(epsilon) / 2
        part_delta = None if delta is None else _round_privacy_down(delta) / 2
        noisy_sum = DPAggregations.dp_sum(values, max_value, part_epsilon, part_delta)
        noisy_count = DPAggregations.dp_count(len(values), part_epsilon, part_delta)
        return float(np.clip(noisy_sum / max(1.0, noisy_count), -max_value, max_value))

    @staticmethod
    def dp_count(count: int, epsilon: float, delta: float | None = None) -> float:
        """Release a count with sensitivity one."""
        count = index(count)
        if not 0 <= count <= 2**53:
            raise ValueError("count must be between 0 and 2**53")
        return _release(float(count), 1.0, epsilon, delta)

    @staticmethod
    def dp_histogram(
        values: list[float], bins: NDArray, epsilon: float, delta: float | None = None
    ) -> tuple[NDArray, NDArray]:
        """Release a histogram over strictly increasing public bin edges."""
        edges = np.asarray(bins, dtype=float)
        if (
            edges.ndim != 1
            or len(edges) < 2
            or not np.isfinite(edges).all()
            or not (edges[1:] > edges[:-1]).all()
        ):
            raise ValueError("bins must be a sequence of finite, increasing public edges")
        true_counts, _ = np.histogram(_finite_values(values), bins=edges)
        centers = edges[:-1] / 2 + edges[1:] / 2
        noisy_counts = _release(true_counts.astype(float).tolist(), 1.0, epsilon, delta)
        return centers, np.maximum(0, noisy_counts)

    @staticmethod
    def dp_quantile(
        values: list[float],
        q: float,
        epsilon: float,
        delta: float | None = None,
        *,
        max_value: float,
    ) -> float:
        """Release a bounded quantile using the full public range as sensitivity."""
        if not 0 <= q <= 1:
            raise ValueError("q must be in [0, 1]")
        _validate_bound(max_value, "max_value")
        _validate_bound(2 * max_value, "quantile range")
        clipped = np.clip(_finite_values(values), -max_value, max_value)
        quantile = float(np.quantile(clipped, q)) if clipped.size else 0.0
        bounded = min(max(quantile, -max_value), max_value)
        return float(
            np.clip(_release(bounded, 2 * max_value, epsilon, delta), -max_value, max_value)
        )


def _finite_values(values: list[float]) -> list[float]:
    # Treat missing and non-finite measurements as zero, preserving one row per value.
    return [float(value) if math.isfinite(value) else 0.0 for value in values]
