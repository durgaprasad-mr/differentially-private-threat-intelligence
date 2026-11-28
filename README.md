# Differentially Private Threat Intelligence

Analyze local CSV and JSON threat feeds and release noisy aggregate statistics. The Python package and `dpti` command support row counts, bounded sums, bounded means, and histograms with public bin edges. The Python API also exposes a bounded quantile and privacy composition utilities.

## Quick start

Use Python 3.10 or newer.

```bash
git clone https://github.com/durgaprasad-mr/differentially-private-threat-intelligence.git
cd differentially-private-threat-intelligence
python -m venv .venv
source .venv/bin/activate
python -m pip install .

dpti examples/synthetic-threats.csv --epsilon 1 count
dpti examples/synthetic-threats.csv --epsilon 1 histogram --range 0 10 --bins 5
```

On Windows, activate the environment with `.venv\Scripts\Activate.ps1`. Each command prints the query name, noisy result, and privacy parameters as JSON. The histogram, sum, and mean commands read the `severity` column by default. Use `--column` to choose a different field. Sum and mean require a public `--max-value` and clip values to its positive and negative bounds. Histograms require public endpoints and omit values outside that interval. Missing or invalid numeric values are treated as zero.

## Run several queries under one budget

```python
from dpti import DPAnalytics, ThreatIntelligenceFeed
from dpti.analytics import CountQuery, MeanQuery

feed = ThreatIntelligenceFeed("examples/synthetic-threats.csv")
severities = [float(row["severity"]) for row in feed]

analytics = DPAnalytics(epsilon=1.0)
print(analytics.execute(CountQuery(epsilon=0.4), feed.indicators))
print(analytics.execute(MeanQuery(epsilon=0.6, max_value=10), severities))
print(analytics.budget_remaining())
```

The privacy unit is one added or removed row. Set bounds, bin edges, and query costs from public information, and keep raw data and diagnostics in a trusted environment. A budget lives in one Python instance. Repeated CLI runs and process restarts each start a new budget, so track their combined cost before sharing results. The project is designed for local, trusted batch analysis. See the [privacy model](docs/privacy-theory.md) and [architecture](docs/architecture.md).

## Contribute

See the [contribution guide](CONTRIBUTING.md) for local checks and look for [good first issues](https://github.com/durgaprasad-mr/differentially-private-threat-intelligence/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22). We welcome bug fixes, synthetic examples, and proposals for future development.

## License

Released under the [MIT License](LICENSE).
