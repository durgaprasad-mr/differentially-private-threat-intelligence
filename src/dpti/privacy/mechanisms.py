"""Scalar, vector and selection mechanisms backed by OpenDP."""

import math
from fractions import Fraction
from secrets import choice
from typing import TypeVar

import opendp.prelude as dp

from .calibration import (
    NoiseCalibrationLaplace,
    NoiseCalibratorGaussian,
    _validate_bound,
    _validate_privacy,
)

dp.enable_features("contrib")

_Value = TypeVar("_Value", float, list[float])
_Option = TypeVar("_Option", int, str)


def _round_privacy_down(value: float) -> float:
    # Match the decimal values charged by PrivacyBudget.
    if Fraction(value) > Fraction(str(value)):
        return math.nextafter(value, 0.0)
    return value


def _release(
    value: _Value, sensitivity: float, epsilon: float, delta: float | None = None
) -> _Value:
    """Apply one calibrated scalar or vector measurement."""
    _validate_privacy(epsilon, delta)
    _validate_bound(sensitivity, "sensitivity")
    vector = isinstance(value, list)
    values = value if vector else [value]
    if not all(math.isfinite(item) for item in values):
        raise ValueError("measurement inputs must be finite")
    if sensitivity == 0:
        return value

    epsilon = _round_privacy_down(epsilon)
    delta = None if delta is None else _round_privacy_down(delta)
    _validate_privacy(epsilon, delta)
    atom = dp.atom_domain(T=float, nan=False)
    domain = dp.vector_domain(atom) if vector else atom
    if delta is None:
        metric = dp.l1_distance(T=float) if vector else dp.absolute_distance(T=float)
        scale = NoiseCalibrationLaplace.calibrate(sensitivity, epsilon)
        make = dp.m.make_laplace
    else:
        metric = dp.l2_distance(T=float) if vector else dp.absolute_distance(T=float)
        scale = NoiseCalibratorGaussian.calibrate(sensitivity, epsilon, delta)
        make = dp.m.make_gaussian

    scale *= 1.000000001  # Leave room for upward rounding in the privacy map.
    for _ in range(8):
        if not math.isfinite(scale) or scale <= 0:
            break
        measurement = make(domain, metric, scale=scale)
        if delta is None:
            if measurement.check(sensitivity, epsilon):
                return measurement(value)
        else:
            approximate = dp.c.make_fix_delta(dp.c.make_zCDP_to_approxDP(measurement), delta)
            if approximate.check(sensitivity, (epsilon, delta)):
                return measurement(value)
        scale *= 2
    raise ValueError("privacy parameters are outside the supported numeric range")


class LaplaceNoise:
    """Laplace mechanism for a scalar with caller-provided sensitivity."""

    @staticmethod
    def add_noise(value: float, sensitivity: float, epsilon: float) -> float:
        return _release(float(value), sensitivity, epsilon)


class GaussianNoise:
    """Gaussian mechanism for a scalar with caller-provided sensitivity."""

    @staticmethod
    def add_noise(value: float, sensitivity: float, epsilon: float, delta: float) -> float:
        return _release(float(value), sensitivity, epsilon, delta)


class ExponentialMechanism:
    """Select an option from a fixed public set using sensitive scores."""

    @staticmethod
    def select(
        options: list[_Option], scores: list[float], sensitivity: float, epsilon: float
    ) -> _Option:
        _validate_privacy(epsilon)
        _validate_bound(sensitivity, "sensitivity")
        if len(options) == 0 or len(options) != len(scores):
            raise ValueError("options and scores must have the same non-zero length")
        scores = list(map(float, scores))
        if not all(map(math.isfinite, scores)):
            raise ValueError("scores must be finite")
        if sensitivity == 0:
            best = max(scores)
            return choice([option for option, score in zip(options, scores) if score == best])

        domain = dp.vector_domain(dp.atom_domain(T=float, nan=False), size=len(scores))
        metric = dp.linf_distance(T=float)
        epsilon = _round_privacy_down(epsilon)
        scale = sensitivity / epsilon * 2.000000002
        for _ in range(8):
            if not math.isfinite(scale) or scale <= 0:
                break
            measurement = dp.m.make_noisy_max(domain, metric, dp.max_divergence(), scale=scale)
            if measurement.check(sensitivity, epsilon):
                return options[measurement(scores)]
            scale *= 2
        raise ValueError("privacy parameters are outside the supported numeric range")
