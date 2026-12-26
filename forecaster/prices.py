"""Time axis, data contracts, and API fetches for DE-LU prices and renewables.

The public price series contract: float ct/kWh values, indexed by tz-aware
local hour-start timestamps (default Europe/Berlin), sorted, unique, without
gaps or NaNs. Only this module performs network I/O.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from .config import DEFAULT_SETTINGS, DEFAULT_TIMEZONE, Settings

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
EUR_MWH_PER_CT_KWH = 10.0
SMARD_HOUR = pd.Timedelta(hours=1)
SMARD_WEEK = pd.Timedelta(days=7)
SMARD_FORECAST_FILTERS = {
    "solar": "125",
    "wind_onshore": "123",
    "wind_offshore": "3791",
    "load": "411",
}
QUARTER = pd.Timedelta(minutes=15)
MAX_REPAIRABLE_GAP = pd.Timedelta(hours=3)
REQUEST_TIMEOUT_SECONDS = 30.0


class DataError(ValueError):
    """Raised when the Energy-Charts payload or request violates the contract."""


def _validate_quarter_hour_index(raw_index: pd.DatetimeIndex, label: str, timezone: str) -> None:
    """Check 15-minute alignment and reject gaps longer than the repair limit."""
    if not raw_index.is_monotonic_increasing or not raw_index.is_unique:
        raise DataError("unix_seconds must be strictly increasing")
    if (raw_index != raw_index.floor("15min")).any():
        raise DataError("timestamps are not aligned to 15-minute boundaries")
    for position in range(len(raw_index) - 1):
        step = raw_index[position + 1] - raw_index[position]
        if step > QUARTER + MAX_REPAIRABLE_GAP:
            missing = step - QUARTER
            at = raw_index[position].tz_convert(timezone)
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


def _require_object(payload: object, label: str) -> dict:
    if not isinstance(payload, dict):
        raise DataError(f"{label} must be a JSON object")
    return payload


def _require_keys(payload: dict, keys: tuple[str, ...]) -> None:
    missing = [key for key in keys if key not in payload]
    if missing:
        raise DataError(f"missing key(s): {', '.join(missing)}")


def _validate_quarter_hour_values(
    unix_seconds: object,
    values: object,
    *,
    value_label: str,
    series_label: str,
    null_error: str,
    numeric_error: str,
    hourly_null_error: str,
    divisor: float,
    series_name: str,
    timezone: str,
) -> pd.Series:
    """Shared timestamp/list/null/resampling contract for Energy-Charts series."""
    if not isinstance(unix_seconds, list) or not isinstance(values, list):
        raise DataError(f"unix_seconds and {value_label} must be lists")
    if not unix_seconds or not values:
        raise DataError("payload is empty")
    if len(unix_seconds) != len(values):
        raise DataError(f"unix_seconds and {value_label} have different lengths")

    try:
        raw_index = pd.to_datetime(unix_seconds, unit="s", utc=True)
    except (TypeError, ValueError, OverflowError) as exc:
        raise DataError("unix_seconds are not valid epoch seconds") from exc
    if raw_index.isna().any():
        raise DataError("unix_seconds contains nulls")

    _validate_quarter_hour_index(raw_index, series_label, timezone)

    try:
        raw_values = pd.Series(values, index=raw_index, dtype="float64")
    except (TypeError, ValueError) as exc:
        raise DataError(numeric_error) from exc
    if raw_values.isna().any():
        raise DataError(null_error)

    hourly = _repair_quarter_hour_gaps(raw_values).resample("1h").mean() / divisor
    if hourly.isna().any():
        raise DataError(hourly_null_error)

    hourly.index = hourly.index.tz_convert(timezone)
    hourly.name = series_name
    return hourly


def parse_payload(payload: dict, *, timezone: str = DEFAULT_TIMEZONE) -> pd.Series:
    """Validate a raw Energy-Charts payload and return hourly ct/kWh prices."""
    payload = _require_object(payload, "payload")
    _require_keys(payload, REQUIRED_KEYS)

    if payload["unit"] != EXPECTED_UNIT:
        raise DataError(f"unexpected unit: {payload['unit']!r}")

    if payload["deprecated"]:
        raise DataError("payload is deprecated")

    return _validate_quarter_hour_values(
        payload["unix_seconds"],
        payload["price"],
        value_label="price",
        series_label="price series",
        null_error="price contains nulls",
        numeric_error="price contains non-numeric values",
        hourly_null_error="hourly series contains nulls",
        divisor=EUR_MWH_PER_CT_KWH,
        series_name="ct_kwh",
        timezone=timezone,
    )


def parse_renewables_payload(
    payload: dict,
    *,
    production_type: str,
    timezone: str = DEFAULT_TIMEZONE,
) -> pd.Series:
    """Validate a public-power-forecast payload and return hourly GW values."""
    if production_type not in RENEWABLE_COLUMNS:
        raise ValueError(f"unknown renewable production type: {production_type!r}")
    payload = _require_object(payload, "renewables payload")
    _require_keys(payload, FORECAST_KEYS)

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

    return _validate_quarter_hour_values(
        payload["unix_seconds"],
        payload["forecast_values"],
        value_label="forecast_values",
        series_label=f"{production_type} forecast",
        null_error="forecast_values contains nulls",
        numeric_error="forecast_values contains non-numeric values",
        hourly_null_error="hourly renewables series contains nulls",
        divisor=MEGAWATT_PER_GIGAWATT,
        series_name=RENEWABLE_COLUMNS[production_type],
        timezone=timezone,
    )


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


def _cache_path(settings: Settings, url: str, params: dict) -> Path | None:
    if settings.cache_dir is None:
        return None
    canonical = json.dumps(
        {"url": url, "params": params},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    key = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return Path(settings.cache_dir) / f"{key}.json"


def _cache_read(
    settings: Settings,
    url: str,
    params: dict,
    *,
    immutable: bool,
) -> Any | None:
    path = _cache_path(settings, url, params)
    if path is None or not path.exists():
        return None
    try:
        envelope = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(envelope, dict) or "payload" not in envelope:
            raise ValueError("invalid cache envelope")
        if not immutable:
            if settings.cache_ttl_seconds <= 0.0:
                return None
            saved_at = float(envelope.get("saved_at", 0.0))
            if time.time() - saved_at > settings.cache_ttl_seconds:
                return None
        return envelope["payload"]
    except (OSError, ValueError, TypeError) as exc:
        print(f"warning: cache read failed for {url}: {exc}", file=sys.stderr)
        return None


def _cache_write(
    settings: Settings,
    url: str,
    params: dict,
    payload: Any,
) -> None:
    path = _cache_path(settings, url, params)
    if path is None:
        return
    temporary = path.with_name(f"{path.name}.{time.time_ns()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        envelope = {"saved_at": time.time(), "url": url, "params": params, "payload": payload}
        temporary.write_text(json.dumps(envelope, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
    except (OSError, TypeError, ValueError) as exc:
        print(f"warning: cache write failed for {url}: {exc}", file=sys.stderr)
        if temporary.exists():
            try:
                temporary.unlink()
            except OSError:
                pass


def _get_json(
    url: str,
    params: dict,
    *,
    session: requests.Session | None,
    settings: Settings,
    label: str,
    cache_immutable: bool = False,
) -> Any:
    """GET a JSON payload with disk caching, retries and exponential backoff."""
    cached = _cache_read(settings, url, params, immutable=cache_immutable)
    if cached is not None:
        return cached
    get = session.get if session is not None else requests.get
    attempts = settings.request_attempts
    delay = settings.request_backoff_seconds
    last_error: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            response = get(url, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
            response.raise_for_status()
            payload = response.json()
            _cache_write(settings, url, params, payload)
            return payload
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


def _ec_year_chunks(
    start: date,
    end: date,
    today: date,
) -> list[tuple[date, date, bool]]:
    """Split an Energy-Charts date range into stable calendar-year chunks.

    A window contained in one calendar year requests only that window; multi-year
    windows keep calendar-year chunks so historical cache keys stay stable.
    Chunks ending at least two days before ``today`` are immutable history;
    chunks touching recent/today/tomorrow data refresh under the cache TTL.
    """
    cutoff = today - timedelta(days=2)
    if start.year == end.year:
        return [(start, end, end <= cutoff)]
    chunks: list[tuple[date, date, bool]] = []
    for year in range(start.year, end.year + 1):
        chunk_start = date(year, 1, 1)
        chunk_end = end if year == end.year else date(year, 12, 31)
        chunks.append((chunk_start, chunk_end, chunk_end <= cutoff))
    return chunks


def _window_bounds(start: date, end: date, timezone: str) -> tuple[float, float]:
    start_ts = pd.Timestamp(start.isoformat(), tz=timezone)
    end_ts = pd.Timestamp((end + timedelta(days=1)).isoformat(), tz=timezone)
    return start_ts.timestamp(), end_ts.timestamp()


def _trim_ec_payload(
    payload: Any,
    *,
    timestamp_key: str,
    value_key: str,
    start: date,
    end: date,
    timezone: str,
) -> Any:
    """Drop out-of-window rows from a raw Energy-Charts payload before parsing."""
    if not isinstance(payload, dict):
        return payload
    timestamps = payload.get(timestamp_key)
    values = payload.get(value_key)
    if (
        not isinstance(timestamps, list)
        or not isinstance(values, list)
        or len(timestamps) != len(values)
    ):
        return payload
    low, high = _window_bounds(start, end, timezone)
    kept_timestamps: list[Any] = []
    kept_values: list[Any] = []
    for timestamp, value in zip(timestamps, values, strict=True):
        if (
            not isinstance(timestamp, (int, float))
            or isinstance(timestamp, bool)
            or low <= float(timestamp) < high
        ):
            kept_timestamps.append(timestamp)
            kept_values.append(value)
    if len(kept_timestamps) == len(timestamps):
        return payload
    trimmed = dict(payload)
    trimmed[timestamp_key] = kept_timestamps
    trimmed[value_key] = kept_values
    return trimmed


def _combine_ec_payloads(
    payloads: list[Any], *, timestamp_key: str, value_key: str, label: str
) -> dict:
    if not payloads:
        raise DataError(f"{label} returned no payloads")
    first = payloads[0]
    if not isinstance(first, dict):
        raise DataError(f"{label} returned an unexpected payload")
    metadata_keys = [
        key for key in first if key not in {timestamp_key, value_key}
    ]
    combined = dict(first)
    merged_timestamps: list = []
    merged_values: list = []
    for payload in payloads:
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get(timestamp_key), list)
            or not isinstance(payload.get(value_key), list)
        ):
            raise DataError(f"{label} returned an unexpected payload shape")
        for key in metadata_keys:
            if key not in payload or payload[key] != first[key]:
                raise DataError(f"{label} chunk metadata mismatch for {key!r}")
        if set(payload) != set(first):
            raise DataError(f"{label} chunk metadata keys differ")
        merged_timestamps.extend(payload[timestamp_key])
        merged_values.extend(payload[value_key])
    combined[timestamp_key] = merged_timestamps
    combined[value_key] = merged_values
    return combined


def _filter_window(series: pd.Series, start: date, end: date, timezone: str) -> pd.Series:
    start_ts = pd.Timestamp(start.isoformat(), tz=timezone)
    end_ts = pd.Timestamp((end + timedelta(days=1)).isoformat(), tz=timezone)
    return series.loc[(series.index >= start_ts) & (series.index < end_ts)]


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
    if settings.cache_dir is not None:
        chunks = _ec_year_chunks(start, end, now.date())
        payloads = [
            _trim_ec_payload(
                _get_json(
                    settings.api_url,
                    {
                        "bzn": settings.bzn,
                        "start": chunk_start.isoformat(),
                        "end": chunk_end.isoformat(),
                    },
                    session=session,
                    settings=settings,
                    label="price API",
                    cache_immutable=immutable,
                ),
                timestamp_key="unix_seconds",
                value_key="price",
                start=start,
                end=end,
                timezone=settings.timezone,
            )
            for chunk_start, chunk_end, immutable in chunks
        ]
        payload = _combine_ec_payloads(
            payloads,
            timestamp_key="unix_seconds",
            value_key="price",
            label="price API",
        )
        filtered = _filter_window(
            parse_payload(payload, timezone=settings.timezone),
            start,
            end,
            settings.timezone,
        )
        if filtered.empty:
            raise DataError("price API returned no values in the requested window")
        return filtered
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
    return parse_payload(payload, timezone=settings.timezone)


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
    chunks = _ec_year_chunks(start, end, now.date()) if settings.cache_dir is not None else []
    series: list[pd.Series] = []

    for production_type in RENEWABLE_TYPES:
        base_params = {
            "country": settings.renewables_country,
            "production_type": production_type,
            "forecast_type": EXPECTED_FORECAST_TYPE,
        }
        if settings.cache_dir is not None:
            payloads = [
                _trim_ec_payload(
                    _get_json(
                        settings.renewables_url,
                        {
                            **base_params,
                            "start": chunk_start.isoformat(),
                            "end": chunk_end.isoformat(),
                        },
                        session=session,
                        settings=settings,
                        label=f"renewables API ({production_type})",
                        cache_immutable=immutable,
                    ),
                    timestamp_key="unix_seconds",
                    value_key="forecast_values",
                    start=start,
                    end=end,
                    timezone=settings.timezone,
                )
                for chunk_start, chunk_end, immutable in chunks
            ]
            payload = _combine_ec_payloads(
                payloads,
                timestamp_key="unix_seconds",
                value_key="forecast_values",
                label=f"renewables API ({production_type})",
            )
        else:
            payload = _get_json(
                settings.renewables_url,
                {**base_params, "start": start.isoformat(), "end": end.isoformat()},
                session=session,
                settings=settings,
                label=f"renewables API ({production_type})",
            )
        parsed = parse_renewables_payload(
            payload,
            production_type=production_type,
            timezone=settings.timezone,
        )
        if settings.cache_dir is not None:
            parsed = _filter_window(parsed, start, end, settings.timezone)
            if parsed.empty:
                raise DataError(
                    f"renewables API ({production_type}) returned no values in the requested window"
                )
        series.append(parsed)

    frame = pd.concat(series, axis=1, join="inner")
    if frame.isna().any().any():
        raise DataError("renewables series do not share a complete hourly index")
    return frame


def _fetch_smard_hourly_series(
    settings: Settings,
    *,
    filter_id: str,
    region: str,
    label: str,
    divisor: float,
    name: str,
    now: datetime | None,
    session: requests.Session | None,
) -> pd.Series:
    """Fetch one SMARD hourly series over the run window as a clean Berlin series."""
    tz = ZoneInfo(settings.timezone)
    local_now = _local_now(now, tz)
    start, end = request_dates(settings, local_now.date())
    win_start = pd.Timestamp(start.isoformat(), tz=settings.timezone)
    win_end = pd.Timestamp((end + timedelta(days=1)).isoformat(), tz=settings.timezone)
    base = settings.smard_base_url.rstrip("/")
    index_payload = _get_json(
        f"{base}/{filter_id}/{region}/index_hour.json",
        {},
        session=session,
        settings=settings,
        label=f"SMARD {label} index",
    )
    if not isinstance(index_payload, dict) or not isinstance(index_payload.get("timestamps"), list):
        raise DataError(f"SMARD {label} index has an unexpected shape")
    raw_timestamps = index_payload["timestamps"]
    if not raw_timestamps:
        raise DataError(f"SMARD {label} index is empty")
    try:
        chunk_starts = pd.to_datetime(raw_timestamps, unit="ms", utc=True)
    except (TypeError, ValueError, OverflowError) as exc:
        raise DataError(f"SMARD {label} index timestamps are invalid") from exc
    if chunk_starts.isna().any():
        raise DataError(f"SMARD {label} index timestamps contain nulls")
    selected = [
        raw
        for raw, ts in zip(raw_timestamps, chunk_starts, strict=False)
        if ts + SMARD_WEEK > win_start and ts < win_end
    ]
    if not selected:
        raise DataError(f"SMARD {label} index has no chunks for the requested window")

    points: dict[int, float] = {}
    cutoff = pd.Timestamp(local_now.date() - timedelta(days=2), tz=settings.timezone)
    for raw_ts in selected:
        chunk_ts = pd.to_datetime(raw_ts, unit="ms", utc=True).tz_convert(settings.timezone)
        immutable = chunk_ts + SMARD_WEEK <= cutoff
        chunk = _get_json(
            f"{base}/{filter_id}/{region}/{filter_id}_{region}_hour_{raw_ts}.json",
            {},
            session=session,
            settings=settings,
            label=f"SMARD {label} chunk {raw_ts}",
            cache_immutable=immutable,
        )
        if not isinstance(chunk, dict) or not isinstance(chunk.get("series"), list):
            raise DataError(f"SMARD {label} chunk {raw_ts} has an unexpected shape")
        for point in chunk["series"]:
            if not (isinstance(point, (list, tuple)) and len(point) == 2):
                raise DataError(f"SMARD {label} chunk {raw_ts} has a malformed point")
            ms, value = point
            if value is None:
                continue
            if not isinstance(ms, (int, float)) or isinstance(ms, bool):
                raise DataError(f"SMARD {label} chunk {raw_ts} has a malformed timestamp")
            try:
                numeric = float(value)
            except (TypeError, ValueError) as exc:
                raise DataError(f"SMARD {label} chunk {raw_ts} has a non-numeric value") from exc
            if not math.isfinite(numeric):
                raise DataError(f"SMARD {label} chunk {raw_ts} has a non-finite value")
            points[int(ms)] = numeric
    if not points:
        raise DataError(f"SMARD {label} returned no hourly values")

    utc_index = pd.to_datetime(list(points.keys()), unit="ms", utc=True)
    series = pd.Series(list(points.values()), index=utc_index, dtype="float64").sort_index()
    series.index = series.index.tz_convert(settings.timezone)
    series = series.loc[(series.index >= win_start) & (series.index < win_end)]
    if series.empty:
        raise DataError(f"SMARD {label} has no values in the requested window")
    if not series.index.is_monotonic_increasing or not series.index.is_unique:
        raise DataError(f"SMARD {label} timestamps are not strictly increasing")
    if (
        (series.index.minute != 0).any()
        or (series.index.second != 0).any()
        or (series.index.microsecond != 0).any()
        or (series.index.nanosecond != 0).any()
    ):
        raise DataError(f"SMARD {label} timestamps are not aligned to hour boundaries")
    for position in range(len(series) - 1):
        step = series.index[position + 1] - series.index[position]
        if step > SMARD_HOUR + MAX_REPAIRABLE_GAP:
            missing = step - SMARD_HOUR
            at = series.index[position]
            raise DataError(
                f"SMARD {label} has a gap of {missing} after {at:%Y-%m-%d %H:%M %Z}; "
                f"gaps longer than {MAX_REPAIRABLE_GAP} are not repaired"
            )
    if len(series) >= 2:
        grid = pd.date_range(series.index[0], series.index[-1], freq="1h")
        if len(grid) != len(series):
            series = series.reindex(grid).interpolate(method="time")
    if series.isna().any():
        raise DataError(f"SMARD {label} hourly series contains nulls")
    series = series / divisor
    series.name = name
    return series


def fetch_prices_smard(
    settings: Settings = DEFAULT_SETTINGS,
    *,
    now: datetime | None = None,
    session: requests.Session | None = None,
) -> pd.Series:
    """Fetch DE-LU day-ahead prices from SMARD (fallback when Energy-Charts is down)."""
    tz = ZoneInfo(settings.timezone)
    resolved_now = _local_now(now, tz)
    active = session if session is not None else requests.Session()
    try:
        return _fetch_smard_hourly_series(
            settings,
            filter_id=settings.smard_price_filter,
            region=settings.smard_price_region,
            label="price API",
            divisor=EUR_MWH_PER_CT_KWH,
            name="ct_kwh",
            now=resolved_now,
            session=active,
        )
    finally:
        if session is None:
            active.close()


def fetch_renewables_smard(
    settings: Settings = DEFAULT_SETTINGS,
    *,
    now: datetime | None = None,
    session: requests.Session | None = None,
) -> pd.DataFrame:
    """Fetch SMARD day-ahead solar, wind and load forecast history as hourly GW columns."""
    tz = ZoneInfo(settings.timezone)
    resolved_now = _local_now(now, tz)
    active = session if session is not None else requests.Session()
    try:
        series: list[pd.Series] = []
        for production_type in RENEWABLE_TYPES:
            series.append(
                _fetch_smard_hourly_series(
                    settings,
                    filter_id=SMARD_FORECAST_FILTERS[production_type],
                    region=settings.smard_renewables_region,
                    label=f"renewables API ({production_type})",
                    divisor=MEGAWATT_PER_GIGAWATT,
                    name=RENEWABLE_COLUMNS[production_type],
                    now=resolved_now,
                    session=active,
                )
            )
        frame = pd.concat(series, axis=1, join="inner")
        if frame.isna().any().any():
            raise DataError("renewables series do not share a complete hourly index")
        return frame
    finally:
        if session is None:
            active.close()


def berlin_day_hours(day: date, timezone: str = DEFAULT_TIMEZONE) -> pd.DatetimeIndex:
    """Return the hour-start timestamps of one calendar day in ``timezone``."""
    start = pd.Timestamp(day.isoformat(), tz=timezone)
    end = pd.Timestamp((day + timedelta(days=1)).isoformat(), tz=timezone)
    return pd.date_range(start=start, end=end, freq="1h", inclusive="left")


def complete_days(series: pd.Series, timezone: str = DEFAULT_TIMEZONE) -> list[date]:
    """Return the contiguous run of complete local days from the series start."""
    if series.empty:
        return []
    local_index = series.index.tz_convert(timezone) if series.index.tz is not None else series.index
    if not isinstance(local_index, pd.DatetimeIndex):
        raise ValueError("series index must be a DatetimeIndex")
    first_day = local_index[0].date()
    last_day = local_index[-1].date()
    day_starts = pd.date_range(
        pd.Timestamp(first_day.isoformat(), tz=timezone),
        pd.Timestamp((last_day + timedelta(days=1)).isoformat(), tz=timezone),
        freq="D",
        inclusive="both",
    )
    if local_index.tz is None:
        day_starts = day_starts.tz_localize(None)
    expected_hours = (
        (day_starts[1:] - day_starts[:-1]) / pd.Timedelta(hours=1)
    ).to_numpy(dtype=float)
    observed = (
        pd.Series(1, index=local_index.normalize())
        .groupby(level=0)
        .sum()
        .reindex(day_starts[:-1], fill_value=0)
        .to_numpy(dtype=float)
    )
    complete = observed == expected_hours
    stop = next(
        (position for position, is_complete in enumerate(complete) if not is_complete),
        len(complete),
    )
    return [stamp.date() for stamp in day_starts[:stop]]
