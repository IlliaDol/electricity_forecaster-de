"""Tests for forecaster.chart — offline figure construction."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure

from forecaster.chart import build_chart
from forecaster.model import Forecast
from forecaster.recommend import Recommendation, Window


def test_build_chart_shows_last_history_forecast_band_and_window():
    observed_hours = pd.date_range(
        pd.Timestamp("2026-12-19 00:00", tz="Europe/Berlin").tz_convert("UTC"),
        periods=72,
        freq="1h",
    ).tz_convert("Europe/Berlin")
    forecast_hours = pd.date_range(
        start=observed_hours[-1] + pd.Timedelta(hours=1),
        periods=24,
        freq="1h",
    )
    prices = pd.Series(
        np.linspace(80.0, 120.0, len(observed_hours)),
        index=observed_hours,
        name="ct_kwh",
    )
    mean = pd.Series(np.linspace(100.0, 110.0, 24), index=forecast_hours)
    forecast = Forecast(mean=mean, lower=mean - 5.0, upper=mean + 5.0)
    window = Window(
        start=forecast_hours[3],
        end=forecast_hours[6],
        avg_ct_kwh=100.0,
    )
    recommendation = Recommendation(window=window, source="forecast")
    updated_at = datetime(2026, 12, 20, 18, 0, tzinfo=ZoneInfo("Europe/Berlin"))

    fig = build_chart(
        prices,
        forecast,
        recommendation,
        updated_at=updated_at,
        history_hours=48,
    )

    assert isinstance(fig, Figure)
    assert len(fig.axes) == 1
    ax = fig.axes[0]
    assert len(ax.lines) == 2
    assert len(ax.lines[0].get_xdata()) == 48
    assert len(ax.lines[1].get_xdata()) == 24
    assert len(ax.collections) >= 1
    assert len(ax.patches) >= 1
    assert ax.get_title().startswith("DE-LU day-ahead")
    assert "GBDT forecast" in ax.get_title()
    assert ax.get_legend() is not None
    labels = [text.get_text() for text in ax.get_legend().get_texts()]
    assert "GBDT forecast" in labels
    assert ax.get_xlabel() == "Europe/Berlin time"
    plt.close(fig)


def test_build_chart_names_actual_model_and_degraded_fallback():
    observed_hours, forecast_hours, prices, forecast, recommendation, updated_at = (
        make_chart_inputs()
    )

    fig = build_chart(
        prices,
        forecast,
        recommendation,
        updated_at=updated_at,
        model_used="SARIMAX",
        degraded=True,
        timezone="UTC",
    )

    ax = fig.axes[0]
    assert "SARIMAX forecast" in ax.get_title()
    assert "degraded fallback" in ax.get_title()
    labels = [text.get_text() for text in ax.get_legend().get_texts()]
    assert "SARIMAX forecast (degraded)" in labels
    assert ax.get_xlabel() == "UTC time"
    plt.close(fig)


def make_chart_inputs():
    observed_hours = pd.date_range(
        pd.Timestamp("2026-12-19 00:00", tz="Europe/Berlin").tz_convert("UTC"),
        periods=72,
        freq="1h",
    ).tz_convert("Europe/Berlin")
    forecast_hours = pd.date_range(
        start=observed_hours[-1] + pd.Timedelta(hours=1),
        periods=24,
        freq="1h",
    )
    prices = pd.Series(
        np.linspace(80.0, 120.0, len(observed_hours)),
        index=observed_hours,
        name="ct_kwh",
    )
    mean = pd.Series(np.linspace(100.0, 110.0, 24), index=forecast_hours)
    forecast = Forecast(mean=mean, lower=mean - 5.0, upper=mean + 5.0)
    window = Window(
        start=forecast_hours[3],
        end=forecast_hours[6],
        avg_ct_kwh=100.0,
    )
    recommendation = Recommendation(window=window, source="forecast")
    updated_at = datetime(2026, 12, 20, 18, 0, tzinfo=ZoneInfo("Europe/Berlin"))
    return observed_hours, forecast_hours, prices, forecast, recommendation, updated_at


def test_build_chart_appends_complete_published_outcome_to_history_line():
    observed_hours, forecast_hours, prices, forecast, recommendation, updated_at = (
        make_chart_inputs()
    )
    outcome = pd.Series(
        np.linspace(105.0, 115.0, len(forecast_hours)),
        index=forecast_hours,
        name="ct_kwh",
    )
    prices_with_outcome = pd.concat([prices, outcome])

    fig = build_chart(
        prices_with_outcome,
        forecast,
        recommendation,
        updated_at=updated_at,
        history_hours=48,
    )

    ax = fig.axes[0]
    assert len(ax.lines) == 2
    assert len(ax.lines[0].get_xdata()) == 48 + 24
    assert len(ax.lines[1].get_xdata()) == 24
    plt.close(fig)


def test_build_chart_skips_a_partial_published_outcome():
    observed_hours, forecast_hours, prices, forecast, recommendation, updated_at = (
        make_chart_inputs()
    )
    partial = pd.Series(
        np.linspace(105.0, 115.0, 12),
        index=forecast_hours[:12],
        name="ct_kwh",
    )
    prices_with_partial = pd.concat([prices, partial])

    fig = build_chart(
        prices_with_partial,
        forecast,
        recommendation,
        updated_at=updated_at,
        history_hours=48,
    )

    ax = fig.axes[0]
    assert len(ax.lines) == 2
    assert len(ax.lines[0].get_xdata()) == 48
    plt.close(fig)


def test_build_chart_rejects_non_positive_history_hours():
    hours = pd.date_range(
        pd.Timestamp("2026-12-20 00:00", tz="Europe/Berlin").tz_convert("UTC"),
        periods=24,
        freq="1h",
    ).tz_convert("Europe/Berlin")
    prices = pd.Series(100.0, index=hours)
    forecast = Forecast(mean=prices, lower=prices - 1.0, upper=prices + 1.0)
    recommendation = Recommendation(
        window=Window(start=hours[0], end=hours[3], avg_ct_kwh=100.0),
        source="forecast",
    )

    with pytest.raises(ValueError):
        build_chart(
            prices,
            forecast,
            recommendation,
            updated_at=datetime(2026, 12, 20, 18, 0),
            history_hours=0,
        )
