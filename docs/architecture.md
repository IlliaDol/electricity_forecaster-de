# Architecture — DE-LU electricity price forecaster

Status: v0.2 turnaround implemented: scheduled forecast + GitHub Pages artifact
deploy (zero bot commits), static README, asymmetric conformalized quantile
regression (CQR) with separate lower/upper offsets, vectorized GBDT features,
expanded backtest metrics, API disk caching, `pyproject.toml`/`uv` toolchain,
Ruff + mypy + offline pytest CI, and merged repository-map tooling. Visual
overview: `docs/architecture.html`.

## Problem

Turn free DE-LU day-ahead electricity prices and day-ahead wind/solar/load
forecasts into:

- a cheapest 3-hour window recommendation for tomorrow;
- a 24 h gradient-boosted tree (GBDT) forecast with 95% asymmetric conformal
  intervals (SARIMAX fallback);
- a lower-confidence speculative 3-day SARIMAX outlook;
- a rolling-origin backtest with RMSE, MAE, pinball loss, 95% coverage and mean
  interval width for naive, SARIMAX and GBDT;
- `forecast.json`, `forecast.png`, a static README and the GitHub Pages site
  (`/`, `/prices.html`, `/architecture.html`, `/architecture.md`,
  `/file-map.html`, `/project-map.html`, `/repo-map.html`,
  `/repo-map.main.html`, plus `/forecast.json` and `/forecast.png`).

`forecast.json`, `forecast.png`, `docs/repo-map*.html` and
`docs/project-map.html` are generated artifacts: they are ignored by Git,
built in CI into `_site/`, and deployed as a GitHub Pages artifact. The repo
never receives bot commits for generated outputs.

## Data sources and fallbacks

- **Energy-Charts**: `GET https://api.energy-charts.info/price` with
  `bzn=DE-LU&start=YYYY-MM-DD&end=YYYY-MM-DD`; `GET
  https://api.energy-charts.info/public_power_forecast` with `country=de`,
  `production_type=solar|wind_onshore|wind_offshore|load`,
  `forecast_type=day-ahead`, same date range. No API key. Both endpoints serve
  15-minute data; `start`/`end` are inclusive Europe/Berlin calendar dates.
- **SMARD fallback**: if Energy-Charts raises `DataError` (for example HTTP
  503), the CLI fetches SMARD.de chart data: filter `4169` / region `DE-LU`
  for hourly day-ahead prices, and `125` solar, `123` wind onshore, `3791`
  wind offshore, `411` load under region `DE` (weekly hourly chunks).
- **Provenance**: every run records `model_used` (`GBDT` or `SARIMAX`),
  `price_source` (`Energy-Charts` or `SMARD`), `features_source`
  (`Energy-Charts`, `SMARD` or `none`), `degraded` (true on SMARD fallback,
  feature fallback or SARIMAX fallback) and `warnings` (list of strings) in
  `forecast.json`; the chart title/legend and both live pages display them and
  show a prominent degraded banner whenever `degraded` is true.
- **Valuation contract**: prices are float ct/kWh (EUR/MWh divided by 10 once),
  features are hourly GW (MW divided by 1000 once), tz-aware hour-start
  timestamps in `settings.timezone` (default `Europe/Berlin`). Quarter-hour
  gaps up to 3 hours are interpolated; longer gaps fail. Requests retry
  timeouts, connection errors, HTTP 429 and 5xx with exponential backoff.
- **Disk cache**: with `--cache-dir` (e.g. `.cache/api` in CI), raw JSON
  responses are keyed by endpoint/params/series. Energy-Charts requests split
  into stable calendar-year chunks; chunks ending at least two days before today
  are immutable history reused indefinitely, while recent/today/tomorrow chunks
  refresh under `Settings.cache_ttl_seconds`. SMARD weekly chunks follow the
  same historical-vs-recent rule. Cache read/write errors log a warning and
  fall back to a live fetch; nothing fails the pipeline over cache I/O.

## Forecast and evaluation

1. Fetch prices and features; derive complete published local days from the
   data itself. Pick the forecast day: tomorrow if it is the last published day
   (post-auction run), otherwise the first unpublished day (tomorrow).
2. Require non-NaN feature coverage for `future_hours` only. Historical gaps are
   tolerated: GBDT training drops incomplete rows (`dropna`), and backtest folds
   whose target hours lack features are skipped rather than failing the run.
3. When features are usable, fit `HistGradientBoostingRegressor` for the mean
   and separate lower/upper quantile models. Features are built with vectorized
   pandas operations (calendar terms, same-hour price lags, groupby/rolling
   daily price statistics and prior-day price context, day-ahead fundamentals).
   If the target day lacks features or too few valid training rows remain, fall
   back to SARIMAX(0,1,1)(0,1,1,24) on the last 60 complete days with a warning.
4. **Asymmetric CQR**: out-of-sample backtest folds produce signed nonconformity
   scores `lower_raw - actual` and `actual - upper_raw`. Separate lower and
   upper additive offsets are calibrated with the finite-sample conformal
   quantile at per-side level `(1 + confidence) / 2`, clipped at non-negative,
   so `lower <= mean <= upper` is preserved and right-skewed spike asymmetry is
   retained. If calibration hours/rank are insufficient, the raw asymmetric
   widths are widened by `BAND_WIDEN` as a safe fallback. Symmetric CQR is kept
   only for benchmark comparison in `scripts/benchmark.py`.
5. Backtest naive, plain/SARIMAX and GBDT on rolling folds, training strictly
   before each target day. Every model score records RMSE, MAE, pinball loss at
   the interval quantiles (when bounds exist), empirical 95% coverage and mean
   interval width (nullable when no band exists).
6. Build the 3-day speculative outlook after the forecast day with plain
   SARIMAX (no future features exist), and write only `forecast.png` and
   `forecast.json` to `--output-dir` (default repo root) after all computation
   succeeds. README is static and hand-maintained.
7. `scripts/benchmark.py` reproduces the model comparison (naive, SARIMAX, GBDT
   raw quantiles, asymmetric CQR, symmetric CQR) over configurable folds from
   cached/live data or a CSV/JSON snapshot and writes Markdown + JSON summaries.
   Do not hardcode benchmark numbers in README; run the script.

## CLI and Settings

`forecaster/config.py` owns immutable `Settings` defaults (DE-LU, timezone,
1095 history days, 3-hour window, 14 backtest folds, 3 outlook days, 95% band,
Energy-Charts/SMARD base URLs, price filter/regions, retry/backoff, cache
dir/TTL, features toggle) and validates timezone/numeric bounds. Parsing and
transport constants (unit factors, quarter/gap limits, request timeout, SMARD
forecast production filters) stay in `forecaster/prices.py`. `forecaster/cli.py`
exposes `argparse` flags `--output-dir`, `--history-days`, `--window-hours`,
`--backtest-folds`, `--outlook-days`, `--no-renewables`, `--cache-dir` and
`--timezone`, wiring overrides into `Settings` while keeping `main(argv=None)`
testable. The timezone flows through prices, model, GBDT, chart and CLI;
`"Europe/Berlin"` is only the default constant in `config.py`.

## Module ownership

| Module | Owns | Does not |
|---|---|---|
| `config.py` | Immutable defaults and validation | Logic |
| `prices.py` | Data contracts, shared payload validation, unit conversion, time axis, retries, SMARD fallback, disk cache | Modeling, forecast outputs |
| `model.py` | Naive baseline, SARIMAX forecast/backtest, shared metric scoring | Network, files |
| `gbdt.py` | Vectorized feature table, quantile predictions, asymmetric CQR, backtest report | Network, files, formatting |
| `recommend.py` | Cheapest contiguous window and day-ahead-vs-forecast rule | Fetching, modeling, formatting |
| `chart.py` | Matplotlib figure with history, band, outcome and window | Saving files |
| `report.py` | Recommendation/Markdown formatting and `forecast.json` schema | Reading templates, files |
| `cli.py` | Clock, orchestration, provenance/warnings, output writing, expected-error exit codes | Domain logic |
| `forecast.py` | Entry point calling `cli.main()` | Everything else |

## CI/CD and Pages

- `.github/workflows/ci.yml`: runs on `pull_request` and push to `main` with
  `contents: read`; uv setup, `uv sync --locked`, Ruff check/format,
  `mypy forecaster scripts`, and pytest with warnings as errors. All actions are
  SHA-pinned.
- `.github/workflows/forecast.yml`: triggers on schedule
  `0 5,12,13,17 * * *` (UTC: 06:00/13:00/14:00/18:00 CET,
  07:00/14:00/15:00/19:00 CEST), push to `main`, and `workflow_dispatch`;
  concurrency group without cancel; permissions only `contents: read`,
  `pages: write`, `id-token: write`. It caches `.cache/api`, runs
  `forecast.py --output-dir _forecast --cache-dir .cache/api`, assembles
  `_site/` from `docs/` plus generated forecast outputs, builds
  `repo-map.html`, `repo-map.main.html` and `project-map.html` directly into
  `_site/`, sanity-checks all required live routes and the `forecast.json`
  provenance schema, then uploads/deploys the Pages artifact. It has no
  `contents: write` permission and makes zero git commits.
- `tools/repo-map/repo_map.py --branches` skips remote-tracking duplicates when
  a local branch of the same name exists, so no duplicate branch map is emitted.
  `build_project_map.py` accepts `--docs-dir`, `--out` and `--forecast-json` so
  builds write directly into `_site/` and read the deployed forecast timestamp.

## Live pages

- `docs/index.html` reads `./forecast.json` and `./forecast.png` from the same
  origin (supporting `?data=` / `?chart=` overrides), while `docs/prices.html`
  reads `./forecast.json` and draws its SVG chart in the browser (supporting
  `?data=`), never scraping `README.md` or `raw.githubusercontent.com`. They
  render `model_used`, `price_source`, `features_source`, a degraded warning
  banner listing `warnings`, the expanded backtest metrics table, live chart,
  recommendation, speculative outlook and the shared footer linking Summary,
  Price graph, Architecture, Architecture notes, File map, Project map,
  Repository map, Main branch map and GitHub.

## Toolchain

`pyproject.toml` (Python >= 3.12) declares runtime dependencies (`requests`,
`pandas`, `numpy`, `statsmodels`, `scikit-learn`, `matplotlib`) and dev
dependencies (`pytest`, `ruff`, `mypy`, `types-requests`); `uv.lock` pins
resolution. `LICENSE` is MIT (© 2026 IlliaDol). Legacy gate ledgers, the README
template, the requirements file and tracked generated artifacts are removed.
