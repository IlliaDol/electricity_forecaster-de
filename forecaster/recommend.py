"""Pure window search and tomorrow's recommendation decision."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import pandas as pd

from .model import Forecast

DAY_AHEAD: Literal["day-ahead"] = "day-ahead"
FORECAST: Literal["forecast"] = "forecast"
Source = Literal["day-ahead", "forecast"]


@dataclass(frozen=True)
class Window:
    """A contiguous run of hours [start, end) and its average price in ct/kWh."""

    start: pd.Timestamp
    end: pd.Timestamp
    avg_ct_kwh: float

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise ValueError("window end must be after window start")
        if not math.isfinite(self.avg_ct_kwh):
            raise ValueError("window average must be finite")


@dataclass(frozen=True)
class Recommendation:
    """A cheapest window plus the source its prices came from."""

    window: Window
    source: Source

    def __post_init__(self) -> None:
        if self.source not in (DAY_AHEAD, FORECAST):
            raise ValueError(f"unknown recommendation source: {self.source!r}")


def cheapest_window(prices: pd.Series, hours: int) -> Window:
    """Find the lowest-average contiguous window; ties go to the earliest."""
    if hours < 1:
        raise ValueError("hours must be a positive integer")
    if not isinstance(prices.index, pd.DatetimeIndex):
        raise ValueError("prices must have a DatetimeIndex")
    if prices.isna().any():
        raise ValueError("prices must not contain NaN values")
    if len(prices) < hours:
        raise ValueError(f"need at least {hours} hourly prices, got {len(prices)}")
    if len(prices) > 1:
        diffs = prices.index[1:] - prices.index[:-1]
        if not (diffs == pd.Timedelta(hours=1)).all():
            raise ValueError("prices must be a contiguous hourly run")

    best_index = 0
    best_average = float(prices.iloc[:hours].mean())
    for index in range(1, len(prices) - hours + 1):
        average = float(prices.iloc[index : index + hours].mean())
        if average < best_average:
            best_index = index
            best_average = average

    start = prices.index[best_index]
    end = start + pd.Timedelta(hours=hours)
    return Window(start=start, end=end, avg_ct_kwh=best_average)


def recommend_tomorrow(
    prices: pd.Series,
    forecast: Forecast | None,
    *,
    tomorrow_hours: pd.DatetimeIndex,
    hours: int,
) -> Recommendation:
    """Prefer published day-ahead prices; fall back to the forecast; otherwise fail."""
    if len(tomorrow_hours) == 0:
        raise ValueError("tomorrow_hours must not be empty")

    published = prices.reindex(tomorrow_hours)
    if not published.isna().any():
        return Recommendation(
            window=cheapest_window(published, hours),
            source=DAY_AHEAD,
        )

    if forecast is not None:
        forecast_prices = forecast.mean.reindex(tomorrow_hours)
        if not forecast_prices.isna().any():
            return Recommendation(
                window=cheapest_window(forecast_prices, hours),
                source=FORECAST,
            )

    raise ValueError("neither published prices nor the forecast cover tomorrow")
