"""Share a noisy row-level summary of pooled synthetic partner feeds."""

from dpti import DPAnalytics
from dpti.analytics import CountQuery, HistogramQuery


def main() -> None:
    partner_a = [6.9, 7.5, 8.2, 8.8]
    partner_b = [7.4, 7.8, 8.1, 8.5]
    severity = partner_a + partner_b

    analytics = DPAnalytics(epsilon=2.0, delta=1e-6)
    count = analytics.execute(CountQuery(epsilon=0.5), severity)
    histogram = analytics.execute(
        HistogramQuery(epsilon=1.5, delta=1e-6, bins=5, range_tuple=(0, 10)), severity
    )
    print(f"Noisy row count: {count:.2f}")
    for center, count in zip(histogram["bin_centers"], histogram["noisy_counts"]):
        print(f"Severity near {center:.1f}: {count:.1f} rows")
    print(f"Privacy spent: ε={analytics.epsilon_used}, δ={analytics.delta_used}")


if __name__ == "__main__":
    main()
