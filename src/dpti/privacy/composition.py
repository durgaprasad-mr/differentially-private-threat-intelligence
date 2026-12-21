"""Privacy composition and an in-memory budget for aggregate releases."""

import math
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from threading import RLock

from .calibration import _validate_bound, _validate_privacy


class CompositionType(Enum):
    """Types of composition bounds."""

    BASIC = "basic"
    SEQUENTIAL = "sequential"
    PARALLEL = "parallel"
    ADVANCED = "advanced"


@dataclass
class CompositionResult:
    """Parameters for the joint release."""

    total_epsilon: float
    total_delta: float
    composition_type: CompositionType
    num_queries: int

    def __str__(self) -> str:
        return f"ε={self.total_epsilon:.4f}, δ={self.total_delta:.2e} (k={self.num_queries})"


def _validate_composition(epsilon: float, delta: float, k: int) -> None:
    _validate_bound(epsilon, "epsilon")
    if not 0 <= delta < 1:
        raise ValueError("delta must be in [0, 1)")
    if not isinstance(k, int) or k < 0:
        raise ValueError("k must be a non-negative integer")


class PrivacyComposition:
    """Compute privacy bounds for a collection of measurements."""

    @staticmethod
    def basic_composition(epsilon: float, delta: float, k: int) -> CompositionResult:
        """Sum the privacy costs of k releases with identical costs."""
        _validate_composition(epsilon, delta, k)
        return CompositionResult(k * epsilon, min(1.0, k * delta), CompositionType.BASIC, k)

    @staticmethod
    def sequential_composition(epsilons: list[float], deltas: list[float]) -> CompositionResult:
        """Sum the privacy costs of releases with individual costs."""
        if len(epsilons) != len(deltas):
            raise ValueError("epsilons and deltas must have the same length")
        for epsilon, delta in zip(epsilons, deltas):
            _validate_composition(epsilon, delta, 1)
        return CompositionResult(
            math.fsum(epsilons),
            min(1.0, math.fsum(deltas)),
            CompositionType.SEQUENTIAL,
            len(epsilons),
        )

    @staticmethod
    def parallel_composition(epsilon: float, delta: float, k: int) -> CompositionResult:
        """Compute the cost of k releases on disjoint, independently assigned rows."""
        _validate_composition(epsilon, delta, k)
        return CompositionResult(
            epsilon if k else 0, delta if k else 0, CompositionType.PARALLEL, k
        )

    @staticmethod
    def advanced_composition(
        epsilon: float, delta: float, k: int, delta_prime: float = 1e-6
    ) -> CompositionResult:
        """Compute the standard advanced bound, falling back to basic when tighter."""
        basic = PrivacyComposition.basic_composition(epsilon, delta, k)
        if not 0 < delta_prime < 1:
            raise ValueError("delta_prime must be in (0, 1)")
        if k and 0 < epsilon < math.log(2):
            epsilon_bound = math.sqrt(
                -2 * k * math.log(delta_prime)
            ) * epsilon + k * epsilon * math.expm1(epsilon)
            if epsilon_bound < basic.total_epsilon:
                return CompositionResult(
                    epsilon_bound,
                    min(1.0, basic.total_delta + delta_prime),
                    CompositionType.ADVANCED,
                    k,
                )
        return CompositionResult(
            basic.total_epsilon, basic.total_delta, CompositionType.ADVANCED, k
        )


def _remaining_as_float(value: Fraction) -> float:
    result = float(value)
    if Fraction(str(result)) > value:
        return math.nextafter(result, 0.0)
    return result


class PrivacyBudget:
    """Track per-release costs in one process using exact decimal accounting."""

    def __init__(self, total_epsilon: float, total_delta: float = 0.0) -> None:
        _validate_privacy(total_epsilon)
        _validate_composition(total_epsilon, total_delta, 0)
        self.total_epsilon = total_epsilon
        self.total_delta = total_delta
        self._epsilon = Fraction(str(total_epsilon))
        self._delta = Fraction(str(total_delta))
        self._spent_epsilon = Fraction(0)
        self._spent_delta = Fraction(0)
        self._lock = RLock()
        self._active = False
        self.queries_executed = 0

    @contextmanager
    def _reserve(self, epsilon: float, delta: float) -> Iterator[None]:
        """Reject overspending before computing and charge only after success."""
        _validate_composition(epsilon, delta, 1)
        with self._lock:
            if self._active:
                raise RuntimeError("A release is already in progress on this budget")
            next_epsilon = self._spent_epsilon + Fraction(str(epsilon))
            next_delta = self._spent_delta + Fraction(str(delta))
            if next_epsilon > self._epsilon:
                raise RuntimeError("Insufficient epsilon budget")
            if next_delta > self._delta:
                raise RuntimeError("Insufficient delta budget")
            self._active = True
            try:
                yield
            finally:
                self._active = False
            self._spent_epsilon = next_epsilon
            self._spent_delta = next_delta
            self.queries_executed += 1

    def _reset(self) -> None:
        with self._lock:
            if self._active:
                raise RuntimeError("A release is already in progress on this budget")
            self._spent_epsilon = self._spent_delta = Fraction(0)
            self.queries_executed = 0

    def spend(self, epsilon: float, delta: float, query_name: str = "") -> None:
        """Record a release cost. The optional query name is kept for compatibility."""
        with self._reserve(epsilon, delta):
            pass

    @property
    def spent_epsilon(self) -> float:
        return float(self._spent_epsilon)

    @property
    def spent_delta(self) -> float:
        return float(self._spent_delta)

    @property
    def remaining_epsilon(self) -> float:
        return _remaining_as_float(self._epsilon - self._spent_epsilon)

    @property
    def remaining_delta(self) -> float:
        return _remaining_as_float(self._delta - self._spent_delta)

    @property
    def epsilon_fraction_used(self) -> float:
        return float(self._spent_epsilon / self._epsilon)

    @property
    def delta_fraction_used(self) -> float:
        return float(self._spent_delta / self._delta) if self._delta else 0.0

    def is_exhausted(self) -> bool:
        """Return whether the remaining epsilon permits further releases."""
        return self.remaining_epsilon == 0

    def __str__(self) -> str:
        return (
            f"Budget: ε={self.spent_epsilon:.4f}/{self.total_epsilon:.4f}, "
            f"δ={self.spent_delta:.2e}/{self.total_delta:.2e}"
        )


class ZCDPAccountant:
    """Track Gaussian releases in zero-concentrated DP (rho-zCDP).

    Each Gaussian release with sensitivity s and noise sigma costs
    rho = s^2 / (2 sigma^2); rho adds across releases. Convert the total
    to (epsilon, delta) with epsilon = rho + 2*sqrt(rho * ln(1/delta)).
    This is tighter than basic composition for many Gaussian queries,
    which is the usual interview follow-up to "how does budget add up?".
    """

    def __init__(self) -> None:
        self._rho = 0.0
        self.releases = 0

    @property
    def rho(self) -> float:
        return self._rho

    def add_gaussian(self, sensitivity: float, sigma: float) -> float:
        """Record one Gaussian release; return its rho cost."""
        _validate_bound(sensitivity, "sensitivity")
        if not math.isfinite(sigma) or sigma <= 0:
            raise ValueError("sigma must be finite and positive")
        cost = sensitivity**2 / (2.0 * sigma**2)
        self._rho += cost
        self.releases += 1
        return cost

    def add_rho(self, rho: float) -> None:
        _validate_bound(rho, "rho")
        self._rho += rho
        self.releases += 1

    def epsilon(self, delta: float) -> float:
        """Convert accumulated rho to epsilon at the given delta."""
        if not 0 < delta < 1:
            raise ValueError("delta must be in (0, 1)")
        if self._rho == 0:
            return 0.0
        return self._rho + 2.0 * math.sqrt(self._rho * math.log(1.0 / delta))

    def __str__(self) -> str:
        return f"zCDP: rho={self._rho:.6f} over {self.releases} release(s)"
