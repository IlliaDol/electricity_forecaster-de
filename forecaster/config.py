"""Tunables: the single owner of every constant. See docs/architecture.md (Settings)."""

from __future__ import annotations

from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE = "Europe/Berlin"


@dataclass(frozen=True)
class Settings:
    """Immutable run settings; defaults are the production values."""

    bzn: str = "DE-LU"
    timezone: str = DEFAULT_TIMEZONE
    history_days: int = 1095
    window_hours: int = 3
    backtest_folds: int = 14
    outlook_days: int = 3
    band: float = 0.95
    api_url: str = "https://api.energy-charts.info/price"
    renewables_url: str = "https://api.energy-charts.info/public_power_forecast"
    renewables_country: str = "de"
    smard_base_url: str = "https://www.smard.de/app/chart_data"
    smard_price_filter: str = "4169"
    smard_price_region: str = "DE-LU"
    smard_renewables_region: str = "DE"
    use_renewables: bool = True
    cache_dir: str | None = None
    cache_ttl_seconds: float = 300.0
    request_attempts: int = 4
    request_backoff_seconds: float = 5.0

    def __post_init__(self) -> None:
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown timezone: {self.timezone!r}") from exc
        if self.history_days < 1:
            raise ValueError("history_days must be at least 1")
        if self.window_hours < 1:
            raise ValueError("window_hours must be at least 1")
        if self.backtest_folds < 1:
            raise ValueError("backtest_folds must be at least 1")
        if self.request_attempts < 1:
            raise ValueError("request_attempts must be at least 1")
        if self.request_backoff_seconds < 0.0:
            raise ValueError("request_backoff_seconds must not be negative")
        if self.cache_ttl_seconds < 0.0:
            raise ValueError("cache_ttl_seconds must not be negative")
        if self.outlook_days < 0:
            raise ValueError("outlook_days must not be negative")


DEFAULT_SETTINGS = Settings()
