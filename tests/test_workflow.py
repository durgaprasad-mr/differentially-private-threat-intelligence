"""Regression coverage for the public release workflow."""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from dpti import DPAnalytics, ThreatIntelligenceFeed
from dpti.analytics import CountQuery, HistogramQuery
from dpti.cli import main


def test_shared_budget_keeps_query_costs_and_rejects_overspending():
    analytics = DPAnalytics(epsilon=1.0, delta=1e-6)
    assert isinstance(analytics.count(3, use_gaussian=True, epsilon=0.3), float)
    with pytest.raises(RuntimeError, match="delta"):
        analytics.execute(CountQuery(0.3, delta=1e-7), [1])
    analytics.execute(CountQuery(0.3), [1])
    with pytest.raises(ValueError, match="public"):
        analytics.execute(HistogramQuery(0.3), [1])
    assert analytics.epsilon_used == 0.6
    assert analytics.delta_used == 1e-6
    analytics.execute(CountQuery(0.4), [1])
    assert analytics.budget_remaining() == 0
    with pytest.raises(RuntimeError, match="epsilon"):
        analytics.execute(CountQuery(0.1), [1])


def test_concurrent_queries_cannot_both_spend_the_same_budget():
    analytics = DPAnalytics(epsilon=1.0)

    def release(_):
        try:
            analytics.execute(CountQuery(0.75), [1])
        except RuntimeError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(release, range(2))) == 1
    assert analytics.epsilon_used == 0.75


def test_count_preserves_default_cost_and_reset():
    analytics = DPAnalytics(epsilon=1.0)
    with pytest.raises(ValueError, match="sensitivity"):
        analytics.count(1, sensitivity=-1)
    assert analytics.budget_remaining() == 1.0
    assert isinstance(analytics.count(1), float)
    assert analytics.epsilon_used == 1.0
    analytics.reset_budget()
    assert analytics.budget_remaining() == 1.0


@pytest.mark.parametrize(
    ("suffix", "contents"),
    [
        (".CSV", "kind,severity\nsynthetic,5\nsynthetic,nan\n"),
        (".json", '[{"kind":"synthetic","severity":5},{"kind":"synthetic"}]'),
        (".json", '{"kind":["synthetic","synthetic"],"severity":[5,null]}'),
    ],
)
def test_cli_and_loader(tmp_path, suffix, contents):
    path = tmp_path / f"feed{suffix}"
    path.write_text(contents, encoding="utf-8")
    assert len(ThreatIntelligenceFeed(path)) == 2
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "dpti.cli",
            str(path),
            "--epsilon",
            "0.75",
            "histogram",
            "--range",
            "0",
            "10",
            "--bins",
            "2",
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    result = json.loads(completed.stdout)
    assert result["query"] == "histogram"
    assert result["epsilon"] == 0.75
    assert result["delta"] == 0
    assert result["result"]["bin_centers"] == [2.5, 7.5]
    assert all(value >= 0 for value in result["result"]["noisy_counts"])
    assert "synthetic" not in completed.stdout


@pytest.mark.parametrize("parameter", ["nan", "inf"])
def test_cli_invalid_parameters_emit_no_result(tmp_path, parameter):
    path = tmp_path / "test.csv"
    path.write_text("severity\n3\n", encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, "-m", "dpti.cli", str(path), "--epsilon", parameter, "count"],
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 2
    assert completed.stdout == ""


@pytest.mark.parametrize("query", ["count", "sum", "mean"])
def test_cli_releases_scalar_queries(capsys, query, tmp_path):
    path = tmp_path / "test.csv"
    path.write_text("severity\n7.6\ninvalid\n", encoding="utf-8")
    args = [str(path), "--epsilon", "1", "--delta", "1e-6", query]
    if query != "count":
        args.extend(["--max-value", "10"])
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["query"] == query
    assert result["epsilon"] == 1.0
    assert result["delta"] == 1e-6
    assert isinstance(result["result"], float)
