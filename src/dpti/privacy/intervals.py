"""Analytic confidence intervals for private releases.

An interval computed from the public noise scale is post-processing: it
costs no extra privacy budget. It answers "how far could this noisy
number plausibly be from the truth?" which a bare point estimate hides,
especially at small epsilon.
"""

import math
from statistics import NormalDist

from .calibration import (
    NoiseCalibrationLaplace,
    NoiseCalibratorGaussian,
    _validate_bound,
    _validate_privacy,
)


def _validate_alpha(alpha: float) -> None:
    if not 0 < alpha < 1:
        raise ValueError("alpha must be in (0, 1)")


def laplace_interval(
    estimate: float, sensitivity: float, epsilon: float, alpha: float = 0.05
) -> tuple[float, float]:
    """Two-sided (1-alpha) interval for a Laplace release.

    P(|noise| > scale * ln(1/alpha)) = alpha, exactly.
    """
    _validate_privacy(epsilon)
    _validate_bound(sensitivity, "sensitivity")
    _validate_alpha(alpha)
    if not math.isfinite(estimate):
        raise ValueError("estimate must be finite")
    scale = NoiseCalibrationLaplace.calibrate(sensitivity, epsilon)
    half_width = scale * math.log(1.0 / alpha)
    return estimate - half_width, estimate + half_width


def gaussian_interval(
    estimate: float,
    sensitivity: float,
    epsilon: float,
    delta: float,
    alpha: float = 0.05,
) -> tuple[float, float]:
    """Two-sided (1-alpha) interval for a Gaussian release."""
    _validate_privacy(epsilon, delta)
    _validate_bound(sensitivity, "sensitivity")
    _validate_alpha(alpha)
    if not math.isfinite(estimate):
        raise ValueError("estimate must be finite")
    sigma = NoiseCalibratorGaussian.calibrate(sensitivity, epsilon, delta)
    half_width = sigma * NormalDist().inv_cdf(1.0 - alpha / 2.0)
    return estimate - half_width, estimate + half_width


def count_interval(noisy_count: float, epsilon: float, alpha: float = 0.05) -> tuple[float, float]:
    """Interval for a Laplace count release, clipped at zero."""
    low, high = laplace_interval(noisy_count, 1.0, epsilon, alpha)
    return max(0.0, low), max(0.0, high)
