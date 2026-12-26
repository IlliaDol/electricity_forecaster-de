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
from .model import Forecast, ModelScore, score_predictions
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

DEFAULT_GBDT_PARAMS: dict[str, Any] = {
    "max_iter": 350,
    "learning_rate": 0.06,
    "max_leaf_nodes": 31,
    "min_samples_leaf": 20,
    "l2_regularization": 1.0,
    "early_stopping": False,
    "random_state": 0,
}
DEFAULT_MAX_TRAIN_DAYS: int | None = None
# Fixed fallback widening when calibration residuals are insufficient.
BAND_WIDEN = 1.35
CONFORMAL_WINDOW_FOLDS = 14
MIN_CALIBRATION_HOURS = 24


@dataclass(frozen=True)
class ConformalCalibration:
    """Asymmetric additive conformal offsets for lower and upper bounds."""

    lower_offset: float
    upper_offset: float

    def __post_init__(self) -> None:
        if self.lower_offset < 0.0 or self.upper_offset < 0.0:
            raise ValueError("conformal offsets must be non-negative")


def _finite_sample_quantile(scores: np.ndarray, level: float) -> float | None:
    """Finite-sample conformal quantile; None when the rank exceeds the sample."""
    count = len(scores)
    if count == 0:
        return None
    rank = int(np.ceil((count + 1) * level))
    if rank > count:
        return None
    ordered = np.sort(scores)
    return max(float(ordered[rank - 1]), 0.0)


def calibrate_band(
    lower_scores: np.ndarray,
    upper_scores: np.ndarray,
    *,
    confidence: float = 0.95,
    mode: str = "asymmetric",
) -> ConformalCalibration | None:
    """Calibrate separate (or symmetric) additive CQR offsets from signed scores.

    ``lower_scores`` are ``lower_raw - actual`` and ``upper_scores`` are
    ``actual - upper_raw``; coverage level per one-sided bound is
    ``(1 + confidence) / 2`` for asymmetric calibration. Symmetric CQR is kept
    only for benchmark comparison.
    """
    if not (0.0 < confidence < 1.0):
        raise ValueError("confidence must be between 0 and 1")
    if mode not in ("asymmetric", "symmetric"):
        raise ValueError(f"unknown calibration mode: {mode!r}")
    lower = np.asarray(lower_scores, dtype=float)
    upper = np.asarray(upper_scores, dtype=float)
    if len(lower) != len(upper):
        raise ValueError("lower and upper calibration scores must have equal length")
    if len(lower) < MIN_CALIBRATION_HOURS:
        return None
    if mode == "symmetric":
        offset = _finite_sample_quantile(np.maximum(lower, upper), confidence)
        if offset is None:
            return None
        return ConformalCalibration(lower_offset=offset, upper_offset=offset)
    level = (1.0 + confidence) / 2.0
    lower_offset = _finite_sample_quantile(lower, level)
    upper_offset = _finite_sample_quantile(upper, level)
    if lower_offset is None or upper_offset is None:
        return None
    return ConformalCalibration(lower_offset=lower_offset, upper_offset=upper_offset)


def _hist_model(
    params: dict[str, Any] | None = None, **overrides: Any
) -> HistGradientBoostingRegressor:
    kwargs = dict(DEFAULT_GBDT_PARAMS)
    if params:
        kwargs.update(params)
    kwargs.update(overrides)
    return HistGradientBoostingRegressor(**kwargs)


def _local_frame(index: pd.DatetimeIndex, timezone: str) -> pd.DatetimeIndex:
    if index.tz is not None:
        return index.tz_convert(timezone)
    return index


def _credit_lag_matrix(
    series: pd.Series,
    day_index: pd.DatetimeIndex,
    max_lag: int,
) -> pd.DataFrame:
    reindexed = series.reindex(day_index)
    return pd.DataFrame(
        {lag: reindexed.shift(lag) for lag in range(1, max_lag + 1)},
        index=day_index,
    )


def _all_finite_mean(frame: pd.DataFrame) -> pd.Series:
    return frame.mean(axis=1).where(frame.notna().all(axis=1))


def _all_finite_std(frame: pd.DataFrame) -> pd.Series:
    return frame.std(axis=1, ddof=0).where(frame.notna().all(axis=1))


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
    local_index = _local_frame(index, timezone)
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

    # Vectorized same-calendar-hour lags keyed by local (date, hour).
    valid = prices.loc[prices.notna()]
    valid_local_index = _local_frame(valid.index, timezone)
    valid_dates = valid_local_index.normalize()
    if valid_dates.tz is not None:
        valid_dates = valid_dates.tz_localize(None)
    price_keys = pd.MultiIndex.from_arrays(
        [valid_dates, valid_local_index.hour], names=["date", "hour"]
    )
    price_by_key = pd.Series(valid.to_numpy(dtype=float), index=price_keys)
    price_by_key = price_by_key.loc[~price_by_key.index.duplicated(keep="last")]
    local_dates = local_index.normalize()
    if local_dates.tz is not None:
        local_dates = local_dates.tz_localize(None)
    row_hours = local_index.hour
    for name, lag_days in (("lag1d", 1), ("lag2d", 2), ("lag7d", 7), ("lag14d", 14)):
        target_keys = pd.MultiIndex.from_arrays(
            [local_dates - pd.Timedelta(days=lag_days), row_hours],
            names=["date", "hour"],
        )
        frame[name] = price_by_key.reindex(target_keys).to_numpy(dtype=float)

    # Vectorized daily statistics and rolling day context.
    full_local_index = _local_frame(prices.index, timezone)
    local_prices = pd.Series(prices.to_numpy(dtype=float), index=full_local_index)
    local_dates_all = full_local_index.normalize()
    if local_dates_all.tz is not None:
        local_dates_all = local_dates_all.tz_localize(None)
    grouped_dates = local_dates_all
    daily_mean = local_prices.groupby(grouped_dates).mean()
    daily_std = local_prices.groupby(grouped_dates).std()
    daily_max = local_prices.groupby(grouped_dates).max()
    daily_min = local_prices.groupby(grouped_dates).min()
    daily_neg = (local_prices < 0).astype(float).groupby(grouped_dates).sum()
    daily_mean28 = daily_mean.rolling(28, min_periods=14).mean()

    day_index = pd.date_range(local_dates[0], local_dates[-1], freq="D")
    mean_lags = _credit_lag_matrix(daily_mean, day_index, 14)
    std_lags = _credit_lag_matrix(daily_std, day_index, 14)
    max_lags = _credit_lag_matrix(daily_max, day_index, 1)
    min_lags = _credit_lag_matrix(daily_min, day_index, 1)
    neg_lags = _credit_lag_matrix(daily_neg, day_index, 1)
    mean28_lags = _credit_lag_matrix(daily_mean28, day_index, 1)

    mean_1d = mean_lags[1]
    mean_3d = _all_finite_mean(mean_lags[[1, 2, 3]])
    mean_7d = _all_finite_mean(mean_lags[[1, 2, 3, 4, 5, 6, 7]])
    mean_14d = _all_finite_mean(mean_lags[list(range(1, 15))])
    std_1d = std_lags[1]
    std_7d = _all_finite_std(std_lags[[1, 2, 3, 4, 5, 6, 7]])
    std_7d_mean = _all_finite_mean(std_lags[[1, 2, 3, 4, 5, 6, 7]])
    std_14d_mean = _all_finite_mean(std_lags[list(range(1, 15))])
    max_1d = max_lags[1]
    min_1d = min_lags[1]
    range_1d = max_1d - min_1d
    daily_features = pd.DataFrame(
        {
            "mean_1d": mean_1d,
            "mean_3d": mean_3d,
            "mean_7d": mean_7d,
            "mean_14d": mean_14d,
            "std_7d": std_7d,
            "delta_1d_3d": mean_1d - mean_3d,
            "delta_1d_7d": mean_1d - mean_7d,
            "std_1d": std_1d,
            "std_7d_mean": std_7d_mean,
            "std_14d_mean": std_14d_mean,
            "max_1d": max_1d,
            "min_1d": min_1d,
            "neg_1d": neg_lags[1],
            "range_1d": range_1d,
            "mean_28d": mean28_lags[1],
        },
        index=day_index,
    )
    row_features = daily_features.reindex(local_dates)
    for column in daily_features.columns:
        frame[column] = row_features[column].to_numpy(dtype=float)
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
    params: dict[str, Any] | None,
    feature_columns: list[str] | None,
    timezone: str = DEFAULT_TIMEZONE,
) -> tuple[pd.DatetimeIndex, np.ndarray, np.ndarray, np.ndarray]:
    """Fit mean and separate lower/upper quantile models; return raw predictions."""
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
    mean = np.asarray(mean_model.predict(x_target), dtype=float)
    alpha = (1.0 - confidence) / 2.0
    lower_model = _hist_model(params, loss="quantile", quantile=alpha).fit(x_train, y_train)
    upper_model = _hist_model(params, loss="quantile", quantile=1.0 - alpha).fit(x_train, y_train)
    lower_raw = np.asarray(lower_model.predict(x_target), dtype=float)
    upper_raw = np.asarray(upper_model.predict(x_target), dtype=float)
    return target_hours, mean, lower_raw, upper_raw


def gbdt_raw_predictions(
    prices: pd.Series,
    fundamentals: pd.DataFrame,
    target_hours: pd.DatetimeIndex,
    *,
    confidence: float = 0.95,
    max_train_days: int | None = DEFAULT_MAX_TRAIN_DAYS,
    params: dict[str, Any] | None = None,
    feature_columns: list[str] | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> tuple[pd.DatetimeIndex, np.ndarray, np.ndarray, np.ndarray]:
    """Return target index, mean, and raw lower/upper quantile predictions."""
    return _fit_predictions(
        prices,
        fundamentals,
        target_hours,
        confidence=confidence,
        max_train_days=max_train_days,
        params=params,
        feature_columns=feature_columns,
        timezone=timezone,
    )


def apply_band(
    mean: np.ndarray,
    lower_raw: np.ndarray,
    upper_raw: np.ndarray,
    *,
    calibration: ConformalCalibration | None,
) -> tuple[np.ndarray, np.ndarray]:
    """Apply asymmetric offsets or the fixed widening fallback to raw quantiles."""
    base_lower = np.minimum(lower_raw, mean)
    base_upper = np.maximum(upper_raw, mean)
    if calibration is None:
        lower = mean - (mean - base_lower) * BAND_WIDEN
        upper = mean + (base_upper - mean) * BAND_WIDEN
        return lower, upper
    lower = base_lower - calibration.lower_offset
    upper = base_upper + calibration.upper_offset
    return lower, upper


def gbdt_forecast(
    prices: pd.Series,
    fundamentals: pd.DataFrame,
    target_hours: pd.DatetimeIndex,
    *,
    confidence: float = 0.95,
    max_train_days: int | None = DEFAULT_MAX_TRAIN_DAYS,
    params: dict[str, Any] | None = None,
    feature_columns: list[str] | None = None,
    band_calibration: ConformalCalibration | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> Forecast:
    """Fit mean and separate quantile models and forecast ``target_hours``.

    With ``band_calibration`` separate additive lower/upper offsets apply to
    the raw quantile bounds; without it the asymmetric raw widths are widened
    by ``BAND_WIDEN`` as a safe fallback.
    """
    target_hours, mean, lower_raw, upper_raw = _fit_predictions(
        prices,
        fundamentals,
        target_hours,
        confidence=confidence,
        max_train_days=max_train_days,
        params=params,
        feature_columns=feature_columns,
        timezone=timezone,
    )
    lower, upper = apply_band(mean, lower_raw, upper_raw, calibration=band_calibration)
    return Forecast(
        mean=pd.Series(mean, index=target_hours, name="mean"),
        lower=pd.Series(lower, index=target_hours, name="lower"),
        upper=pd.Series(upper, index=target_hours, name="upper"),
    )


@dataclass(frozen=True)
class GBDTBacktest:
    """Pooled GBDT score, asymmetric conformal calibration, and skipped folds."""

    score: ModelScore
    calibration: ConformalCalibration | None
    calibration_hours: int
    skipped_folds: int = 0


def gbdt_backtest_report(
    prices: pd.Series,
    fundamentals: pd.DataFrame,
    *,
    folds: int,
    confidence: float = 0.95,
    max_train_days: int | None = DEFAULT_MAX_TRAIN_DAYS,
    params: dict[str, Any] | None = None,
    feature_columns: list[str] | None = None,
    calibration_skip_day: date | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> GBDTBacktest:
    """Pooled score over usable folds and asymmetric CQR calibration offsets.

    Folds whose target hours lack features (or that have too few training rows)
    are skipped; calibration scores come from the remaining out-of-sample folds.
    ``calibration_skip_day`` excludes the forecast day itself from calibration
    when its published prices are already part of the backtest.
    """
    if folds < 1:
        raise ValueError("folds must be a positive integer")
    if not (0.0 < confidence < 1.0):
        raise ValueError("confidence must be between 0 and 1")
    days = complete_days(prices, timezone)
    if len(days) < folds + 1:
        raise ValueError("not enough complete days for the GBDT backtest")

    actual_parts: list[np.ndarray] = []
    mean_parts: list[np.ndarray] = []
    lower_parts: list[np.ndarray] = []
    upper_parts: list[np.ndarray] = []
    lower_scores: list[np.ndarray] = []
    upper_scores: list[np.ndarray] = []
    skipped = 0

    for day in days[-folds:]:
        target_hours = berlin_day_hours(day, timezone)
        actual = prices.reindex(target_hours).to_numpy(dtype=float)
        if np.isnan(actual).any():
            raise ValueError(f"missing published values for backtest day {day.isoformat()}")
        train_prices = prices.loc[prices.index < target_hours[0]]
        try:
            target_hours, mean, lower_raw, upper_raw = _fit_predictions(
                train_prices,
                fundamentals,
                target_hours,
                confidence=confidence,
                max_train_days=max_train_days,
                params=params,
                feature_columns=feature_columns,
                timezone=timezone,
            )
        except ValueError:
            skipped += 1
            continue
        actual_parts.append(actual)
        mean_parts.append(mean)
        lower_parts.append(lower_raw)
        upper_parts.append(upper_raw)
        if calibration_skip_day is None or day != calibration_skip_day:
            lower_scores.append(lower_raw - actual)
            upper_scores.append(actual - upper_raw)

    if not actual_parts:
        raise ValueError("no usable folds for the GBDT backtest")

    actual_all = np.concatenate(actual_parts)
    mean_all = np.concatenate(mean_parts)
    lower_all = np.concatenate(lower_parts)
    upper_all = np.concatenate(upper_parts)
    score = score_predictions(
        GBDT_MODEL,
        actual_all,
        mean_all,
        lower=lower_all,
        upper=upper_all,
        confidence=confidence,
    )

    calibration_hours = sum(len(part) for part in lower_scores)
    calibration = None
    if lower_scores:
        calibration = calibrate_band(
            np.concatenate(lower_scores),
            np.concatenate(upper_scores),
            confidence=confidence,
            mode="asymmetric",
        )
    return GBDTBacktest(
        score=score,
        calibration=calibration,
        calibration_hours=int(calibration_hours),
        skipped_folds=skipped,
    )


def gbdt_backtest_score(
    prices: pd.Series,
    fundamentals: pd.DataFrame,
    *,
    folds: int,
    confidence: float = 0.95,
    max_train_days: int | None = DEFAULT_MAX_TRAIN_DAYS,
    params: dict[str, Any] | None = None,
    feature_columns: list[str] | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> ModelScore:
    """Pooled score of the GBDT forecast over the last ``folds`` complete days."""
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
