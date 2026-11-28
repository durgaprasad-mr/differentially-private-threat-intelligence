"""Validate public bin edges and assign each value to at most one bin."""

import math
from bisect import bisect_right
from collections.abc import Sequence

import numpy as np
from numpy.typing import ArrayLike, NDArray


def public_edges(bins: ArrayLike) -> NDArray:
    edges = np.asarray(bins, dtype=float)
    if (
        edges.ndim != 1
        or len(edges) < 2
        or not np.isfinite(edges).all()
        or not (edges[1:] > edges[:-1]).all()
    ):
        raise ValueError("bins must be a sequence of finite, increasing public edges")
    return edges


def numeric_value(value: object, default: float = 0.0) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return numeric if math.isfinite(numeric) else default


def bucket_index(value: object, edges: Sequence[float]) -> int:
    severity = numeric_value(value, math.nan)
    outside = len(edges) - 1
    if edges[0] <= severity <= edges[-1]:
        return min(bisect_right(edges, severity) - 1, outside - 1)
    return outside


def bucket_indices(values: ArrayLike, edges: NDArray) -> NDArray:
    """Use the final bucket for non-finite and out-of-range values."""
    values = np.asarray(values, dtype=float)
    outside = len(edges) - 1
    indices = np.searchsorted(edges, values, side="right") - 1
    indices[values == edges[-1]] = outside - 1
    indices[(values < edges[0]) | (values > edges[-1]) | ~np.isfinite(values)] = outside
    return indices
