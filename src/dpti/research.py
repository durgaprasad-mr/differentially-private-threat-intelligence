"""Private classification, anomaly scoring, and aggregate forecasting."""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np

from .analytics.bins import bucket_index, public_edges
from .privacy.calibration import _validate_privacy
from .privacy.mechanisms import _release


@dataclass(frozen=True)
class PrivateThreatModel:
    """A publishable histogram classifier trained once on labeled rows."""

    labels: tuple[str, ...]
    edges: tuple[float, ...]
    noisy_counts: tuple[tuple[float, ...], ...]
    epsilon: float
    delta: float

    def _bucket(self, severity: object) -> int:
        return bucket_index(severity, self.edges)

    def probabilities(self, severity: object) -> dict[str, float]:
        """Estimate P(category | severity bucket) using a public pseudocount of one."""
        bucket = self._bucket(severity)
        weights = [row[bucket] + 1.0 for row in self.noisy_counts]
        total = math.fsum(weights)
        return dict(zip(self.labels, (weight / total for weight in weights)))

    def predict(self, severity: object) -> str:
        """Predict the most likely public label for a supplied severity."""
        probabilities = self.probabilities(severity)
        return max(probabilities, key=probabilities.__getitem__)

    def anomaly_score(self, severity: object) -> float:
        """Score a supplied severity by the negative log probability of its bucket."""
        counts = np.asarray(self.noisy_counts)
        marginal = counts.sum(axis=0) + 1.0
        return -math.log(marginal[self._bucket(severity)] / marginal.sum())


def train_private_model(
    rows: Iterable[tuple[str, object]],
    *,
    labels: Sequence[str],
    edges: Sequence[float],
    epsilon: float,
    delta: float | None = None,
) -> PrivateThreatModel:
    """Train from one sensitivity-one joint release over public labels and severity bins."""
    _validate_privacy(epsilon, delta)
    edges = tuple(public_edges(edges).tolist())
    labels = tuple(labels)
    index = {label: i for i, label in enumerate(labels)}
    if not labels or len(index) != len(labels) or len(labels) * len(edges) > 100_000:
        raise ValueError("provide unique public labels and at most 100,000 histogram cells")
    counts = np.zeros((len(labels), len(edges)), dtype=np.int64)
    for label, value in rows:
        if label in index:
            bucket = bucket_index(value, edges)
            cell = index[label], bucket
            counts[cell] = min(counts[cell] + 1, 2**53)

    noisy = _release(counts.astype(float).ravel().tolist(), 1.0, epsilon, delta)
    return PrivateThreatModel(
        labels,
        edges,
        tuple(
            tuple(max(0.0, count) for count in noisy[i : i + len(edges)])
            for i in range(0, len(noisy), len(edges))
        ),
        epsilon,
        delta or 0.0,
    )


def forecast_next_count(history: Sequence[float], *, alpha: float = 0.35) -> float:
    """Forecast the next window by smoothing already-released counts."""
    if not 0 < alpha <= 1:
        raise ValueError("alpha must be in (0, 1]")
    if len(history) == 0 or not all(math.isfinite(value) for value in history):
        raise ValueError("provide a nonempty history of finite released counts")
    level = max(0.0, history[0])
    for value in history[1:]:
        level = alpha * max(0.0, value) + (1.0 - alpha) * level
    return level
