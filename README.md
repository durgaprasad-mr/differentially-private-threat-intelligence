# Differentially Private Threat Intelligence

**Share what your threat data says in aggregate, without exposing any single record.**

[![Tests](https://github.com/durgaprasad-mr/differentially-private-threat-intelligence/actions/workflows/tests.yml/badge.svg)](https://github.com/durgaprasad-mr/differentially-private-threat-intelligence/actions/workflows/tests.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-0078D4?style=flat)
![License MIT](https://img.shields.io/badge/license-MIT-green?style=flat)

![How it works: threat feed, validate and bound, measure with OpenDP, budget accounting, private release](docs/assets/how-it-works.gif)

## Epsilon, in one command

Security teams want to share threat statistics ("how many high-severity phishing events this week?") without leaking the underlying records. Differential privacy adds carefully calibrated noise to aggregate answers, so no single row can be identified from the result. The privacy budget, **epsilon (ε)**, sets the trade-off: smaller ε means stronger privacy and noisier answers; larger ε means a sharper number and a weaker guarantee.

```bash
git clone https://github.com/durgaprasad-mr/differentially-private-threat-intelligence.git
cd differentially-private-threat-intelligence
python -m venv .venv && source .venv/bin/activate   # Python 3.10+
python -m pip install .

$ dpti examples/synthetic-threats.csv --epsilon 1 count
{"query": "count", "epsilon": 1.0, "delta": 0.0, "result": 5.53}

$ dpti examples/synthetic-threats.json --epsilon 1 histogram --range 0 10 --bins 5
{"query": "histogram", "epsilon": 1.0, "delta": 0.0, "result": {"bin_centers": [1.0, 3.0, 5.0, 7.0, 9.0], "noisy_counts": [0.0, 1.01, 2.98, 1.24, 0.53]}}
```

The bundled CSV and JSON examples contain the same fictional rows, and the answers vary per release. That variation is the privacy mechanism, not a bug. On Windows, activate the environment with `.venv\Scripts\Activate.ps1` instead.

DPTI is a Python toolkit for that workflow, built on [OpenDP](https://opendp.org/): a CLI and Python API for private counts, sums, means, variances, histograms and quantiles; streaming window releases; trusted distributed processing; an audited REST service with a persistent privacy ledger; and reproducible research experiments.

[Epsilon example](#epsilon-in-one-command) · [Live demo](#live-demo) · [Other queries](#other-queries-and-workflows) · [Architecture](#architecture) · [Accuracy](#accuracy-at-ε--1) · [Limitations](#limitations) · [Documentation](#documentation)

## Live demo

Watch simulated threat events stream through the differential-privacy pipeline, with noisy aggregates updating live:

```bash
dpti-demo
# open http://127.0.0.1:8765
```

![DPTI live demo dashboard with noisy severity histogram and per-window totals](docs/assets/live-demo.gif)

*Real screenshot of the running demo. Synthetic events (phishing, malware, ransomware, scans…) stream into disjoint 5-second windows; each window is released once with ε = 0.5 and the dashboard updates every second. Options: `dpti-demo --epsilon 0.2 --interval 2 --port 8765`. Docker: `docker build -t dpti . && docker run -p 8765:8765 dpti`.*

## Other queries and workflows

Each CLI command prints the query, noisy result, and privacy parameters as JSON. Sum and mean use a public `--max-value`. Histograms use public bin edges. The default numeric field is `severity`.

| Workflow | Run it |
| --- | --- |
| Batch analytics | `dpti` for counts, bounded sums and means, and histograms. Use the Python API for quantiles, variance, confidence intervals and a shared in-memory budget. |
| Event streams | `dpti-stream` for fixed-window JSONL releases. Use `LiveWindows` to ingest events and release windows on a public schedule. |
| Distributed processing | Use local processes with `--workers` or install `.[scale]` and connect to a trusted Dask scheduler. |
| Audited API | Install `.[service]` and run `dpti-serve` with dataset-scoped roles and a persistent privacy ledger. |
| Research | Install `.[research]` and run the synthetic study or use the private classifier, anomaly scoring, and count forecasting APIs. |

Try the distributed reducer locally with the bundled event feed.

```bash
dpti-stream examples/synthetic-events.jsonl --start 0 --width 60 --windows 3 \
  --edges 0 5 10 --epsilon 1 --workers 2
```

## Architecture

Threat feed → validate and bound → measure with OpenDP → budget accounting → private release.

![Architecture overview showing feed ingestion, OpenDP measurement and budget accounting, and audited releases](docs/assets/architecture.gif)

A few accuracy choices worth knowing, all at the same epsilon:

- **Quantiles** are read off a noisy histogram over a public grid (one
  sensitivity-1 release, then post-processing), not by noising the
  quantile directly, which would need sensitivity equal to the whole
  public range.
- **Means** split epsilon between sum and count by default; pass
  `public_count` when the row count is genuinely public and the whole
  budget goes to the sum. `count_share` tunes the split otherwise.
- **Histograms** can be projected onto a public total
  (`public_total=...`, consistency post-processing) instead of only
  clipping negatives; counts are clipped at zero.
- **Confidence intervals** (`laplace_interval`, `count_interval`,
  `gaussian_interval`) come from the public noise scale, so they cost no
  extra budget. A `ZCDPAccountant` tracks Gaussian releases in rho-zCDP
  for tighter composition than basic epsilon addition.

## Accuracy at ε = 1

`python benchmarks/bench_accuracy.py --trials 400` compares methods at
the same epsilon on 1,000 synthetic severities (~N(5, 2) clipped to
[0, 10], seed 42), epsilon = 1, mean absolute error over 400 trials.
OpenDP noise is not seedable, so reruns vary slightly:

| Release | Naive method | This toolkit |
| --- | ---: | ---: |
| Median | 7.50 (direct Laplace, full-range sensitivity) | **0.042** (noisy public-grid CDF) |
| Mean | 0.040 (epsilon split sum/count) | **0.021** (`public_count`, all epsilon on sum) |
| Histogram, MAE per bin | 1.00 (clip negatives) | **0.96** (projected onto public total) |
| Count of 3 | 1.06 (raw Laplace) | **1.05** (clipped at zero) |

The public-count and public-total rows only apply when that total really
is public knowledge; using a private total there would leak it. The
median row is the headline: method choice matters more than
epsilon tweaks.

## Why I built this

I'm a third-year BCA student specialising in AI, Big Data Analytics and
Cybersecurity, and I built this to learn differential privacy by
implementing it, not just reading about it. The part that changed how I think: the
median. Noising it directly gave an error of 7.50 at ε = 1; reading it
off a noisy public-grid histogram gave 0.042 at the same epsilon.
Method choice mattered more than the budget. The trade-off I keep
coming back to is `public_count`: it halves the mean's error, but only
when the row count is truly public, so the toolkit makes you opt in.

## Limitations

- **Epsilon is a policy choice, not a magic number.** ε = 1 is a common research setting; production sharing needs a deliberate budget across *all* releases on overlapping data, not per query in isolation.
- **The privacy unit is one row.** If one person/device contributes many rows, row-level DP does not hide that entity.
- **Each direct CLI run starts a fresh budget.** Use the REST service's persistent ledger for real accounting; composing separately released outputs is your responsibility.
- **Bounds must be public.** Choosing ranges/bins after looking at private data leaks information; the toolkit assumes you set them in advance.
- **Trusted processing.** Raw feeds, Dask workers and diagnostics stay inside your trusted environment; DP protects the *released aggregates*, not your infrastructure.
- **Quantile extremes are not private min/max.** q=0 and q=1 land near the public bounds by construction; interior quantiles are the accurate ones.
- **Variance leans high** at small n or epsilon, because noise inflates the squared terms; it is clipped to [0, max²] but not debiased.
- This is a research implementation (Alpha), not an audited production privacy product.

## Research results

![Synthetic study chart showing mean absolute severity error at four epsilon values for three dataset sizes](docs/assets/privacy-utility.png)

The chart uses 32 synthetic trials per setting. The study also records histogram and count error, model accuracy, anomaly false positives and recall, and one-step forecast error. It includes timings for serial and two-worker execution on the same feed. [Study setup and results](docs/research.md)

## Roadmap

| Phase | Completed in this research implementation |
| --- | --- |
| 1. Core differential privacy | Laplace, Gaussian, and private selection mechanisms, budget enforcement, and composition tracking |
| 2. Analytics engine | Counts, bounded sums and means, histograms, and bounded quantiles |
| 3. Scalability | Bounded-memory streaming, public live window cutoffs, local and Dask workers, and vectorized aggregation with throughput measurements |
| 4. Service and governance | REST API, role- and dataset-scoped access, persistent privacy accounting, and audit reports for governance review |
| 5. Machine learning and advanced analytics | Private category classification, severity anomaly scoring, and next-window forecasts from released counts |

## Documentation

- [Architecture and Python API](docs/architecture.md)
- [Privacy model and composition](docs/privacy-theory.md)
- [Streaming and distributed processing](docs/streaming.md)
- [REST service and audit ledger](docs/service.md)
- [Persistent CLI budget ledger proposal](docs/cli-budget-ledger.md)
- [Synthetic research and reproducibility](docs/research.md)

The privacy unit is one added or removed row. Choose public bounds, bins, labels, windows, and costs before seeing private data. Keep raw feeds and diagnostics inside the trusted environment. Each direct CLI run starts a fresh budget. Use the service ledger for persistent accounting, and compose separately released outputs on overlapping rows.

## Contribute

See the [contribution guide](CONTRIBUTING.md) or pick up a [good first issue](https://github.com/durgaprasad-mr/differentially-private-threat-intelligence/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22).

## License

MIT. See [LICENSE](LICENSE).
