"""Offline smoke test for scripts/benchmark.py on a CSV snapshot."""

from __future__ import annotations

import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from forecaster.prices import berlin_day_hours

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "scripts" / "benchmark.py"


def load_benchmark():
    spec = importlib.util.spec_from_file_location("benchmark_contract", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_snapshot(path: Path, days: int = 15) -> None:
    start = date(2026, 1, 1)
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


def test_benchmark_script_runs_offline_and_writes_markdown_and_json(tmp_path, monkeypatch):
    benchmark = load_benchmark()
    snapshot = tmp_path / "snapshot.csv"
    make_snapshot(snapshot)
    output_dir = tmp_path / "bench"

    def fake_gbdt(train_prices, features, target_hours, **kwargs):
        target_hours = pd.DatetimeIndex(target_hours)
        count = len(target_hours)
        return (
            target_hours,
            np.full(count, 60.0),
            np.full(count, 50.0),
            np.full(count, 70.0),
        )

    monkeypatch.setattr(benchmark, "gbdt_raw_predictions", fake_gbdt)
    completed = benchmark.main(
        [
            "--snapshot",
            str(snapshot),
            "--folds",
            "1",
            "--calibration-days",
            "0",
            "--output-dir",
            str(output_dir),
        ]
    )
    assert completed == 0
    markdown_path = output_dir / "benchmark-summary.md"
    json_path = output_dir / "benchmark-summary.json"
    assert markdown_path.exists() and json_path.exists()
    summary = json.loads(json_path.read_text(encoding="utf-8"))
    results = summary["results"]
    expected_models = {
        "naive",
        "SARIMAX",
        "GBDT raw quantiles",
        "GBDT asymmetric CQR",
        "GBDT symmetric CQR",
    }
    assert expected_models <= set(results)
    for name in expected_models:
        assert results[name]["hours"] == 24
    assert results["SARIMAX"]["pinball_loss_ct_kwh"] is not None
    assert results["GBDT asymmetric CQR"]["coverage_95"] is not None
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "| GBDT asymmetric CQR |" in markdown
    assert "| GBDT symmetric CQR |" in markdown
