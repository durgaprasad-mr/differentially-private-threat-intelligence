# Streaming and distributed processing

The streaming path accepts one JSON object per line. Each event uses an integer `timestamp` and a numeric `severity`. All times must use the same units. A public window plan specifies the first timestamp, window width, number of windows, and the severity bin edges. A row outside the public time range, or with an invalid timestamp, contributes zero. An in-range row with a missing, nonnumeric, non-finite, or out-of-range severity contributes to the last, unscored bucket.

```bash
dpti-stream examples/synthetic-events.jsonl --start 0 --width 60 --windows 3 \
  --edges 0 5 10 --epsilon 1 --workers 2
```

Each window covers a half-open interval `[start, end)`. The last severity bin includes the final severity edge. Every configured window is returned, including empty windows. The reported total is the sum of noisy, non-negative bin counts including the unscored bucket. It can be biased upward for small feeds with many bins.

## Parallel batch reduction

The reader dispatches bounded chunks, and each worker uses vectorized bin lookup and integer counts. The coordinator combines the counts and measures the whole grid once. Chunk boundaries, input order, and the number of workers do not change the row contribution bound. Memory scales with the public grid, chunk size, and in-flight work.

Install the distributed extra on the client and worker machines. Start a scheduler and workers on a trusted network, then provide the scheduler address.

```bash
python -m pip install '.[scale]'
dpti-stream examples/synthetic-events.jsonl --start 0 --width 60 --windows 3 \
  --edges 0 5 10 --epsilon 1 --scheduler tls://scheduler.example:8786
```

Configure Dask TLS on the cluster and client before using a `tls://` address. Dask workers receive raw records and return exact partial counts. Restrict access to the cluster, dashboard, logs, spill directory, and coordinator.

## Live windows

Use `LiveWindows` when outputs are needed before the feed closes. A trusted clock or watermark scheduler calls `close(index)` at a preannounced cutoff, even when there are no events. Call it in order and use an independent schedule for every run. Route arrivals through `ingest(event)` on the same owner thread. Late events for closed windows are dropped.

```python
from dpti.pipeline import LiveWindows, WindowPlan

live = LiveWindows(WindowPlan(start=0, width=60, windows=2, edges=(0, 5, 10)), epsilon=0.5)
live.ingest({"timestamp": 21, "severity": 6.5})
first = live.close(0)
second = live.close(1)
```

One row can contribute to at most one disjoint window, so parallel composition applies to the set of releases from one plan. A new stream instance, overlapping plans, and replays on the same data must be accounted for as additional releases. Stream state lives in memory.
