# Architecture

DPTI runs in a trusted local Python process. The input is a UTF-8 CSV with a header or a JSON array of objects. A pandas-style column-oriented JSON object is also accepted. Keep the file format and query configuration public and consistent across neighboring inputs.

1. `ThreatIntelligenceFeed` loads records and makes the raw data available to the caller. The CLI converts the chosen numeric field independently for each row.
2. `DPAnalytics.execute` checks the requested epsilon and delta against the instance's remaining budgets before running the query.
3. The query computes an aggregate using the public bounds. OpenDP calibrates and samples noise, and the library applies any documented clipping to the result.
4. The budget charges a successful release. The CLI serializes the result and the charged costs as JSON.

## Python API

| Entry point | Behavior |
| --- | --- |
| `CountQuery(epsilon, delta=None)` | Counts rows with sensitivity one. |
| `SumQuery(epsilon, delta=None, max_value=1.0)` | Clips every numeric value to the public interval `[-max_value, max_value]` and releases the sum. |
| `MeanQuery(epsilon, delta=None, max_value=1.0)` | Divides a noisy bounded sum by a noisy count floored at one and clips the result to the public interval. |
| `HistogramQuery(epsilon, delta=None, bins=10, range_tuple=(lower, upper))` | Releases counts and public bin centers. Values outside the range are omitted. |
| `DPAggregations.dp_quantile(values, q, epsilon, delta=None, max_value=bound)` | Releases a quantile for a public absolute bound and `q` between zero and one, read off a noisy public-grid histogram CDF. Interior quantiles are much more accurate than direct noising; q=0/q=1 are near the public bounds, not private min/max. |

Queries called directly with `query.execute(data)` or through `DPAggregations` are individual releases. Use `DPAnalytics` for the query classes or account for the costs of direct calls independently. For an existing exact count, `DPAnalytics.count` accepts a caller-supplied sensitivity and optional per-release costs. Omitting epsilon spends the available epsilon for that call. `DPAnalytics.reset_budget()` is for switching to an independent privacy unit population.

Both example scripts use synthetic data and can be run after installing the package.

```bash
python examples/01_basic_analytics.py
python examples/02_threat_sharing.py
```

## Scaling, governance, and research

Batch loading and in-memory budget accounting remain available through the original package API. The [streaming pipeline](streaming.md) reduces fixed window and severity bins incrementally and can distribute exact partial aggregation across trusted workers. The [REST service](service.md) adds dataset-scoped authorization and a transactional budget ledger. The [research module](research.md) trains a classifier from one private histogram and uses private outputs for anomaly scoring and aggregate forecasting.
