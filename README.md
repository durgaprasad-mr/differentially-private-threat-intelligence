# Differentially Private Threat Intelligence

Analyze threat feeds and share aggregate results with row-level differential privacy. DPTI combines a Python API and CLI, trusted distributed processing, an audited REST service, and reproducible experiments for private classification, anomaly scoring, and aggregate forecasting.

![Architecture overview showing feed ingestion, OpenDP measurement and budget accounting, and audited releases](docs/assets/architecture.png)

[Quick start](#quick-start) · [Research results](#research-results) · [Roadmap](#roadmap) · [Documentation](#documentation) · [Contribute](#contribute)

## Quick start

Use Python 3.10 or newer.

```bash
git clone https://github.com/durgaprasad-mr/differentially-private-threat-intelligence.git
cd differentially-private-threat-intelligence
python -m venv .venv
source .venv/bin/activate
python -m pip install .
dpti examples/synthetic-threats.csv --epsilon 1 count
dpti examples/synthetic-threats.json --epsilon 1 histogram --range 0 10 --bins 5
```

On Windows, activate the environment with `.venv\Scripts\Activate.ps1`. Each command prints the query, noisy result, and privacy parameters as JSON. Sum and mean use a public `--max-value`. Histograms use public bin edges. The default numeric field is `severity`. The bundled CSV and JSON examples contain the same fictional rows. A histogram returns public bin centers and noisy counts that vary per release.

| Workflow | Run it |
| --- | --- |
| Batch analytics | `dpti` for counts, bounded sums and means, and histograms. Use the Python API for quantiles and a shared in-memory budget. |
| Event streams | `dpti-stream` for fixed-window JSONL releases. Use `LiveWindows` to ingest events and release windows on a public schedule. |
| Distributed processing | Use local processes with `--workers` or install `.[scale]` and connect to a trusted Dask scheduler. |
| Audited API | Install `.[service]` and run `dpti-serve` with dataset-scoped roles and a persistent privacy ledger. |
| Research | Install `.[research]` and run the synthetic study or use the private classifier, anomaly scoring, and count forecasting APIs. |

Try the distributed reducer locally with the bundled event feed.

```bash
dpti-stream examples/synthetic-events.jsonl --start 0 --width 60 --windows 3 \
  --edges 0 5 10 --epsilon 1 --workers 2
```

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

See the [contribution guide](CONTRIBUTING.md) or pick up a [good first issue](https://github.com/durgaprasad-mr/differentially-private-threat-intelligence/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22). The project is released under the [MIT License](LICENSE).
