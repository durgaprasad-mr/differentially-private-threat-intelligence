# Synthetic research study

Run the evaluation from the repository root.

```bash
python -m pip install '.[research]'
python examples/03_research_study.py --trials 32 --events 40000 --output study-output
```

The script writes the architecture image, the privacy and utility plot, and a JSON report. The report records the synthetic seed, package versions, and machine architecture. OpenDP draws fresh noise for each release, so exact metrics vary across runs. [Committed run](assets/study.json)

## Experiments

| Experiment | Method and metric |
| --- | --- |
| Aggregate utility | Generate severity values between 0 and 10 at 64, 512, and 4,096 rows. Run independent trials at epsilon 0.2, 0.5, 1, and 2. Record relative count MAE, bounded severity mean MAE, and MAE per histogram bin. Evaluate the mean at public bounds ±5, ±10, and ±20 on the same synthetic draws for a given setting. Each statistic uses the listed per-release cost. |
| Classification | Train a public three-category histogram classifier at epsilon 1. Evaluate accuracy on 300 fresh, labeled synthetic rows. Compare against the majority-class accuracy. The classes have deliberately separated severity distributions. |
| Anomaly scoring | Score held-out nominal rows and synthetic high-severity cases using the trained noisy marginal. Record recall and false-positive rate at a fixed threshold of 4. The score measures rarity in the model's public severity buckets. |
| Forecasting | Release a 24-window severity histogram at epsilon 1. Forecast the next count using exponential smoothing of released window totals. Compare mean absolute error against the last released count. |
| Scaling | Process the same 40,000 events serially and with two local worker processes. Timings include worker startup and privacy noise. Use a larger `--events` value to examine the crossover on your machine. |

The mean error compares the private result with the unclipped synthetic mean. The report also includes
clipping-only error and the sample standard deviation of absolute error per bound. This shows how tighter
bounds can remove signal through clipping while wider bounds can increase noise. Set `--mean-bounds` to
compare other public bounds. The ±10 reference is always included so the README plot remains comparable.
Set `--seed` to change the generated data while keeping the default experiment layout.

The bundled results are observations on generated data. The model has one feature, and the forecast estimates aggregate volume. Evaluate utility on a relevant dataset and choose public settings before drawing operational conclusions.

## Use the research API

```python
from dpti.research import forecast_next_count, train_private_model

model = train_private_model(
    [("phishing", 3.5), ("malware", 8.2)],
    labels=("phishing", "malware"),
    edges=(0, 5, 10),
    epsilon=1,
)
print(model.probabilities(7.0))
print(model.anomaly_score(7.0))

# Values here represent already released window totals.
print(forecast_next_count([41.2, 38.6, 42.1]))
```

Training releases a noisy joint histogram once. Probabilities, classification, and anomaly scores computed from that model and public inputs are post-processing. Forecasting is also post-processing when it uses already private window releases. Score an individual private row inside the trusted environment.
