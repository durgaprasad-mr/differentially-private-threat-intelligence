"""Measure release accuracy (MAE) of the current methods vs the naive ones.

Same synthetic data, same epsilon, many trials; only the method changes:

- quantile: direct Laplace noise with full-range sensitivity (the old
  approach) vs the noisy public-grid CDF used now.
- mean: epsilon split between sum and count vs public_count (whole
  budget on the sum) — only valid when the count really is public.
- histogram: clip negatives at zero vs consistency projection onto the
  public total.
- count: raw Laplace release vs clipped at zero, at a small true count
  where clipping matters.

Noise comes from OpenDP and is not seedable, so numbers vary a little
between runs; trial counts are chosen so MAE is stable to ~2-3 digits.
Run:  python benchmarks/bench_accuracy.py [--trials 200] [--json]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dpti.analytics import DPAggregations  # noqa: E402
from dpti.privacy.mechanisms import LaplaceNoise  # noqa: E402


def mae(errors) -> float:
    return round(float(np.mean(np.abs(errors))), 4)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=200)
    parser.add_argument("--epsilon", type=float, default=1.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    eps, trials = args.epsilon, args.trials

    rng = np.random.default_rng(42)
    values = np.clip(rng.normal(5.0, 2.0, 1000), 0, 10)
    rows = values.tolist()
    true_median, true_mean = float(np.median(values)), float(values.mean())
    edges = np.linspace(0, 10, 11)
    true_hist, _ = np.histogram(values, bins=edges)

    started = time.perf_counter()
    old_q, new_q, split_mean, public_mean = [], [], [], []
    clip_hist, proj_hist, raw_count, clipped_count = [], [], [], []
    for _ in range(trials):
        # Old quantile: Laplace noise, sensitivity = full public range
        # (20 for the old symmetric +/-10 bound).
        old = np.clip(LaplaceNoise.add_noise(true_median, 20.0, eps), -10, 10)
        old_q.append(old - true_median)
        new_q.append(
            DPAggregations.dp_quantile(rows, 0.5, eps, max_value=10.0, lower_bound=0.0)
            - true_median
        )
        split_mean.append(DPAggregations.dp_mean(rows, 10.0, eps) - true_mean)
        public_mean.append(
            DPAggregations.dp_mean(rows, 10.0, eps, public_count=len(rows)) - true_mean
        )
        _, clipped = DPAggregations.dp_histogram(rows, edges, eps)
        clip_hist.append(np.abs(clipped - true_hist).mean())
        _, projected = DPAggregations.dp_histogram(rows, edges, eps, public_total=float(len(rows)))
        proj_hist.append(np.abs(projected - true_hist).mean())
        raw = LaplaceNoise.add_noise(3, 1.0, eps)  # paired: same draw
        raw_count.append(raw - 3)
        clipped_count.append(max(0.0, raw) - 3)  # what dp_count returns
    elapsed = time.perf_counter() - started

    result = {
        "epsilon": eps,
        "trials": trials,
        "n": len(rows),
        "data": "1000 synthetic severities ~ N(5, 2) clipped to [0, 10], seed 42",
        "true_median": round(true_median, 4),
        "true_mean": round(true_mean, 4),
        "median_mae_direct_laplace": mae(old_q),
        "median_mae_noisy_cdf": mae(new_q),
        "mean_mae_split_budget": mae(split_mean),
        "mean_mae_public_count": mae(public_mean),
        "histogram_mae_per_bin_clip": round(float(np.mean(clip_hist)), 4),
        "histogram_mae_per_bin_projected": round(float(np.mean(proj_hist)), 4),
        "count3_mae_raw": mae(raw_count),
        "count3_mae_clipped": mae(clipped_count),
        "elapsed_s": round(elapsed, 2),
    }
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"n={result['n']}  epsilon={eps}  trials={trials}  " f"({result['data']})")
        print(
            f"Median MAE: direct Laplace {result['median_mae_direct_laplace']}"
            f"  ->  noisy CDF {result['median_mae_noisy_cdf']}"
        )
        print(
            f"Mean MAE:   split budget {result['mean_mae_split_budget']}"
            f"  ->  public count {result['mean_mae_public_count']}"
        )
        print(
            f"Histogram MAE/bin: clip {result['histogram_mae_per_bin_clip']}"
            f"  ->  projected {result['histogram_mae_per_bin_projected']}"
        )
        print(
            f"Count(=3) MAE: raw {result['count3_mae_raw']}"
            f"  ->  clipped {result['count3_mae_clipped']}"
        )
        print(f"({trials * 8} releases in {result['elapsed_s']}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
