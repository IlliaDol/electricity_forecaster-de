"""Tunables: the single owner of every constant. See docs/architecture.md (Settings)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Immutable run settings; defaults are the production values."""

    bzn: str = "DE-LU"
    timezone: str = "Europe/Berlin"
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
    request_attempts: int = 4
    request_backoff_seconds: float = 5.0

    def __post_init__(self) -> None:
        if self.request_attempts < 1:
            raise ValueError("request_attempts must be at least 1")
        if self.request_backoff_seconds < 0.0:
            raise ValueError("request_backoff_seconds must not be negative")
        if self.outlook_days < 0:
            raise ValueError("outlook_days must not be negative")


DEFAULT_SETTINGS = Settings()
