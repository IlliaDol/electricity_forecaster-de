"""Matplotlib figure for observed prices, forecast band, and recommended window."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
from matplotlib.figure import Figure
import matplotlib.pyplot as plt

from .model import Forecast
from .recommend import Recommendation


def _local_axis(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Drop timezone for readable local Berlin wall-clock plotting."""
    if index.tz is not None:
        return index.tz_convert("Europe/Berlin").tz_localize(None)
    return index


def _format_updated(updated_at: datetime) -> str:
    if updated_at.tzinfo is not None:
        return updated_at.strftime("%Y-%m-%d %H:%M %Z")
    return updated_at.strftime("%Y-%m-%d %H:%M")


def build_chart(
    prices: pd.Series,
    forecast: Forecast,
    recommendation: Recommendation,
    *,
    updated_at: datetime,
    history_hours: int = 48,
) -> Figure:
    """Return a figure with observed prices, the forecast band, and the shaded window.

    Published prices for the forecast day are appended to the history line when
    all of them are available, so the forecast sits next to the real outcome.
    """
    if history_hours < 1:
        raise ValueError("history_hours must be a positive integer")

    forecast_start = forecast.mean.index[0]
    observed = prices.loc[prices.index < forecast_start].iloc[-history_hours:]
    outcome = prices.reindex(forecast.mean.index)
    if len(outcome) > 0 and not outcome.isna().any():
        observed = pd.concat([observed, outcome])
    observed_x = _local_axis(observed.index)
    forecast_x = _local_axis(forecast.mean.index)

    fig, ax = plt.subplots(figsize=(11, 5))
    if len(observed) > 0:
        ax.plot(
            observed_x,
            observed.to_numpy(dtype=float),
            label="Published prices",
            color="#2563eb",
            linewidth=1.6,
        )
    ax.plot(
        forecast_x,
        forecast.mean.to_numpy(dtype=float),
        label="SARIMA forecast",
        color="#d97706",
        linewidth=1.8,
    )
    ax.fill_between(
        forecast_x,
        forecast.lower.to_numpy(dtype=float),
        forecast.upper.to_numpy(dtype=float),
        color="#f59e0b",
        alpha=0.22,
        label="Forecast band",
    )

    window_axis = _local_axis(
        pd.DatetimeIndex([recommendation.window.start, recommendation.window.end])
    )
    ax.axvspan(
        window_axis[0].to_pydatetime(),
        window_axis[1].to_pydatetime(),
        color="#22c55e",
        alpha=0.18,
        label="Recommended window",
    )

    ax.set_title(f"DE-LU day-ahead electricity prices — updated {_format_updated(updated_at)}")
    ax.set_xlabel("Europe/Berlin time")
    ax.set_ylabel("Price (ct/kWh)")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best")
    fig.autofmt_xdate()
    fig.tight_layout()
    return fig
