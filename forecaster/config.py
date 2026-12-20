"""Tunables: the single owner of every constant. See docs/architecture.md (Settings)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Immutable run settings; defaults are the production values."""

    bzn: str = "DE-LU"
    timezone: str = "Europe/Berlin"
    history_days: int = 60
    window_hours: int = 3
    backtest_folds: int = 5
    band: float = 0.95
    api_url: str = "https://api.energy-charts.info/price"
