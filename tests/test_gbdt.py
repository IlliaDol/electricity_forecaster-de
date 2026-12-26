"""Offline tests for forecaster.gbdt — feature table, leakage guards and forecast shape."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from forecaster.gbdt import (
    BAND_WIDEN,
    FEATURE_COLUMNS,
    GBDT_MODEL,
    build_feature_frame,
    gbdt_backtest_report,
    gbdt_backtest_score,
    gbdt_forecast,
)
from forecaster.model import Forecast, ModelScore
from forecaster.prices import berlin_day_hours

FAST_PARAMS = {"max_iter": 12, "min_samples_leaf": 10}
START = date(2024, 1, 1)


def make_world(history_days: int = 45, extra_days: int = 1):
    """Synthetic Berlin prices for ``history_days`` plus fundamentals covering extra days."""
    target_day = START + timedelta(days=history_days)
    all_days = [START + timedelta(days=offset) for offset in range(history_days + extra_days)]
    index = pd.DatetimeIndex(np.concatenate([berlin_day_hours(day).to_numpy() for day in all_days]))
    hours = index.hour.to_numpy(dtype=float)
    day_number = (index.normalize() - index[0].normalize()).days.to_numpy(dtype=float)

    price_values = 60.0 + 12.0 * np.sin(2 * np.pi * (hours - 7.0) / 24.0) + 4.0 * (day_number % 7.0)
    history_index = index[index < berlin_day_hours(target_day)[0]]
    prices = pd.Series(price_values[: len(history_index)], index=history_index, name="ct_kwh")

    fundamentals = pd.DataFrame(
        {
            "solar_gw": np.maximum(0.0, 3.0 * np.sin(np.pi * (hours - 6.0) / 12.0)),
            "wind_onshore_gw": 5.0 + 1.5 * np.sin(day_number / 3.0),
            "wind_offshore_gw": 1.5 + 0.5 * np.cos(day_number / 5.0),
            "load_gw": 40.0 + 8.0 * np.sin(2 * np.pi * (hours - 8.0) / 24.0),
        },
        index=index,
    )
    return prices, fundamentals, target_day


def test_build_feature_frame_has_all_features_and_expected_lag_values():
    prices, fundamentals, target_day = make_world(history_days=45, extra_days=1)

    frame = build_feature_frame(prices, fundamentals)

    assert len(frame) == len(prices)
    assert set(FEATURE_COLUMNS) <= set(frame.columns)
    assert frame["y"].equals(prices)
    probe = pd.Timestamp("2024-01-20 12:00", tz="Europe/Berlin")
    assert frame.loc[probe, "lag1d"] == pytest.approx(
        prices.loc[pd.Timestamp("2024-01-19 12:00", tz="Europe/Berlin")]
    )
    assert frame.loc[probe, "lag7d"] == pytest.approx(
        prices.loc[pd.Timestamp("2024-01-13 12:00", tz="Europe/Berlin")]
    )
    assert frame.loc[probe, "hour"] == 12.0
    assert frame.loc[probe, "dow_sin"] == pytest.approx(np.sin(2 * np.pi * probe.day_of_week / 7.0))
    daily = prices.groupby(prices.index.normalize()).mean()
    prior_daily = [
        daily.loc[pd.Timestamp((probe.date() - timedelta(days=k)).isoformat(), tz="Europe/Berlin")]
        for k in range(1, 15)
    ]
    assert frame.loc[probe, "mean_1d"] == pytest.approx(prior_daily[0])
    assert frame.loc[probe, "mean_3d"] == pytest.approx(np.mean(prior_daily[:3]))
    assert frame.loc[probe, "mean_14d"] == pytest.approx(np.mean(prior_daily))
    assert frame.loc[probe, "delta_1d_3d"] == pytest.approx(
        prior_daily[0] - np.mean(prior_daily[:3])
    )
    prev_day = probe.date() - timedelta(days=1)
    prev_vals = prices.loc[prices.index.date == prev_day]
    assert frame.loc[probe, "std_1d"] == pytest.approx(float(prev_vals.std()))
    assert frame.loc[probe, "max_1d"] == pytest.approx(float(prev_vals.max()))
    assert frame.loc[probe, "min_1d"] == pytest.approx(float(prev_vals.min()))
    assert frame.loc[probe, "range_1d"] == pytest.approx(float(prev_vals.max() - prev_vals.min()))
    assert frame.loc[probe, "neg_1d"] == pytest.approx(float((prev_vals < 0).sum()))
    prior_stds7 = [
        float(prices.loc[prices.index.date == probe.date() - timedelta(days=k)].std())
        for k in range(1, 8)
    ]
    prior_stds14 = [
        float(prices.loc[prices.index.date == probe.date() - timedelta(days=k)].std())
        for k in range(1, 15)
    ]
    assert frame.loc[probe, "std_7d_mean"] == pytest.approx(float(np.mean(prior_stds7)))
    assert frame.loc[probe, "std_14d_mean"] == pytest.approx(float(np.mean(prior_stds14)))
    rolling28 = daily.rolling(28, min_periods=14).mean()
    prior_key = pd.Timestamp(prev_day.isoformat(), tz="Europe/Berlin")
    expected_mean28 = (
        float(rolling28.loc[prior_key])
        if prior_key in rolling28.index
        else float(frame.loc[probe, "mean_14d"])
    )
    assert frame.loc[probe, "mean_28d"] == pytest.approx(expected_mean28)
    expected_total = (
        fundamentals.loc[probe, "wind_onshore_gw"] + fundamentals.loc[probe, "wind_offshore_gw"]
    )
    assert frame.loc[probe, "wind_total_gw"] == pytest.approx(expected_total)
    assert frame.loc[probe, "residual_load_gw"] == pytest.approx(
        fundamentals.loc[probe, "load_gw"] - fundamentals.loc[probe, "solar_gw"] - expected_total
    )

    extra = build_feature_frame(prices, fundamentals, extra_hours=berlin_day_hours(target_day))
    assert len(extra) == len(prices) + 24
    target_last = pd.Timestamp(f"{target_day.isoformat()} 12:00", tz="Europe/Berlin")
    assert pd.isna(extra.loc[target_last, "y"])
    previous_day = target_day - timedelta(days=1)
    assert extra.loc[target_last, "lag1d"] == pytest.approx(
        prices.loc[pd.Timestamp(f"{previous_day.isoformat()} 12:00", tz="Europe/Berlin")]
    )


def test_build_feature_frame_rejects_missing_fundamentals_and_empty_prices():
    prices, fundamentals, _ = make_world(history_days=20, extra_days=0)

    with pytest.raises(ValueError, match="missing column"):
        build_feature_frame(prices, fundamentals.drop(columns=["load_gw"]))

    empty = pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="Europe/Berlin", name="ct_kwh"))
    with pytest.raises(ValueError, match="must not be empty"):
        build_feature_frame(empty, fundamentals)


def test_target_day_features_ignore_target_day_prices():
    prices, fundamentals, target_day = make_world(history_days=45, extra_days=1)
    assert target_day == date(2024, 2, 15)
    extended = pd.concat(
        [
            prices,
            pd.Series(
                np.nan,
                index=berlin_day_hours(target_day),
                name="ct_kwh",
            ),
        ]
    )
    mutated = pd.concat(
        [
            prices,
            pd.Series(
                500.0,
                index=berlin_day_hours(target_day),
                name="ct_kwh",
            ),
        ]
    )

    base = build_feature_frame(extended, fundamentals, extra_hours=berlin_day_hours(target_day))
    changed = build_feature_frame(mutated, fundamentals, extra_hours=berlin_day_hours(target_day))

    target_rows = berlin_day_hours(target_day)
    assert np.allclose(
        base.loc[target_rows, FEATURE_COLUMNS].to_numpy(dtype=float),
        changed.loc[target_rows, FEATURE_COLUMNS].to_numpy(dtype=float),
        equal_nan=True,
    )
    assert np.isnan(base.loc[target_rows, "y"]).all()
    assert (changed.loc[target_rows, "y"] == 500.0).all()


def test_gbdt_forecast_returns_ordered_band_and_ignores_target_day_prices():
    prices, fundamentals, target_day = make_world(history_days=45, extra_days=1)
    target_hours = berlin_day_hours(target_day)

    forecast = gbdt_forecast(prices, fundamentals, target_hours, params=FAST_PARAMS)

    assert isinstance(forecast, Forecast)
    assert forecast.mean.index.equals(target_hours)
    assert forecast.lower.index.equals(target_hours)
    assert forecast.upper.index.equals(target_hours)
    assert np.isfinite(forecast.mean.to_numpy()).all()
    assert (forecast.lower <= forecast.mean).all()
    assert (forecast.mean <= forecast.upper).all()
    assert np.allclose(forecast.lower + forecast.upper, 2.0 * forecast.mean)
    assert forecast.mean.between(20.0, 100.0).all()

    truncated = prices.loc[prices.index < target_hours[0]]
    forecast_without_target = gbdt_forecast(
        truncated, fundamentals, target_hours, params=FAST_PARAMS
    )
    assert np.allclose(
        forecast.mean.to_numpy(), forecast_without_target.mean.to_numpy(), atol=1e-12
    )
    assert np.allclose(
        forecast.lower.to_numpy(), forecast_without_target.lower.to_numpy(), atol=1e-12
    )
    assert np.allclose(
        forecast.upper.to_numpy(), forecast_without_target.upper.to_numpy(), atol=1e-12
    )


def test_gbdt_forecast_validates_inputs_and_feature_coverage():
    prices, fundamentals, target_day = make_world(history_days=45, extra_days=1)
    target_hours = berlin_day_hours(target_day)

    with pytest.raises(ValueError, match="confidence"):
        gbdt_forecast(prices, fundamentals, target_hours, confidence=0.0, params=FAST_PARAMS)
    with pytest.raises(ValueError, match="confidence"):
        gbdt_forecast(prices, fundamentals, target_hours, confidence=1.0, params=FAST_PARAMS)
    with pytest.raises(ValueError, match="target_hours"):
        gbdt_forecast(
            prices, fundamentals, pd.DatetimeIndex([], tz="Europe/Berlin"), params=FAST_PARAMS
        )

    partial_fundamentals = fundamentals.loc[fundamentals.index < target_hours[0]]
    with pytest.raises(ValueError, match="features do not cover"):
        gbdt_forecast(prices, partial_fundamentals, target_hours, params=FAST_PARAMS)

    short_prices, short_fundamentals, short_target = make_world(history_days=15, extra_days=1)
    with pytest.raises(ValueError, match="not enough training rows"):
        gbdt_forecast(
            short_prices,
            short_fundamentals,
            berlin_day_hours(short_target),
            params=FAST_PARAMS,
        )


def test_gbdt_forecast_applies_additive_conformal_band_calibration():
    prices, fundamentals, target_day = make_world(history_days=45, extra_days=1)
    target_hours = berlin_day_hours(target_day)

    base = gbdt_forecast(prices, fundamentals, target_hours, params=FAST_PARAMS)
    raw_half = (base.upper - base.lower) / 2.0 / BAND_WIDEN
    calibrated = gbdt_forecast(
        prices, fundamentals, target_hours, params=FAST_PARAMS, band_calibration=(1.0, 2.0)
    )

    assert np.allclose(calibrated.mean, base.mean)
    assert np.allclose(
        (calibrated.upper - calibrated.lower) / 2.0,
        np.maximum(raw_half, 1.0) + 2.0,
    )
    assert np.allclose(calibrated.lower + calibrated.upper, 2.0 * calibrated.mean)
    with pytest.raises(ValueError, match="non-negative"):
        gbdt_forecast(
            prices,
            fundamentals,
            target_hours,
            params=FAST_PARAMS,
            band_calibration=(-1.0, 2.0),
        )


def test_gbdt_backtest_report_returns_score_and_conformal_calibration():
    prices, fundamentals, _ = make_world(history_days=45, extra_days=1)

    report = gbdt_backtest_report(prices, fundamentals, folds=2, params=FAST_PARAMS)

    assert isinstance(report.score, ModelScore)
    assert report.score.model == GBDT_MODEL
    assert report.calibration_hours == 48
    assert report.calibration is not None
    floor, offset = report.calibration
    assert floor >= 0.5 and offset >= 0.0
    last_day = max(prices.index.date)
    skipped = gbdt_backtest_report(
        prices,
        fundamentals,
        folds=2,
        params=FAST_PARAMS,
        calibration_skip_day=last_day,
    )
    assert skipped.score == report.score
    assert skipped.calibration_hours == 24
    assert skipped.calibration is not None


def test_gbdt_backtest_score_reports_pooled_rmse_and_validates_folds():
    prices, fundamentals, _ = make_world(history_days=45, extra_days=1)
    last_day = max(prices.index.date)
    last_hours = berlin_day_hours(last_day)
    train = prices.loc[prices.index < last_hours[0]]

    score = gbdt_backtest_score(prices, fundamentals, folds=1, params=FAST_PARAMS)

    assert isinstance(score, ModelScore)
    assert score.model == GBDT_MODEL
    forecast = gbdt_forecast(train, fundamentals, last_hours, params=FAST_PARAMS)
    errors = forecast.mean.to_numpy() - prices.loc[last_hours].to_numpy()
    assert score.rmse_ct_kwh == pytest.approx(float(np.sqrt(np.mean(errors**2))))

    with pytest.raises(ValueError, match="folds"):
        gbdt_backtest_score(prices, fundamentals, folds=0, params=FAST_PARAMS)
    with pytest.raises(ValueError, match="not enough complete days"):
        gbdt_backtest_score(
            prices,
            fundamentals,
            folds=len(pd.unique(prices.index.date)),
            params=FAST_PARAMS,
        )
