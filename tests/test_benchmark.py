"""Offline smoke test for scripts/benchmark.py on a CSV snapshot."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from forecaster.prices import berlin_day_hours

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "scripts" / "benchmark.py"


def make_snapshot(path: Path) -> None:
    start = date(2026, 1, 1)
    days = 30
    all_days = [start + timedelta(days=offset) for offset in range(days)]
    index = pd.DatetimeIndex(np.concatenate([berlin_day_hours(day).to_numpy() for day in all_days]))
    hours = index.hour.to_numpy(dtype=float)
    day_number = (index.normalize() - index[0].normalize()).days.to_numpy(dtype=float)
    frame = pd.DataFrame(
        {
            "timestamp": [timestamp.isoformat() for timestamp in index],
            "price": 60.0
            + 12.0 * np.sin(2 * np.pi * (hours - 7.0) / 24.0)
            + 4.0 * (day_number % 7.0),
            "solar_gw": np.maximum(0.0, 3.0 * np.sin(np.pi * (hours - 6.0) / 12.0)),
            "wind_onshore_gw": 5.0 + 1.5 * np.sin(day_number / 3.0),
            "wind_offshore_gw": 1.5 + 0.5 * np.cos(day_number / 5.0),
            "load_gw": 40.0 + 8.0 * np.sin(2 * np.pi * (hours - 8.0) / 24.0),
        }
    )
    frame.to_csv(path, index=False)


def test_benchmark_script_runs_offline_and_writes_markdown_and_json(tmp_path):
    snapshot = tmp_path / "snapshot.csv"
    make_snapshot(snapshot)
    output_dir = tmp_path / "bench"
    completed = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--snapshot",
            str(snapshot),
            "--folds",
            "1",
            "--calibration-days",
            "0",
            "--output-dir",
            str(output_dir),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    markdown_path = output_dir / "benchmark-summary.md"
    json_path = output_dir / "benchmark-summary.json"
    assert markdown_path.exists() and json_path.exists()
    summary = json.loads(json_path.read_text(encoding="utf-8"))
    results = summary["results"]
    assert {
        "naive",
        "SARIMAX",
        "GBDT raw quantiles",
        "GBDT asymmetric CQR",
        "GBDT symmetric CQR",
    } <= set(results)
    for name in ("naive", "SARIMAX", "GBDT asymmetric CQR", "GBDT symmetric CQR"):
        row = results[name]
        assert row["hours"] == 24
        assert row["rmse_ct_kwh"] >= 0.0
        assert row["mae_ct_kwh"] >= 0.0
    assert results["SARIMAX"]["pinball_loss_ct_kwh"] is not None
    assert results["GBDT asymmetric CQR"]["coverage_95"] is not None
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "# DE-LU day-ahead forecast benchmark" in markdown
    assert "| GBDT asymmetric CQR |" in markdown
    assert "| GBDT symmetric CQR |" in markdown
    assert "| SARIMAX |" in markdown
