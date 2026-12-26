"""Thin CLI wiring: clock -> fetch -> model -> recommend -> files."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pandas as pd

from .chart import build_chart
from .config import Settings
from .gbdt import gbdt_backtest_report, gbdt_forecast
from .model import DEFAULT_SPEC, Forecast, backtest, sarimax_forecast, sarimax_window
from .prices import (
    DataError,
    berlin_day_hours,
    complete_days,
    fetch_prices,
    fetch_prices_smard,
    fetch_renewables,
    fetch_renewables_smard,
)
from .recommend import recommend_tomorrow
from .report import build_price_data, format_recommendation, render_readme

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = ROOT / "README.template.md"
README_PATH = ROOT / "README.md"
CHART_PATH = ROOT / "forecast.png"
PRICE_DATA_PATH = ROOT / "forecast.json"
SARIMAX_EXOG_COLUMNS = ("solar_gw", "wind_onshore_gw", "wind_offshore_gw")


def _write_outputs(figure, readme: str, price_json: str) -> None:
    """Write all artifacts only after every computation has succeeded."""
    chart_tmp = CHART_PATH.with_name(CHART_PATH.name + ".tmp")
    readme_tmp = README_PATH.with_name(README_PATH.name + ".tmp")
    data_tmp = PRICE_DATA_PATH.with_name(PRICE_DATA_PATH.name + ".tmp")
    try:
        figure.savefig(chart_tmp, format="png", dpi=150, bbox_inches="tight")
        readme_tmp.write_text(readme, encoding="utf-8")
        data_tmp.write_text(price_json, encoding="utf-8")
        chart_tmp.replace(CHART_PATH)
        readme_tmp.replace(README_PATH)
        data_tmp.replace(PRICE_DATA_PATH)
    finally:
        if chart_tmp.exists():
            chart_tmp.unlink()
        if readme_tmp.exists():
            readme_tmp.unlink()
        if data_tmp.exists():
            data_tmp.unlink()


def _load_prices(settings: Settings, now: datetime) -> pd.Series:
    """Fetch prices from Energy-Charts, falling back to SMARD when it is unavailable."""
    try:
        return fetch_prices(settings, now=now)
    except DataError as exc:
        print(
            f"warning: Energy-Charts price API unavailable ({exc}); "
            "falling back to SMARD",
            file=sys.stderr,
        )
        return fetch_prices_smard(settings, now=now)


def _reuse_previous_day_features(
    features: pd.DataFrame,
    missing: pd.DataFrame,
    future_hours: pd.DatetimeIndex,
) -> pd.DataFrame | None:
    """Fill missing forecast-day features from the previous day's same hours."""
    missing_hours = missing.index[missing.any(axis=1)]
    if not missing_hours.isin(future_hours).all():
        return None
    prior = features.reindex(missing_hours - pd.Timedelta(days=1))
    prior.index = missing_hours
    if prior.isna().any().any():
        return None
    filled = features.reindex(features.index.union(missing_hours))
    for ts in missing_hours:
        prior_row = prior.loc[ts]
        for column in filled.columns:
            if pd.isna(filled.at[ts, column]):
                filled.at[ts, column] = prior_row[column]
    return filled


def _load_features(
    settings: Settings,
    now: datetime,
    prices: pd.Series,
    future_hours: pd.DatetimeIndex,
) -> pd.DataFrame | None:
    """Fetch day-ahead features; return None when disabled, failing or incomplete."""
    if not settings.use_renewables:
        return None
    used_fallback = False
    try:
        features = fetch_renewables(settings, now=now)
    except DataError as exc:
        print(
            f"warning: Energy-Charts day-ahead features unavailable ({exc}); "
            "trying SMARD",
            file=sys.stderr,
        )
        try:
            features = fetch_renewables_smard(settings, now=now)
            used_fallback = True
        except DataError as fallback_exc:
            print(
                f"warning: day-ahead features unavailable: {fallback_exc}",
                file=sys.stderr,
            )
            return None
    needed = pd.Index(future_hours).union(prices.index[prices.index <= future_hours[-1]])
    missing = features.reindex(needed).isna()
    if missing.any().any():
        if used_fallback:
            filled = _reuse_previous_day_features(features, missing, future_hours)
            if filled is not None:
                print(
                    "warning: SMARD features do not cover the forecast day; "
                    "reusing the previous day's forecast profile for GBDT",
                    file=sys.stderr,
                )
                return filled
        print(
            "warning: day-ahead features do not cover the needed hours; "
            "running without them",
            file=sys.stderr,
        )
        return None
    return features


def _build_outlook(
    settings: Settings,
    prices: pd.Series,
    forecast_day: date,
) -> Forecast | None:
    """Plain SARIMAX outlook for the days after the forecast day (no future features exist)."""
    if settings.outlook_days < 1:
        return None
    days = [forecast_day + timedelta(days=offset) for offset in range(1, settings.outlook_days + 1)]
    outlook_hours = berlin_day_hours(days[0])
    for day in days[1:]:
        outlook_hours = outlook_hours.append(berlin_day_hours(day))
    train = sarimax_window(prices, outlook_hours[0])
    if train.empty:
        raise DataError("no published prices available for the speculative outlook")
    horizon = pd.date_range(
        start=train.index[-1] + pd.Timedelta(hours=1),
        end=outlook_hours[-1],
        freq="1h",
    )
    fitted = sarimax_forecast(train, len(horizon), spec=DEFAULT_SPEC, confidence=settings.band)
    if not fitted.mean.index.equals(horizon):
        raise DataError("outlook forecast index does not match the requested hours")
    chosen = fitted.mean.index.isin(outlook_hours)
    if int(chosen.sum()) != len(outlook_hours):
        raise DataError("outlook forecast does not cover the outlook hours")
    return Forecast(
        mean=fitted.mean[chosen],
        lower=fitted.lower[chosen],
        upper=fitted.upper[chosen],
    )


def main() -> int:
    """Run the pipeline once; return 0 on success, 1 on expected failure."""
    settings = Settings()
    try:
        now = datetime.now(ZoneInfo(settings.timezone))
        prices = _load_prices(settings, now)
        days = complete_days(prices)
        if not days:
            raise DataError("no complete Berlin day found in fetched prices")

        forecast_day = days[-1]
        tomorrow = now.date() + timedelta(days=1)
        if forecast_day != tomorrow:
            # Before the day-ahead auction publishes tomorrow, forecast tomorrow
            # (the first unpublished day) so the recommendation can still use it.
            forecast_day = forecast_day + timedelta(days=1)
        future_hours = berlin_day_hours(forecast_day)

        features = _load_features(settings, now, prices, future_hours)

        gbdt_backtest = None
        if features is not None:
            gbdt_backtest = gbdt_backtest_report(
                prices,
                features,
                folds=settings.backtest_folds,
                confidence=settings.band,
                calibration_skip_day=forecast_day,
            )
            forecast = gbdt_forecast(
                prices,
                features,
                future_hours,
                confidence=settings.band,
                band_calibration=gbdt_backtest.calibration,
            )
        else:
            forecast = sarimax_forecast(
                sarimax_window(prices, future_hours[0]),
                len(future_hours),
                spec=DEFAULT_SPEC,
                confidence=settings.band,
            )
        if not forecast.mean.index.equals(future_hours):
            raise DataError("forecast index does not match target day hours")

        backtest_exog = (
            features[list(SARIMAX_EXOG_COLUMNS)] if features is not None else None
        )
        backtest_result = backtest(
            prices,
            folds=settings.backtest_folds,
            spec=DEFAULT_SPEC,
            exog=backtest_exog,
        )
        if gbdt_backtest is not None:
            backtest_result = replace(
                backtest_result,
                scores=backtest_result.scores + (gbdt_backtest.score,),
            )
        recommendation = recommend_tomorrow(
            prices,
            forecast,
            tomorrow_hours=berlin_day_hours(tomorrow),
            hours=settings.window_hours,
        )
        outlook = _build_outlook(settings, prices, forecast_day)

        template = TEMPLATE_PATH.read_text(encoding="utf-8")
        readme = render_readme(
            template,
            recommendation=recommendation,
            backtest=backtest_result,
            updated_at=now,
            forecast_day=forecast_day,
        )
        figure = build_chart(
            prices,
            forecast,
            recommendation,
            updated_at=now,
        )
        price_data = build_price_data(
            prices=prices,
            forecast=forecast,
            recommendation=recommendation,
            backtest=backtest_result,
            updated_at=now,
            forecast_day=forecast_day,
            outlook=outlook,
        )
        price_json = json.dumps(price_data, separators=(",", ":"), ensure_ascii=False)

        _write_outputs(figure, readme, price_json)
        print(format_recommendation(recommendation))
        return 0
    except (DataError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
