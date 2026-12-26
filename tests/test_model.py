"""Contract tests for forecaster.model — offline, small specs."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from forecaster.model import (
    DEFAULT_SPEC,
    MIN_TRAIN_DAYS,
    BacktestResult,
    Forecast,
    ModelScore,
    SarimaSpec,
    backtest,
    naive_forecast,
    sarimax_forecast,
    sarimax_window,
    score_predictions,
)
from forecaster.prices import berlin_day_hours, complete_days

SMALL_SPEC = SarimaSpec(order=(1, 0, 0), seasonal_order=(0, 0, 0, 0))


def make_series(days: int, start: date = date(2026, 12, 1)) -> pd.Series:
    start_ts = pd.Timestamp(f"{start.isoformat()} 00:00", tz="Europe/Berlin").tz_convert("UTC")
    index = pd.date_range(start_ts, periods=days * 24, freq="1h").tz_convert("Europe/Berlin")
    values = 100.0 + 10.0 * np.sin(2 * np.pi * np.arange(len(index)) / 24.0)
    return pd.Series(values, index=index, name="ct_kwh")


def hours_before(target_day: date, hours: int) -> pd.Series:
    target_start = berlin_day_hours(target_day)[0].tz_convert("UTC")
    index = pd.date_range(
        target_start - pd.Timedelta(hours=hours), periods=hours, freq="1h"
    ).tz_convert("Europe/Berlin")
    return pd.Series(np.arange(hours, dtype=float), index=index, name="ct_kwh")


def test_default_spec_matches_documented_orders():
    assert DEFAULT_SPEC.order == (0, 1, 1)
    assert DEFAULT_SPEC.seasonal_order == (0, 1, 1, 24)
    assert SarimaSpec() == DEFAULT_SPEC


def test_naive_forecast_repeats_final_steps_positionally():
    train = make_series(2)

    result = naive_forecast(train, 24)

    expected_index = pd.date_range(
        start=train.index[-1] + pd.Timedelta(hours=1), periods=24, freq="1h"
    )
    assert result.index.equals(expected_index)
    np.testing.assert_allclose(result.to_numpy(), train.iloc[-24:].to_numpy())


def test_naive_forecast_is_positional_on_fall_back_day():
    day = date(2026, 10, 25)
    target_hours = berlin_day_hours(day)
    train = hours_before(day, 48)

    result = naive_forecast(train, len(target_hours))

    assert len(target_hours) == 25
    assert result.index.equals(target_hours)
    np.testing.assert_allclose(result.to_numpy(), train.iloc[-25:].to_numpy())


def test_forecast_checks_band_and_alignment():
    index = pd.date_range("2026-12-21 00:00", periods=3, freq="1h", tz="Europe/Berlin")
    mean = pd.Series([1.0, 2.0, 3.0], index=index)
    lower = mean - 1.0
    upper = mean + 1.0

    forecast = Forecast(mean=mean, lower=lower, upper=upper)
    assert forecast.mean.index.equals(index)

    with pytest.raises(ValueError):
        Forecast(mean=mean, lower=mean + 1.0, upper=upper)
    with pytest.raises(ValueError):
        Forecast(mean=mean, lower=lower.iloc[:2], upper=upper)
    with pytest.raises(ValueError):
        Forecast(mean=mean, lower=lower, upper=pd.Series([np.nan] * 3, index=index))


def test_sarimax_forecast_returns_aligned_band_on_future_hours():
    train = make_series(14)

    forecast = sarimax_forecast(train, 24, spec=SMALL_SPEC)

    expected_index = pd.date_range(
        start=train.index[-1] + pd.Timedelta(hours=1), periods=24, freq="1h"
    )
    assert isinstance(forecast, Forecast)
    assert forecast.mean.index.equals(expected_index)
    assert np.isfinite(forecast.mean).all()
    assert (forecast.lower <= forecast.mean).all()
    assert (forecast.mean <= forecast.upper).all()


def test_sarimax_forecast_rejects_bad_confidence():
    train = make_series(14)

    with pytest.raises(ValueError):
        sarimax_forecast(train, 24, spec=SMALL_SPEC, confidence=1.0)


def test_backtest_scores_both_models_on_the_same_hours():
    series = make_series(MIN_TRAIN_DAYS + 2)

    result = backtest(series, folds=2, spec=SMALL_SPEC)

    assert isinstance(result, BacktestResult)
    assert result.folds == 2
    assert result.hours == 48
    assert [score.model for score in result.scores] == ["naive", "SARIMA"]
    for score in result.scores:
        assert isinstance(score, ModelScore)
        assert np.isfinite(score.rmse_ct_kwh)
        assert score.rmse_ct_kwh >= 0.0
        assert np.isfinite(score.mae_ct_kwh)
        assert score.mae_ct_kwh >= 0.0
    naive_score, sarima_score = result.scores
    assert naive_score.pinball_loss_ct_kwh is None
    assert naive_score.coverage_95 is None
    assert naive_score.mean_width_ct_kwh is None
    assert sarima_score.pinball_loss_ct_kwh is not None
    assert sarima_score.pinball_loss_ct_kwh >= 0.0
    assert sarima_score.coverage_95 is not None
    assert 0.0 <= sarima_score.coverage_95 <= 1.0
    assert sarima_score.mean_width_ct_kwh is not None
    assert sarima_score.mean_width_ct_kwh >= 0.0
    assert result.score_for("naive") == result.scores[0].rmse_ct_kwh


def test_backtest_requires_enough_complete_days():
    series = make_series(MIN_TRAIN_DAYS + 1)

    with pytest.raises(ValueError):
        backtest(series, folds=2, spec=SMALL_SPEC)


def make_exog(index: pd.Index) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "solar_gw": np.linspace(0.0, 5.0, len(index)),
            "wind_gw": np.linspace(3.0, 1.0, len(index)),
        },
        index=index,
    )


def test_sarimax_forecast_uses_aligned_exog():
    train = make_series(14)
    future = pd.date_range(start=train.index[-1] + pd.Timedelta(hours=1), periods=24, freq="1h")

    forecast = sarimax_forecast(
        train,
        24,
        exog=make_exog(train.index),
        future_exog=make_exog(future),
        spec=SMALL_SPEC,
    )

    assert forecast.mean.index.equals(future)
    assert np.isfinite(forecast.mean).all()
    assert (forecast.lower <= forecast.mean).all()
    assert (forecast.mean <= forecast.upper).all()


def test_sarimax_forecast_rejects_misaligned_exog():
    train = make_series(14)
    future = pd.date_range(start=train.index[-1] + pd.Timedelta(hours=1), periods=24, freq="1h")
    exog = make_exog(train.index)
    future_exog = make_exog(future)
    nan_exog = exog.copy()
    nan_exog.iloc[0, 0] = np.nan

    with pytest.raises(ValueError):
        sarimax_forecast(train, 24, exog=exog, spec=SMALL_SPEC)
    with pytest.raises(ValueError):
        sarimax_forecast(train, 24, future_exog=future_exog, spec=SMALL_SPEC)
    with pytest.raises(ValueError):
        sarimax_forecast(train, 24, exog=exog.iloc[1:], future_exog=future_exog, spec=SMALL_SPEC)
    with pytest.raises(ValueError):
        sarimax_forecast(train, 24, exog=exog, future_exog=future_exog.iloc[:-1], spec=SMALL_SPEC)
    with pytest.raises(ValueError):
        sarimax_forecast(
            train,
            24,
            exog=exog,
            future_exog=future_exog.rename(columns={"wind_gw": "other"}),
            spec=SMALL_SPEC,
        )
    with pytest.raises(ValueError):
        sarimax_forecast(train, 24, exog=nan_exog, future_exog=future_exog, spec=SMALL_SPEC)


def test_backtest_trains_strictly_before_each_target_day(monkeypatch):
    series = make_series(MIN_TRAIN_DAYS + 2)
    seen_training_ends: list[pd.Timestamp] = []
    original = sarimax_forecast

    def spy(train, steps, **kwargs):
        seen_training_ends.append(train.index[-1])
        return original(train, steps, **kwargs)

    monkeypatch.setattr("forecaster.model.sarimax_forecast", spy)

    result = backtest(series, folds=2, spec=SMALL_SPEC)

    days = complete_days(series)
    assert result.folds == 2
    assert len(seen_training_ends) == 2
    for train_end, target_day in zip(seen_training_ends, days[-2:], strict=False):
        expected_end = berlin_day_hours(target_day)[0] - pd.Timedelta(hours=1)
        assert train_end == expected_end


def test_sarimax_window_keeps_the_last_complete_days_before_a_boundary():
    series = make_series(90, start=date(2026, 5, 1))
    before = berlin_day_hours(date(2026, 7, 20))[0]

    windowed = sarimax_window(series, before, days=60)

    assert windowed.index[0] == pd.Timestamp("2026-05-21 00:00", tz="Europe/Berlin")
    assert windowed.index[-1] == before - pd.Timedelta(hours=1)
    assert len(complete_days(windowed)) == 60
    assert len(windowed) == 60 * 24
    assert sarimax_window(series, before, days=200).equals(series.loc[series.index < before])


def test_backtest_caps_sarimax_training_to_last_60_days(monkeypatch):
    series = make_series(80, start=date(2026, 5, 1))
    seen: list[pd.Series] = []
    original = sarimax_forecast

    def spy(train, steps, **kwargs):
        seen.append(train)
        return original(train, steps, **kwargs)

    monkeypatch.setattr("forecaster.model.sarimax_forecast", spy)

    result = backtest(series, folds=2, spec=SMALL_SPEC)

    assert result.folds == 2
    assert len(seen) == 2
    for train in seen:
        assert len(complete_days(train)) == 60


def test_backtest_passes_fold_aligned_exog_without_leakage(monkeypatch):
    series = make_series(MIN_TRAIN_DAYS + 2)
    target_days = complete_days(series)[-2:]
    exog = make_exog(series.index)
    seen: list[tuple[pd.Series, pd.DataFrame, pd.DataFrame]] = []
    original = sarimax_forecast

    def spy(train, steps, *, exog=None, future_exog=None, **kwargs):
        seen.append((train, exog, future_exog))
        return original(train, steps, exog=exog, future_exog=future_exog, **kwargs)

    monkeypatch.setattr("forecaster.model.sarimax_forecast", spy)

    result = backtest(series, folds=2, spec=SMALL_SPEC, exog=exog)

    assert result.folds == 2
    assert len(seen) == 2
    for (train, train_exog, target_exog), day in zip(seen, target_days, strict=False):
        target_hours = berlin_day_hours(day)
        assert train_exog.index.equals(train.index)
        assert target_exog.index.equals(target_hours)
        assert train_exog.index.max() < target_hours[0]


def test_backtest_rejects_exog_that_does_not_cover_a_fold():
    series = make_series(MIN_TRAIN_DAYS + 2)
    exog = make_exog(series.index).iloc[1:]

    with pytest.raises(ValueError, match="exog"):
        backtest(series, folds=2, spec=SMALL_SPEC, exog=exog)


def test_backtest_rejects_invalid_confidence_and_scores_pinball_manually():
    series = make_series(MIN_TRAIN_DAYS + 2)

    with pytest.raises(ValueError, match="confidence"):
        backtest(series, folds=2, spec=SMALL_SPEC, confidence=1.0)

    actual = np.array([1.0, 2.0, 3.0, 4.0])
    mean = np.array([1.5, 1.5, 3.5, 3.5])
    lower = np.array([0.5, 0.5, 2.5, 2.5])
    upper = np.array([2.5, 2.5, 4.5, 4.5])
    score = score_predictions("test", actual, mean, lower=lower, upper=upper, confidence=0.95)
    assert score.rmse_ct_kwh == pytest.approx(float(np.sqrt(np.mean((mean - actual) ** 2))))
    assert score.mae_ct_kwh == pytest.approx(0.5)
    assert score.coverage_95 == pytest.approx(1.0)
    assert score.mean_width_ct_kwh == pytest.approx(2.0)
    assert score.pinball_loss_ct_kwh is not None and score.pinball_loss_ct_kwh > 0.0
