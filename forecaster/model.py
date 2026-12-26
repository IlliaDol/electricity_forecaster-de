"""Pure statistical core: naive baseline, SARIMAX forecast, rolling-origin backtest."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from statsmodels.tsa.statespace.sarimax import SARIMAX

from .config import DEFAULT_TIMEZONE
from .prices import berlin_day_hours, complete_days

MIN_TRAIN_DAYS = 14
SARIMAX_TRAIN_DAYS = 60
NAIVE_MODEL = "naive"
SARIMA_MODEL = "SARIMA"


@dataclass(frozen=True)
class SarimaSpec:
    """ARIMA and seasonal ARIMA orders; explicit so tests can use cheaper specs."""

    order: tuple[int, int, int] = (0, 1, 1)
    seasonal_order: tuple[int, int, int, int] = (0, 1, 1, 24)

    def __post_init__(self) -> None:
        if len(self.order) != 3 or any(
            not isinstance(value, int) or value < 0 for value in self.order
        ):
            raise ValueError("order must be three non-negative integers")
        if len(self.seasonal_order) != 4 or any(
            not isinstance(value, int) or value < 0 for value in self.seasonal_order
        ):
            raise ValueError("seasonal_order must be four non-negative integers")


# Alias matching the architecture's "model spec" wording.
ModelSpec = SarimaSpec
DEFAULT_SPEC = SarimaSpec()


@dataclass(frozen=True)
class Forecast:
    """Aligned mean, lower, and upper forecast series on one future hourly index."""

    mean: pd.Series
    lower: pd.Series
    upper: pd.Series

    def __post_init__(self) -> None:
        for name, series in (
            ("mean", self.mean),
            ("lower", self.lower),
            ("upper", self.upper),
        ):
            if not isinstance(series, pd.Series):
                raise ValueError(f"{name} must be a pandas Series")
            if series.isna().any():
                raise ValueError(f"{name} must not contain NaN values")
        if len(self.mean) == 0:
            raise ValueError("forecast must contain at least one hour")
        if not self.lower.index.equals(self.mean.index) or not self.upper.index.equals(
            self.mean.index
        ):
            raise ValueError("mean, lower, and upper must share one index")
        if not (self.lower <= self.mean).all() or not (self.mean <= self.upper).all():
            raise ValueError("forecast band must satisfy lower <= mean <= upper")


@dataclass(frozen=True)
class ModelScore:
    """One model's pooled backtest score in ct/kWh, with optional interval metrics."""

    model: str
    rmse_ct_kwh: float
    mae_ct_kwh: float
    pinball_loss_ct_kwh: float | None = None
    coverage_95: float | None = None
    mean_width_ct_kwh: float | None = None


def _pinball_loss(actual: np.ndarray, forecast: np.ndarray, tau: float) -> float:
    diff = actual - forecast
    return float(np.mean(np.where(diff >= 0.0, tau * diff, (tau - 1.0) * diff)))


def score_predictions(
    model: str,
    actual: np.ndarray,
    mean: np.ndarray,
    *,
    lower: np.ndarray | None = None,
    upper: np.ndarray | None = None,
    confidence: float = 0.95,
) -> ModelScore:
    """Compute RMSE, MAE and, when bounds exist, pinball, coverage and mean width."""
    actual_values = np.asarray(actual, dtype=float)
    mean_values = np.asarray(mean, dtype=float)
    if actual_values.shape != mean_values.shape:
        raise ValueError("actual and mean must have the same shape")
    if len(actual_values) == 0:
        raise ValueError("score needs at least one hour")
    error = mean_values - actual_values
    rmse = float(np.sqrt(np.mean(error**2)))
    mae = float(np.mean(np.abs(error)))
    pinball = None
    coverage = None
    mean_width = None
    if (lower is None) != (upper is None):
        raise ValueError("lower and upper must be provided together")
    if lower is not None and upper is not None:
        lower_values = np.asarray(lower, dtype=float)
        upper_values = np.asarray(upper, dtype=float)
        if lower_values.shape != actual_values.shape or upper_values.shape != actual_values.shape:
            raise ValueError("actual, lower and upper must have the same shape")
        alpha = 1.0 - confidence
        pinball = 0.5 * (
            _pinball_loss(actual_values, lower_values, alpha / 2.0)
            + _pinball_loss(actual_values, upper_values, 1.0 - alpha / 2.0)
        )
        coverage = float(np.mean((actual_values >= lower_values) & (actual_values <= upper_values)))
        mean_width = float(np.mean(upper_values - lower_values))
    return ModelScore(
        model=model,
        rmse_ct_kwh=rmse,
        mae_ct_kwh=mae,
        pinball_loss_ct_kwh=pinball,
        coverage_95=coverage,
        mean_width_ct_kwh=mean_width,
    )


@dataclass(frozen=True)
class BacktestResult:
    """Pooled rolling-origin scores for the models, with evaluated folds and hours."""

    folds: int
    hours: int
    scores: tuple[ModelScore, ...]

    def score_for(self, model: str) -> float:
        for score in self.scores:
            if score.model == model:
                return score.rmse_ct_kwh
        raise KeyError(model)


def _future_index(train: pd.Series, steps: int) -> pd.DatetimeIndex:
    if steps < 1:
        raise ValueError("steps must be a positive integer")
    if len(train) < steps:
        raise ValueError("not enough training observations for the requested horizon")
    return pd.date_range(
        start=train.index[-1] + pd.Timedelta(hours=1),
        periods=steps,
        freq="1h",
    )


def _validate_exog(
    exog: pd.DataFrame,
    future_exog: pd.DataFrame,
    train_index: pd.Index,
    future_index: pd.DatetimeIndex,
) -> tuple[np.ndarray, np.ndarray]:
    """Check that training and future features align exactly to the target hours."""
    if not isinstance(exog, pd.DataFrame) or not isinstance(future_exog, pd.DataFrame):
        raise ValueError("exog and future_exog must be pandas DataFrames")
    if not exog.index.equals(train_index):
        raise ValueError("exog index must match the training index")
    if not future_exog.index.equals(future_index):
        raise ValueError("future_exog index must match the forecast hours")
    if list(exog.columns) != list(future_exog.columns):
        raise ValueError("exog and future_exog must have the same columns")
    if exog.isna().any().any() or future_exog.isna().any().any():
        raise ValueError("exog must not contain NaN values")
    return exog.to_numpy(dtype=float), future_exog.to_numpy(dtype=float)


def naive_forecast(train: pd.Series, steps: int) -> pd.Series:
    """Repeat the final ``steps`` observations positionally onto the future hourly index.

    On ordinary 24-hour Berlin days this is the same as "same hour yesterday";
    on 23/25-hour DST days it stays a simple positional repeat.
    """
    future_index = _future_index(train, steps)
    values = train.iloc[-steps:].to_numpy(dtype=float)
    return pd.Series(values, index=future_index, name=NAIVE_MODEL)


def sarimax_window(
    prices: pd.Series,
    before: pd.Timestamp,
    days: int = SARIMAX_TRAIN_DAYS,
    timezone: str = DEFAULT_TIMEZONE,
) -> pd.Series:
    """Return the last ``days`` complete local days strictly before ``before``.

    SARIMAX stays on a bounded training window (benchmarked at 60 days) even when
    the fetched history is much longer for the GBDT.
    """
    hist = prices.loc[prices.index < before]
    prior = complete_days(hist, timezone)[-days:]
    if not prior:
        return hist
    start = pd.Timestamp(prior[0].isoformat(), tz=timezone)
    return hist.loc[hist.index >= start]


def sarimax_forecast(
    train: pd.Series,
    steps: int,
    *,
    exog: pd.DataFrame | None = None,
    future_exog: pd.DataFrame | None = None,
    spec: SarimaSpec = DEFAULT_SPEC,
    confidence: float = 0.95,
) -> Forecast:
    """Fit SARIMAX on ``train`` and return a mean plus confidence band for ``steps`` hours.

    When ``exog`` is given, it must align exactly to ``train.index`` and ``future_exog``
    to the future hours; both are required together.
    """
    if not (0.0 < confidence < 1.0):
        raise ValueError("confidence must be between 0 and 1")
    if (exog is None) != (future_exog is None):
        raise ValueError("exog and future_exog must be provided together")
    future_index = _future_index(train, steps)
    train_exog: np.ndarray | None = None
    future_exog_values: np.ndarray | None = None
    if exog is not None:
        assert future_exog is not None
        train_exog, future_exog_values = _validate_exog(
            exog, future_exog, train.index, future_index
        )
    values = train.to_numpy(dtype=float)

    model = SARIMAX(
        values,
        exog=train_exog,
        order=spec.order,
        seasonal_order=spec.seasonal_order,
        enforce_stationarity=False,
        enforce_invertibility=False,
    )
    result = model.fit(disp=False)
    prediction = result.get_forecast(steps=steps, exog=future_exog_values)
    mean_values = np.asarray(prediction.predicted_mean, dtype=float)
    interval = np.asarray(prediction.conf_int(alpha=1.0 - confidence), dtype=float)

    mean = pd.Series(mean_values, index=future_index, name="mean")
    lower = pd.Series(interval[:, 0], index=future_index, name="lower")
    upper = pd.Series(interval[:, 1], index=future_index, name="upper")
    return Forecast(mean=mean, lower=lower, upper=upper)


def backtest(
    prices: pd.Series,
    *,
    folds: int,
    spec: SarimaSpec = DEFAULT_SPEC,
    exog: pd.DataFrame | None = None,
    confidence: float = 0.95,
    timezone: str = DEFAULT_TIMEZONE,
) -> BacktestResult:
    """Rolling-origin backtest over the last ``folds`` complete local days.

    Each fold trains strictly on data before its target day and compares the
    naive baseline with SARIMAX on the same published target hours. When
    ``exog`` is given, every training hour and target hour must be covered.
    """
    if folds < 1:
        raise ValueError("folds must be a positive integer")
    if not (0.0 < confidence < 1.0):
        raise ValueError("confidence must be between 0 and 1")
    days = complete_days(prices, timezone)
    required_days = folds + MIN_TRAIN_DAYS
    if len(days) < required_days:
        raise ValueError(
            f"backtest needs at least {required_days} complete days, found {len(days)}"
        )

    actual_parts: list[np.ndarray] = []
    naive_parts: list[np.ndarray] = []
    sarima_parts: list[np.ndarray] = []
    lower_parts: list[np.ndarray] = []
    upper_parts: list[np.ndarray] = []
    target_days = days[-folds:]
    total_hours = 0

    for day in target_days:
        target_hours = berlin_day_hours(day, timezone)
        target_start = target_hours[0]
        train = sarimax_window(prices, target_start, timezone=timezone)
        actual = prices.reindex(target_hours)
        if actual.isna().any():
            raise ValueError(f"missing published values for backtest day {day.isoformat()}")

        train_exog = None
        target_exog = None
        if exog is not None:
            train_exog = exog.reindex(train.index)
            target_exog = exog.reindex(target_hours)
            if train_exog.isna().any().any() or target_exog.isna().any().any():
                raise ValueError(f"exog does not cover backtest day {day.isoformat()}")

        naive_pred = naive_forecast(train, len(target_hours))
        if not naive_pred.index.equals(target_hours):
            raise ValueError("naive forecast index does not match target day hours")
        sarima_forecast = sarimax_forecast(
            train,
            len(target_hours),
            exog=train_exog,
            future_exog=target_exog,
            spec=spec,
            confidence=confidence,
        )
        if not sarima_forecast.mean.index.equals(target_hours):
            raise ValueError("SARIMA forecast index does not match target day hours")

        actual_parts.append(actual.to_numpy(dtype=float))
        naive_parts.append(naive_pred.to_numpy(dtype=float))
        sarima_parts.append(sarima_forecast.mean.to_numpy(dtype=float))
        lower_parts.append(sarima_forecast.lower.to_numpy(dtype=float))
        upper_parts.append(sarima_forecast.upper.to_numpy(dtype=float))
        total_hours += len(target_hours)

    actual_all = np.concatenate(actual_parts)
    naive_score = score_predictions(
        NAIVE_MODEL, actual_all, np.concatenate(naive_parts), confidence=confidence
    )
    sarima_score = score_predictions(
        SARIMA_MODEL,
        actual_all,
        np.concatenate(sarima_parts),
        lower=np.concatenate(lower_parts),
        upper=np.concatenate(upper_parts),
        confidence=confidence,
    )

    return BacktestResult(
        folds=len(target_days),
        hours=total_hours,
        scores=(naive_score, sarima_score),
    )
