# DE-LU day-ahead electricity price forecaster

[![CI](https://github.com/IlliaDol/electricity_forecaster-de/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/IlliaDol/electricity_forecaster-de/actions/workflows/ci.yml)
[![Forecast and Pages deploy](https://github.com/IlliaDol/electricity_forecaster-de/actions/workflows/forecast.yml/badge.svg?branch=main)](https://github.com/IlliaDol/electricity_forecaster-de/actions/workflows/forecast.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)

A reproducible DE-LU day-ahead electricity price forecaster: it fetches hourly
prices and day-ahead wind, solar and load forecasts from Energy-Charts (falling
back to SMARD.de when Energy-Charts is unavailable), trains a gradient-boosted
tree model with asymmetric conformalized quantile regression (CQR) intervals,
and publishes a cheapest-window recommendation, machine-readable
`forecast.json`, an interactive dashboard and a price graph on GitHub Pages.

**[Live dashboard](https://illiadol.github.io/electricity_forecaster-de/)** ·
[Price graph](https://illiadol.github.io/electricity_forecaster-de/prices.html) ·
[Architecture](https://illiadol.github.io/electricity_forecaster-de/architecture.html) ·
[Project map](https://illiadol.github.io/electricity_forecaster-de/project-map.html) ·
[Repository map](https://illiadol.github.io/electricity_forecaster-de/repo-map.html)

![Latest DE-LU day-ahead electricity price forecast](https://illiadol.github.io/electricity_forecaster-de/forecast.png)

## How it works

`python forecast.py` runs one linear pipeline:

1. Fetch `history_days` (default 1095) of Europe/Berlin hourly day-ahead prices
   and day-ahead solar, onshore wind, offshore wind and load forecasts. Raw
   Energy-Charts JSON responses are cached on disk when `--cache-dir` is set;
   immutable historical chunks are reused while recent/today/tomorrow slices
   refresh under a TTL. Transient request failures retry with exponential
   backoff and short quarter-hour gaps are repaired by interpolation.
2. Derive complete published days from the data, pick the forecast day, and train
   `HistGradientBoostingRegressor` on calendar terms, price lags, rolling daily
   price context and day-ahead fundamentals. Historical rows with gaps are
   dropped safely; only the forecast day requires complete feature coverage.
3. Produce 95% intervals with asymmetric CQR: separate lower and upper quantile
   models are calibrated by separate additive offsets from out-of-sample
   backtest residuals, preserving `lower <= mean <= upper` and price-spike
   asymmetry. Missing calibration history falls back to fixed asymmetric
   widening.
4. **Honest fallbacks and provenance:** if Energy-Charts fails, prices and
   features fall back to SMARD.de. If the forecast day lacks features (or GBDT
   cannot train safely), the model falls back to SARIMAX. Every `forecast.json`
   records `model_used`, `price_source`, `features_source`, `degraded` and
   `warnings`; the dashboard and price graph render a prominent degraded banner
   and never present a fallback model as the primary one.
5. Backtest naive, SARIMAX and GBDT on the same rolling folds with RMSE, MAE,
   pinball loss, 95% coverage and mean interval width. A lower-confidence
   speculative 3-day SARIMAX outlook is produced after the forecast day.

Scheduled runs use `.github/workflows/forecast.yml` at 05:00, 12:00, 13:00 and
17:00 UTC plus manual dispatch and pushes to pipeline inputs. The workflow never
commits generated files: it assembles `_site/` from `docs/`, copies
`forecast.json` and `forecast.png`, builds the interactive repository maps into
`_site/`, and deploys the artifact to GitHub Pages. CI
(`.github/workflows/ci.yml`) runs Ruff, mypy and the offline pytest suite on
pull requests and pushes to `main`.

## Quickstart

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest
uv run python forecast.py --output-dir _site
uv run python scripts/benchmark.py --cache-dir .cache/api
```

CLI flags include `--output-dir`, `--history-days`, `--window-hours`,
`--backtest-folds`, `--outlook-days`, `--no-renewables`, `--cache-dir` and
`--timezone`.

`scripts/benchmark.py` reproduces the reported model comparison (naive, SARIMAX,
GBDT raw quantiles, asymmetric CQR and symmetric CQR) over configurable rolling
folds using cached/live API data or a local CSV/JSON snapshot, and writes a
Markdown + JSON summary (`benchmark-results/` by default). Every benchmark
number is computed by that script rather than hardcoded here.

## Project layout

- `.github/workflows/ci.yml` — PR/push lint, type-check and offline test CI
- `.github/workflows/forecast.yml` — scheduled/manual forecast, cache, `_site/` assembly and Pages deploy
- `forecast.py` — entry point
- `forecaster/config.py` — immutable `Settings` defaults
- `forecaster/prices.py` — data contracts, Energy-Charts/SMARD fetching, disk cache, retries and gap repair
- `forecaster/model.py` — naive baseline, SARIMAX forecast/backtest and shared metrics
- `forecaster/gbdt.py` — vectorized features, GBDT forecast, asymmetric CQR and backtest
- `forecaster/recommend.py` — cheapest-window search and recommendation rule
- `forecaster/chart.py` — matplotlib forecast chart
- `forecaster/report.py` — Markdown formatting and `forecast.json` schema
- `forecaster/cli.py` — argparse CLI wiring
- `scripts/benchmark.py` — reproducible rolling benchmark
- `tests/` — offline pytest suite
- `docs/` — live dashboard (`index.html`, `prices.html`), architecture docs and hand-maintained file map
- `tools/repo-map/` — vendored stdlib repository/project map generator
- `pyproject.toml`, `uv.lock` — single dependency and toolchain source of truth
- `LICENSE` — MIT license

## Documentation & maps

- [Architecture notes](docs/architecture.md) — design contracts, data flow and load-bearing decisions
- [Visual architecture](docs/architecture.html) — dark-mode overview
- [File map](docs/file-map.html) — hand-maintained runtime and file connections
- [Project map](https://illiadol.github.io/electricity_forecaster-de/project-map.html) —
  combined interactive code/runtime/architecture map
- [Repository map](https://illiadol.github.io/electricity_forecaster-de/repo-map.html) ·
  [Main branch map](https://illiadol.github.io/electricity_forecaster-de/repo-map.main.html)

## Data

Prices and day-ahead solar, wind and load forecasts come from the
Energy-Charts API (`bzn=DE-LU`; `public_power_forecast` for `solar`,
`wind_onshore`, `wind_offshore` and `load`; 15-minute source data resampled to
hourly ct/kWh and GW). If Energy-Charts fails, the run falls back to SMARD.de's
chart-data API (`4169`/`DE-LU` hourly day-ahead prices; `125` solar, `123` wind
onshore, `3791` wind offshore and `411` load under `DE`). Source attribution:
CC BY 4.0 Bundesnetzagentur | SMARD.de via Energy-Charts.

## License

[MIT](LICENSE) © 2026 IlliaDol
