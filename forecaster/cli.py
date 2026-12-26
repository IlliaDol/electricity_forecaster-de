"""Thin CLI wiring: clock -> fetch -> model -> recommend -> files."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from matplotlib.figure import Figure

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
from .report import build_price_data, format_recommendation

ROOT = Path(__file__).resolve().parents[1]
SARIMAX_EXOG_COLUMNS = ("solar_gw", "wind_onshore_gw", "wind_offshore_gw")


def build_parser() -> argparse.ArgumentParser:
    """Return the CLI parser; every production tunable can be overridden."""
    parser = argparse.ArgumentParser(
        description="Forecast DE-LU day-ahead electricity prices and write chart/JSON outputs."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="directory for forecast.png and forecast.json (default: repo root)",
    )
    parser.add_argument("--history-days", type=int, default=None, help="days of history to fetch")
    parser.add_argument("--window-hours", type=int, default=None, help="cheapest window length")
    parser.add_argument("--backtest-folds", type=int, default=None, help="rolling backtest folds")
    parser.add_argument("--outlook-days", type=int, default=None, help="speculative outlook days")
    parser.add_argument(
        "--no-renewables",
        action="store_true",
        help="disable day-ahead solar/wind/load features",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="optional disk cache directory for raw API responses",
    )
    parser.add_argument("--timezone", type=str, default=None, help="IANA timezone for the run")
    return parser


def _settings_from_args(args: argparse.Namespace) -> Settings:
    defaults = Settings()
    return replace(
        defaults,
        history_days=args.history_days if args.history_days is not None else defaults.history_days,
        window_hours=args.window_hours if args.window_hours is not None else defaults.window_hours,
        backtest_folds=(
            args.backtest_folds if args.backtest_folds is not None else defaults.backtest_folds
        ),
        outlook_days=args.outlook_days if args.outlook_days is not None else defaults.outlook_days,
        use_renewables=False if args.no_renewables else defaults.use_renewables,
        cache_dir=str(args.cache_dir) if args.cache_dir is not None else defaults.cache_dir,
        timezone=args.timezone if args.timezone is not None else defaults.timezone,
    )


def _write_outputs(
    figure: Figure,
    price_json: str,
    *,
    output_dir: Path,
) -> None:
    """Write all artifacts only after every computation has succeeded."""
    output_dir.mkdir(parents=True, exist_ok=True)
    chart_path = output_dir / "forecast.png"
    price_data_path = output_dir / "forecast.json"
    chart_tmp = chart_path.with_name(chart_path.name + ".tmp")
    data_tmp = price_data_path.with_name(price_data_path.name + ".tmp")
    try:
        figure.savefig(chart_tmp, format="png", dpi=150, bbox_inches="tight")
        data_tmp.write_text(price_json, encoding="utf-8")
        chart_tmp.replace(chart_path)
        data_tmp.replace(price_data_path)
    finally:
        for temporary in (chart_tmp, data_tmp):
            if temporary.exists():
                temporary.unlink()


def _warn(message: str, warnings: list[str]) -> None:
    print(f"warning: {message}", file=sys.stderr)
    warnings.append(message)


def _load_prices(settings: Settings, now: datetime, warnings: list[str]) -> tuple[pd.Series, str]:
    """Fetch prices from Energy-Charts, falling back to SMARD when unavailable."""
    try:
        return fetch_prices(settings, now=now), "Energy-Charts"
    except DataError as exc:
        _warn(
            f"Energy-Charts price API unavailable ({exc}); falling back to SMARD",
            warnings,
        )
        return fetch_prices_smard(settings, now=now), "SMARD"


def _load_features(
    settings: Settings,
    now: datetime,
    prices: pd.Series,
    future_hours: pd.DatetimeIndex,
    warnings: list[str],
) -> tuple[pd.DataFrame | None, str]:
    """Fetch day-ahead features, requiring coverage only for the target day.

    Historical gaps are tolerated because GBDT training drops incomplete rows;
    missing target-day coverage still falls back to SARIMAX with a warning.
    """
    if not settings.use_renewables:
        return None, "none"
    try:
        features = fetch_renewables(settings, now=now)
        source = "Energy-Charts"
    except DataError as exc:
        _warn(
            f"Energy-Charts day-ahead features unavailable ({exc}); trying SMARD",
            warnings,
        )
        try:
            features = fetch_renewables_smard(settings, now=now)
            source = "SMARD"
        except DataError as fallback_exc:
            _warn(f"day-ahead features unavailable: {fallback_exc}", warnings)
            return None, "none"
    if features.reindex(pd.DatetimeIndex(future_hours)).isna().any().any():
        _warn(
            "day-ahead features do not cover the needed hours; running without them",
            warnings,
        )
        return None, "none"
    return features, source


def _build_outlook(
    settings: Settings,
    prices: pd.Series,
    forecast_day: date,
) -> Forecast | None:
    """Plain SARIMAX outlook for the days after the forecast day (no future features exist)."""
    if settings.outlook_days < 1:
        return None
    days = [forecast_day + timedelta(days=offset) for offset in range(1, settings.outlook_days + 1)]
    outlook_hours = berlin_day_hours(days[0], settings.timezone)
    for day in days[1:]:
        outlook_hours = outlook_hours.append(berlin_day_hours(day, settings.timezone))
    train = sarimax_window(prices, outlook_hours[0], timezone=settings.timezone)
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


def _sarimax_target_forecast(
    settings: Settings,
    prices: pd.Series,
    future_hours: pd.DatetimeIndex,
) -> Forecast:
    """Fit SARIMAX through the target day, tolerating a lag day before it."""
    train = sarimax_window(prices, future_hours[0], timezone=settings.timezone)
    if train.empty:
        raise DataError("no published prices available for the SARIMAX forecast")
    horizon = pd.date_range(
        start=train.index[-1] + pd.Timedelta(hours=1),
        end=future_hours[-1],
        freq="1h",
    )
    fitted = sarimax_forecast(
        train, len(horizon), spec=DEFAULT_SPEC, confidence=settings.band
    )
    if not fitted.mean.index.equals(horizon):
        raise DataError("SARIMAX forecast index does not match the target horizon")
    chosen = fitted.mean.index.isin(future_hours)
    if int(chosen.sum()) != len(future_hours):
        raise DataError("SARIMAX forecast does not cover the target day hours")
    return Forecast(
        mean=fitted.mean[chosen],
        lower=fitted.lower[chosen],
        upper=fitted.upper[chosen],
    )


def main(argv: list[str] | None = None) -> int:
    """Run the pipeline once; return 0 on success, 1 on expected failure."""
    args = build_parser().parse_args(argv)
    try:
        settings = _settings_from_args(args)
        output_dir = args.output_dir if args.output_dir is not None else ROOT
        warnings: list[str] = []
        now = datetime.now(ZoneInfo(settings.timezone))
        prices, price_source = _load_prices(settings, now, warnings)
        days = complete_days(prices, settings.timezone)
        if not days:
            raise DataError("no complete day found in fetched prices")

        tomorrow = now.date() + timedelta(days=1)
        forecast_day = max(days[-1], tomorrow)
        future_hours = berlin_day_hours(forecast_day, settings.timezone)

        features, features_source = _load_features(settings, now, prices, future_hours, warnings)

        gbdt_backtest = None
        model_used = "SARIMAX"
        if features is not None:
            try:
                gbdt_backtest = gbdt_backtest_report(
                    prices,
                    features,
                    folds=settings.backtest_folds,
                    confidence=settings.band,
                    calibration_skip_day=forecast_day,
                    timezone=settings.timezone,
                )
                if gbdt_backtest.skipped_folds:
                    _warn(
                        "GBDT backtest skipped "
                        f"{gbdt_backtest.skipped_folds} fold(s) without complete features",
                        warnings,
                    )
                forecast = gbdt_forecast(
                    prices,
                    features,
                    future_hours,
                    confidence=settings.band,
                    band_calibration=gbdt_backtest.calibration,
                    timezone=settings.timezone,
                )
                model_used = "GBDT"
            except ValueError as exc:
                _warn(
                    f"GBDT forecast unavailable ({exc}); falling back to SARIMAX",
                    warnings,
                )
                features = None
                features_source = "none"
                gbdt_backtest = None
        if model_used == "SARIMAX":
            forecast = _sarimax_target_forecast(settings, prices, future_hours)
        if not forecast.mean.index.equals(future_hours):
            raise DataError("forecast index does not match target day hours")

        degraded = price_source == "SMARD" or features_source == "SMARD" or model_used == "SARIMAX"
        backtest_exog = features[list(SARIMAX_EXOG_COLUMNS)] if features is not None else None
        backtest_result = backtest(
            prices,
            folds=settings.backtest_folds,
            spec=DEFAULT_SPEC,
            exog=backtest_exog,
            confidence=settings.band,
            timezone=settings.timezone,
        )
        if gbdt_backtest is not None:
            backtest_result = replace(
                backtest_result,
                scores=backtest_result.scores + (gbdt_backtest.score,),
            )
        recommendation = recommend_tomorrow(
            prices,
            forecast,
            tomorrow_hours=berlin_day_hours(tomorrow, settings.timezone),
            hours=settings.window_hours,
        )
        outlook = _build_outlook(settings, prices, forecast_day)

        figure = build_chart(
            prices,
            forecast,
            recommendation,
            updated_at=now,
            model_used=model_used,
            degraded=degraded,
            timezone=settings.timezone,
        )
        price_data = build_price_data(
            prices=prices,
            forecast=forecast,
            recommendation=recommendation,
            backtest=backtest_result,
            updated_at=now,
            forecast_day=forecast_day,
            model_used=model_used,
            price_source=price_source,
            features_source=features_source,
            degraded=degraded,
            warnings=warnings,
            outlook=outlook,
        )
        price_json = json.dumps(price_data, separators=(",", ":"), ensure_ascii=False)

        _write_outputs(figure, price_json, output_dir=output_dir)
        print(format_recommendation(recommendation))
        return 0
    except (DataError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
