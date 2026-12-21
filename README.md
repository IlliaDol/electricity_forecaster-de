# DE-LU day-ahead electricity price forecaster

An automated daily forecast for German/Luxembourg (DE-LU) day-ahead electricity prices. Every day, fresh prices and day-ahead wind, solar and load forecasts are fetched from the free Energy-Charts API, checked, converted to ct/kWh (prices) and GW (forecasts), and used to produce:

- a cheapest 3-hour window recommendation for tomorrow;
- a gradient-boosted tree (GBDT) forecast chart for the forecast day, with its 95% band;
- a speculative 2-day outlook after the forecast day (plain SARIMAX, mean only, dotted on the live price graph);
- a rolling-origin backtest against naive and SARIMAX baselines.

**Updated:** 2026-12-21 14:32 CET

## Tomorrow at a glance

2026-12-22: cheapest 3-hour window 00:00–03:00, average 14.56 ct/kWh (published day-ahead prices).

## Forecast day: 2026-12-22

![GBDT forecast and recommended window](forecast.png)

## Backtest

Backtest over 5 folds (120 evaluated hours):

| Model | RMSE (ct/kWh) |
|---|---:|
| naive | 3.32 |
| SARIMA | 3.51 |

## How it works

`python forecast.py` runs the complete pipeline. It reads the clock once in Europe/Berlin, fetches the last 1095 Berlin calendar days (three years) ending tomorrow of hourly prices and day-ahead load, wind and solar forecasts, derives which days are fully published from the data itself, and picks the forecast day: when tomorrow is already fully published (the 18:00 Berlin run after the day-ahead auction), it forecasts tomorrow — the last published day — using the day-ahead load, wind and solar forecasts as model inputs; otherwise it forecasts the next unpublished day (tomorrow). If tomorrow is already fully published, the recommendation comes from those real day-ahead prices; otherwise it comes from the forecast.

The primary model is a gradient-boosted tree (`HistGradientBoostingRegressor` from scikit-learn) on calendar terms, lagged prices and rolling daily price statistics, and day-ahead load, wind and solar fundamentals (including wind total and residual load); two quantile-loss models give the width of its 95% band, centred on the mean and widened ×1.35 to calibrate coverage (80.4% raw → 95.4% over the 28-fold benchmark). Over a 28-day rolling benchmark it scored 5.28 ct/kWh RMSE, versus 9.06 for SARIMAX(60 d) with wind/solar features, 9.55 for plain SARIMAX(60 d) and 11.07 for the naive baseline; over the last 90 days it scored 4.22 vs 8.04 naive (better on 70/90 days). When the day-ahead features do not cover every needed hour, the run prints a warning and falls back to SARIMAX(0,1,1)(0,1,1,24) on hourly ct/kWh prices (trained on the last 60 complete days). After the forecast day, a speculative 2-day outlook is produced with plain SARIMAX (no wind/solar features exist for those days) and drawn mean-only as a dotted violet line on the price graph.

Transient network failures (timeouts, connection errors, HTTP 429 and 5xx) are retried with exponential backoff, and short gaps in the 15-minute source data are repaired by interpolation. The backtest retrains strictly before each target day and compares the naive baseline and plain SARIMAX on the same published hours (plus the GBDT when the day-ahead features cover every fold).

The scheduled workflow runs at 18:00 Berlin time every day: two UTC crons (16:00 in summer, 17:00 in winter) and a first-step guard that keeps only the one that lands on local hour 18.

The code is split into a pure core (`prices`, `model`, `gbdt`, `recommend`, `chart`, `report`) and a thin CLI (`cli` plus `forecast.py`). The test suite is offline and uses captured API fixtures.

## Run locally

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python forecast.py
```

`README.md`, `forecast.png` and `forecast.json` are generated artifacts; edit `README.template.md` for prose changes. `docs/index.html` and `docs/prices.html` are live pages that read `README.md`/`forecast.png` and `forecast.json` from the repo.

## Data

Prices and day-ahead solar, wind and load forecasts come from the Energy-Charts API (`bzn=DE-LU`; `public_power_forecast` for `solar`, `wind_onshore`, `wind_offshore` and `load`; 15-minute source data resampled to hourly ct/kWh and GW). Source attribution: CC BY 4.0 from Bundesnetzagentur | SMARD.de via Energy-Charts.

## Project layout

- `forecaster/prices.py` — payload validation, unit conversion, Europe/Berlin hourly time axis, complete-day derivation, retry and short-gap repair, price and solar/wind/load forecast fetch
- `forecaster/model.py` — naive baseline, SARIMAX forecast with band and optional wind/solar features, rolling-origin backtest
- `forecaster/gbdt.py` — gradient-boosted tree forecast from calendar, lagged prices and day-ahead fundamentals, with quantile band and backtest RMSE
- `forecaster/recommend.py` — cheapest-window search and day-ahead-vs-forecast rule
- `forecaster/chart.py`, `forecaster/report.py` — figure, README formatting and `forecast.json` snapshot
- `forecaster/cli.py`, `forecast.py` — wiring and entry point
- `docs/index.html`, `docs/prices.html` — live summary dashboard and interactive price graph (GitHub Pages)
- `tests/` — offline test suite, including `test_gbdt.py`, `test_workflow.py` for the two-cron Berlin-18:00 guard
- `docs/architecture.md` — design notes

Core design and product decisions live in `docs/architecture.md`; implementation and the test suite were written with AI-agent assistance.
