"""Sensitivity bounds and noise calibration for add/remove adjacency."""

import math


def _validate_privacy(epsilon: float, delta: float | None = None) -> None:
    if not math.isfinite(epsilon) or epsilon <= 0:
        raise ValueError("epsilon must be finite and positive")
    if delta is not None and not 0 < delta < 1:
        raise ValueError("delta must be in (0, 1)")


def _validate_bound(value: float, name: str) -> None:
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be finite and non-negative")


class NoiseCalibratorGaussian:
    """Calibrate Gaussian noise using a sufficient zCDP conversion bound."""

    @staticmethod
    def calibrate(sensitivity: float, epsilon: float, delta: float) -> float:
        """Return a standard deviation for the requested privacy parameters."""
        _validate_privacy(epsilon, delta)
        _validate_bound(sensitivity, "sensitivity")
        log_delta = -math.log(delta)
        factor = (math.sqrt(log_delta + epsilon) + math.sqrt(log_delta)) / math.sqrt(2)
        return sensitivity / epsilon * factor


class NoiseCalibrationLaplace:
    """Calibrate Laplace noise."""

    @staticmethod
    def calibrate(sensitivity: float, epsilon: float) -> float:
        """Return the Laplace scale."""
        _validate_privacy(epsilon)
        _validate_bound(sensitivity, "sensitivity")
        return sensitivity / epsilon


class SensitivityCalculator:
    """Sensitivity for count, sum, histogram and bounded fixed-domain statistics."""

    @staticmethod
    def count_sensitivity() -> float:
        """Adding or removing one row changes a count by one."""
        return 1.0

    @staticmethod
    def sum_sensitivity(max_value: float) -> float:
        """Return the mathematical sensitivity of a sum clipped to ±max_value."""
        _validate_bound(max_value, "max_value")
        return max_value

    @staticmethod
    def mean_sensitivity(max_value: float, n: int) -> float:
        """Return a bound for replacement in a bounded dataset of public size n."""
        _validate_bound(max_value, "max_value")
        if n <= 0:
            raise ValueError("n must be positive")
        return (max_value / n) * 2

    @staticmethod
    def histogram_sensitivity(num_bins: int = 1) -> float:
        """One row contributes to at most one public bin."""
        if num_bins <= 0:
            raise ValueError("num_bins must be positive")
        return 1.0

    @staticmethod
    def percentile_sensitivity(percentile: float, max_value: float, n: int) -> float:
        """Return a global bound for a percentile clipped to ±max_value."""
        if not 0 <= percentile <= 100:
            raise ValueError("percentile must be in [0, 100]")
        _validate_bound(max_value, "max_value")
        if n <= 0:
            raise ValueError("n must be positive")
        return 2 * max_value
