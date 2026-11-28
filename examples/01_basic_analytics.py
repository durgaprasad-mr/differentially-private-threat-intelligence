"""Run aggregate releases against the bundled synthetic CSV."""

from pathlib import Path

from dpti import DPAnalytics, ThreatIntelligenceFeed
from dpti.analytics import CountQuery, HistogramQuery, MeanQuery, SumQuery


def main() -> None:
    feed = ThreatIntelligenceFeed(Path(__file__).with_name("synthetic-threats.csv"))
    severities = [float(record["severity"]) for record in feed]
    analytics = DPAnalytics(epsilon=2.0)
    for name, query, data in (
        ("Row count", CountQuery(epsilon=0.5), feed.indicators),
        ("Severity sum", SumQuery(epsilon=0.5, max_value=10), severities),
        ("Mean severity", MeanQuery(epsilon=0.5, max_value=10), severities),
        ("Severity histogram", HistogramQuery(0.5, bins=5, range_tuple=(0, 10)), severities),
    ):
        print(f"{name}: {analytics.execute(query, data)}")
    print(f"Epsilon used: {analytics.epsilon_used}")


if __name__ == "__main__":
    main()
