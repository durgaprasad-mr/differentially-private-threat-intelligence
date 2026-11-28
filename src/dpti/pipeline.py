"""Bounded-memory windowed analytics with local or Dask workers."""

import argparse
import json
import math
from collections.abc import Iterable, Iterator, Mapping, Sequence
from concurrent.futures import Executor, ProcessPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from functools import partial
from itertools import islice
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from .analytics.bins import bucket_index, bucket_indices, numeric_value, public_edges
from .privacy.calibration import _validate_privacy
from .privacy.mechanisms import _release

_MAX_EXACT_COUNT = 2**53


@dataclass(frozen=True)
class WindowPlan:
    """Public grid of fixed-width, nonoverlapping windows and severity bins."""

    start: int
    width: int
    windows: int
    edges: tuple[float, ...]

    def __post_init__(self) -> None:
        if type(self.start) is not int or type(self.width) is not int:
            raise ValueError("start and width must be integer timestamps")
        if type(self.windows) is not int or self.width < 1 or self.windows < 1:
            raise ValueError("width and windows must be positive integers")
        edges = tuple(public_edges(self.edges).tolist())
        if self.windows * len(edges) > 100_000:
            raise ValueError("the public window grid may contain at most 100,000 cells")
        object.__setattr__(self, "edges", edges)


@dataclass(frozen=True)
class WindowRelease:
    start: int
    end: int
    noisy_counts: tuple[float, ...]

    @property
    def noisy_total(self) -> float:
        return math.fsum(self.noisy_counts)


def _window_index(row: Mapping[str, object], plan: WindowPlan) -> int | None:
    timestamp = row.get("timestamp")
    if type(timestamp) is not int:
        return None
    window = (timestamp - plan.start) // plan.width
    return window if 0 <= window < plan.windows else None


def _window_release(plan: WindowPlan, index: int, readings: Sequence[float]) -> WindowRelease:
    start = plan.start + index * plan.width
    return WindowRelease(start, start + plan.width, tuple(max(0.0, count) for count in readings))


class LiveWindows:
    """Ingest events and release each disjoint window at a public, operator-chosen cutoff."""

    def __init__(self, plan: WindowPlan, epsilon: float, delta: float | None = None) -> None:
        _validate_privacy(epsilon, delta)
        self.plan = plan
        self.epsilon, self.delta = epsilon, delta
        self._next = 0
        self._counts = np.zeros((plan.windows, len(plan.edges)), dtype=np.int64)

    def ingest(self, event: Mapping[str, object]) -> None:
        """Accumulate a single event. Invalid timestamps and closed windows are ignored."""
        window = _window_index(event, self.plan)
        if window is None or window < self._next:
            return
        bucket = bucket_index(event.get("severity"), self.plan.edges)
        self._counts[window, bucket] = min(self._counts[window, bucket] + 1, _MAX_EXACT_COUNT)

    def close(self, window: int) -> WindowRelease:
        """Publish the next window once, including empty windows."""
        if window != self._next or window >= self.plan.windows:
            raise ValueError("close each configured window once, in order")
        counts = self._counts[window].astype(float).tolist()
        noisy = _release(counts, 1.0, self.epsilon, self.delta)
        self._counts[window].fill(0)
        self._next += 1
        return _window_release(self.plan, window, noisy)


def _summarize(
    rows: list[Mapping[str, object]], plan: WindowPlan, width: int, column: str
) -> NDArray:
    windows, values = [], []
    for row in rows:
        window = _window_index(row, plan)
        if window is not None:
            windows.append(window)
            values.append(numeric_value(row.get(column), math.nan))
    buckets = bucket_indices(values, np.asarray(plan.edges))
    cells = np.asarray(windows, dtype=np.int64) * width + buckets
    return np.bincount(cells, minlength=plan.windows * width)


def private_windows(
    events: Iterable[Mapping[str, object]],
    plan: WindowPlan,
    epsilon: float,
    delta: float | None = None,
    *,
    column: str = "severity",
    chunk_size: int = 8192,
    executor: Executor | None = None,
    max_in_flight: int = 4,
) -> list[WindowRelease]:
    """Release the complete public grid once. The final cell in each row is unscored."""
    _validate_privacy(epsilon, delta)
    if not 1 <= chunk_size <= 1_000_000 or not 1 <= max_in_flight <= 128:
        raise ValueError("chunk_size or max_in_flight is outside its supported range")
    width = len(plan.edges)
    counts = np.zeros(plan.windows * width, dtype=np.int64)
    summarize = partial(_summarize, plan=plan, width=width, column=column)
    source = iter(events)

    if executor is None:
        while batch := list(islice(source, chunk_size)):
            np.minimum(counts + summarize(batch), _MAX_EXACT_COUNT, out=counts)
    else:
        while batch := list(islice(source, chunk_size)):
            pending = [executor.submit(summarize, batch)]
            for _ in range(max_in_flight - 1):
                batch = list(islice(source, chunk_size))
                if not batch:
                    break
                pending.append(executor.submit(summarize, batch))
            for job in pending:
                np.minimum(counts + job.result(), _MAX_EXACT_COUNT, out=counts)

    # One row changes at most one coordinate by one across the entire fixed grid.
    released = _release(counts.astype(float).tolist(), 1.0, epsilon, delta)
    return [
        _window_release(plan, i, released[i * width : (i + 1) * width]) for i in range(plan.windows)
    ]


def _jsonl(path: Path) -> Iterator[dict]:
    with path.open(encoding="utf-8") as source:
        for line in source:
            try:
                row = json.loads(line)
            except (ValueError, RecursionError):
                continue
            if isinstance(row, dict):
                yield row


def main(argv: Sequence[str] | None = None) -> int:
    """Release windowed counts from a finite or closing JSONL stream."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("jsonl", type=Path)
    parser.add_argument("--start", required=True, type=int)
    parser.add_argument("--width", required=True, type=int)
    parser.add_argument("--windows", required=True, type=int)
    parser.add_argument("--edges", required=True, type=float, nargs="+")
    parser.add_argument("--epsilon", required=True, type=float)
    parser.add_argument("--delta", type=float)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--scheduler", help="Address of a trusted Dask scheduler")
    args = parser.parse_args(argv)

    try:
        plan = WindowPlan(args.start, args.width, args.windows, tuple(args.edges))
        if not 1 <= args.workers <= 64:
            raise ValueError("workers must be between 1 and 64")
        with ExitStack() as stack:
            executor = None
            if args.scheduler:
                try:
                    from distributed import Client
                except ImportError:
                    parser.error("install dpti[scale] to use the Dask scheduler")
                client = stack.enter_context(Client(args.scheduler))
                executor = client.get_executor()
            elif args.workers > 1:
                executor = stack.enter_context(ProcessPoolExecutor(max_workers=args.workers))
            result = private_windows(
                _jsonl(args.jsonl),
                plan,
                args.epsilon,
                args.delta,
                executor=executor,
                max_in_flight=min(128, 2 * args.workers),
            )
        print(
            json.dumps(
                {
                    "epsilon": args.epsilon,
                    "delta": args.delta or 0.0,
                    "edges": plan.edges,
                    "windows": [
                        {
                            "start": row.start,
                            "end": row.end,
                            "noisy_counts": row.noisy_counts,
                            "noisy_total": row.noisy_total,
                        }
                        for row in result
                    ],
                },
                allow_nan=False,
            )
        )
    except (ValueError, OSError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
