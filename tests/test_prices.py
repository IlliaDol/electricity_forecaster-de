"""Contract tests for ``forecaster.prices`` — offline, no network.

The implementation lives in ``forecaster/prices.py`` (written by hand).
Run from the repo root::

    python -m pytest tests/test_prices.py -q

What the module must expose:

* ``parse_payload(payload) -> pandas.Series``: validate the raw Energy-Charts payload,
  convert EUR/MWh to ct/kWh (divide by 10), resample 15-minute points to hourly in UTC,
  repair short quarter-hour gaps by interpolation, and return a float Series indexed by
  Europe/Berlin hour-start timestamps.
* ``parse_renewables_payload(payload, production_type=...) -> pandas.Series``: validate a
  public-power-forecast payload and return hourly GW values with a documented column name.
* ``berlin_day_hours(day) -> pandas.DatetimeIndex``: the hour-start timestamps of one
  Europe/Berlin calendar day (23, 24 or 25 hours around DST).
* ``complete_days(series) -> list[datetime.date]``: the contiguous run of fully published
  Berlin days from the start of a parsed series; a partial or missing tail does not count.
* ``DataError``: the one exception type raised on any payload-contract violation.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest
import requests

from forecaster.config import Settings
from forecaster.prices import (
    DataError,
    berlin_day_hours,
    complete_days,
    fetch_prices,
    fetch_prices_smard,
    fetch_renewables,
    fetch_renewables_smard,
    parse_payload,
    parse_renewables_payload,
    request_dates,
)

FIXTURE = Path(__file__).parent / "fixtures" / "price_response.json"

SPRING_FORWARD = date(2026, 3, 29)  # 23-hour Berlin day
FALL_BACK = date(2026, 10, 25)  # 25-hour Berlin day
NORMAL_DAY = date(2026, 12, 18)  # 24-hour Berlin day
NOW = datetime(2026, 12, 20, 18, 0, tzinfo=ZoneInfo("Europe/Berlin"))


def load_payload() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def make_payload(start_berlin: pd.Timestamp, prices_eur_mwh: list[float]) -> dict:
    """Synthetic API payload: consecutive quarter-hours from a Europe/Berlin start."""
    quarters = pd.date_range(start=start_berlin, periods=len(prices_eur_mwh), freq="15min")
    return {
        "license_info": "test fixture",
        "unix_seconds": [int(ts.timestamp()) for ts in quarters],
        "price": list(prices_eur_mwh),
        "unit": "EUR / MWh",
        "deprecated": False,
    }


def day_payload(day: date, price_eur_mwh: float = 100.0) -> dict:
    """Synthetic payload covering one full Berlin calendar day (92, 96 or 100 quarters)."""
    start = pd.Timestamp(f"{day.isoformat()} 00:00", tz="Europe/Berlin")
    end = pd.Timestamp(f"{(day + timedelta(days=1)).isoformat()} 00:00", tz="Europe/Berlin")
    quarters = pd.date_range(start=start, end=end, freq="15min", inclusive="left")
    return make_payload(start, [price_eur_mwh] * len(quarters))


def forecast_payload(
    start_berlin: pd.Timestamp,
    values_mw: list[float],
    *,
    production_type: str = "solar",
    forecast_type: str = "day-ahead",
) -> dict:
    """Synthetic public-power-forecast payload: quarter-hours of MW values."""
    quarters = pd.date_range(start=start_berlin, periods=len(values_mw), freq="15min")
    return {
        "unix_seconds": [int(ts.timestamp()) for ts in quarters],
        "forecast_values": list(values_mw),
        "production_type": production_type,
        "forecast_type": forecast_type,
        "deprecated": False,
    }


# --- parse_payload: happy paths -------------------------------------------------


def test_parse_fixture_yields_hourly_ct_per_kwh_in_berlin_time():
    series = parse_payload(load_payload())

    assert isinstance(series, pd.Series)
    assert pd.api.types.is_float_dtype(series.dtype)
    assert len(series) == 8  # 32 quarter-hours -> 8 hours
    assert isinstance(series.index, pd.DatetimeIndex)
    assert str(series.index.tz) == "Europe/Berlin"
    assert series.index.is_monotonic_increasing
    assert series.index.is_unique
    assert not series.isna().any()
    assert series.index[0] == pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    assert series.index[-1] == pd.Timestamp("2026-12-18 07:00", tz="Europe/Berlin")
    # 4 quarter-hours averaged per hour, then EUR/MWh divided by 10
    assert series.iloc[0] == pytest.approx(15.7385)
    assert series.iloc[-1] == pytest.approx(16.71875)


def test_parse_keeps_negative_prices():
    start = pd.Timestamp("2026-01-01 00:00", tz="Europe/Berlin")
    series = parse_payload(make_payload(start, [-50.0] * 4))

    assert len(series) == 1
    assert series.iloc[0] == pytest.approx(-5.0)


def test_parse_fall_back_day_has_25_hourly_points():
    series = parse_payload(day_payload(FALL_BACK))

    assert len(series) == 25
    assert str(series.index.tz) == "Europe/Berlin"
    assert series.index.is_monotonic_increasing
    assert series.index.is_unique
    assert not series.isna().any()


def test_parse_repairs_a_missing_quarter_hour_by_interpolation():
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    prices = [float(value) for value in range(32)]
    payload = make_payload(start, prices)
    del payload["unix_seconds"][10]  # 02:30, between 9 and 11 EUR/MWh
    del payload["price"][10]

    series = parse_payload(payload)

    assert len(series) == 8
    assert not series.isna().any()
    # Hour 02 holds 8, 9, interpolated 10, 11 EUR/MWh -> mean 9.5 -> 0.95 ct/kWh
    assert series.loc[pd.Timestamp("2026-12-18 02:00", tz="Europe/Berlin")] == pytest.approx(0.95)


def test_parse_repairs_a_gap_of_exactly_three_hours():
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    payload = make_payload(start, [100.0] * 32)  # 8 hours of quarter-hours
    del payload["unix_seconds"][8:20]  # 12 missing quarters = 3 hours
    del payload["price"][8:20]

    series = parse_payload(payload)

    assert len(series) == 8
    assert not series.isna().any()
    assert series.iloc[2] == pytest.approx(10.0)


# --- parse_payload: contract violations -----------------------------------------


def test_parse_rejects_mismatched_lengths():
    payload = load_payload()
    payload["price"] = payload["price"][:-1]
    with pytest.raises(DataError):
        parse_payload(payload)


def test_parse_rejects_missing_key():
    payload = load_payload()
    del payload["unix_seconds"]
    with pytest.raises(DataError):
        parse_payload(payload)


def test_parse_rejects_unexpected_unit():
    payload = load_payload()
    payload["unit"] = "EUR/MWh"
    with pytest.raises(DataError):
        parse_payload(payload)


def test_parse_rejects_deprecated_payload():
    payload = load_payload()
    payload["deprecated"] = True
    with pytest.raises(DataError):
        parse_payload(payload)


def test_parse_rejects_null_price():
    payload = load_payload()
    payload["price"][10] = None
    with pytest.raises(DataError):
        parse_payload(payload)


def test_parse_rejects_a_gap_longer_than_three_hours():
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    payload = make_payload(start, [100.0] * 32)
    del payload["unix_seconds"][8:22]  # 14 missing quarters = 3.5 hours
    del payload["price"][8:22]

    with pytest.raises(DataError, match="gap"):
        parse_payload(payload)


def test_parse_rejects_empty_payload():
    payload = load_payload()
    payload["unix_seconds"] = []
    payload["price"] = []
    with pytest.raises(DataError):
        parse_payload(payload)


# --- renewables payload parsing --------------------------------------------------


def test_parse_renewables_payload_resamples_to_hourly_gw():
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    payload = forecast_payload(start, [4000.0] * 8)  # 2 hours at 4000 MW

    series = parse_renewables_payload(payload, production_type="solar")

    assert series.name == "solar_gw"
    assert str(series.index.tz) == "Europe/Berlin"
    assert len(series) == 2
    assert not series.isna().any()
    assert series.iloc[0] == pytest.approx(4.0)


def test_parse_renewables_repairs_a_short_gap():
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    payload = forecast_payload(start, [1000.0] * 8)
    del payload["unix_seconds"][2]  # 00:30, between two 1000 MW points
    del payload["forecast_values"][2]

    series = parse_renewables_payload(payload, production_type="solar")

    assert len(series) == 2
    assert series.iloc[0] == pytest.approx(1.0)


def test_parse_renewables_rejects_wrong_production_type():
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    payload = forecast_payload(start, [1000.0] * 4, production_type="wind_onshore")

    with pytest.raises(DataError):
        parse_renewables_payload(payload, production_type="solar")


def test_parse_renewables_rejects_wrong_forecast_type():
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    payload = forecast_payload(start, [1000.0] * 4, forecast_type="intraday")

    with pytest.raises(DataError):
        parse_renewables_payload(payload, production_type="solar")


def test_parse_renewables_rejects_deprecated_and_null_payloads():
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")

    deprecated = forecast_payload(start, [1000.0] * 4)
    deprecated["deprecated"] = True
    with pytest.raises(DataError):
        parse_renewables_payload(deprecated, production_type="solar")

    nulled = forecast_payload(start, [1000.0] * 4)
    nulled["forecast_values"][1] = None
    with pytest.raises(DataError):
        parse_renewables_payload(nulled, production_type="solar")


def test_parse_renewables_rejects_a_gap_longer_than_three_hours():
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    payload = forecast_payload(start, [1000.0] * 32)
    del payload["unix_seconds"][8:22]
    del payload["forecast_values"][8:22]

    with pytest.raises(DataError, match="gap"):
        parse_renewables_payload(payload, production_type="solar")


# --- berlin_day_hours -----------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "expected_hours"),
    [
        (NORMAL_DAY, 24),
        (SPRING_FORWARD, 23),
        (FALL_BACK, 25),
    ],
)
def test_berlin_day_hours_counts_dst_days(day, expected_hours):
    hours = berlin_day_hours(day)

    assert isinstance(hours, pd.DatetimeIndex)
    assert str(hours.tz) == "Europe/Berlin"
    assert len(hours) == expected_hours
    assert hours.is_monotonic_increasing
    assert hours.is_unique
    assert hours[0] == pd.Timestamp(f"{day.isoformat()} 00:00", tz="Europe/Berlin")
    assert hours[-1] == pd.Timestamp(f"{day.isoformat()} 23:00", tz="Europe/Berlin")


# --- complete_days --------------------------------------------------------------


def test_complete_days_returns_full_days_in_order():
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    series = parse_payload(make_payload(start, [100.0] * (96 * 2)))

    assert complete_days(series) == [date(2026, 12, 18), date(2026, 12, 19)]


def test_complete_days_ignores_partial_tail():
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    # full Dec 18 + only 00:00-05:45 of Dec 19
    series = parse_payload(make_payload(start, [100.0] * (96 + 24)))

    assert complete_days(series) == [date(2026, 12, 18)]


def test_complete_days_counts_a_full_dst_day():
    series = parse_payload(day_payload(FALL_BACK))

    assert complete_days(series) == [FALL_BACK]


def test_complete_days_is_empty_for_a_partial_fixture():
    series = parse_payload(load_payload())

    assert complete_days(series) == []


# --- fetch / request dates ------------------------------------------------------


class FakeResponse:
    def __init__(self, payload=None, *, status_code: int = 200):
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error", response=self)

    def json(self):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


class FakeSession:
    """Replays outcomes in order; the last outcome repeats if called again."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls: list[dict] = []

    def get(self, url, *, params, timeout):
        self.calls.append({"url": url, "params": params, "timeout": timeout})
        if not self.outcomes:
            raise AssertionError("FakeSession ran out of outcomes")
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


FAST = Settings(request_attempts=3, request_backoff_seconds=0.0)


def smard_chunk(start_berlin: pd.Timestamp, values: list[float | None]) -> dict:
    """Synthetic SMARD weekly chunk: hourly points with Berlin-aligned timestamps."""
    hours = pd.date_range(start_berlin, periods=len(values), freq="1h")
    return {
        "meta_data": {"version": 1},
        "series": [
            [int(ts.timestamp() * 1000), value] for ts, value in zip(hours, values, strict=False)
        ],
    }


def smard_index(chunk_starts: list[pd.Timestamp]) -> dict:
    return {"timestamps": [int(ts.timestamp() * 1000) for ts in chunk_starts]}


def test_parse_names_series_ct_kwh():
    assert parse_payload(load_payload()).name == "ct_kwh"


def test_request_dates_cover_history_days_inclusive_ending_tomorrow():
    settings = Settings(history_days=60)

    start, end = request_dates(settings, date(2026, 12, 20))

    assert end == date(2026, 12, 21)
    assert start == date(2026, 10, 23)
    assert (end - start).days + 1 == settings.history_days


def test_fetch_prices_requests_berlin_dates_and_parses_response():
    settings = Settings(history_days=60)
    session = FakeSession(FakeResponse(load_payload()))

    series = fetch_prices(settings, now=NOW, session=session)

    assert session.calls[0]["url"] == settings.api_url
    assert session.calls[0]["params"] == {
        "bzn": "DE-LU",
        "start": "2026-10-23",
        "end": "2026-12-21",
    }
    assert session.calls[0]["timeout"] > 0
    assert len(series) == 8
    assert series.iloc[0] == pytest.approx(15.7385)
    assert str(series.index.tz) == "Europe/Berlin"


def test_fetch_prices_uses_berlin_date_for_now_in_utc():
    session = FakeSession(FakeResponse(load_payload()))
    # 23:30 UTC on Dec 20 is already Dec 21 in Berlin.
    now = datetime(2026, 12, 20, 23, 30, tzinfo=ZoneInfo("UTC"))

    fetch_prices(Settings(history_days=60), now=now, session=session)

    assert session.calls[0]["params"]["start"] == "2026-10-24"
    assert session.calls[0]["params"]["end"] == "2026-12-22"


def test_fetch_prices_retries_timeout_then_succeeds():
    session = FakeSession(requests.Timeout("blip"), FakeResponse(load_payload()))

    series = fetch_prices(FAST, now=NOW, session=session)

    assert len(session.calls) == 2
    assert len(series) == 8


def test_fetch_prices_retries_rate_limit_and_server_errors_then_succeeds():
    session = FakeSession(
        FakeResponse(status_code=429),
        FakeResponse(status_code=503),
        FakeResponse(load_payload()),
    )

    series = fetch_prices(FAST, now=NOW, session=session)

    assert len(session.calls) == 3
    assert len(series) == 8


def test_fetch_prices_does_not_retry_client_errors():
    session = FakeSession(FakeResponse(status_code=404))

    with pytest.raises(DataError):
        fetch_prices(
            Settings(request_attempts=4, request_backoff_seconds=0.0), now=NOW, session=session
        )

    assert len(session.calls) == 1


def test_fetch_prices_gives_up_after_configured_attempts():
    session = FakeSession(requests.Timeout("down"))

    with pytest.raises(DataError):
        fetch_prices(
            Settings(request_attempts=3, request_backoff_seconds=0.0), now=NOW, session=session
        )

    assert len(session.calls) == 3


def test_fetch_prices_backs_off_exponentially(monkeypatch):
    delays: list[float] = []
    monkeypatch.setattr("forecaster.prices.time.sleep", delays.append)
    session = FakeSession(requests.Timeout("down"))

    with pytest.raises(DataError):
        fetch_prices(
            Settings(request_attempts=3, request_backoff_seconds=2.0), now=NOW, session=session
        )

    assert delays == [2.0, 4.0]


def test_fetch_prices_wraps_request_errors():
    session = FakeSession(requests.Timeout("timed out"))

    with pytest.raises(DataError):
        fetch_prices(FAST, now=NOW, session=session)


def test_fetch_prices_wraps_http_errors():
    session = FakeSession(FakeResponse(status_code=500))

    with pytest.raises(DataError):
        fetch_prices(FAST, now=NOW, session=session)


def test_fetch_prices_wraps_invalid_json():
    session = FakeSession(FakeResponse(ValueError("not json")))

    with pytest.raises(DataError):
        fetch_prices(
            Settings(request_attempts=1, request_backoff_seconds=0.0), now=NOW, session=session
        )


def test_fetch_renewables_requests_four_day_ahead_series_in_gw_columns():
    settings = Settings(history_days=60)
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    payloads = [
        forecast_payload(start, [1000.0] * 4, production_type="solar"),
        forecast_payload(start, [2000.0] * 4, production_type="wind_onshore"),
        forecast_payload(start, [3000.0] * 4, production_type="wind_offshore"),
        forecast_payload(start, [4000.0] * 4, production_type="load"),
    ]
    session = FakeSession(*(FakeResponse(payload) for payload in payloads))

    frame = fetch_renewables(settings, now=NOW, session=session)

    assert list(frame.columns) == ["solar_gw", "wind_onshore_gw", "wind_offshore_gw", "load_gw"]
    assert len(frame) == 1
    assert frame.iloc[0].tolist() == pytest.approx([1.0, 2.0, 3.0, 4.0])
    assert [call["params"]["production_type"] for call in session.calls] == [
        "solar",
        "wind_onshore",
        "wind_offshore",
        "load",
    ]
    for call in session.calls:
        assert call["url"] == settings.renewables_url
        assert call["params"]["country"] == "de"
        assert call["params"]["forecast_type"] == "day-ahead"
        assert call["params"]["start"] == "2026-10-23"
        assert call["params"]["end"] == "2026-12-21"


def test_fetch_renewables_retries_a_rate_limit():
    settings = Settings(request_attempts=2, request_backoff_seconds=0.0, history_days=60)
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    payloads = [
        forecast_payload(start, [1000.0] * 4, production_type="solar"),
        forecast_payload(start, [2000.0] * 4, production_type="wind_onshore"),
        forecast_payload(start, [3000.0] * 4, production_type="wind_offshore"),
        forecast_payload(start, [4000.0] * 4, production_type="load"),
    ]
    session = FakeSession(
        FakeResponse(status_code=429),
        FakeResponse(payloads[0]),
        FakeResponse(payloads[1]),
        FakeResponse(payloads[2]),
        FakeResponse(payloads[3]),
    )

    frame = fetch_renewables(settings, now=NOW, session=session)

    assert len(session.calls) == 5
    assert list(frame.columns) == ["solar_gw", "wind_onshore_gw", "wind_offshore_gw", "load_gw"]


def test_fetch_prices_smard_reads_weekly_chunks_over_window():
    settings = Settings(history_days=7)
    earlier_start = pd.Timestamp("2026-12-07 00:00", tz="Europe/Berlin")
    chunk1_start = pd.Timestamp("2026-12-14 00:00", tz="Europe/Berlin")
    chunk2_start = pd.Timestamp("2026-12-21 00:00", tz="Europe/Berlin")
    session = FakeSession(
        FakeResponse(smard_index([earlier_start, chunk1_start, chunk2_start])),
        FakeResponse(smard_chunk(chunk1_start, [100.0 + i for i in range(168)])),
        FakeResponse(smard_chunk(chunk2_start, [200.0 + i for i in range(168)])),
    )

    series = fetch_prices_smard(settings, now=NOW, session=session)

    assert series.name == "ct_kwh"
    assert str(series.index.tz) == "Europe/Berlin"
    assert len(series) == 7 * 24
    assert series.index[0] == pd.Timestamp("2026-12-15 00:00", tz="Europe/Berlin")
    assert series.index[-1] == pd.Timestamp("2026-12-21 23:00", tz="Europe/Berlin")
    assert series.iloc[0] == pytest.approx((100.0 + 24) / 10.0)
    assert series.iloc[-1] == pytest.approx((200.0 + 23) / 10.0)
    chunk1_ms = int(chunk1_start.timestamp() * 1000)
    chunk2_ms = int(chunk2_start.timestamp() * 1000)
    assert [call["url"] for call in session.calls] == [
        f"{settings.smard_base_url}/4169/DE-LU/index_hour.json",
        f"{settings.smard_base_url}/4169/DE-LU/4169_DE-LU_hour_{chunk1_ms}.json",
        f"{settings.smard_base_url}/4169/DE-LU/4169_DE-LU_hour_{chunk2_ms}.json",
    ]
    assert all(call["params"] == {} for call in session.calls)


def test_fetch_prices_smard_ignores_unpublished_future_nulls():
    settings = Settings(history_days=1)
    chunk_start = pd.Timestamp("2026-12-21 00:00", tz="Europe/Berlin")
    session = FakeSession(
        FakeResponse(smard_index([chunk_start])),
        FakeResponse(smard_chunk(chunk_start, [123.0] * 24 + [None] * 144)),
    )

    series = fetch_prices_smard(settings, now=NOW, session=session)

    assert len(series) == 24
    assert series.iloc[0] == pytest.approx(12.3)
    assert series.index[-1] == pd.Timestamp("2026-12-21 23:00", tz="Europe/Berlin")


def test_fetch_prices_smard_handles_fall_back_dst_day():
    settings = Settings(history_days=1)
    now = datetime(2026, 10, 24, 18, 0, tzinfo=ZoneInfo("Europe/Berlin"))
    chunk_start = pd.Timestamp("2026-10-19 00:00", tz="Europe/Berlin")
    session = FakeSession(
        FakeResponse(smard_index([chunk_start])),
        FakeResponse(smard_chunk(chunk_start, [100.0] * 169)),
    )

    series = fetch_prices_smard(settings, now=now, session=session)

    assert len(series) == 25
    assert series.index[0] == pd.Timestamp("2026-10-25 00:00", tz="Europe/Berlin")
    assert series.index[-1] == pd.Timestamp("2026-10-25 23:00", tz="Europe/Berlin")
    assert series.index.is_unique
    assert str(series.index[3].tz) == "Europe/Berlin"


def test_fetch_prices_smard_rejects_a_gap_longer_than_three_hours():
    settings = Settings(history_days=1)
    chunk_start = pd.Timestamp("2026-12-21 00:00", tz="Europe/Berlin")
    chunk = smard_chunk(chunk_start, [100.0] * 24)
    del chunk["series"][5:11]
    session = FakeSession(FakeResponse(smard_index([chunk_start])), FakeResponse(chunk))

    with pytest.raises(DataError, match="gap"):
        fetch_prices_smard(settings, now=NOW, session=session)


def test_fetch_renewables_smard_uses_forecast_filters_and_gw_columns():
    settings = Settings(history_days=1)
    chunk_start = pd.Timestamp("2026-12-21 00:00", tz="Europe/Berlin")
    values = [("125", 1000.0), ("123", 2000.0), ("3791", 3000.0), ("411", 4000.0)]
    outcomes = []
    for _, value in values:
        outcomes.append(FakeResponse(smard_index([chunk_start])))
        outcomes.append(FakeResponse(smard_chunk(chunk_start, [value] * 24)))
    session = FakeSession(*outcomes)

    frame = fetch_renewables_smard(settings, now=NOW, session=session)

    assert list(frame.columns) == [
        "solar_gw",
        "wind_onshore_gw",
        "wind_offshore_gw",
        "load_gw",
    ]
    assert len(frame) == 24
    assert frame.iloc[0].tolist() == pytest.approx([1.0, 2.0, 3.0, 4.0])
    chunk_ms = int(chunk_start.timestamp() * 1000)
    base = settings.smard_base_url
    expected_urls = []
    for filter_id, _ in values:
        expected_urls.append(f"{base}/{filter_id}/DE/index_hour.json")
        expected_urls.append(f"{base}/{filter_id}/DE/{filter_id}_DE_hour_{chunk_ms}.json")
    assert [call["url"] for call in session.calls] == expected_urls


def test_fetch_prices_cache_reuses_historical_and_refreshes_recent_after_ttl(tmp_path):
    settings = Settings(
        history_days=500,
        cache_dir=str(tmp_path / "cache"),
        cache_ttl_seconds=3600.0,
        request_attempts=1,
        request_backoff_seconds=0.0,
    )
    payload_2025 = make_payload(pd.Timestamp("2025-12-31 22:00", tz="Europe/Berlin"), [100.0] * 8)
    payload_2026 = make_payload(pd.Timestamp("2026-01-01 00:00", tz="Europe/Berlin"), [200.0] * 8)
    first_session = FakeSession(FakeResponse(payload_2025), FakeResponse(payload_2026))

    series = fetch_prices(settings, now=NOW, session=first_session)

    assert len(first_session.calls) == 2
    assert first_session.calls[0]["params"]["start"] == "2025-01-01"
    assert first_session.calls[0]["params"]["end"] == "2025-12-31"
    assert first_session.calls[1]["params"]["start"] == "2026-01-01"
    assert first_session.calls[1]["params"]["end"] == "2026-12-21"
    assert series.tolist() == pytest.approx([10.0, 10.0, 20.0, 20.0])
    assert list((tmp_path / "cache").glob("*.json"))

    cached_session = FakeSession()
    cached = fetch_prices(settings, now=NOW, session=cached_session)
    assert cached_session.calls == []
    assert cached.equals(series)

    stale_settings = Settings(
        history_days=500,
        cache_dir=str(tmp_path / "cache"),
        cache_ttl_seconds=0.0,
        request_attempts=1,
        request_backoff_seconds=0.0,
    )
    payload_2026_new = make_payload(
        pd.Timestamp("2026-01-01 00:00", tz="Europe/Berlin"), [300.0] * 8
    )
    refresh_session = FakeSession(FakeResponse(payload_2026_new))

    refreshed = fetch_prices(stale_settings, now=NOW, session=refresh_session)

    assert len(refresh_session.calls) == 1
    assert refresh_session.calls[0]["params"]["start"] == "2026-01-01"
    assert refreshed.tolist() == pytest.approx([10.0, 10.0, 30.0, 30.0])


def test_fetch_prices_cache_trims_out_of_window_payload_gaps(tmp_path):
    settings = Settings(
        history_days=365,
        cache_dir=str(tmp_path / "cache"),
        request_attempts=1,
        request_backoff_seconds=0.0,
    )
    start_2025 = pd.Timestamp("2025-01-01 00:00", tz="Europe/Berlin")
    end_2025 = pd.Timestamp("2025-12-31 22:00", tz="Europe/Berlin")
    first_2025 = make_payload(start_2025, [1.0] * 4)
    valid_2025 = make_payload(end_2025, [100.0] * 8)
    payload_2025 = {
        **first_2025,
        "unix_seconds": first_2025["unix_seconds"] + valid_2025["unix_seconds"],
        "price": first_2025["price"] + valid_2025["price"],
    }
    payload_2026 = make_payload(
        pd.Timestamp("2026-01-01 00:00", tz="Europe/Berlin"), [200.0] * 8
    )
    session = FakeSession(FakeResponse(payload_2025), FakeResponse(payload_2026))

    series = fetch_prices(settings, now=NOW, session=session)

    assert len(session.calls) == 2
    assert series.tolist() == pytest.approx([10.0, 10.0, 20.0, 20.0])


def test_fetch_prices_cache_rejects_metadata_mismatch_in_later_chunk(tmp_path):
    settings = Settings(
        history_days=500,
        cache_dir=str(tmp_path / "cache"),
        request_attempts=1,
        request_backoff_seconds=0.0,
    )
    payload_2025 = make_payload(
        pd.Timestamp("2025-12-31 22:00", tz="Europe/Berlin"), [100.0] * 8
    )
    payload_2026 = make_payload(
        pd.Timestamp("2026-01-01 00:00", tz="Europe/Berlin"), [200.0] * 8
    )
    payload_2026["deprecated"] = True
    session = FakeSession(FakeResponse(payload_2025), FakeResponse(payload_2026))

    with pytest.raises(DataError, match="metadata"):
        fetch_prices(settings, now=NOW, session=session)


def test_fetch_prices_cache_empty_window_raises_data_error(tmp_path):
    settings = Settings(
        history_days=60,
        cache_dir=str(tmp_path / "cache"),
        request_attempts=1,
        request_backoff_seconds=0.0,
    )
    stale_payload = make_payload(
        pd.Timestamp("2025-12-18 00:00", tz="Europe/Berlin"), [100.0] * 8
    )
    session = FakeSession(FakeResponse(stale_payload))

    with pytest.raises(DataError):
        fetch_prices(settings, now=NOW, session=session)
    assert len(session.calls) == 1


def test_fetch_refresh_requests_only_requested_window_for_single_year(tmp_path):
    settings = Settings(
        history_days=60,
        cache_dir=str(tmp_path / "cache"),
        request_attempts=1,
        request_backoff_seconds=0.0,
    )
    start, end = request_dates(settings, NOW.date())
    payload = load_payload()
    session = FakeSession(FakeResponse(payload))

    fetch_prices(settings, now=NOW, session=session)

    assert len(session.calls) == 1
    assert session.calls[0]["params"]["start"] == start.isoformat()
    assert session.calls[0]["params"]["end"] == end.isoformat()


def test_fetch_renewables_cache_reuses_and_refreshes_after_ttl(tmp_path):
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    settings = Settings(
        history_days=60,
        cache_dir=str(tmp_path / "cache"),
        cache_ttl_seconds=3600.0,
        request_attempts=1,
        request_backoff_seconds=0.0,
    )

    def payloads(offset: float) -> list[dict]:
        return [
            forecast_payload(start, [1000.0 + offset] * 8, production_type="solar"),
            forecast_payload(start, [2000.0 + offset] * 8, production_type="wind_onshore"),
            forecast_payload(start, [3000.0 + offset] * 8, production_type="wind_offshore"),
            forecast_payload(start, [4000.0 + offset] * 8, production_type="load"),
        ]

    first_session = FakeSession(*(FakeResponse(p) for p in payloads(0.0)))
    frame = fetch_renewables(settings, now=NOW, session=first_session)
    assert len(first_session.calls) == 4
    assert frame.iloc[0].tolist() == pytest.approx([1.0, 2.0, 3.0, 4.0])

    cached_session = FakeSession()
    cached = fetch_renewables(settings, now=NOW, session=cached_session)
    assert cached_session.calls == []
    assert cached.equals(frame)

    stale_settings = Settings(
        history_days=60,
        cache_dir=str(tmp_path / "cache"),
        cache_ttl_seconds=0.0,
        request_attempts=1,
        request_backoff_seconds=0.0,
    )
    refresh_session = FakeSession(*(FakeResponse(p) for p in payloads(100.0)))
    refreshed = fetch_renewables(stale_settings, now=NOW, session=refresh_session)
    assert len(refresh_session.calls) == 4
    assert refreshed.iloc[0].tolist() == pytest.approx([1.1, 2.1, 3.1, 4.1])


def test_fetch_prices_smard_cache_refreshes_only_recent_slices(tmp_path):
    settings = Settings(
        history_days=21,
        cache_dir=str(tmp_path / "cache"),
        cache_ttl_seconds=3600.0,
        request_attempts=1,
        request_backoff_seconds=0.0,
    )
    starts = [
        pd.Timestamp("2026-12-01 00:00", tz="Europe/Berlin"),
        pd.Timestamp("2026-12-08 00:00", tz="Europe/Berlin"),
        pd.Timestamp("2026-12-15 00:00", tz="Europe/Berlin"),
    ]
    values = [100.0, 200.0, 300.0]
    first_outcomes = [FakeResponse(smard_index(starts))]
    for start, value in zip(starts, values, strict=True):
        first_outcomes.append(FakeResponse(smard_chunk(start, [value] * 168)))
    first_session = FakeSession(*first_outcomes)

    series = fetch_prices_smard(settings, now=NOW, session=first_session)

    assert len(first_session.calls) == 4
    assert len(series) == 21 * 24
    assert series.iloc[0] == pytest.approx(10.0)
    assert series.iloc[-1] == pytest.approx(30.0)

    cached_session = FakeSession()
    cached = fetch_prices_smard(settings, now=NOW, session=cached_session)
    assert cached_session.calls == []
    assert cached.equals(series)

    stale_settings = Settings(
        history_days=21,
        cache_dir=str(tmp_path / "cache"),
        cache_ttl_seconds=0.0,
        request_attempts=1,
        request_backoff_seconds=0.0,
    )
    refresh_session = FakeSession(
        FakeResponse(smard_index(starts)),
        FakeResponse(smard_chunk(starts[-1], [400.0] * 168)),
    )
    refreshed = fetch_prices_smard(stale_settings, now=NOW, session=refresh_session)
    assert len(refresh_session.calls) == 2
    assert refresh_session.calls[0]["url"].endswith("/index_hour.json")
    assert refresh_session.calls[1]["url"].endswith(
        f"/4169_DE-LU_hour_{int(starts[-1].timestamp() * 1000)}.json"
    )
    assert refreshed.iloc[0] == pytest.approx(10.0)
    assert refreshed.iloc[-1] == pytest.approx(40.0)


def test_cache_read_and_write_failures_warn_and_fetch_live(tmp_path, capsys):
    cache_dir = tmp_path / "cache"
    settings = Settings(
        history_days=60,
        cache_dir=str(cache_dir),
        request_attempts=1,
        request_backoff_seconds=0.0,
    )
    payload = load_payload()
    first = fetch_prices(settings, now=NOW, session=FakeSession(FakeResponse(payload)))
    assert len(first) == 8
    for cache_file in cache_dir.glob("*.json"):
        cache_file.write_text("{not-json", encoding="utf-8")

    second_session = FakeSession(FakeResponse(payload))
    second = fetch_prices(settings, now=NOW, session=second_session)

    assert len(second_session.calls) == 1
    assert second.equals(first)
    assert "cache read failed" in capsys.readouterr().err

    blocked = tmp_path / "blocked-cache"
    blocked.write_text("file, not a directory", encoding="utf-8")
    blocked_settings = Settings(
        history_days=60,
        cache_dir=str(blocked),
        request_attempts=1,
        request_backoff_seconds=0.0,
    )
    third = fetch_prices(blocked_settings, now=NOW, session=FakeSession(FakeResponse(payload)))
    assert len(third) == 8
    assert "cache write failed" in capsys.readouterr().err


def test_settings_reject_invalid_retry_values():
    with pytest.raises(ValueError):
        Settings(request_attempts=0)
    with pytest.raises(ValueError):
        Settings(request_backoff_seconds=-1.0)
    with pytest.raises(ValueError):
        Settings(outlook_days=-1)
    with pytest.raises(ValueError):
        Settings(timezone="Not/A_Timezone")
    with pytest.raises(ValueError):
        Settings(history_days=0)
    with pytest.raises(ValueError):
        Settings(window_hours=0)
    with pytest.raises(ValueError):
        Settings(backtest_folds=0)
    with pytest.raises(ValueError):
        Settings(cache_ttl_seconds=-1.0)
    assert Settings().outlook_days == 3
    assert Settings().history_days == 1095
    assert Settings().backtest_folds == 14
    assert Settings().timezone == "Europe/Berlin"


def test_parse_and_day_helpers_honor_configured_timezone():
    start = pd.Timestamp("2026-12-18 00:00", tz="Europe/Berlin")
    payload = make_payload(start, [100.0] * 8)

    parsed = parse_payload(payload, timezone="UTC")

    assert str(parsed.index.tz) == "UTC"
    assert parsed.index[0] == pd.Timestamp("2026-12-17 23:00", tz="UTC")
    assert len(berlin_day_hours(NORMAL_DAY, "UTC")) == 24
    assert berlin_day_hours(NORMAL_DAY, "UTC")[0] == pd.Timestamp("2026-12-18 00:00", tz="UTC")
