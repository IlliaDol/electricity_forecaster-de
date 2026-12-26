"""Pure Markdown formatting and README template rendering."""

from __future__ import annotations

import re
from datetime import date, datetime

import pandas as pd

from .model import BacktestResult, Forecast, ModelScore
from .recommend import Recommendation

PLACEHOLDERS = ("updated_at", "recommendation", "backtest_table", "forecast_day")
_PLACEHOLDER_RE = re.compile(r"\{\{[^{}]+\}\}")


def format_recommendation(rec: Recommendation) -> str:
    """One line naming the day, cheapest window, average, and price source."""
    window = rec.window
    hours = int(round((window.end - window.start).total_seconds() / 3600.0))
    if rec.source == "day-ahead":
        source_text = "published day-ahead prices"
    else:
        source_text = "model forecast"
    return (
        f"{window.start:%Y-%m-%d}: cheapest {hours}-hour window "
        f"{window.start:%H:%M}–{window.end:%H:%M}, average "
        f"{window.avg_ct_kwh:.2f} ct/kWh ({source_text})."
    )


def _format_metric(value: float | None, *, percent: bool = False) -> str:
    if value is None:
        return "—"
    if percent:
        return f"{value * 100:.1f}%"
    return f"{value:.2f}"


def format_scores(backtest: BacktestResult) -> str:
    """Markdown table with RMSE, MAE, pinball, coverage and width per model."""
    lines = [
        f"Backtest over {backtest.folds} folds ({backtest.hours} evaluated hours):",
        "",
        "| Model | RMSE (ct/kWh) | MAE (ct/kWh) | Pinball (ct/kWh) | 95% coverage | Mean width (ct/kWh) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for score in backtest.scores:
        lines.append(
            f"| {score.model} | {_format_metric(score.rmse_ct_kwh)} "
            f"| {_format_metric(score.mae_ct_kwh)} "
            f"| {_format_metric(score.pinball_loss_ct_kwh)} "
            f"| {_format_metric(score.coverage_95, percent=True)} "
            f"| {_format_metric(score.mean_width_ct_kwh)} |"
        )
    return "\n".join(lines)


# Alias matching the placeholder name in the template.
format_backtest_table = format_scores


def _format_updated_at(updated_at: datetime) -> str:
    if updated_at.tzinfo is not None:
        return updated_at.strftime("%Y-%m-%d %H:%M %Z")
    return updated_at.strftime("%Y-%m-%d %H:%M")


def _epoch_seconds(timestamp: pd.Timestamp) -> int:
    return int(timestamp.timestamp())


def _forecast_rows(forecast: Forecast) -> list[list]:
    return [
        [
            _epoch_seconds(timestamp),
            round(float(mean), 2),
            round(float(forecast.lower.loc[timestamp]), 2),
            round(float(forecast.upper.loc[timestamp]), 2),
        ]
        for timestamp, mean in forecast.mean.items()
    ]


def _score_payload(score: ModelScore) -> dict:
    return {
        "model": score.model,
        "rmse_ct_kwh": round(float(score.rmse_ct_kwh), 2),
        "mae_ct_kwh": round(float(score.mae_ct_kwh), 2),
        "pinball_loss_ct_kwh": (
            None
            if score.pinball_loss_ct_kwh is None
            else round(float(score.pinball_loss_ct_kwh), 2)
        ),
        "coverage_95": (None if score.coverage_95 is None else round(float(score.coverage_95), 4)),
        "mean_width_ct_kwh": (
            None if score.mean_width_ct_kwh is None else round(float(score.mean_width_ct_kwh), 2)
        ),
    }


def build_price_data(
    *,
    prices: pd.Series,
    forecast: Forecast,
    recommendation: Recommendation,
    backtest: BacktestResult,
    updated_at: datetime,
    forecast_day: date,
    model_used: str,
    price_source: str,
    features_source: str,
    degraded: bool,
    warnings: list[str],
    outlook: Forecast | None = None,
) -> dict:
    """Machine-readable snapshot for the live price page (epoch seconds, ct/kWh)."""
    window = recommendation.window
    hours = int(round((window.end - window.start).total_seconds() / 3600.0))
    return {
        "updated_at": updated_at.isoformat(timespec="minutes"),
        "forecast_day": forecast_day.isoformat(),
        "model_used": model_used,
        "price_source": price_source,
        "features_source": features_source,
        "degraded": bool(degraded),
        "warnings": list(warnings),
        "recommendation": {
            "day": window.start.date().isoformat(),
            "start": _epoch_seconds(window.start),
            "end": _epoch_seconds(window.end),
            "hours": hours,
            "avg_ct_kwh": round(float(window.avg_ct_kwh), 2),
            "source": recommendation.source,
        },
        "backtest": {
            "folds": backtest.folds,
            "hours": backtest.hours,
            "scores": [_score_payload(score) for score in backtest.scores],
        },
        "history": [
            [_epoch_seconds(timestamp), round(float(value), 2)]
            for timestamp, value in prices.items()
        ],
        "forecast": _forecast_rows(forecast),
        "outlook": _forecast_rows(outlook) if outlook is not None else [],
    }


def render_readme(
    template: str,
    *,
    recommendation: Recommendation,
    backtest: BacktestResult,
    updated_at: datetime,
    forecast_day: date,
) -> str:
    """Fill the four README placeholders and refuse to leave any placeholder behind."""
    day_text = (
        forecast_day.date().isoformat()
        if isinstance(forecast_day, datetime)
        else forecast_day.isoformat()
    )
    replacements = {
        "updated_at": _format_updated_at(updated_at),
        "recommendation": format_recommendation(recommendation),
        "backtest_table": format_scores(backtest),
        "forecast_day": day_text,
    }
    rendered = template
    for key, value in replacements.items():
        rendered = rendered.replace("{{" + key + "}}", value)

    leftover = _PLACEHOLDER_RE.findall(rendered)
    if leftover:
        raise ValueError(f"unfilled placeholder(s): {', '.join(leftover)}")
    return rendered
