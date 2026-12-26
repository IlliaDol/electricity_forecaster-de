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
    ConformalCalibration,
    GBDTDataError,
    apply_band,
    build_feature_frame,
    calibrate_band,
    gbdt_backtest_report,
    gbdt_forecast,
    gbdt_raw_predictions,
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
    assert prior_key in rolling28.index
    assert frame.loc[probe, "mean_28d"] == pytest.approx(float(rolling28.loc[prior_key]))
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


def test_build_feature_frame_vectorized_dst_and_gaps_match_reference():
    start_day = date(2026, 10, 15)
    all_days = [start_day + timedelta(days=offset) for offset in range(20)]
    index = pd.DatetimeIndex(np.concatenate([berlin_day_hours(day).to_numpy() for day in all_days]))
    hours = index.hour.to_numpy(dtype=float)
    prices = pd.Series(
        60.0 + 10.0 * np.sin(2 * np.pi * (hours - 7.0) / 24.0),
        index=index,
        name="ct_kwh",
    )
    funds = pd.DataFrame(
        {
            "solar_gw": 1.0,
            "wind_onshore_gw": 2.0,
            "wind_offshore_gw": 0.5,
            "load_gw": 40.0,
        },
        index=index,
    )
    missing_day = date(2026, 10, 20)
    prices = prices.loc[prices.index.date != missing_day]

    frame = build_feature_frame(prices, funds)

    probe = pd.Timestamp("2026-10-26 12:00", tz="Europe/Berlin")
    prev = pd.Timestamp("2026-10-25 12:00", tz="Europe/Berlin")
    assert frame.loc[probe, "lag1d"] == pytest.approx(float(prices.loc[prev]))
    fallback_probe = pd.Timestamp("2026-10-26 02:00", tz="Europe/Berlin")
    fallback_prev = pd.Timestamp("2026-10-25 01:00", tz="UTC").tz_convert("Europe/Berlin")
    expected_last = float(prices.loc[fallback_prev])
    assert frame.loc[fallback_probe, "lag1d"] == pytest.approx(expected_last)
    after_gap = pd.Timestamp("2026-10-22 12:00", tz="Europe/Berlin")
    assert np.isnan(frame.loc[after_gap, "std_7d"])
    assert np.isnan(frame.loc[after_gap, "std_7d_mean"])
    assert frame.loc[probe, "hour"] == 12.0
    assert np.isfinite(frame.loc[probe, "wind_total_gw"])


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
    lower_width = (forecast.mean - forecast.lower).to_numpy()
    upper_width = (forecast.upper - forecast.mean).to_numpy()
    assert np.all(lower_width >= 0.0)
    assert np.all(upper_width >= 0.0)
    assert not np.allclose(lower_width, upper_width)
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


def test_gbdt_forecast_preserves_separate_raw_quantiles_and_widens_fallback():
    prices, fundamentals, target_day = make_world(history_days=45, extra_days=1)
    target_hours = berlin_day_hours(target_day)

    target, mean, lower_raw, upper_raw = gbdt_raw_predictions(
        prices, fundamentals, target_hours, params=FAST_PARAMS
    )
    forecast = gbdt_forecast(prices, fundamentals, target_hours, params=FAST_PARAMS)

    expected_lower = mean - np.maximum(mean - lower_raw, 0.0) * BAND_WIDEN
    expected_upper = mean + np.maximum(upper_raw - mean, 0.0) * BAND_WIDEN
    assert target.equals(target_hours)
    assert np.allclose(forecast.lower.to_numpy(), expected_lower)
    assert np.allclose(forecast.upper.to_numpy(), expected_upper)
    assert not np.allclose(lower_raw, upper_raw)


def test_gbdt_forecast_applies_asymmetric_conformal_band_calibration():
    prices, fundamentals, target_day = make_world(history_days=45, extra_days=1)
    target_hours = berlin_day_hours(target_day)
    _, mean, lower_raw, upper_raw = gbdt_raw_predictions(
        prices, fundamentals, target_hours, params=FAST_PARAMS
    )
    calibration = ConformalCalibration(lower_offset=1.0, upper_offset=2.5)

    calibrated = gbdt_forecast(
        prices,
        fundamentals,
        target_hours,
        params=FAST_PARAMS,
        band_calibration=calibration,
    )

    expected_lower = np.minimum(lower_raw, mean) - calibration.lower_offset
    expected_upper = np.maximum(upper_raw, mean) + calibration.upper_offset
    assert np.allclose(calibrated.lower.to_numpy(), expected_lower)
    assert np.allclose(calibrated.upper.to_numpy(), expected_upper)
    assert (calibrated.lower <= calibrated.mean).all()
    assert (calibrated.mean <= calibrated.upper).all()
    assert not np.allclose(calibrated.mean - calibrated.lower, calibrated.upper - calibrated.mean)
    with pytest.raises(ValueError, match="non-negative"):
        ConformalCalibration(lower_offset=-1.0, upper_offset=2.0)
    with pytest.raises(ValueError, match="non-negative"):
        ConformalCalibration(lower_offset=1.0, upper_offset=-2.0)


def test_apply_band_keeps_lower_le_mean_le_upper():
    mean = np.array([10.0, 20.0])
    lower_raw = np.array([15.0, 18.0])
    upper_raw = np.array([8.0, 25.0])
    calibration = ConformalCalibration(lower_offset=0.5, upper_offset=1.5)

    lower, upper = apply_band(mean, lower_raw, upper_raw, calibration=calibration)

    assert np.all(lower <= mean)
    assert np.all(mean <= upper)
    assert np.allclose(lower, np.minimum(lower_raw, mean) - 0.5)
    assert np.allclose(upper, np.maximum(upper_raw, mean) + 1.5)


def test_calibrate_band_asymmetric_offsets_are_separate_and_cover():
    count = 100
    actual = np.arange(count, dtype=float)
    lower_raw = actual - np.linspace(-1.0, 3.0, count)
    upper_raw = actual - np.linspace(5.0, -4.0, count)
    lower_scores = lower_raw - actual
    upper_scores = actual - upper_raw

    calibration = calibrate_band(lower_scores, upper_scores, confidence=0.95)
    symmetric = calibrate_band(lower_scores, upper_scores, confidence=0.95, mode="symmetric")

    assert calibration is not None
    assert calibration.lower_offset >= 0.0
    assert calibration.upper_offset >= 0.0
    assert calibration.lower_offset != calibration.upper_offset
    lower = lower_raw - calibration.lower_offset
    upper = upper_raw + calibration.upper_offset
    coverage = float(np.mean((actual >= lower) & (actual <= upper)))
    assert coverage >= 0.95
    assert symmetric is not None
    assert symmetric.lower_offset == symmetric.upper_offset
    assert calibrate_band(lower_scores[:24], upper_scores[:24], confidence=0.95) is None
    with pytest.raises(ValueError, match="confidence"):
        calibrate_band(lower_scores, upper_scores, confidence=1.0)
    with pytest.raises(ValueError, match="unknown calibration mode"):
        calibrate_band(lower_scores, upper_scores, mode="other")


def test_gbdt_backtest_report_returns_score_and_conformal_calibration():
    prices, fundamentals, _ = make_world(history_days=45, extra_days=1)

    report = gbdt_backtest_report(prices, fundamentals, folds=2, params=FAST_PARAMS)

    assert isinstance(report.score, ModelScore)
    assert report.score.model == GBDT_MODEL
    assert report.score.mae_ct_kwh >= 0.0
    assert report.score.pinball_loss_ct_kwh is not None
    assert report.score.coverage_95 is not None
    assert report.score.mean_width_ct_kwh is not None
    assert report.calibration_hours == 48
    assert report.skipped_folds == 0
    assert isinstance(report.calibration, ConformalCalibration)
    assert report.calibration.lower_offset >= 0.0
    assert report.calibration.upper_offset >= 0.0
    last_day = max(prices.index.date)
    skipped = gbdt_backtest_report(
        prices,
        fundamentals,
        folds=2,
        params=FAST_PARAMS,
        calibration_skip_day=last_day,
    )
    assert skipped.score.rmse_ct_kwh == report.score.rmse_ct_kwh
    assert skipped.calibration_hours == 24
    assert skipped.calibration is None


def test_gbdt_backtest_report_skips_folds_without_target_features():
    prices, fundamentals, _ = make_world(history_days=45, extra_days=1)
    last_day = max(prices.index.date)
    last_start = berlin_day_hours(last_day)[0]
    partial = fundamentals.loc[fundamentals.index < last_start]

    report = gbdt_backtest_report(prices, partial, folds=2, params=FAST_PARAMS)

    assert report.score.model == GBDT_MODEL
    assert np.isfinite(report.score.rmse_ct_kwh)
    assert report.skipped_folds == 1
    assert report.calibration_hours == 24
    assert report.calibration is None


def test_gbdt_backtest_report_scores_pooled_rmse_and_validates_folds():
    prices, fundamentals, _ = make_world(history_days=45, extra_days=1)
    last_day = max(prices.index.date)
    last_hours = berlin_day_hours(last_day)
    train = prices.loc[prices.index < last_hours[0]]

    score = gbdt_backtest_report(prices, fundamentals, folds=1, params=FAST_PARAMS).score

    assert isinstance(score, ModelScore)
    assert score.model == GBDT_MODEL
    assert score.mae_ct_kwh >= 0.0
    assert score.pinball_loss_ct_kwh is not None
    assert score.coverage_95 is not None
    assert score.mean_width_ct_kwh is not None
    forecast = gbdt_forecast(train, fundamentals, last_hours, params=FAST_PARAMS)
    errors = forecast.mean.to_numpy() - prices.loc[last_hours].to_numpy()
    assert score.rmse_ct_kwh == pytest.approx(float(np.sqrt(np.mean(errors**2))))

    with pytest.raises(ValueError, match="folds"):
        gbdt_backtest_report(prices, fundamentals, folds=0, params=FAST_PARAMS)
    with pytest.raises(ValueError, match="not enough complete days"):
        gbdt_backtest_report(
            prices,
            fundamentals,
            folds=len(pd.unique(prices.index.date)),
            params=FAST_PARAMS,
        )


def test_gbdt_backtest_report_requires_training_window_and_surfaces_param_errors():
    short_prices, short_fundamentals, _ = make_world(history_days=10, extra_days=0)
    with pytest.raises(ValueError, match="not enough complete days"):
        gbdt_backtest_report(short_prices, short_fundamentals, folds=1, params=FAST_PARAMS)

    prices, fundamentals, _ = make_world(history_days=45, extra_days=1)
    with pytest.raises(ValueError):
        gbdt_backtest_report(prices, fundamentals, folds=1, params={"max_iter": -1})


def test_gbdt_data_errors_are_specific_value_errors():
    assert issubclass(GBDTDataError, ValueError)
