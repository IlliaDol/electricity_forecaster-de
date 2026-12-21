"""Contract tests for forecaster.report — offline string formatting."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from forecaster.model import BacktestResult, ModelScore
from forecaster.recommend import Recommendation, Window
from forecaster.report import (
    PLACEHOLDERS,
    format_recommendation,
    format_scores,
    render_readme,
)

ROOT = Path(__file__).parents[1]


def make_recommendation(source: str = "day-ahead") -> Recommendation:
    start = pd.Timestamp("2026-12-21 13:00", tz="Europe/Berlin")
    end = pd.Timestamp("2026-12-21 16:00", tz="Europe/Berlin")
    return Recommendation(
        window=Window(start=start, end=end, avg_ct_kwh=8.42),
        source=source,  # type: ignore[arg-type]
    )


def make_backtest() -> BacktestResult:
    return BacktestResult(
        folds=2,
        hours=48,
        scores=(
            ModelScore("naive", 1.234),
            ModelScore("SARIMA", 0.987),
        ),
    )


def test_format_recommendation_includes_day_window_average_and_source():
    line = format_recommendation(make_recommendation("day-ahead"))

    assert "2026-12-21" in line
    assert "cheapest 3-hour window" in line
    assert "13:00" in line and "16:00" in line
    assert "8.42 ct/kWh" in line
    assert "published day-ahead prices" in line


def test_format_recommendation_mentions_forecast_source():
    line = format_recommendation(make_recommendation("forecast"))

    assert "SARIMA forecast" in line


def test_format_scores_renders_markdown_table():
    table = format_scores(make_backtest())

    assert "2 folds" in table
    assert "48 evaluated hours" in table
    assert "| Model | RMSE (ct/kWh) |" in table
    assert "| naive | 1.23 |" in table
    assert "| SARIMA | 0.99 |" in table


def test_render_readme_fills_all_placeholders():
    template = (
        "Updated: {{updated_at}}\n\n"
        "{{recommendation}}\n\n"
        "Forecast day: {{forecast_day}}\n\n"
        "{{backtest_table}}\n"
    )
    updated_at = datetime(2026, 12, 20, 18, 0, tzinfo=ZoneInfo("Europe/Berlin"))

    rendered = render_readme(
        template,
        recommendation=make_recommendation(),
        backtest=make_backtest(),
        updated_at=updated_at,
        forecast_day=date(2026, 12, 22),
    )

    assert "{{" not in rendered
    assert "2026-12-20 18:00" in rendered
    assert "cheapest 3-hour window" in rendered
    assert "2026-12-22" in rendered
    assert "| naive | 1.23 |" in rendered


def test_render_readme_refuses_leftover_placeholder():
    updated_at = datetime(2026, 12, 20, 18, 0, tzinfo=ZoneInfo("Europe/Berlin"))

    with pytest.raises(ValueError, match="unfilled placeholder"):
        render_readme(
            "{{updated_at}} {{mystery}}",
            recommendation=make_recommendation(),
            backtest=make_backtest(),
            updated_at=updated_at,
            forecast_day=date(2026, 12, 22),
        )


def test_project_template_has_all_placeholders_and_renders():
    template = (ROOT / "README.template.md").read_text(encoding="utf-8")
    for placeholder in PLACEHOLDERS:
        assert "{{" + placeholder + "}}" in template

    rendered = render_readme(
        template,
        recommendation=make_recommendation(),
        backtest=make_backtest(),
        updated_at=datetime(2026, 12, 20, 18, 0, tzinfo=ZoneInfo("Europe/Berlin")),
        forecast_day=date(2026, 12, 22),
    )

    assert "{{" not in rendered
    assert "DE-LU day-ahead electricity price forecaster" in rendered
