"""Gradient-boosted tree forecast on calendar, lagged prices and day-ahead fundamentals.

Features for a target hour only use prices strictly before the target day
(lags and rolling day statistics) and the day-ahead load/wind/solar forecasts
for that hour, which are known before the day-ahead auction.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from .config import DEFAULT_TIMEZONE
from .model import Forecast, ModelScore
from .prices import berlin_day_hours, complete_days

GBDT_MODEL = "GBDT"
FUNDAMENTAL_COLUMNS = ("solar_gw", "wind_onshore_gw", "wind_offshore_gw", "load_gw")
CALENDAR_COLUMNS = ["hour", "dow_sin", "dow_cos", "is_weekend", "month_sin", "month_cos"]
LAG_COLUMNS = [
    "lag1d",
    "lag2d",
    "lag7d",
    "lag14d",
    "mean_1d",
    "mean_3d",
    "mean_7d",
    "mean_14d",
    "std_7d",
    "delta_1d_3d",
    "delta_1d_7d",
]
FUNDAMENTAL_FEATURES = [
    "load_gw",
    "solar_gw",
    "wind_onshore_gw",
    "wind_offshore_gw",
    "wind_total_gw",
    "residual_load_gw",
]
# Prior-day price context: volatility, range, negative hours, 28-day level.
# Validated on the 28-fold benchmark (5.278 -> 5.170) and 62 earlier held-out
# days (3.636 -> 3.399, better on 40/62 days).
PRICE_CONTEXT_COLUMNS = [
    "std_1d",
    "std_7d_mean",
    "std_14d_mean",
    "max_1d",
    "min_1d",
    "neg_1d",
    "range_1d",
    "mean_28d",
]
FEATURE_COLUMNS = CALENDAR_COLUMNS + LAG_COLUMNS + PRICE_CONTEXT_COLUMNS + FUNDAMENTAL_FEATURES
MIN_TRAIN_HOURS = 24 * 14

DEFAULT_GBDT_PARAMS = {
    "max_iter": 350,
    "learning_rate": 0.06,
    "max_leaf_nodes": 31,
    "min_samples_leaf": 20,
    "l2_regularization": 1.0,
    "early_stopping": False,
    "random_state": 0,
}
DEFAULT_MAX_TRAIN_DAYS: int | None = None
# Fallback fixed calibration when no rolling backtest residuals are available:
# the raw 2.5/97.5 quantile models under-cover (80.4% raw on the base GBDT,
# 88.8% on the final price-context model) and are off-centre. Centring their
# average half-width on the mean and widening by 1.35 lifts coverage to
# 95.4% on the base GBDT and 96.1% on the final model (mean width 14.43 ct/kWh).
BAND_WIDEN = 1.35
# Rolling additive conformal calibration (conformalized quantile regression):
# on the final model over 28 folds, calibrating an additive offset on the
# previous 14 out-of-sample days reached 95.8% coverage at 14.06 ct/kWh mean
# width (vs 14.43 fixed; 25/28 days >= 90% covered).
CONFORMAL_WINDOW_FOLDS = 14
CONFORMAL_FLOOR_FRACTION = 0.5


def _hist_model(
    params: dict[str, Any] | None = None, **overrides: Any
) -> HistGradientBoostingRegressor:
    kwargs = dict(DEFAULT_GBDT_PARAMS)
    if params:
        kwargs.update(params)
    kwargs.update(overrides)
    return HistGradientBoostingRegressor(**kwargs)


def build_feature_frame(
    prices: pd.Series,
    fundamentals: pd.DataFrame,
    extra_hours: pd.DatetimeIndex | None = None,
    *,
    timezone: str = DEFAULT_TIMEZONE,
) -> pd.DataFrame:
    """One row per hour with target ``y`` and all ``FEATURE_COLUMNS``.

    ``extra_hours`` (future target hours) extend the hourly index; their ``y`` is NaN.
    """
    missing = [column for column in FUNDAMENTAL_COLUMNS if column not in fundamentals.columns]
    if missing:
        raise ValueError(f"fundamentals missing column(s): {', '.join(missing)}")
    if prices.empty:
        raise ValueError("prices must not be empty")
    start, end = prices.index[0], prices.index[-1]
    if extra_hours is not None and len(extra_hours):
        start = min(start, extra_hours[0])
        end = max(end, extra_hours[-1])
    index = pd.date_range(start=start, end=end, freq="1h")
    local_index = index.tz_convert(timezone) if index.tz is not None else index
    y = prices.reindex(index)

    frame = pd.DataFrame(index=index)
    frame["y"] = y
    hour = local_index.hour.to_numpy(dtype=float)
    dow = local_index.day_of_week.to_numpy(dtype=float)
    month = local_index.month.to_numpy(dtype=float)
    frame["hour"] = hour
    frame["dow_sin"] = np.sin(2 * np.pi * dow / 7.0)
    frame["dow_cos"] = np.cos(2 * np.pi * dow / 7.0)
    frame["is_weekend"] = (dow >= 5).astype(float)
    frame["month_sin"] = np.sin(2 * np.pi * month / 12.0)
    frame["month_cos"] = np.cos(2 * np.pi * month / 12.0)

    hours = index.hour.to_numpy()
    price_by = {
        (ts.date(), ts.hour): float(value) for ts, value in prices.items() if pd.notna(value)
    }
    dates = index.date
    for name, lag_days in (("lag1d", 1), ("lag2d", 2), ("lag7d", 7), ("lag14d", 14)):
        frame[name] = [
            price_by.get((day - timedelta(days=lag_days), int(hour)), np.nan)
            for day, hour in zip(dates, hours, strict=False)
        ]

    daily_mean = prices.groupby(prices.index.normalize()).mean()
    daily_std = prices.groupby(prices.index.normalize()).std()
    daily_max = prices.groupby(prices.index.normalize()).max()
    daily_min = prices.groupby(prices.index.normalize()).min()
    daily_neg = (prices < 0).astype(float).groupby(prices.index.normalize()).sum()
    daily_mean28 = daily_mean.rolling(28, min_periods=14).mean()
    mean_by_date = {ts.date(): float(value) for ts, value in daily_mean.items()}
    std_by_date = {ts.date(): float(value) for ts, value in daily_std.items()}
    max_by_date = {ts.date(): float(value) for ts, value in daily_max.items()}
    min_by_date = {ts.date(): float(value) for ts, value in daily_min.items()}
    neg_by_date = {ts.date(): float(value) for ts, value in daily_neg.items()}
    mean28_by_date = {
        ts.date(): float(value) for ts, value in daily_mean28.items() if pd.notna(value)
    }

    stats: dict = {}
    context: dict = {}
    for day in dict.fromkeys(index.date):
        means = [mean_by_date.get(day - timedelta(days=k), np.nan) for k in range(1, 15)]
        stds7 = [std_by_date.get(day - timedelta(days=k), np.nan) for k in range(1, 8)]
        stds14 = [std_by_date.get(day - timedelta(days=k), np.nan) for k in range(1, 15)]
        m1 = means[0]
        m3 = float(np.mean(means[:3])) if np.isfinite(means[:3]).all() else np.nan
        m7 = float(np.mean(means[:7])) if np.isfinite(means[:7]).all() else np.nan
        m14 = float(np.mean(means)) if np.isfinite(means).all() else np.nan
        s7 = float(np.std(stds7)) if np.isfinite(stds7).all() else np.nan
        stats[day] = (
            m1,
            m3,
            m7,
            m14,
            s7,
            m1 - m3 if np.isfinite(m3) else np.nan,
            m1 - m7 if np.isfinite(m7) else np.nan,
        )
        prev_max = max_by_date.get(day - timedelta(days=1), np.nan)
        prev_min = min_by_date.get(day - timedelta(days=1), np.nan)
        context[day] = (
            std_by_date.get(day - timedelta(days=1), np.nan),
            float(np.mean(stds7)) if np.isfinite(stds7).all() else np.nan,
            float(np.mean(stds14)) if np.isfinite(stds14).all() else np.nan,
            prev_max,
            prev_min,
            neg_by_date.get(day - timedelta(days=1), np.nan),
            prev_max - prev_min if np.isfinite(prev_max) and np.isfinite(prev_min) else np.nan,
            mean28_by_date.get(day - timedelta(days=1), np.nan),
        )
    stats_array = np.array(
        [stats.get(day, (np.nan,) * 7) for day in index.date],
        dtype=float,
    )
    stat_columns = [
        "mean_1d",
        "mean_3d",
        "mean_7d",
        "mean_14d",
        "std_7d",
        "delta_1d_3d",
        "delta_1d_7d",
    ]
    for position, name in enumerate(stat_columns):
        frame[name] = stats_array[:, position]
    context_array = np.array(
        [context.get(day, (np.nan,) * len(PRICE_CONTEXT_COLUMNS)) for day in index.date],
        dtype=float,
    )
    for position, name in enumerate(PRICE_CONTEXT_COLUMNS):
        frame[name] = context_array[:, position]
    frame["mean_28d"] = frame["mean_28d"].fillna(frame["mean_14d"])

    for name in ("lag1d", "lag2d", "lag7d", "lag14d"):
        frame[name] = frame[name].fillna(frame["mean_1d"]).fillna(frame["mean_3d"])

    joined = fundamentals.reindex(index)
    for column in FUNDAMENTAL_COLUMNS:
        frame[column] = joined[column].astype(float)
    frame["wind_total_gw"] = frame["wind_onshore_gw"] + frame["wind_offshore_gw"]
    frame["residual_load_gw"] = frame["load_gw"] - frame["solar_gw"] - frame["wind_total_gw"]
    return frame


def _fit_predictions(
    prices: pd.Series,
    fundamentals: pd.DataFrame,
    target_hours: pd.DatetimeIndex,
    *,
    confidence: float,
    max_train_days: int | None,
    params: dict | None,
    feature_columns: list[str] | None,
    timezone: str = DEFAULT_TIMEZONE,
) -> tuple[pd.DatetimeIndex, np.ndarray, np.ndarray]:
    """Fit mean and quantile models; return target index, mean and raw centred half-width."""
    if not (0.0 < confidence < 1.0):
        raise ValueError("confidence must be between 0 and 1")
    if len(target_hours) == 0:
        raise ValueError("target_hours must not be empty")
    columns = list(feature_columns) if feature_columns is not None else list(FEATURE_COLUMNS)
    target_hours = pd.DatetimeIndex(target_hours)
    frame = build_feature_frame(prices, fundamentals, target_hours, timezone=timezone)
    target = frame.reindex(target_hours)
    if target[columns].isna().any().any():
        raise ValueError("features do not cover the forecast hours")

    train = frame.loc[frame.index < target_hours[0]].dropna(subset=["y"] + columns)
    if max_train_days is not None:
        first = target_hours[0].date() - timedelta(days=max_train_days)
        cutoff = pd.Timestamp(first.isoformat(), tz=timezone)
        train = train.loc[train.index >= cutoff]
    if len(train) < MIN_TRAIN_HOURS:
        raise ValueError("not enough training rows for the GBDT forecast")

    x_train = train[columns].to_numpy(dtype=float)
    y_train = train["y"].to_numpy(dtype=float)
    x_target = target[columns].to_numpy(dtype=float)

    mean_model = _hist_model(params).fit(x_train, y_train)
    mean = mean_model.predict(x_target)
    alpha = (1.0 - confidence) / 2.0
    lower_model = _hist_model(params, loss="quantile", quantile=alpha).fit(x_train, y_train)
    upper_model = _hist_model(params, loss="quantile", quantile=1.0 - alpha).fit(x_train, y_train)
    raw_half = np.maximum(
        (upper_model.predict(x_target) - lower_model.predict(x_target)) / 2.0, 0.0
    )
    return target_hours, np.asarray(mean, dtype=float), raw_half


def gbdt_forecast(
    prices: pd.Series,
    fundamentals: pd.DataFrame,
    target_hours: pd.DatetimeIndex,
    *,
    confidence: float = 0.95,
    max_train_days: int | None = DEFAULT_MAX_TRAIN_DAYS,
    params: dict | None = None,
    feature_columns: list[str] | None = None,
    band_calibration: tuple[float, float] | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> Forecast:
    """Fit three boosted-tree models (mean + quantile band) and forecast ``target_hours``.

    Without ``band_calibration`` the centred quantile half-width is multiplied by
    ``BAND_WIDEN``. With ``(floor, offset)`` from the rolling backtest, the half-width
    is ``max(raw_half, floor) + offset`` (additive conformalized quantile regression).
    """
    if band_calibration is not None:
        floor, offset = band_calibration
        if floor < 0.0 or offset < 0.0:
            raise ValueError("band calibration values must be non-negative")
    target_hours, mean, raw_half = _fit_predictions(
        prices,
        fundamentals,
        target_hours,
        confidence=confidence,
        max_train_days=max_train_days,
        params=params,
        feature_columns=feature_columns,
        timezone=timezone,
    )
    if band_calibration is None:
        half = raw_half * BAND_WIDEN
    else:
        floor, offset = band_calibration
        half = np.maximum(raw_half, floor) + offset
    lower = mean - half
    upper = mean + half

    return Forecast(
        mean=pd.Series(mean, index=target_hours, name="mean"),
        lower=pd.Series(lower, index=target_hours, name="lower"),
        upper=pd.Series(upper, index=target_hours, name="upper"),
    )


@dataclass(frozen=True)
class GBDTBacktest:
    """Pooled GBDT backtest score and its out-of-sample conformal band calibration."""

    score: ModelScore
    calibration: tuple[float, float] | None
    calibration_hours: int


def gbdt_backtest_report(
    prices: pd.Series,
    fundamentals: pd.DataFrame,
    *,
    folds: int,
    confidence: float = 0.95,
    max_train_days: int | None = DEFAULT_MAX_TRAIN_DAYS,
    params: dict | None = None,
    feature_columns: list[str] | None = None,
    calibration_skip_day: date | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> GBDTBacktest:
    """Pooled RMSE over the last ``folds`` complete days plus additive CQR calibration.

    Calibration scores (``|error| - max(raw_half, floor)``) come from the out-of-sample
    backtest folds; ``calibration_skip_day`` excludes the forecast day itself when its
    published prices are already part of the backtest (post-auction run).
    """
    if folds < 1:
        raise ValueError("folds must be a positive integer")
    days = complete_days(prices, timezone)
    if len(days) < folds + 1:
        raise ValueError("not enough complete days for the GBDT backtest")
    squared: list[np.ndarray] = []
    abs_errors: list[np.ndarray] = []
    raw_halves: list[np.ndarray] = []
    for day in days[-folds:]:
        target_hours = berlin_day_hours(day, timezone)
        actual = prices.reindex(target_hours).to_numpy(dtype=float)
        if np.isnan(actual).any():
            raise ValueError(f"missing published values for backtest day {day.isoformat()}")
        train_prices = prices.loc[prices.index < target_hours[0]]
        target_hours, mean, raw_half = _fit_predictions(
            train_prices,
            fundamentals,
            target_hours,
            confidence=confidence,
            max_train_days=max_train_days,
            params=params,
            feature_columns=feature_columns,
            timezone=timezone,
        )
        error = mean - actual
        squared.append(error**2)
        if calibration_skip_day is None or day != calibration_skip_day:
            abs_errors.append(np.abs(error))
            raw_halves.append(raw_half)
    rmse = float(np.sqrt(np.mean(np.concatenate(squared))))
    score = ModelScore(model=GBDT_MODEL, rmse_ct_kwh=rmse)

    calibration: tuple[float, float] | None = None
    hours = 0
    if abs_errors:
        abs_all = np.concatenate(abs_errors)
        half_all = np.concatenate(raw_halves)
        hours = int(len(abs_all))
        if hours >= 24:
            floor = max(0.5, CONFORMAL_FLOOR_FRACTION * float(np.median(half_all)))
            scores = abs_all - np.maximum(half_all, floor)
            rank = int(np.ceil((hours + 1) * confidence))
            if rank <= hours:
                offset = max(float(np.sort(scores)[rank - 1]), 0.0)
                calibration = (float(floor), float(offset))
    return GBDTBacktest(score=score, calibration=calibration, calibration_hours=hours)


def gbdt_backtest_score(
    prices: pd.Series,
    fundamentals: pd.DataFrame,
    *,
    folds: int,
    confidence: float = 0.95,
    max_train_days: int | None = DEFAULT_MAX_TRAIN_DAYS,
    params: dict | None = None,
    feature_columns: list[str] | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> ModelScore:
    """Pooled RMSE of the GBDT forecast over the last ``folds`` complete days."""
    return gbdt_backtest_report(
        prices,
        fundamentals,
        folds=folds,
        confidence=confidence,
        max_train_days=max_train_days,
        params=params,
        feature_columns=feature_columns,
        timezone=timezone,
    ).score
