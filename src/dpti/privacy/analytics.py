"""Run local aggregate queries under a shared privacy budget."""

from operator import index
from typing import TYPE_CHECKING, Any

from .composition import PrivacyBudget
from .mechanisms import GaussianNoise, LaplaceNoise

if TYPE_CHECKING:
    from ..analytics.queries import DPQuery


class DPAnalytics:
    """Track sequential privacy loss for queries on one dataset in this process."""

    def __init__(self, epsilon: float, delta: float | None = None) -> None:
        if delta is not None and not 0 < delta < 1:
            raise ValueError("delta must be in (0, 1)")
        self.total_epsilon = epsilon
        self.total_delta = delta
        self._budget = PrivacyBudget(epsilon, delta or 0.0)

    @property
    def epsilon_used(self) -> float:
        return self._budget.spent_epsilon

    @property
    def delta_used(self) -> float:
        return self._budget.spent_delta

    def count(
        self,
        value: int,
        sensitivity: int = 1,
        use_gaussian: bool = False,
        *,
        epsilon: float | None = None,
        delta: float | None = None,
    ) -> float:
        """Release a true count, using the remaining budget when no cost is specified."""
        value = index(value)
        if not 0 <= value <= 2**53:
            raise ValueError("count must be between 0 and 2**53")
        if delta is not None and not use_gaussian:
            raise ValueError("delta is only used with the Gaussian mechanism")
        with self._budget._lock:
            cost = self.budget_remaining() if epsilon is None else epsilon
            if cost == 0 and epsilon is None:
                raise RuntimeError("Privacy budget exhausted")
            if use_gaussian:
                if self.total_delta is None:
                    raise ValueError("delta budget required for Gaussian mechanism")
                delta_cost = self._budget.remaining_delta if delta is None else delta
                if delta_cost == 0 and delta is None:
                    raise RuntimeError("Delta budget exhausted")
                with self._budget._reserve(cost, delta_cost):
                    return max(0.0, GaussianNoise.add_noise(value, sensitivity, cost, delta_cost))
            with self._budget._reserve(cost, 0.0):
                return max(0.0, LaplaceNoise.add_noise(value, sensitivity, cost))

    def execute(self, query: "DPQuery", data: Any) -> Any:
        """Execute a query and charge its stated epsilon and delta costs on success."""
        with self._budget._reserve(query.epsilon, query.delta or 0.0):
            return query.execute(data)

    def budget_remaining(self) -> float:
        """Return unspent epsilon."""
        return self._budget.remaining_epsilon

    def reset_budget(self) -> None:
        """Reset local accounting before switching to an independent dataset."""
        self._budget._reset()
