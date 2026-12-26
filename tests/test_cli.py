"""Offline wiring tests for forecaster.cli and the entry point."""

from __future__ import annotations

from datetime import date, datetime
import json
import subprocess
import sys

import matplotlib

matplotlib.use("Agg")
import pandas as pd
import pytest

from forecaster import cli
from forecaster.gbdt import GBDTBacktest
from forecaster.model import BacktestResult, Forecast, ModelScore
from forecaster.prices import DataError, berlin_day_hours


class FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return datetime(2026, 12, 20, 18, 0)
        return datetime(2026, 12, 20, 18, 0, tzinfo=tz)


def make_prices(start: date = date(2026, 12, 2), days: int = 20) -> pd.Series:
    start_ts = pd.Timestamp(f"{start.isoformat()} 00:00", tz="Europe/Berlin").tz_convert("UTC")
    index = pd.date_range(start_ts, periods=days * 24, freq="1h").tz_convert("Europe/Berlin")
    values = [100.0 + (index_i % 24) for index_i in range(len(index))]
    return pd.Series(values, index=index, name="ct_kwh")


def make_features(index: pd.Index) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "solar_gw": [1.0 + 0.1 * (i % 24) for i in range(len(index))],
            "wind_onshore_gw": [5.0] * len(index),
            "wind_offshore_gw": [1.5] * len(index),
            "load_gw": [30.0] * len(index),
        },
        index=index,
    )


def fake_sarimax_forecast(
    train, steps, *, exog=None, future_exog=None, spec=None, confidence=0.95
):
    index = pd.date_range(
        start=train.index[-1] + pd.Timedelta(hours=1),
        periods=steps,
        freq="1h",
    )
    mean = pd.Series([100.0] * steps, index=index)
    return Forecast(mean=mean, lower=mean - 1.0, upper=mean + 1.0)


def fake_gbdt_forecast(
    prices, fundamentals, target_hours, *, confidence=0.95, band_calibration=None
):
    index = pd.DatetimeIndex(target_hours)
    mean = pd.Series([100.0] * len(index), index=index)
    return Forecast(mean=mean, lower=mean - 1.0, upper=mean + 1.0)


def fake_backtest(prices, *, folds, spec=None, exog=None):
    return BacktestResult(
        folds=folds,
        hours=folds * 24,
        scores=(ModelScore("naive", 1.5), ModelScore("SARIMA", 1.2)),
    )


def make_template(tmp_path):
    template = tmp_path / "README.template.md"
    template.write_text(
        "Updated: {{updated_at}}\n\n{{recommendation}}\n\n"
        "Forecast day: {{forecast_day}}\n\n{{backtest_table}}\n",
        encoding="utf-8",
    )
    return template


def test_cli_main_forecasts_last_published_day_with_features_and_writes_outputs(
    monkeypatch, tmp_path, capsys
):
    template = make_template(tmp_path)
    readme = tmp_path / "README.md"
    chart = tmp_path / "forecast.png"
    price_data = tmp_path / "forecast.json"
    prices = make_prices()
    features = make_features(prices.index)
    seen = {}

    def forecast_spy(train, steps, *, exog=None, future_exog=None, spec=None, confidence=0.95):
        seen.setdefault("calls", []).append({
            "train_end": train.index[-1],
            "steps": steps,
            "exog": exog,
            "future_exog": future_exog,
        })
        return fake_sarimax_forecast(
            train,
            steps,
            exog=exog,
            future_exog=future_exog,
            spec=spec,
            confidence=confidence,
        )

    def gbdt_spy(prices_arg, fundamentals, target_hours, *, confidence=0.95, band_calibration=None):
        seen["gbdt"] = {
            "prices": prices_arg,
            "fundamentals": fundamentals,
            "target_hours": pd.DatetimeIndex(target_hours),
            "confidence": confidence,
            "band_calibration": band_calibration,
        }
        return fake_gbdt_forecast(
            prices_arg,
            fundamentals,
            target_hours,
            confidence=confidence,
            band_calibration=band_calibration,
        )

    def gbdt_report_spy(
        prices_arg, fundamentals, *, folds, confidence=0.95, calibration_skip_day=None
    ):
        seen["gbdt_report"] = {
            "prices": prices_arg,
            "fundamentals": fundamentals,
            "folds": folds,
            "confidence": confidence,
            "calibration_skip_day": calibration_skip_day,
        }
        return GBDTBacktest(
            score=ModelScore("GBDT", 1.1),
            calibration=(1.5, 2.5),
            calibration_hours=(folds - 1) * 24,
        )

    def backtest_spy(prices_arg, *, folds, spec=None, exog=None):
        seen["backtest_exog"] = exog
        return fake_backtest(prices_arg, folds=folds, spec=spec, exog=exog)

    monkeypatch.setattr(cli, "datetime", FixedDateTime)
    monkeypatch.setattr(cli, "fetch_prices", lambda settings, *, now=None: prices)
    monkeypatch.setattr(cli, "fetch_renewables", lambda settings, *, now=None: features)
    monkeypatch.setattr(cli, "gbdt_forecast", gbdt_spy)
    monkeypatch.setattr(cli, "gbdt_backtest_report", gbdt_report_spy)
    monkeypatch.setattr(cli, "sarimax_forecast", forecast_spy)
    monkeypatch.setattr(cli, "backtest", backtest_spy)
    monkeypatch.setattr(cli, "TEMPLATE_PATH", template)
    monkeypatch.setattr(cli, "README_PATH", readme)
    monkeypatch.setattr(cli, "CHART_PATH", chart)
    monkeypatch.setattr(cli, "PRICE_DATA_PATH", price_data)

    assert cli.main() == 0

    assert chart.exists()
    assert chart.stat().st_size > 0
    text = readme.read_text(encoding="utf-8")
    assert "{{" not in text
    assert "Forecast day: 2026-12-21" in text
    assert "cheapest 3-hour window" in text
    assert "| SARIMA | 1.20 |" in text
    assert "| GBDT | 1.10 |" in text
    assert price_data.exists()
    data = json.loads(price_data.read_text(encoding="utf-8"))
    assert data["forecast_day"] == "2026-12-21"
    assert data["recommendation"]["day"] == "2026-12-21"
    assert data["recommendation"]["hours"] == 3
    assert data["recommendation"]["source"] == "day-ahead"
    assert data["backtest"] == {
        "folds": 14,
        "hours": 336,
        "scores": [
            {"model": "naive", "rmse_ct_kwh": 1.5},
            {"model": "SARIMA", "rmse_ct_kwh": 1.2},
            {"model": "GBDT", "rmse_ct_kwh": 1.1},
        ],
    }
    assert len(data["history"]) == len(prices)
    assert data["history"][0] == [int(prices.index[0].timestamp()), 100.0]
    assert len(data["forecast"]) == 24
    assert all(len(row) == 4 for row in data["forecast"])
    assert data["forecast"][0][1:] == [100.0, 99.0, 101.0]
    assert len(data["outlook"]) == 72
    assert all(len(row) == 4 for row in data["outlook"])
    assert data["outlook"][0][0] == int(berlin_day_hours(date(2026, 12, 22))[0].timestamp())
    assert data["outlook"][0][1:] == [100.0, 99.0, 101.0]
    assert seen["gbdt"]["prices"].equals(prices)
    assert seen["gbdt"]["fundamentals"].equals(features)
    assert seen["gbdt"]["target_hours"].equals(berlin_day_hours(date(2026, 12, 21)))
    assert seen["gbdt"]["confidence"] == 0.95
    assert seen["gbdt"]["band_calibration"] == (1.5, 2.5)
    assert seen["gbdt_report"]["prices"].equals(prices)
    assert seen["gbdt_report"]["fundamentals"].equals(features)
    assert seen["gbdt_report"]["folds"] == 14
    assert seen["gbdt_report"]["confidence"] == 0.95
    assert seen["gbdt_report"]["calibration_skip_day"] == date(2026, 12, 21)
    (outlook_call,) = seen["calls"]
    assert outlook_call["steps"] == 72
    assert outlook_call["exog"] is None
    assert outlook_call["future_exog"] is None
    assert outlook_call["train_end"] == pd.Timestamp("2026-12-21 23:00", tz="Europe/Berlin")
    assert list(seen["backtest_exog"].columns) == list(cli.SARIMAX_EXOG_COLUMNS)
    assert seen["backtest_exog"].equals(features[list(cli.SARIMAX_EXOG_COLUMNS)])
    output = capsys.readouterr().out
    assert "2026-12-21" in output
    assert "cheapest 3-hour window" in output
    assert "published day-ahead prices" in output


class MorningDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return datetime(2026, 12, 20, 9, 0)
        return datetime(2026, 12, 20, 9, 0, tzinfo=tz)


def test_cli_main_before_auction_forecasts_tomorrow_without_features(
    monkeypatch, tmp_path, capsys
):
    template = make_template(tmp_path)
    readme = tmp_path / "README.md"
    chart = tmp_path / "forecast.png"
    price_data = tmp_path / "forecast.json"
    prices = make_prices(days=19)  # Dec 2 .. Dec 20; tomorrow is not published yet
    features = make_features(prices.index)
    seen = {}

    def forecast_spy(train, steps, *, exog=None, future_exog=None, spec=None, confidence=0.95):
        seen.setdefault("calls", []).append({
            "steps": steps, "exog": exog, "future_exog": future_exog,
        })
        return fake_sarimax_forecast(
            train,
            steps,
            exog=exog,
            future_exog=future_exog,
            spec=spec,
            confidence=confidence,
        )

    def backtest_spy(prices_arg, *, folds, spec=None, exog=None):
        seen["backtest_exog"] = exog
        return fake_backtest(prices_arg, folds=folds, spec=spec, exog=exog)

    monkeypatch.setattr(cli, "datetime", MorningDateTime)
    monkeypatch.setattr(cli, "fetch_prices", lambda settings, *, now=None: prices)
    monkeypatch.setattr(cli, "fetch_renewables", lambda settings, *, now=None: features)
    monkeypatch.setattr(cli, "sarimax_forecast", forecast_spy)
    monkeypatch.setattr(cli, "backtest", backtest_spy)
    monkeypatch.setattr(cli, "TEMPLATE_PATH", template)
    monkeypatch.setattr(cli, "README_PATH", readme)
    monkeypatch.setattr(cli, "CHART_PATH", chart)
    monkeypatch.setattr(cli, "PRICE_DATA_PATH", price_data)

    assert cli.main() == 0

    assert chart.exists()
    assert "Forecast day: 2026-12-21" in readme.read_text(encoding="utf-8")
    data = json.loads(price_data.read_text(encoding="utf-8"))
    assert data["recommendation"]["source"] == "forecast"
    assert len(data["forecast"]) == 24 and len(data["outlook"]) == 72
    primary_call, outlook_call = seen["calls"]
    assert primary_call == {"steps": 24, "exog": None, "future_exog": None}
    assert outlook_call["steps"] == 96
    assert outlook_call["exog"] is None and outlook_call["future_exog"] is None
    assert seen["backtest_exog"] is None
    captured = capsys.readouterr()
    assert "model forecast" in captured.out
    assert "SARIMA forecast" not in captured.out
    assert "published day-ahead prices" not in captured.out
    assert "day-ahead features do not cover the needed hours" in captured.err


def test_cli_main_falls_back_without_incomplete_features(monkeypatch, tmp_path, capsys):
    template = make_template(tmp_path)
    readme = tmp_path / "README.md"
    chart = tmp_path / "forecast.png"
    price_data = tmp_path / "forecast.json"
    prices = make_prices()
    cutoff = pd.Timestamp("2026-12-20 23:00", tz="Europe/Berlin")
    partial_features = make_features(prices.index[prices.index <= cutoff])
    seen = {}

    def forecast_spy(train, steps, *, exog=None, future_exog=None, spec=None, confidence=0.95):
        seen.setdefault("calls", []).append({"exog": exog, "future_exog": future_exog})
        return fake_sarimax_forecast(
            train,
            steps,
            exog=exog,
            future_exog=future_exog,
            spec=spec,
            confidence=confidence,
        )

    def backtest_spy(prices_arg, *, folds, spec=None, exog=None):
        seen["backtest_exog"] = exog
        return fake_backtest(prices_arg, folds=folds, spec=spec, exog=exog)

    monkeypatch.setattr(cli, "datetime", FixedDateTime)
    monkeypatch.setattr(cli, "fetch_prices", lambda settings, *, now=None: prices)
    monkeypatch.setattr(
        cli, "fetch_renewables", lambda settings, *, now=None: partial_features
    )
    monkeypatch.setattr(cli, "sarimax_forecast", forecast_spy)
    monkeypatch.setattr(cli, "backtest", backtest_spy)
    monkeypatch.setattr(cli, "TEMPLATE_PATH", template)
    monkeypatch.setattr(cli, "README_PATH", readme)
    monkeypatch.setattr(cli, "CHART_PATH", chart)
    monkeypatch.setattr(cli, "PRICE_DATA_PATH", price_data)

    assert cli.main() == 0

    assert chart.exists()
    assert "Forecast day: 2026-12-21" in readme.read_text(encoding="utf-8")
    assert len(seen["calls"]) == 2
    assert seen["calls"][0]["exog"] is None
    assert seen["calls"][0]["future_exog"] is None
    assert seen["calls"][1]["exog"] is None
    assert seen["backtest_exog"] is None
    assert "day-ahead features do not cover the needed hours" in capsys.readouterr().err


def test_cli_main_falls_back_when_feature_fetch_fails(monkeypatch, tmp_path, capsys):
    template = make_template(tmp_path)
    prices = make_prices()

    def failing_primary_prices(settings, *, now=None):
        raise DataError("Energy-Charts price API is down")

    def failing_features(settings, *, now=None):
        raise DataError("Energy-Charts renewables API is down")

    def failing_smard_features(settings, *, now=None):
        raise DataError("SMARD renewables API is down")

    monkeypatch.setattr(cli, "datetime", FixedDateTime)
    monkeypatch.setattr(cli, "fetch_prices", failing_primary_prices)
    monkeypatch.setattr(cli, "fetch_prices_smard", lambda settings, *, now=None: prices)
    monkeypatch.setattr(cli, "fetch_renewables", failing_features)
    monkeypatch.setattr(cli, "fetch_renewables_smard", failing_smard_features)
    monkeypatch.setattr(cli, "sarimax_forecast", fake_sarimax_forecast)
    monkeypatch.setattr(cli, "backtest", fake_backtest)
    monkeypatch.setattr(cli, "TEMPLATE_PATH", template)
    monkeypatch.setattr(cli, "README_PATH", tmp_path / "README.md")
    monkeypatch.setattr(cli, "CHART_PATH", tmp_path / "forecast.png")
    monkeypatch.setattr(cli, "PRICE_DATA_PATH", tmp_path / "forecast.json")

    assert cli.main() == 0

    err = capsys.readouterr().err
    assert "falling back to SMARD" in err
    assert "trying SMARD" in err
    assert "day-ahead features unavailable" in err
    assert (tmp_path / "forecast.json").exists()


def test_load_features_reuses_previous_day_profile_for_missing_forecast_day(
    monkeypatch, capsys
):
    prices = make_prices()
    future_hours = berlin_day_hours(date(2026, 12, 21))
    cutoff = pd.Timestamp("2026-12-21 00:00", tz="Europe/Berlin")
    smard_features = make_features(prices.index[prices.index < cutoff])

    def failing_primary(settings, *, now=None):
        raise DataError("Energy-Charts features are down")

    monkeypatch.setattr(cli, "fetch_renewables", failing_primary)
    monkeypatch.setattr(
        cli, "fetch_renewables_smard", lambda settings, *, now=None: smard_features
    )

    result = cli._load_features(
        cli.Settings(), FixedDateTime.now(tz=None), prices, future_hours
    )

    assert result is not None
    assert not result.reindex(future_hours).isna().any().any()
    prior = smard_features.reindex(future_hours - pd.Timedelta(days=1))
    assert result.reindex(future_hours).to_numpy() == pytest.approx(prior.to_numpy())
    assert "reusing the previous day's forecast profile for GBDT" in capsys.readouterr().err


def test_load_features_keeps_sarimax_fallback_when_fallback_history_has_hole(
    monkeypatch, capsys
):
    prices = make_prices()
    future_hours = berlin_day_hours(date(2026, 12, 21))
    cutoff = pd.Timestamp("2026-12-21 00:00", tz="Europe/Berlin")
    smard_features = make_features(prices.index[prices.index < cutoff])
    smard_features = smard_features.drop(
        pd.Timestamp("2026-12-15 12:00", tz="Europe/Berlin")
    )

    def failing_primary(settings, *, now=None):
        raise DataError("Energy-Charts features are down")

    monkeypatch.setattr(cli, "fetch_renewables", failing_primary)
    monkeypatch.setattr(
        cli, "fetch_renewables_smard", lambda settings, *, now=None: smard_features
    )

    assert (
        cli._load_features(
            cli.Settings(), FixedDateTime.now(tz=None), prices, future_hours
        )
        is None
    )
    assert "day-ahead features do not cover the needed hours" in capsys.readouterr().err


def test_load_features_falls_back_to_smard_when_primary_fails(monkeypatch, capsys):
    prices = make_prices()
    future_hours = berlin_day_hours(date(2026, 12, 21))
    needed = pd.Index(future_hours).union(prices.index[prices.index <= future_hours[-1]])
    features = make_features(needed)

    def failing_primary(settings, *, now=None):
        raise DataError("Energy-Charts features are down")

    monkeypatch.setattr(cli, "fetch_renewables", failing_primary)
    monkeypatch.setattr(
        cli, "fetch_renewables_smard", lambda settings, *, now=None: features
    )

    result = cli._load_features(
        cli.Settings(), FixedDateTime.now(tz=None), prices, future_hours
    )

    assert result is not None
    assert result.equals(features)
    assert "trying SMARD" in capsys.readouterr().err


def test_cli_main_turns_expected_data_error_into_exit_code_one(monkeypatch, tmp_path, capsys):
    def boom(settings, *, now=None):
        raise DataError("Energy-Charts API is down")

    def smard_boom(settings, *, now=None):
        raise DataError("SMARD is down")

    monkeypatch.setattr(cli, "datetime", FixedDateTime)
    monkeypatch.setattr(cli, "fetch_prices", boom)
    monkeypatch.setattr(cli, "fetch_prices_smard", smard_boom)
    monkeypatch.setattr(cli, "README_PATH", tmp_path / "README.md")
    monkeypatch.setattr(cli, "CHART_PATH", tmp_path / "forecast.png")
    monkeypatch.setattr(cli, "PRICE_DATA_PATH", tmp_path / "forecast.json")

    assert cli.main() == 1

    captured = capsys.readouterr()
    assert "falling back to SMARD" in captured.err
    assert "error: SMARD is down" in captured.err
    assert not (tmp_path / "README.md").exists()
    assert not (tmp_path / "forecast.png").exists()
    assert not (tmp_path / "forecast.json").exists()


def test_forecast_entry_point_imports_cli_main():
    completed = subprocess.run(
        [sys.executable, "-c", "import forecast; assert callable(forecast.main)"],
        cwd=str(cli.ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert completed.returncode == 0, completed.stderr
