"""Validate the public vector, row contribution and distributed reducers."""

from concurrent.futures import ProcessPoolExecutor

import pytest

from dpti.pipeline import LiveWindows, WindowPlan, private_windows
from dpti.research import forecast_next_count, train_private_model


@pytest.fixture
def window_data():
    plan = WindowPlan(0, 10, 3, (0, 5, 10))
    events = [
        {"timestamp": 1, "severity": 2},
        {"timestamp": 9, "severity": 5},
        {"timestamp": 10, "severity": 10},
        {"timestamp": 19, "severity": 11},
        {"timestamp": 30, "severity": 3},
        {"timestamp": 9},
        {"timestamp": True, "severity": 3},
    ]
    return plan, events


def test_partitioning_does_not_change_the_public_grid(window_data, monkeypatch):
    monkeypatch.setattr("dpti.pipeline._release", lambda values, *args: values)
    plan, events = window_data
    serial = private_windows(iter(events), plan, 1, chunk_size=1)
    assert [row.noisy_counts for row in serial] == [(1, 1, 1), (0, 1, 1), (0, 0, 0)]
    assert [row.noisy_total for row in serial] == [3, 2, 0]
    assert [(row.start, row.end) for row in serial] == [(0, 10), (10, 20), (20, 30)]
    with ProcessPoolExecutor(2) as pool:
        assert private_windows(iter(events), plan, 1, executor=pool, chunk_size=2) == serial


def test_one_joint_release_across_dask_workers(window_data, monkeypatch):
    distributed = pytest.importorskip("distributed")
    calls = []

    def release(values, sensitivity, epsilon, delta):
        calls.append((values, sensitivity, epsilon, delta))
        return values

    monkeypatch.setattr("dpti.pipeline._release", release)
    plan, data = window_data
    with distributed.LocalCluster(n_workers=2, threads_per_worker=1, processes=False) as cluster:
        with distributed.Client(cluster) as client:
            private_windows(
                iter(data), plan, 0.4, 1e-6, executor=client.get_executor(), chunk_size=2
            )
    assert calls == [([1, 1, 1, 0, 1, 1, 0, 0, 0], 1, 0.4, 1e-6)]


def test_stream_preserves_empty_windows():
    results = private_windows(iter(()), WindowPlan(0, 1, 2, (0, 1)), 0.5)
    assert len(results) == 2
    assert all(len(row.noisy_counts) == 2 and row.noisy_total >= 0 for row in results)


def test_model_uses_one_joint_release_and_post_processing(monkeypatch):
    def measurement(values, sensitivity, epsilon, delta):
        assert values == [30, 0, 0, 0, 25, 0]
        assert (sensitivity, epsilon, delta) == (1.0, 0.75, 1e-7)
        return values

    monkeypatch.setattr("dpti.research._release", measurement)
    model = train_private_model(
        iter([("a", 1)] * 30 + [("b", 8)] * 25 + [("unlisted", 6)]),
        labels=("a", "b"),
        edges=(0, 5, 10),
        epsilon=0.75,
        delta=1e-7,
    )
    assert model.predict(1) == "a"
    assert model.predict(8) == "b"
    assert sum(model.probabilities(4).values()) == pytest.approx(1)
    assert model.anomaly_score(100) > model.anomaly_score(8)
    assert forecast_next_count([10, 20, 30], alpha=0.5) == 22.5


def test_model_and_forecast_validate_public_configuration():
    with pytest.raises(ValueError):
        train_private_model([], labels=("a", "a"), edges=(0, 1), epsilon=1)
    with pytest.raises(ValueError):
        forecast_next_count([])
    with pytest.raises(ValueError):
        WindowPlan(0, 1, 2, (1, 0))


def test_live_windows_close_on_public_schedule_and_ignore_late_rows(window_data, monkeypatch):
    monkeypatch.setattr("dpti.pipeline._release", lambda values, *args: values)
    plan, data = window_data
    live = LiveWindows(plan, epsilon=0.5)
    for event in data:
        live.ingest(event)
    with pytest.raises(ValueError):
        live.close(1)
    assert live.close(0).noisy_counts == (1, 1, 1)
    live.ingest({"timestamp": 2, "severity": 8})
    with pytest.raises(ValueError):
        live.close(0)
    assert live.close(1).noisy_counts == (0, 1, 1)
    assert live.close(2).noisy_counts == (0, 0, 0)
