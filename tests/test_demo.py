from dpti.demo import DemoState


def test_demo_tick_releases_noisy_window():
    state = DemoState(epsilon=0.5, seed=7)
    record = state.tick()
    assert len(record["noisy_counts"]) == 5  # 4 severity bins + unscored bucket
    assert all(c >= 0 for c in record["noisy_counts"])
    assert record["noisy_total"] >= 0
    assert state.events_ingested > 0


def test_demo_snapshot_shape():
    state = DemoState(epsilon=1.0, seed=3)
    for _ in range(3):
        state.tick()
    snap = state.snapshot()
    assert snap["epsilon_per_window"] == 1.0
    assert len(snap["releases"]) == 3
    assert snap["recent_events"]
