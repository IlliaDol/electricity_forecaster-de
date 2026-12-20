"""Contract tests for ``forecaster.prices`` — offline, no network.

The implementation lives in ``forecaster/prices.py`` (written by hand).
Run from the repo root::

    python -m pytest tests/test_prices.py -q

What the module must expose:

* ``parse_payload(payload) -> pandas.Series``: validate the raw Energy-Charts payload,
  convert EUR/MWh to ct/kWh (divide by 10), resample 15-minute points to hourly in UTC,
  and return a float Series indexed by Europe/Berlin hour-start timestamps.
* ``berlin_day_hours(day) -> pandas.DatetimeIndex``: the hour-start timestamps of one
  Europe/Berlin calendar day (23, 24 or 25 hours around DST).
* ``complete_days(series) -> list[datetime.date]``: the contiguous run of fully published
  Berlin days from the start of a parsed series; a partial or missing tail does not count.
* ``DataError``: the one exception type raised on any payload-contract violation.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from forecaster.prices import DataError, berlin_day_hours, complete_days, parse_payload

FIXTURE = Path(__file__).parent / "fixtures" / "price_response.json"

SPRING_FORWARD = date(2026, 3, 29)  # 23-hour Berlin day
FALL_BACK = date(2026, 10, 25)  # 25-hour Berlin day
NORMAL_DAY = date(2026, 12, 18)  # 24-hour Berlin day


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


def test_parse_rejects_quarter_hour_gap():
    payload = load_payload()
    del payload["unix_seconds"][10]
    del payload["price"][10]
    with pytest.raises(DataError):
        parse_payload(payload)


def test_parse_rejects_empty_payload():
    payload = load_payload()
    payload["unix_seconds"] = []
    payload["price"] = []
    with pytest.raises(DataError):
        parse_payload(payload)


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
