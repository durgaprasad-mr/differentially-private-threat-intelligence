"""Evaluate private aggregate, model and streaming utility on synthetic data."""

import argparse
import json
import math
import platform
from concurrent.futures import ProcessPoolExecutor
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

from dpti.analytics import DPAggregations  # noqa: E402
from dpti.pipeline import WindowPlan, private_windows  # noqa: E402
from dpti.research import forecast_next_count, train_private_model  # noqa: E402

INK, MUTED, BG, PANEL = "#edf5fd", "#a6b9d1", "#0e1623", "#172438"
TEAL, AMBER, VIOLET = "#6bead0", "#ffc28b", "#bfbaff"
EDGES = tuple(np.linspace(0, 10, 11))
EPSILONS = (0.2, 0.5, 1.0, 2.0)
DATASET_SIZES = (64, 512, 4096)
REFERENCE_BOUND = 10.0


def aggregate_study(rng, trials, bounds):
    rows = []
    for size in DATASET_SIZES:
        for epsilon in EPSILONS:
            errors = []
            mean_errors = {bound: [] for bound in bounds}
            clipping_errors = {bound: [] for bound in bounds}
            for _ in range(trials):
                values = rng.beta(2.5, 2.5, size=size) * 10
                true_mean = values.mean()
                true_bins = np.histogram(values, bins=EDGES)[0]
                histogram = DPAggregations.dp_histogram(values, EDGES, epsilon)[1]
                errors.append(
                    (
                        abs(DPAggregations.dp_count(size, epsilon) - size) / size,
                        np.abs(histogram - true_bins).mean(),
                    )
                )
                for bound in bounds:
                    private_mean = DPAggregations.dp_mean(values, bound, epsilon)
                    mean_errors[bound].append(abs(private_mean - true_mean))
                    clipped_mean = np.clip(values, -bound, bound).mean()
                    clipping_errors[bound].append(abs(clipped_mean - true_mean))
            count_mae, histogram_mae = np.mean(errors, axis=0)
            metrics = [
                {
                    "max_value": bound,
                    "mae": float(np.mean(mean_errors[bound])),
                    "absolute_error_sd": (
                        float(np.std(mean_errors[bound], ddof=1)) if trials > 1 else None
                    ),
                    "clipping_only_mae": float(np.mean(clipping_errors[bound])),
                }
                for bound in bounds
            ]
            reference = next(
                item["mae"] for item in metrics if item["max_value"] == REFERENCE_BOUND
            )
            rows.append(
                {
                    "rows": size,
                    "epsilon": epsilon,
                    "relative_count_mae": float(count_mae),
                    "severity_mean_mae": reference,
                    "histogram_mae_per_bin": float(histogram_mae),
                    "severity_mean_by_bound": metrics,
                }
            )
    return rows


def model_study(rng):
    labels = ("phishing", "credential-abuse", "malware")
    centers = (2.3, 5.1, 7.0)
    train = [
        (label, score)
        for label, center in zip(labels, centers)
        for score in rng.normal(center, 0.4, 200)
    ]
    model = train_private_model(train, labels=labels, edges=EDGES, epsilon=1)
    test = [
        (label, score)
        for label, center in zip(labels, centers)
        for score in rng.normal(center, 0.4, 100)
    ]
    predicted = [model.predict(value) == label for label, value in test]
    nominal = [model.anomaly_score(value) >= 4 for _, value in test]
    unusual = [model.anomaly_score(value) >= 4 for value in rng.uniform(9, 10, 100)]
    return {
        "classification_accuracy": float(np.mean(predicted)),
        "majority_baseline_accuracy": 1 / len(labels),
        "anomaly_threshold": 4,
        "anomaly_recall": float(np.mean(unusual)),
        "anomaly_false_positive_rate": float(np.mean(nominal)),
    }


def window_study(rng, size):
    plan = WindowPlan(start=0, width=60, windows=24, edges=EDGES)
    sizes = rng.multinomial(size, np.full(plan.windows, 1 / plan.windows))
    buckets = rng.beta(2.5, 2.5, size=size) * 10
    timestamps = np.repeat(np.arange(plan.windows) * plan.width, sizes)
    events = [
        {"timestamp": int(timestamp), "severity": float(severity)}
        for timestamp, severity in zip(timestamps, buckets)
    ]
    started = perf_counter()
    released = private_windows(iter(events), plan, epsilon=1)
    serial_seconds = perf_counter() - started
    started = perf_counter()
    with ProcessPoolExecutor(max_workers=2) as executor:
        private_windows(iter(events), plan, epsilon=1, executor=executor)
    worker_seconds = perf_counter() - started
    noisy = [window.noisy_total for window in released]
    forecasts = [forecast_next_count(noisy[:i]) for i in range(6, len(sizes))]
    return {
        "rows": size,
        "serial_seconds": serial_seconds,
        "two_worker_seconds": worker_seconds,
        "forecast_mae": float(np.abs(np.asarray(forecasts) - sizes[6:]).mean()),
        "last_release_baseline_mae": float(np.abs(np.asarray(noisy[5:-1]) - sizes[6:]).mean()),
    }


def architecture_image(path):
    fig = plt.figure(figsize=(10, 5.0), facecolor=BG)
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_axis_off()
    ax.text(0.065, 0.86, "Private threat intelligence", fontsize=31, color=INK, weight="bold")
    ax.text(0.065, 0.77, "From local feeds to shareable research outputs", fontsize=16, color=MUTED)
    cards = [
        (0.065, PANEL, TEAL, "Ingest", "CSV / JSON batch\nJSONL event windows\nTrusted workers"),
        (0.365, PANEL, AMBER, "Measure", "Public bins and bounds\nOpenDP noise\nBudget accounting"),
        (
            0.665,
            PANEL,
            VIOLET,
            "Release",
            "Audited REST results\nPrivate classification\nAnomalies and forecasts",
        ),
    ]
    for left, panel, accent, headline, body in cards:
        ax.add_patch(
            FancyBboxPatch(
                (left, 0.20),
                0.27,
                0.44,
                boxstyle="round,pad=0.01,rounding_size=0.025",
                facecolor=panel,
                edgecolor="#30415b",
            )
        )
        ax.text(left + 0.027, 0.54, headline, fontsize=20, color=accent, weight="bold")
        ax.text(left + 0.027, 0.424, body, fontsize=12, color=INK, linespacing=1.55, va="top")
    ax.text(0.065, 0.08, "Privacy unit  •  One added or removed row", fontsize=12, color=MUTED)
    fig.savefig(path, dpi=144, facecolor=BG)
    plt.close(fig)


def utility_image(path, metrics):
    fig, ax = plt.subplots(figsize=(9, 4.6), facecolor=BG)
    ax.set_facecolor(PANEL)
    for size, accent in zip(DATASET_SIZES, (AMBER, VIOLET, TEAL)):
        points = [row["severity_mean_mae"] for row in metrics if row["rows"] == size]
        ax.plot(EPSILONS, points, "o-", label=f"{size:,} rows", color=accent, linewidth=2)
    ax.set_xticks(EPSILONS, [str(value) for value in EPSILONS])
    ax.set_xlabel("Epsilon per mean release", color=INK)
    ax.set_ylabel("Mean absolute error · severity points", color=INK)
    ax.tick_params(colors=MUTED)
    ax.spines[:].set_color("#30415b")
    ax.grid(axis="y", color="#30415b", alpha=0.75)
    ax.legend(facecolor=BG, edgecolor="#30415b", labelcolor=INK)
    fig.text(0.13, 0.90, "Privacy and utility", fontsize=25, weight="bold", color=INK)
    fig.text(0.13, 0.82, "Synthetic severity means with public bound ±10", fontsize=13, color=MUTED)
    fig.subplots_adjust(top=0.75, left=0.13, right=0.95, bottom=0.17)
    fig.savefig(path, dpi=144, facecolor=BG)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("study-output"))
    parser.add_argument("--trials", type=int, default=32)
    parser.add_argument("--events", type=int, default=40_000)
    parser.add_argument("--seed", type=int, default=6184, help="Seed for synthetic inputs")
    parser.add_argument("--mean-bounds", type=float, nargs="+", default=(5.0, 10.0, 20.0))
    args = parser.parse_args()
    if args.trials < 1 or args.events < 1:
        parser.error("trials and events must be positive")
    if args.seed < 0:
        parser.error("seed must be non-negative")
    if any(not math.isfinite(bound) or bound <= 0 for bound in args.mean_bounds):
        parser.error("mean bounds must be finite and positive")
    bounds = sorted({REFERENCE_BOUND, *args.mean_bounds})
    args.output.mkdir(parents=True, exist_ok=True)
    aggregate_rng, model_rng, window_rng = (
        np.random.default_rng(seed) for seed in np.random.SeedSequence(args.seed).spawn(3)
    )
    report = {
        "schema_version": 2,
        "synthetic_seed": args.seed,
        "environment": {
            "python": platform.python_version(),
            "platform": platform.system(),
            "architecture": platform.machine(),
            "packages": {name: version(name) for name in ("dpti", "numpy", "opendp")},
        },
        "public_mean_bounds": bounds,
        "plot_reference_bound": REFERENCE_BOUND,
        "trials_per_aggregate_setting": args.trials,
        "aggregates": aggregate_study(aggregate_rng, args.trials, bounds),
        "models": model_study(model_rng),
        "windows": window_study(window_rng, args.events),
    }
    architecture_image(args.output / "architecture.png")
    utility_image(args.output / "privacy-utility.png", report["aggregates"])
    (args.output / "study.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
