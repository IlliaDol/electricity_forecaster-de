# DE-LU day-ahead electricity price forecaster

An automated forecast for German/Luxembourg (DE-LU) day-ahead electricity prices, refreshed every hour by GitHub Actions. It fetches prices and day-ahead wind, solar and load forecasts from the free Energy-Charts API (falling back to SMARD.de chart data when Energy-Charts is unavailable), checks and converts them to ct/kWh (prices) and GW (forecasts), and produces:

- a cheapest 3-hour window recommendation for tomorrow;
- a gradient-boosted tree (GBDT) forecast chart for the forecast day, with its 95% band;
- a lower-confidence speculative 3-day outlook after the forecast day (plain SARIMAX, mean only, dotted on the price graph and summarised in a separate per-day table);
- a 14-fold rolling-origin backtest against naive and SARIMAX baselines (plus the GBDT when features cover every fold).

**Updated:** 2026-12-23 20:48 CET

## Tomorrow at a glance

2026-12-24: cheapest 3-hour window 02:00–05:00, average 0.35 ct/kWh (published day-ahead prices).

## Forecast day: 2026-12-24

![GBDT forecast and recommended window](forecast.png)

## Backtest

Backtest over 14 folds (336 evaluated hours):

| Model | RMSE (ct/kWh) |
|---|---:|
| naive | 4.73 |
| SARIMA | 4.91 |
| GBDT | 2.15 |

## How it works

`python forecast.py` runs the complete pipeline. It reads the clock once in Europe/Berlin, fetches the last 1095 Berlin calendar days (three years) ending tomorrow of hourly prices and day-ahead load, wind and solar forecasts, derives which days are fully published from the data itself, and picks the forecast day: when tomorrow is already fully published (any post-auction run after the day-ahead auction), it forecasts tomorrow — the last published day — using the day-ahead load, wind and solar forecasts as model inputs; otherwise it forecasts the next unpublished day (tomorrow). If tomorrow is already fully published, the recommendation comes from those real day-ahead prices; otherwise it comes from the forecast.

The primary model is a gradient-boosted tree (`HistGradientBoostingRegressor` from scikit-learn) on calendar terms, lagged prices and rolling daily price statistics, prior-day volatility and range context, and day-ahead load, wind and solar fundamentals (including wind total and residual load). Two quantile-loss models supply the raw width of its 95% band; the 14-fold backtest's out-of-sample residuals calibrate an additive conformal offset (rolling conformalized quantile regression), which reached 95.8% coverage at 14.06 ct/kWh mean width on the 28-fold benchmark (raw 88.8%, fixed ×1.35 fallback 96.1% at 14.43). Over 28 rolling days it scored 5.17 ct/kWh RMSE, versus 5.28 without the prior-day context features, 9.06 for SARIMAX(60 d) with wind/solar features, 9.55 for plain SARIMAX(60 d) and 11.07 for the naive baseline; on the 62 earlier held-out days it scored 3.40 vs 3.64 for the previous GBDT and 6.21 naive, and over all 90 days 4.03 vs 4.22 and 8.04. Ensembles, peak/off-peak splits, absolute-loss models and SARIMAX blends were tested on the same folds and rejected (no meaningful or broad gain). When the day-ahead features do not cover every needed hour, the run prints a warning and falls back to SARIMAX(0,1,1)(0,1,1,24) on hourly ct/kWh prices (trained on the last 60 complete days). After the forecast day, a lower-confidence speculative 3-day outlook is produced with plain SARIMAX (no wind/solar features exist for those days), drawn mean-only as a dotted violet line and summarised in a separate per-day table (mean, range, cheapest 3-hour window, widest 95% band); over a 22-day check plain SARIMAX beat the naive baseline at all three horizons (day +1/+2/+3 RMSE 10.5/12.6/12.9 vs 12.1/16.1/14.9 ct/kWh).

Transient network failures (timeouts, connection errors, HTTP 429 and 5xx) are retried with exponential backoff, and short gaps in the 15-minute source data are repaired by interpolation. The 14-fold backtest retrains strictly before each target day and compares the naive baseline and plain SARIMAX on the same published hours (plus the GBDT when the day-ahead features cover every fold).

The scheduled workflow runs every hour (UTC cron `0 * * * *`, at the top of each hour) plus manual dispatch, serialized so runs do not overlap; each run recalculates the forecast and writes `README.md`, `forecast.png` and `forecast.json` when outputs change. Day-ahead auction prices and their forecasts are themselves republished around the daily auction, so hourly runs refresh timestamps every hour and incorporate new predictions whenever new inputs arrive. The Repository map workflow also runs after every successful hourly forecast run (`workflow_run`) to refresh and deploy the live maps.

The code is split into a pure core (`prices`, `model`, `gbdt`, `recommend`, `chart`, `report`) and a thin CLI (`cli` plus `forecast.py`). The test suite is offline and uses captured API fixtures.

## Run locally

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python forecast.py
```

`README.md`, `forecast.png` and `forecast.json` are generated artifacts; edit `README.template.md` for prose changes. `docs/index.html` and `docs/prices.html` are live pages that read `README.md`/`forecast.png` and `forecast.json` from the repo. The dashboard's collapsible debug panel lets visitors test local what-if preferences (window length, avoided hours, price source, bias, band width, outlook confidence) beside read-only ground values; its inline preview has hour/day ticks and a hover readout for time and values, with legend entries for the orange-dashed repo window, green local window, and tweaked 95% band. Tweaks stay in the visitor's browser (`localStorage`) and never modify repo settings or `forecast.json`. `docs/architecture.html` and `docs/file-map.html` summarize the design and runtime connections; `docs/project-map.html`, `docs/repo-map.html` and per-branch `docs/repo-map*.html` are generated interactive maps with a three-column layout (code flow in the middle, written/read files on the right, test files shown on the left by default with a tests toggle), Manhattan orthogonal arrows, faint shortcut imports, dashed read arrows, test-count badges and hover edge details, click/double-click/search isolation of a file and its direct connections (double-click the background to fit), a bottom-left Draw control that opens a compact overlay (freehand, line, arrow, rectangle, circle and Rubber eraser that only cuts existing strokes; white/black/red; numeric radius 1-20 for drawing and rubber) and reset. All live pages share a Berlin-time footer linking Summary, Project map, Repository map and GitHub.

## Data

Prices and day-ahead solar, wind and load forecasts come from the Energy-Charts API (`bzn=DE-LU`; `public_power_forecast` for `solar`, `wind_onshore`, `wind_offshore` and `load`; 15-minute source data resampled to hourly ct/kWh and GW). If Energy-Charts fails (for example an HTTP 503 outage), the run falls back to SMARD.de's chart-data API (`4169`/`DE-LU` hourly day-ahead prices; `125` solar, `123` wind onshore, `3791` wind offshore and `411` load under `DE`; weekly hourly chunks with the same ct/kWh and GW contract). Source attribution: CC BY 4.0 from Bundesnetzagentur | SMARD.de via Energy-Charts.

## Project layout

- `forecaster/prices.py` — payload validation, unit conversion, Europe/Berlin hourly time axis, complete-day derivation, retry and short-gap repair, price and solar/wind/load forecast fetch
- `forecaster/model.py` — naive baseline, SARIMAX forecast with band and optional wind/solar features, rolling-origin backtest
- `forecaster/gbdt.py` — gradient-boosted tree forecast from calendar, lagged prices, prior-day price context and day-ahead fundamentals, with conformal-calibrated quantile band and backtest report
- `forecaster/recommend.py` — cheapest-window search and day-ahead-vs-forecast rule
- `forecaster/chart.py`, `forecaster/report.py` — figure, README formatting and `forecast.json` snapshot
- `forecaster/cli.py`, `forecast.py` — wiring and entry point
- `tools/repo-map/` - vendored stdlib generators and shared template for the repository/project maps (three-column code/file/test layout, test-count badges, Manhattan arrows, shortcut/read edge styling, hover edge details, drawing, search isolation, branch pages, health flags)
- `docs/index.html`, `docs/prices.html` — live summary dashboard and interactive price graph (GitHub Pages)
- `docs/architecture.html`, `docs/file-map.html`, `docs/project-map.html`, `docs/repo-map*.html` — architecture overview, hand-maintained runtime file map and generated interactive maps
- `tests/` — offline test suite, including `test_gbdt.py`, `test_workflow.py` for the hourly schedule and push flow, and `test_repo_map_workflow.py` for map/page contracts
- `docs/architecture.md` — design notes

Core design and product decisions live in `docs/architecture.md`; implementation and the test suite were written with AI-agent assistance.
