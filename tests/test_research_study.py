"""Check the public benchmark report and artifact contract."""

import json
import subprocess
import sys
from pathlib import Path

import pytest


def test_study_reports_public_bounds_and_provenance(tmp_path):
    pytest.importorskip("matplotlib")
    script = Path(__file__).resolve().parents[1] / "examples" / "03_research_study.py"
    subprocess.run(
        [
            sys.executable,
            str(script),
            "--output",
            str(tmp_path),
            "--trials",
            "2",
            "--events",
            "1000",
            "--seed",
            "42",
            "--mean-bounds",
            "4",
            "12",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    report = json.loads((tmp_path / "study.json").read_text(encoding="utf-8"))
    assert report["schema_version"] == 2
    assert report["synthetic_seed"] == 42
    assert report["public_mean_bounds"] == [4.0, 10.0, 12.0]
    assert {"dpti", "numpy", "opendp"} == report["environment"]["packages"].keys()
    assert len(report["aggregates"]) == 12
    for case in report["aggregates"]:
        metrics = {entry["max_value"]: entry for entry in case["severity_mean_by_bound"]}
        assert set(metrics) == {4.0, 10.0, 12.0}
        assert metrics[4.0]["clipping_only_mae"] > 0
        assert metrics[10.0]["clipping_only_mae"] == 0
        assert metrics[4.0]["absolute_error_sd"] >= 0
        assert case["severity_mean_mae"] == metrics[10.0]["mae"]
    assert (tmp_path / "privacy-utility.png").stat().st_size > 0
