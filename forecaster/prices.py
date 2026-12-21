"""Time axis, data contracts, and API fetches for DE-LU prices and renewables.

The public price series contract: float ct/kWh values, indexed by tz-aware
Europe/Berlin hour-start timestamps, sorted, unique, without gaps or NaNs.
Only this module performs network I/O.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import time
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from .config import DEFAULT_SETTINGS, Settings

REQUIRED_KEYS = ("unix_seconds", "price", "unit", "deprecated")
FORECAST_KEYS = (
    "unix_seconds",
    "forecast_values",
    "production_type",
    "forecast_type",
    "deprecated",
)
EXPECTED_UNIT = "EUR / MWh"
EXPECTED_FORECAST_TYPE = "day-ahead"
RENEWABLE_TYPES = ("solar", "wind_onshore", "wind_offshore", "load")
RENEWABLE_COLUMNS = {
    "solar": "solar_gw",
    "wind_onshore": "wind_onshore_gw",
    "wind_offshore": "wind_offshore_gw",
    "load": "load_gw",
}
MEGAWATT_PER_GIGAWATT = 1000.0
QUARTER = pd.Timedelta(minutes=15)
MAX_REPAIRABLE_GAP = pd.Timedelta(hours=3)
REQUEST_TIMEOUT_SECONDS = 30.0


class DataError(ValueError):
    """Raised when the Energy-Charts payload or request violates the contract."""


def _validate_quarter_hour_index(raw_index: pd.DatetimeIndex, label: str) -> None:
    """Check 15-minute alignment and reject gaps longer than the repair limit."""
    if not raw_index.is_monotonic_increasing or not raw_index.is_unique:
        raise DataError("unix_seconds must be strictly increasing")
    if (raw_index != raw_index.floor("15min")).any():
        raise DataError("timestamps are not aligned to 15-minute boundaries")
    for position in range(len(raw_index) - 1):
        step = raw_index[position + 1] - raw_index[position]
        if step > QUARTER + MAX_REPAIRABLE_GAP:
            missing = step - QUARTER
            at = raw_index[position].tz_convert("Europe/Berlin")
            raise DataError(
                f"{label} has a gap of {missing} after {at:%Y-%m-%d %H:%M %Z}; "
                f"gaps longer than {MAX_REPAIRABLE_GAP} are not repaired"
            )


def _repair_quarter_hour_gaps(raw: pd.Series) -> pd.Series:
    """Fill missing quarter-hours by time interpolation; gaps were length-checked."""
    if len(raw) < 2:
        return raw
    grid = pd.date_range(raw.index[0], raw.index[-1], freq=QUARTER)
    if len(grid) == len(raw):
        return raw
    return raw.reindex(grid).interpolate(method="time")


def parse_payload(payload: dict) -> pd.Series:
    """Validate a raw Energy-Charts payload and return hourly ct/kWh prices."""
    if not isinstance(payload, dict):
        raise DataError("payload must be a JSON object")

    missing = [key for key in REQUIRED_KEYS if key not in payload]
    if missing:
        raise DataError(f"missing key(s): {', '.join(missing)}")

    if payload["unit"] != EXPECTED_UNIT:
        raise DataError(f"unexpected unit: {payload['unit']!r}")

    if payload["deprecated"]:
        raise DataError("payload is deprecated")

    unix_seconds = payload["unix_seconds"]
    prices = payload["price"]
    if not isinstance(unix_seconds, list) or not isinstance(prices, list):
        raise DataError("unix_seconds and price must be lists")
    if not unix_seconds or not prices:
        raise DataError("payload is empty")
    if len(unix_seconds) != len(prices):
        raise DataError("unix_seconds and price have different lengths")

    try:
        raw_index = pd.to_datetime(unix_seconds, unit="s", utc=True)
    except (TypeError, ValueError, OverflowError) as exc:
        raise DataError("unix_seconds are not valid epoch seconds") from exc
    if raw_index.isna().any():
        raise DataError("unix_seconds contains nulls")

    _validate_quarter_hour_index(raw_index, "price series")

    try:
        raw_prices = pd.Series(prices, index=raw_index, dtype="float64")
    except (TypeError, ValueError) as exc:
        raise DataError("price contains non-numeric values") from exc
    if raw_prices.isna().any():
        raise DataError("price contains nulls")

    hourly = _repair_quarter_hour_gaps(raw_prices).resample("1h").mean() / 10.0
    if hourly.isna().any():
        raise DataError("hourly series contains nulls")

    hourly.index = hourly.index.tz_convert("Europe/Berlin")
    hourly.name = "ct_kwh"
    return hourly


def parse_renewables_payload(payload: dict, *, production_type: str) -> pd.Series:
    """Validate a public-power-forecast payload and return hourly GW values."""
    if production_type not in RENEWABLE_COLUMNS:
        raise ValueError(f"unknown renewable production type: {production_type!r}")
    if not isinstance(payload, dict):
        raise DataError("renewables payload must be a JSON object")

    missing = [key for key in FORECAST_KEYS if key not in payload]
    if missing:
        raise DataError(f"missing key(s): {', '.join(missing)}")

    if payload["deprecated"]:
        raise DataError("renewables payload is deprecated")

    if payload["production_type"] != production_type:
        raise DataError(
            f"unexpected production_type: {payload['production_type']!r}, "
            f"expected {production_type!r}"
        )

    if payload["forecast_type"] != EXPECTED_FORECAST_TYPE:
        raise DataError(
            f"unexpected forecast_type: {payload['forecast_type']!r}, "
            f"expected {EXPECTED_FORECAST_TYPE!r}"
        )

    unix_seconds = payload["unix_seconds"]
    values = payload["forecast_values"]
    if not isinstance(unix_seconds, list) or not isinstance(values, list):
        raise DataError("unix_seconds and forecast_values must be lists")
    if not unix_seconds or not values:
        raise DataError("payload is empty")
    if len(unix_seconds) != len(values):
        raise DataError("unix_seconds and forecast_values have different lengths")

    try:
        raw_index = pd.to_datetime(unix_seconds, unit="s", utc=True)
    except (TypeError, ValueError, OverflowError) as exc:
        raise DataError("unix_seconds are not valid epoch seconds") from exc
    if raw_index.isna().any():
        raise DataError("unix_seconds contains nulls")

    _validate_quarter_hour_index(raw_index, f"{production_type} forecast")

    try:
        raw_values = pd.Series(values, index=raw_index, dtype="float64")
    except (TypeError, ValueError) as exc:
        raise DataError("forecast_values contains non-numeric values") from exc
    if raw_values.isna().any():
        raise DataError("forecast_values contains nulls")

    hourly = (
        _repair_quarter_hour_gaps(raw_values).resample("1h").mean()
        / MEGAWATT_PER_GIGAWATT
    )
    if hourly.isna().any():
        raise DataError("hourly renewables series contains nulls")

    hourly.index = hourly.index.tz_convert("Europe/Berlin")
    hourly.name = RENEWABLE_COLUMNS[production_type]
    return hourly


def request_dates(settings: Settings, today: date) -> tuple[date, date]:
    """Return the inclusive Berlin-date range: history_days ending tomorrow."""
    end = today + timedelta(days=1)
    start = end - timedelta(days=settings.history_days - 1)
    return start, end


def _local_now(now: datetime | None, tz: ZoneInfo) -> datetime:
    if now is None:
        return datetime.now(tz)
    if now.tzinfo is None:
        return now.replace(tzinfo=tz)
    return now.astimezone(tz)


def _get_json(
    url: str,
    params: dict,
    *,
    session: requests.Session | None,
    settings: Settings,
    label: str,
):
    """GET a JSON payload, retrying timeouts, connection errors, HTTP 429 and 5xx."""
    get = session.get if session is not None else requests.get
    attempts = settings.request_attempts
    delay = settings.request_backoff_seconds
    last_error: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            response = get(url, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
            response.raise_for_status()
            return response.json()
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            last_error = exc
            retryable = status is None or status == 429 or status >= 500
            if not retryable:
                raise DataError(f"{label} request failed: {exc}") from exc
        except (requests.Timeout, requests.ConnectionError) as exc:
            last_error = exc
        except ValueError as exc:
            raise DataError(f"{label} returned invalid JSON: {exc}") from exc
        except requests.RequestException as exc:
            raise DataError(f"{label} request failed: {exc}") from exc
        if attempt < attempts:
            time.sleep(delay)
            delay *= 2.0

    raise DataError(f"{label} request failed after {attempts} attempt(s): {last_error}")


def fetch_prices(
    settings: Settings = DEFAULT_SETTINGS,
    *,
    now: datetime | None = None,
    session: requests.Session | None = None,
) -> pd.Series:
    """Fetch the history window from Energy-Charts and return a clean price series."""
    tz = ZoneInfo(settings.timezone)
    now = _local_now(now, tz)
    start, end = request_dates(settings, now.date())
    params = {
        "bzn": settings.bzn,
        "start": start.isoformat(),
        "end": end.isoformat(),
    }
    payload = _get_json(
        settings.api_url,
        params,
        session=session,
        settings=settings,
        label="price API",
    )
    return parse_payload(payload)


def fetch_renewables(
    settings: Settings = DEFAULT_SETTINGS,
    *,
    now: datetime | None = None,
    session: requests.Session | None = None,
) -> pd.DataFrame:
    """Fetch day-ahead solar, wind and load forecasts as hourly GW columns."""
    tz = ZoneInfo(settings.timezone)
    now = _local_now(now, tz)
    start, end = request_dates(settings, now.date())
    series: list[pd.Series] = []

    for production_type in RENEWABLE_TYPES:
        params = {
            "country": settings.renewables_country,
            "production_type": production_type,
            "forecast_type": EXPECTED_FORECAST_TYPE,
            "start": start.isoformat(),
            "end": end.isoformat(),
        }
        payload = _get_json(
            settings.renewables_url,
            params,
            session=session,
            settings=settings,
            label=f"renewables API ({production_type})",
        )
        series.append(
            parse_renewables_payload(payload, production_type=production_type)
        )

    frame = pd.concat(series, axis=1, join="inner")
    if frame.isna().any().any():
        raise DataError("renewables series do not share a complete hourly index")
    return frame


def berlin_day_hours(day: date) -> pd.DatetimeIndex:
    """Return the Europe/Berlin hour-start timestamps of one calendar day."""
    start = pd.Timestamp(day.isoformat(), tz="Europe/Berlin")
    end = pd.Timestamp((day + timedelta(days=1)).isoformat(), tz="Europe/Berlin")
    return pd.date_range(start=start, end=end, freq="1h", inclusive="left")


def complete_days(series: pd.Series) -> list[date]:
    """Return the contiguous run of complete Berlin days from the series start."""
    if series.empty:
        return []

    complete: list[date] = []
    day = series.index[0].date()
    last_day = series.index[-1].date()

    while day <= last_day:
        expected = berlin_day_hours(day)
        if not expected.isin(series.index).all():
            break
        complete.append(day)
        day += timedelta(days=1)

    return complete
