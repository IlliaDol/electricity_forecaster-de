"""Contract tests for forecaster.recommend — offline, no network."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from forecaster.model import Forecast
from forecaster.prices import berlin_day_hours
from forecaster.recommend import (
    Recommendation,
    Window,
    cheapest_window,
    recommend_tomorrow,
)

NORMAL_DAY = date(2026, 12, 21)


def day_hours() -> pd.DatetimeIndex:
    return berlin_day_hours(NORMAL_DAY)


def test_cheapest_window_finds_lowest_average_with_exclusive_end():
    hours = day_hours()
    prices = pd.Series(
        [10.0, 10.0, 10.0, 5.0, 5.0, 5.0, 10.0, 10.0],
        index=hours[:8],
    )

    window = cheapest_window(prices, 3)

    assert window.start == hours[3]
    assert window.end == hours[6]
    assert window.avg_ct_kwh == pytest.approx(5.0)


def test_cheapest_window_ties_go_to_earliest():
    hours = day_hours()
    prices = pd.Series([10.0] * 6, index=hours[:6])

    window = cheapest_window(prices, 3)

    assert window.start == hours[0]
    assert window.end == hours[3]
    assert window.avg_ct_kwh == pytest.approx(10.0)


def test_cheapest_window_rejects_invalid_inputs():
    hours = day_hours()

    with pytest.raises(ValueError):
        cheapest_window(pd.Series([1.0], index=hours[:1]), 2)
    with pytest.raises(ValueError):
        cheapest_window(pd.Series([1.0, np.nan], index=hours[:2]), 1)
    gapped = pd.Series([1.0, 2.0, 3.0], index=[hours[0], hours[1], hours[3]])
    with pytest.raises(ValueError):
        cheapest_window(gapped, 2)


def test_window_rejects_bad_bounds_and_average():
    hours = day_hours()

    with pytest.raises(ValueError):
        Window(start=hours[0], end=hours[0], avg_ct_kwh=1.0)
    with pytest.raises(ValueError):
        Window(start=hours[0], end=hours[1], avg_ct_kwh=float("nan"))


def test_recommend_uses_published_day_ahead_prices_when_tomorrow_is_complete():
    hours = day_hours()
    prices = pd.Series(np.arange(len(hours), dtype=float), index=hours)

    recommendation = recommend_tomorrow(
        prices,
        None,
        tomorrow_hours=hours,
        hours=3,
    )

    assert recommendation.source == "day-ahead"
    assert recommendation.window.start == hours[0]
    assert recommendation.window.end == hours[3]
    assert recommendation.window.avg_ct_kwh == pytest.approx(1.0)


def test_recommend_falls_back_to_forecast_when_tomorrow_is_incomplete():
    hours = day_hours()
    published = pd.Series([50.0, 50.0, 50.0], index=hours[:3])
    mean = pd.Series([10.0] * len(hours), index=hours)
    mean.iloc[5:8] = 1.0
    forecast = Forecast(mean=mean, lower=mean - 1.0, upper=mean + 1.0)

    recommendation = recommend_tomorrow(
        published,
        forecast,
        tomorrow_hours=hours,
        hours=3,
    )

    assert recommendation.source == "forecast"
    assert recommendation.window.start == hours[5]
    assert recommendation.window.end == hours[8]
    assert recommendation.window.avg_ct_kwh == pytest.approx(1.0)


def test_recommend_fails_when_neither_published_prices_nor_forecast_covers_tomorrow():
    hours = day_hours()
    published = pd.Series([50.0, 50.0, 50.0], index=hours[:3])
    other_hours = berlin_day_hours(date(2026, 12, 22))
    other_mean = pd.Series([10.0] * len(other_hours), index=other_hours)
    other_forecast = Forecast(
        mean=other_mean,
        lower=other_mean - 1.0,
        upper=other_mean + 1.0,
    )

    with pytest.raises(ValueError):
        recommend_tomorrow(published, None, tomorrow_hours=hours, hours=3)
    with pytest.raises(ValueError):
        recommend_tomorrow(
            published,
            other_forecast,
            tomorrow_hours=hours,
            hours=3,
        )


def test_recommendation_rejects_unknown_source():
    hours = day_hours()
    window = Window(start=hours[0], end=hours[3], avg_ct_kwh=1.0)

    with pytest.raises(ValueError):
        Recommendation(window=window, source="guess")  # type: ignore[arg-type]
