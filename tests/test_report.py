"""Contract tests for forecaster.report — offline string formatting."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from forecaster.model import BacktestResult, Forecast, ModelScore
from forecaster.recommend import Recommendation, Window
from forecaster.report import (
    PLACEHOLDERS,
    build_price_data,
    format_recommendation,
    format_scores,
    render_readme,
)

ROOT = Path(__file__).parents[1]


def make_recommendation(source: str = "day-ahead") -> Recommendation:
    start = pd.Timestamp("2026-12-21 13:00", tz="Europe/Berlin")
    end = pd.Timestamp("2026-12-21 16:00", tz="Europe/Berlin")
    return Recommendation(
        window=Window(start=start, end=end, avg_ct_kwh=8.42),
        source=source,  # type: ignore[arg-type]
    )


def make_backtest() -> BacktestResult:
    return BacktestResult(
        folds=2,
        hours=48,
        scores=(
            ModelScore("naive", 1.234, 0.912),
            ModelScore("SARIMA", 0.987, 0.744, 0.456, 0.96, 2.345),
        ),
    )


def test_format_recommendation_includes_day_window_average_and_source():
    line = format_recommendation(make_recommendation("day-ahead"))

    assert "2026-12-21" in line
    assert "cheapest 3-hour window" in line
    assert "13:00" in line and "16:00" in line
    assert "8.42 ct/kWh" in line
    assert "published day-ahead prices" in line


def test_format_recommendation_mentions_forecast_source():
    line = format_recommendation(make_recommendation("forecast"))

    assert "model forecast" in line


def test_format_scores_renders_markdown_table():
    table = format_scores(make_backtest())

    assert "2 folds" in table
    assert "48 evaluated hours" in table
    assert (
        "| Model | RMSE (ct/kWh) | MAE (ct/kWh) | Pinball (ct/kWh) | 95% coverage | Mean width (ct/kWh) |"
        in table
    )
    assert "| naive | 1.23 | 0.91 | — | — | — |" in table
    assert "| SARIMA | 0.99 | 0.74 | 0.46 | 96.0% | 2.35 |" in table


def test_render_readme_fills_all_placeholders():
    template = (
        "Updated: {{updated_at}}\n\n"
        "{{recommendation}}\n\n"
        "Forecast day: {{forecast_day}}\n\n"
        "{{backtest_table}}\n"
    )
    updated_at = datetime(2026, 12, 20, 18, 0, tzinfo=ZoneInfo("Europe/Berlin"))

    rendered = render_readme(
        template,
        recommendation=make_recommendation(),
        backtest=make_backtest(),
        updated_at=updated_at,
        forecast_day=date(2026, 12, 22),
    )

    assert "{{" not in rendered
    assert "2026-12-20 18:00" in rendered
    assert "cheapest 3-hour window" in rendered
    assert "2026-12-22" in rendered
    assert "| naive | 1.23 |" in rendered


def test_render_readme_refuses_leftover_placeholder():
    updated_at = datetime(2026, 12, 20, 18, 0, tzinfo=ZoneInfo("Europe/Berlin"))

    with pytest.raises(ValueError, match="unfilled placeholder"):
        render_readme(
            "{{updated_at}} {{mystery}}",
            recommendation=make_recommendation(),
            backtest=make_backtest(),
            updated_at=updated_at,
            forecast_day=date(2026, 12, 22),
        )


def test_build_price_data_exports_history_forecast_and_recommendation():
    index = pd.date_range("2026-12-20 00:00", periods=24, freq="1h", tz="Europe/Berlin")
    prices = pd.Series([10.0 + (i % 5) for i in range(24)], index=index)
    target = pd.date_range("2027-01-01 00:00", periods=3, freq="1h", tz="Europe/Berlin")
    forecast = Forecast(
        mean=pd.Series([12.0, 13.0, 14.0], index=target),
        lower=pd.Series([11.0, 12.0, 13.0], index=target),
        upper=pd.Series([13.0, 14.0, 15.0], index=target),
    )
    outlook_index = pd.date_range("2027-01-02 00:00", periods=2, freq="1h", tz="Europe/Berlin")
    outlook = Forecast(
        mean=pd.Series([20.0, 21.0], index=outlook_index),
        lower=pd.Series([19.0, 20.0], index=outlook_index),
        upper=pd.Series([21.0, 22.0], index=outlook_index),
    )

    data = build_price_data(
        prices=prices,
        forecast=forecast,
        recommendation=make_recommendation("forecast"),
        backtest=make_backtest(),
        updated_at=datetime(2026, 12, 20, 18, 0, tzinfo=ZoneInfo("Europe/Berlin")),
        forecast_day=date(2027, 1, 1),
        model_used="GBDT",
        price_source="Energy-Charts",
        features_source="Energy-Charts",
        degraded=False,
        warnings=[],
        outlook=outlook,
    )

    assert data["updated_at"] == "2026-12-20T18:00+01:00"
    assert data["forecast_day"] == "2027-01-01"
    assert data["model_used"] == "GBDT"
    assert data["price_source"] == "Energy-Charts"
    assert data["features_source"] == "Energy-Charts"
    assert data["degraded"] is False
    assert data["warnings"] == []
    assert data["recommendation"]["day"] == "2026-12-21"
    assert data["recommendation"]["start"] == int(
        pd.Timestamp("2026-12-21 13:00", tz="Europe/Berlin").timestamp()
    )
    assert data["recommendation"]["end"] == int(
        pd.Timestamp("2026-12-21 16:00", tz="Europe/Berlin").timestamp()
    )
    assert data["recommendation"]["hours"] == 3
    assert data["recommendation"]["avg_ct_kwh"] == 8.42
    assert data["recommendation"]["source"] == "forecast"
    assert data["backtest"] == {
        "folds": 2,
        "hours": 48,
        "scores": [
            {
                "model": "naive",
                "rmse_ct_kwh": 1.23,
                "mae_ct_kwh": 0.91,
                "pinball_loss_ct_kwh": None,
                "coverage_95": None,
                "mean_width_ct_kwh": None,
            },
            {
                "model": "SARIMA",
                "rmse_ct_kwh": 0.99,
                "mae_ct_kwh": 0.74,
                "pinball_loss_ct_kwh": 0.46,
                "coverage_95": 0.96,
                "mean_width_ct_kwh": 2.35,
            },
        ],
    }
    assert len(data["history"]) == 24
    assert data["history"][0] == [int(index[0].timestamp()), 10.0]
    assert data["forecast"] == [
        [int(target[0].timestamp()), 12.0, 11.0, 13.0],
        [int(target[1].timestamp()), 13.0, 12.0, 14.0],
        [int(target[2].timestamp()), 14.0, 13.0, 15.0],
    ]
    assert data["outlook"] == [
        [int(outlook_index[0].timestamp()), 20.0, 19.0, 21.0],
        [int(outlook_index[1].timestamp()), 21.0, 20.0, 22.0],
    ]

    without_outlook = build_price_data(
        prices=prices,
        forecast=forecast,
        recommendation=make_recommendation("forecast"),
        backtest=make_backtest(),
        updated_at=datetime(2026, 12, 20, 18, 0, tzinfo=ZoneInfo("Europe/Berlin")),
        forecast_day=date(2027, 1, 1),
        model_used="SARIMAX",
        price_source="SMARD",
        features_source="SMARD",
        degraded=True,
        warnings=["Energy-Charts price API unavailable; falling back to SMARD"],
    )
    assert without_outlook["outlook"] == []
    assert without_outlook["model_used"] == "SARIMAX"
    assert without_outlook["price_source"] == "SMARD"
    assert without_outlook["features_source"] == "SMARD"
    assert without_outlook["degraded"] is True
    assert without_outlook["warnings"] == [
        "Energy-Charts price API unavailable; falling back to SMARD"
    ]


def test_project_template_has_all_placeholders_and_renders():
    template = (ROOT / "README.template.md").read_text(encoding="utf-8")
    for placeholder in PLACEHOLDERS:
        assert "{{" + placeholder + "}}" in template

    rendered = render_readme(
        template,
        recommendation=make_recommendation(),
        backtest=make_backtest(),
        updated_at=datetime(2026, 12, 20, 18, 0, tzinfo=ZoneInfo("Europe/Berlin")),
        forecast_day=date(2026, 12, 22),
    )

    assert "{{" not in rendered
    assert "DE-LU day-ahead electricity price forecaster" in rendered
