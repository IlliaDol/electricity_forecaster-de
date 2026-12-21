# DE-LU day-ahead electricity price forecaster

An automated daily forecast for German/Luxembourg (DE-LU) day-ahead electricity prices. Every day, fresh prices and day-ahead wind/solar forecasts are fetched from the free Energy-Charts API, checked, converted to ct/kWh (prices) and GW (wind/solar), and used to produce:

- a cheapest 3-hour window recommendation for tomorrow;
- a SARIMA forecast chart for the forecast day, with a 95% band;
- a rolling-origin backtest against a naive baseline.

**Updated:** 2026-12-21 13:38 CET

## Tomorrow at a glance

2026-12-22: cheapest 3-hour window 00:00–03:00, average 14.56 ct/kWh (published day-ahead prices).

## Forecast day: 2026-12-22

![SARIMA forecast and recommended window](forecast.png)

## Backtest

Backtest over 5 folds (120 evaluated hours):

| Model | RMSE (ct/kWh) |
|---|---:|
| naive | 3.32 |
| SARIMA | 3.54 |

## How it works

`python forecast.py` runs the complete pipeline. It reads the clock once in Europe/Berlin, fetches the last 60 Berlin calendar days ending tomorrow, derives which days are fully published from the data itself, and picks the forecast day: when tomorrow is already fully published (the 18:00 Berlin run after the day-ahead auction), it forecasts tomorrow — the last published day — using the day-ahead wind and solar forecasts as extra model inputs; otherwise it forecasts the next unpublished day (tomorrow) without them. If tomorrow is already fully published, the recommendation comes from those real day-ahead prices; otherwise it comes from the forecast. The forecast uses a SARIMAX(0,1,1)(0,1,1,24) model on hourly ct/kWh prices; if the wind/solar forecasts do not cover every needed hour, the run prints a warning and falls back to plain SARIMAX. Transient network failures (timeouts, connection errors, HTTP 429 and 5xx) are retried with exponential backoff, and short gaps in the 15-minute source data are repaired by interpolation. The backtest retrains strictly before each target day and compares the naive baseline with SARIMAX on the same published hours.

The scheduled workflow runs at 18:00 Berlin time every day: two UTC crons (16:00 in summer, 17:00 in winter) and a first-step guard that keeps only the one that lands on local hour 18.

The code is split into a pure core (`prices`, `model`, `recommend`, `chart`, `report`) and a thin CLI (`cli` plus `forecast.py`). The test suite is offline and uses captured API fixtures.

## Run locally

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python forecast.py
```

`README.md` and `forecast.png` are generated artifacts; edit `README.template.md` for prose changes.

## Data

Prices and day-ahead wind/solar forecasts come from the Energy-Charts API (`bzn=DE-LU`; `public_power_forecast` for `solar`, `wind_onshore` and `wind_offshore`; 15-minute source data resampled to hourly ct/kWh and GW). Source attribution: CC BY 4.0 from Bundesnetzagentur | SMARD.de via Energy-Charts.

## Project layout

- `forecaster/prices.py` — payload validation, unit conversion, Europe/Berlin hourly time axis, complete-day derivation, retry and short-gap repair, price and wind/solar fetch
- `forecaster/model.py` — naive baseline, SARIMAX forecast with band and optional wind/solar features, rolling-origin backtest
- `forecaster/recommend.py` — cheapest-window search and day-ahead-vs-forecast rule
- `forecaster/chart.py`, `forecaster/report.py` — figure and README rendering
- `forecaster/cli.py`, `forecast.py` — wiring and entry point
- `tests/` — offline test suite, including `test_workflow.py` for the two-cron Berlin-18:00 guard
- `docs/architecture.md` — design notes

Core design and product decisions live in `docs/architecture.md`; implementation and the test suite were written with AI-agent assistance.
