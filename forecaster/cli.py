"""Thin CLI wiring: clock -> fetch -> model -> recommend -> files."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pandas as pd

from .chart import build_chart
from .config import Settings
from .model import DEFAULT_SPEC, backtest, sarimax_forecast
from .prices import (
    DataError,
    berlin_day_hours,
    complete_days,
    fetch_prices,
    fetch_renewables,
)
from .recommend import recommend_tomorrow
from .report import build_price_data, format_recommendation, render_readme

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = ROOT / "README.template.md"
README_PATH = ROOT / "README.md"
CHART_PATH = ROOT / "forecast.png"
PRICE_DATA_PATH = ROOT / "forecast.json"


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


def _load_features(
    settings: Settings,
    now: datetime,
    prices: pd.Series,
    future_hours: pd.DatetimeIndex,
) -> pd.DataFrame | None:
    """Fetch wind/solar features; return None when disabled, failing or incomplete."""
    if not settings.use_renewables:
        return None
    try:
        features = fetch_renewables(settings, now=now)
    except DataError as exc:
        print(f"warning: wind/solar features unavailable: {exc}", file=sys.stderr)
        return None
    needed = pd.Index(future_hours).union(prices.index[prices.index <= future_hours[-1]])
    if features.reindex(needed).isna().any().any():
        print(
            "warning: wind/solar features do not cover the needed hours; "
            "running without them",
            file=sys.stderr,
        )
        return None
    return features


def main() -> int:
    """Run the pipeline once; return 0 on success, 1 on expected failure."""
    settings = Settings()
    try:
        now = datetime.now(ZoneInfo(settings.timezone))
        prices = fetch_prices(settings, now=now)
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
        train = prices.loc[prices.index < future_hours[0]]

        features = _load_features(settings, now, prices, future_hours)
        exog = features.reindex(train.index) if features is not None else None
        future_exog = (
            features.reindex(future_hours) if features is not None else None
        )

        forecast = sarimax_forecast(
            train,
            len(future_hours),
            exog=exog,
            future_exog=future_exog,
            spec=DEFAULT_SPEC,
            confidence=settings.band,
        )
        if not forecast.mean.index.equals(future_hours):
            raise DataError("forecast index does not match target day hours")

        backtest_result = backtest(
            prices,
            folds=settings.backtest_folds,
            spec=DEFAULT_SPEC,
            exog=features,
        )
        recommendation = recommend_tomorrow(
            prices,
            forecast,
            tomorrow_hours=berlin_day_hours(tomorrow),
            hours=settings.window_hours,
        )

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
        )
        price_json = json.dumps(price_data, separators=(",", ":"), ensure_ascii=False)

        _write_outputs(figure, readme, price_json)
        print(format_recommendation(recommendation))
        return 0
    except (DataError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
