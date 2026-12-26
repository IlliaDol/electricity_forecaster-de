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
        help="directory for forecast.png, forecast.json and README.md (default: repo root)",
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
    figure: object,
    readme: str,
    price_json: str,
    *,
    output_dir: Path,
) -> None:
    """Write all artifacts only after every computation has succeeded."""
    output_dir.mkdir(parents=True, exist_ok=True)
    chart_path = output_dir / "forecast.png"
    readme_path = output_dir / "README.md"
    price_data_path = output_dir / "forecast.json"
    chart_tmp = chart_path.with_name(chart_path.name + ".tmp")
    readme_tmp = readme_path.with_name(readme_path.name + ".tmp")
    data_tmp = price_data_path.with_name(price_data_path.name + ".tmp")
    try:
        figure.savefig(chart_tmp, format="png", dpi=150, bbox_inches="tight")  # type: ignore[attr-defined]
        readme_tmp.write_text(readme, encoding="utf-8")
        data_tmp.write_text(price_json, encoding="utf-8")
        chart_tmp.replace(chart_path)
        readme_tmp.replace(readme_path)
        data_tmp.replace(price_data_path)
    finally:
        for temporary in (chart_tmp, readme_tmp, data_tmp):
            if temporary.exists():
                temporary.unlink()


def _load_prices(settings: Settings, now: datetime) -> pd.Series:
    """Fetch prices from Energy-Charts, falling back to SMARD when it is unavailable."""
    try:
        return fetch_prices(settings, now=now)
    except DataError as exc:
        print(
            f"warning: Energy-Charts price API unavailable ({exc}); falling back to SMARD",
            file=sys.stderr,
        )
        return fetch_prices_smard(settings, now=now)


def _load_features(
    settings: Settings,
    now: datetime,
    prices: pd.Series,
    future_hours: pd.DatetimeIndex,
) -> pd.DataFrame | None:
    """Fetch day-ahead features; return None when disabled, failing or incomplete."""
    if not settings.use_renewables:
        return None
    try:
        features = fetch_renewables(settings, now=now)
    except DataError as exc:
        print(
            f"warning: Energy-Charts day-ahead features unavailable ({exc}); trying SMARD",
            file=sys.stderr,
        )
        try:
            features = fetch_renewables_smard(settings, now=now)
        except DataError as fallback_exc:
            print(
                f"warning: day-ahead features unavailable: {fallback_exc}",
                file=sys.stderr,
            )
            return None
    needed = pd.Index(future_hours).union(prices.index[prices.index <= future_hours[-1]])
    if features.reindex(needed).isna().any().any():
        print(
            "warning: day-ahead features do not cover the needed hours; running without them",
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


def main(argv: list[str] | None = None) -> int:
    """Run the pipeline once; return 0 on success, 1 on expected failure."""
    args = build_parser().parse_args(argv)
    try:
        settings = _settings_from_args(args)
        output_dir = args.output_dir if args.output_dir is not None else ROOT
        now = datetime.now(ZoneInfo(settings.timezone))
        prices = _load_prices(settings, now)
        days = complete_days(prices, settings.timezone)
        if not days:
            raise DataError("no complete day found in fetched prices")

        forecast_day = days[-1]
        tomorrow = now.date() + timedelta(days=1)
        if forecast_day != tomorrow:
            # Before the day-ahead auction publishes tomorrow, forecast tomorrow
            # (the first unpublished day) so the recommendation can still use it.
            forecast_day = forecast_day + timedelta(days=1)
        future_hours = berlin_day_hours(forecast_day, settings.timezone)

        features = _load_features(settings, now, prices, future_hours)

        gbdt_backtest = None
        if features is not None:
            gbdt_backtest = gbdt_backtest_report(
                prices,
                features,
                folds=settings.backtest_folds,
                confidence=settings.band,
                calibration_skip_day=forecast_day,
                timezone=settings.timezone,
            )
            forecast = gbdt_forecast(
                prices,
                features,
                future_hours,
                confidence=settings.band,
                band_calibration=gbdt_backtest.calibration,
                timezone=settings.timezone,
            )
        else:
            forecast = sarimax_forecast(
                sarimax_window(prices, future_hours[0], timezone=settings.timezone),
                len(future_hours),
                spec=DEFAULT_SPEC,
                confidence=settings.band,
            )
        if not forecast.mean.index.equals(future_hours):
            raise DataError("forecast index does not match target day hours")

        backtest_exog = features[list(SARIMAX_EXOG_COLUMNS)] if features is not None else None
        backtest_result = backtest(
            prices,
            folds=settings.backtest_folds,
            spec=DEFAULT_SPEC,
            exog=backtest_exog,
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
            timezone=settings.timezone,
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

        _write_outputs(figure, readme, price_json, output_dir=output_dir)
        print(format_recommendation(recommendation))
        return 0
    except (DataError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
