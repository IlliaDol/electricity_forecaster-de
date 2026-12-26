# Architecture — DE-LU electricity price forecaster

Status: v1.2 + round-2 + live maps implemented and deployed (hourly workflow, generated
repository/project maps and browser-local graph/dashboard tools). Visual overview:
`docs/architecture.html` (dark-mode HTML).

## Problem

Every hour, unattended (GitHub Actions), turn free DE-LU day-ahead electricity prices and day-ahead
wind/solar/load forecasts into outputs committed back to the repo: (a) a "cheapest 3-hour window
tomorrow" recommendation, (b) a 24 h model forecast chart (gradient-boosted trees, conformal-
calibrated 95% band) — compared against the published prices of the forecast day — plus a
lower-confidence speculative 3-day outlook (plain SARIMAX, mean only, separate per-day table) and a
14-fold rolling backtest against naive and SARIMAX baselines, for the README, `forecast.json` and
the live Pages price graph.

What makes the shape non-obvious is the data source, verified live on 2026-12-20 and 2026-12-21, with the SMARD fallback verified live on 2026-12-26:

- `GET https://api.energy-charts.info/price?bzn=DE-LU&start=YYYY-MM-DD&end=YYYY-MM-DD`, no API key.
  Response carries `unix_seconds` (UTC epoch), `price` (EUR/MWh), `unit` (`"EUR / MWh"`),
  `deprecated`, `license_info`.
- `GET https://api.energy-charts.info/public_power_forecast?country=de&production_type=solar|wind_onshore|wind_offshore|load&forecast_type=day-ahead&start=YYYY-MM-DD&end=YYYY-MM-DD`,
  no API key. Response carries `unix_seconds`, `forecast_values` (MW), `production_type`,
  `forecast_type`, `deprecated`. 1095 days of day-ahead history fetched, zero nulls observed.
- Both endpoints use **15-minute resolution**, not hourly: 96 points per Berlin day (100 on the
  October DST day, 92 on the March DST day), resampled to hourly.
- `start` and `end` are **Europe/Berlin calendar dates, both inclusive**; `end` may be in the future.
- Values can be negative (prices); 1095 days held zero nulls and no gaps.
- The tail of the price response is *published future*: after the day-ahead auction, **tomorrow** is
  already published through 23:45 CET.
- **Wind/solar day-ahead forecasts may end at the current day.** Checked on 2026-12-21 14:27
  Berlin: solar/wind day-ahead forecasts covered today through 23:45 Berlin, while prices and
  load forecasts reached tomorrow (2026-12-22 23:45). A run whose forecast day is not covered by
  wind/solar prints a warning and falls back to plain SARIMAX; when they do cover it, the GBDT
  uses them as day-ahead features.
- **Fallback when Energy-Charts is unavailable.** If the price fetch raises `DataError` (for
  example the HTTP 503 outage observed 2026-12-24..26), the CLI falls back to the Bundesnetzagentur
  SMARD.de chart-data API: filter `4169` / region `DE-LU` for hourly day-ahead prices, and filters
  `125` solar, `123` wind onshore, `3791` wind offshore and `411` load under region `DE` for
  day-ahead forecasts. SMARD publishes weekly hourly chunks (167-169 hours across DST weeks); the
  fallback reads all chunks overlapping the 1095-day window, drops unpublished trailing nulls,
  enforces the same Berlin hourly alignment and gap contract (up to 3 h interpolated; longer fails)
  and converts EUR/MWh by /10 to ct/kWh and MW by /1000 to GW. A run stays green and uses GBDT
  whenever the SMARD features cover the forecast day; if history is covered but the forecast day
  is not yet published, it reuses the previous day's same-hour forecast profile (with a warning)
  so GBDT still runs; only a missing historical hour forces plain SARIMAX.

So one fetched series mixes history and already-known tomorrow. Which day is published, which day
is forecast, and what the recommendation rests on must be **derived** from the data, never assumed
("last 24 rows = tomorrow" is wrong half the day).

Systems the design touches: the Energy-Charts price and public-power-forecast APIs with the
SMARD.de chart-data fallback (the only external runtime dependencies), the GitHub Actions runner
(UTC hourly cron, git push, workflow_run maps), the repo's `README.md`, `forecast.png` and
`forecast.json` as published artifacts plus the
live Pages pages `docs/index.html`, `docs/prices.html`, `docs/architecture.html`,
`docs/file-map.html`, `docs/project-map.html` and `docs/repo-map*.html`, and the local Python
environment (3.12 in CI, 3.14 locally; requests, pandas, numpy, statsmodels, scikit-learn,
matplotlib, pytest).

## Usage (caller's view)

What anyone runs:

- `python forecast.py` — fetch, model, overwrite `forecast.png`, `README.md` and `forecast.json`,
  print the recommendation line. The only command CI and the user need.
- `python -m pytest -q` — offline test suite, no network.

What the README reader sees: the recommendation line (day, cheapest 3-hour window, average ct/kWh,
and whether it rests on published prices or the model forecast), the backtest table (naive, SARIMA
and GBDT RMSE), and `forecast.png`: the last 48 h of published prices, the 24 h model forecast
with its 95 % band (and the published prices of the forecast day overlaid when they exist), with
the recommended window shaded. The live Pages pages show the same run: `index.html` summarises the
README and chart, and `prices.html` draws the history, forecast band, speculative 3-day outlook line
and a separate lower-confidence per-day outlook table (mean, range, cheapest 3 hours, widest 95%
band) from `forecast.json`, refreshing every 60 s.

The live Pages site also exposes the design and map pages: `docs/architecture.html` is the visual
design overview, `docs/file-map.html` is the hand-maintained runtime/connection map, and
`docs/repo-map*.html` plus `docs/project-map.html` are generated by `tools/repo-map/`. All live
pages share a Berlin-time `Updated … · checked …` footer linking Summary, Project map, Repository
map and GitHub. The generated graph uses a three-column layout (code flow in the middle, written
and read files on the right, test files shown on the left by default with a toggle) with Manhattan orthogonal
arrows, faint shortcut imports, dashed read arrows, test-count badges and hover details for edge
kind/line/imported symbols; dragging a box re-routes its arrows, and clicking or double-clicking a
box or searching a file isolates it with its direct connections (the highlight persists while
panning the background and clears when that box is clicked again or another box is clicked;
double-clicking the background fits the view);
a bottom-left Draw button opens a compact drawing toolbar (white/black/red; freehand, line, arrow,
rectangle, circle and rubber eraser that only erases existing strokes; numeric radius 1-20 for
drawing and rubber) over the graph, and Reset clears drawings plus moved boxes.

What a later explorer (REPL or notebook) can do without touching files: import the package, fetch
one price series and/or the day-ahead features, ask the same pieces for a forecast, a cheapest
window, or a backtest, and get plain values back — the pure parts never write files and never read
the clock.

## What you learn by building it

The build order is also the ARIMA learning path; each step adds one visible part of the repo:

1. Look at the data: one fetched series, resampled to hours and plotted for a week — daily double
   peak, weekend dip, midday solar trough, the occasional negative price.
2. Beat the naive baseline first: positional repeat of the last 24 h, scored by the same backtest
   SARIMA will face.
3. Plain ARIMA: fit without seasonality and see the residual autocorrelation still spike at 24 h.
4. SARIMA: add the 24 h seasonal order, read the forecast mean and its 95 % band from the fitted
   model's own interval.
5. Exogenous features: add the day-ahead wind and solar forecasts as regressors (SARIMAX), aligning
   every training hour and target hour, and fall back to plain SARIMA when they are not available.
6. Honest evaluation: rolling-origin folds that train strictly before each target day, pooled
   squared errors, naive versus SARIMA on the same hours.
7. Ship it: CLI, README template, chart, hourly scheduled workflow — the README updates itself
   every hour.

## Shape

### Core concepts and their invariants

| Concept | Meaning | Invariant |
|---|---|---|
| Settings | The tunables: bidding zone DE-LU, timezone Europe/Berlin, 1095 days of history, 3-hour window, 14 backtest folds, 3 outlook days, 95 % band, Energy-Charts price and forecast URLs, SMARD fallback base URL/filters/regions, retry attempts/backoff, features toggle. Immutable, one owner of every constant. | Created once with defaults; nothing else hard-codes these numbers; retry attempts >= 1 and backoff >= 0; outlook days >= 0. |
| Price series | Hourly prices in **ct/kWh**, indexed by Europe/Berlin hour-start timestamps. | Float, sorted, unique hours, no gaps, no NaNs. Only the parsing step creates one; gaps up to 3 h in the source are interpolated, longer gaps fail. |
| Renewable features | Day-ahead solar, wind and load forecasts in **GW**, hourly, same Europe/Berlin index: `solar_gw`, `wind_onshore_gw`, `wind_offshore_gw`, `load_gw`. | Day-ahead features for the GBDT (calendar/lags/fundamentals) and SARIMAX exogenous regressors; used only when they cover every needed hour, otherwise the run warns and falls back to plain SARIMAX. |
| Model spec | The ARIMA and seasonal ARIMA orders as an explicit value. | Default is `(0,1,1)(0,1,1,24)`; tests and experiments can use other orders. |
| GBDT forecast | Gradient-boosted trees on calendar terms, price lags/day statistics, prior-day volatility/range context and day-ahead fundamentals, plus a conformal-calibrated 95% quantile band. | Features for an hour only use prices strictly before its day and day-ahead forecasts for its own day; the band half-width is `max(raw_half, floor) + offset`, with floor and additive offset calibrated from the 14-fold out-of-sample backtest residuals (fixed ×1.35 fallback). |
| Forecast | Mean plus lower and upper band on the future hourly index. | Three aligned series on one index starting the hour after training data ends; lower ≤ mean ≤ upper, checked when the value is created. |
| Window | Start (inclusive), end (exclusive), average ct/kWh. | End is exclusive so a 13:00–16:00 window reads naturally. |
| Recommendation | A Window plus its source: published day-ahead prices, or the forecast. | Source is part of the value, never inferred later from timestamps. |
| Backtest result | One score per model: model label and pooled RMSE in ct/kWh, plus folds and hours evaluated. | Naive, SARIMA and GBDT scored on the same target hours; every fold trains strictly before its target day. |
| Speculative outlook | Plain SARIMAX forecast for the 3 days after the forecast day, mean and band stored. | Mean-only dotted line plus a separate per-day table labelled lower confidence, with the widest 95% band stated. |

### Repo layout

```
electricity_forecaster-de/
├── forecast.py                 entry point: python forecast.py
├── README.template.md          prose with placeholders
├── README.md                   GENERATED every run (do not hand-edit)
├── forecast.png                GENERATED every run
├── forecast.json               GENERATED every run (history, forecast, outlook, backtest)
├── requirements.txt            requests, pandas, numpy, statsmodels, scikit-learn, matplotlib, pytest
├── GATES.md                    v1.1 completion-gate ledger
├── GATES-repo-map.md           map/page/workflow completion-gate ledger
├── .github/workflows/
│   ├── daily_forecast.yml      hourly UTC forecast workflow
│   └── repo-map.yml            map refresh and Pages deploy workflow
├── forecaster/
│   ├── __init__.py
│   ├── config.py               tunables only
│   ├── prices.py               time axis + data contracts; only module doing network
│   ├── model.py                naive, SARIMAX with optional features, backtest; no I/O
│   ├── gbdt.py                 gradient-boosted tree forecast, conformal band, backtest; no I/O
│   ├── recommend.py            window + recommendation decision; no I/O
│   ├── chart.py                matplotlib figure; no I/O
│   ├── report.py               markdown + forecast.json text; no I/O
│   └── cli.py                  wiring only: clock -> fetch -> model -> recommend -> write files
├── tests/
│   ├── fixtures/price_response.json    trimmed real payload (a few hours, 15-min)
│   ├── test_prices.py          validation, units, gaps, retries, renewables, DST day
│   ├── test_model.py           naive mapping, forecast invariants, exog alignment, backtest
│   ├── test_gbdt.py            GBDT features, leakage guards, conformal band, backtest
│   ├── test_recommend.py       cheapest window, tie-break, day-ahead vs forecast source
│   ├── test_report.py          placeholders filled, leftover placeholder refused
│   ├── test_chart.py           history, forecast band, published outcome, shaded window
│   ├── test_cli.py             offline wiring, feature fallback, file writes, exit code
│   ├── test_workflow.py        hourly cron + commit outputs
│   └── test_repo_map_workflow.py  map workflow and page/template contracts
├── tools/repo-map/
│   ├── repo_map.py             stdlib repo-map generator (imports/tests/writes/CI)
│   ├── build_project_map.py    combines maps + file/architecture panels
│   └── template.html           shared shell: three-column map layout, drawing, search
└── docs/
    ├── architecture.md         this design
    ├── architecture.html       dark-mode visual overview
    ├── file-map.html           hand-maintained runtime/file map
    ├── index.html              live summary dashboard (README + forecast.png)
    ├── prices.html             interactive price graph (forecast.json, outlook, pan/zoom)
    ├── project-map.html        generated combined project map
    ├── repo-map.html           generated multi-branch repository map
    ├── repo-map.main.html      generated branch map (main)
    ├── repo-map.origin-main.html  generated branch map (origin/main)
    └── repo-map.notes.json     notes sidecar embedded by the repo maps
```

### What each module owns

| Module | Owns | Does not |
|---|---|---|
| `config.py` | The settings value and its defaults, including retry and features settings, history and outlook days. | Any logic. |
| `prices.py` | The time axis and the data contracts. Validates raw payloads (keys, equal lengths, unit / production type / forecast type, deprecated flag), converts prices from EUR/MWh to ct/kWh and forecasts from MW to GW, resamples 15-minute points to hourly in UTC and converts to Berlin time, raises the one data-error type on contract violations and gaps longer than 3 h, interpolates shorter quarter-hour gaps, retries transient fetch failures (timeouts, connection errors, HTTP 429 and 5xx) with exponential backoff, and builds the hourly solar/wind/load feature frame. Also knows what "a Berlin day's hours" means (23, 24 or 25) and derives the contiguous run of fully published Berlin days from a series. Fetching prices and features is its one network-using area. | Modeling, decisions, files. |
| `model.py` | Everything statistical for SARIMAX: the naive baseline, the SARIMAX forecast with its band and optional aligned wind/solar features, the rolling-origin backtest (with the same features, sliced per fold). | Network, files, formatting. |
| `gbdt.py` | The primary gradient-boosted tree forecast: feature table (calendar, price lags/day stats, day-ahead load/wind/solar fundamentals), calibrated quantile band, and its rolling backtest RMSE. | Network, files, formatting. |
| `recommend.py` | The cheapest 3-hour window over a contiguous hourly run (ties to the earliest), and the rule for tomorrow: published prices if all of tomorrow's hours are present, otherwise the forecast. | Fetching, modeling, formatting. |
| `chart.py` | Turning the price history, forecast and recommendation into a matplotlib figure containing the last 48 observed hours, the forecast mean and band, the published outcome of the forecast day when complete, and a shaded span over the recommended window. | Saving files (the CLI saves). |
| `report.py` | Formatting the recommendation line and the score table, filling `README.template.md`'s placeholders (`updated_at`, `recommendation`, `backtest_table`, `forecast_day`) and the `forecast.json` snapshot. Refuses to emit text with an unfilled placeholder left. | Reading templates from disk (the CLI passes the text in). |
| `cli.py` | The run itself: read the clock once, call the modules in order, fetch features with fallback, build the speculative outlook, write `forecast.png`, `README.md` and `forecast.json` to the repo root (independent of working directory), print the recommendation, handle expected failures (API/data errors become a message and exit code 1). | Any domain logic. |
| `forecast.py` | Entry point only: hand control to the CLI. | Everything else. |

Repo-map tooling has its own owners: `tools/repo-map/repo_map.py` parses the working tree and
branches into facts and static map payloads; `tools/repo-map/build_project_map.py` combines the
repo map, runtime flow, architecture and file/health/notes panels; `tools/repo-map/template.html`
owns the shared graph layout, search/selection and drawing behaviour. These tools never import the
forecast package and are stdlib-only.

### Data flow of one run

1. Read the clock once in Europe/Berlin time.
2. Fetch the last 1095 Berlin calendar days ending tomorrow (both dates inclusive, as
   the API defines them) from the price API. Transient request failures are retried with exponential
   backoff; gaps up to 3 hours are repaired by time interpolation on the 15-minute grid; longer
   gaps fail the run.
3. Derive the contiguous run of fully published Berlin days from the fetched series; the last one is
   "covered". Nothing else decides what is real.
4. Pick the forecast day from "covered" and tomorrow:
   - If covered is tomorrow (any post-auction run, once tomorrow's prices are published): the
     forecast day is **covered**, the last published day. Wind/solar day-ahead forecasts may exist
     for it.
   - Otherwise (before the auction publishes tomorrow): the forecast day is **covered + 1**, the
     first unpublished day, which is tomorrow. No wind/solar forecast exists for it yet.

   Training data is everything strictly before the forecast day; the model predicts that day's own
   hour count (23, 24 or 25). The returned forecast index must match those hours or the run fails.
5. Fetch the day-ahead solar, wind and load forecasts for the same date range (four requests:
   solar, wind_onshore, wind_offshore, load; same retry/gap policy; hourly GW). Use them only if
   they cover every hour of training and the forecast day; otherwise print a warning and run plain
   SARIMAX. Before the auction the forecast day is unpublished, so features are absent.
6. If features cover the forecast day, fit the GBDT (calendar, price lags/day stats, prior-day
   price context, day-ahead fundamentals) and predict the target hours with its calibrated 95%
   quantile band; otherwise fit SARIMAX(0,1,1)(0,1,1,24) with the aligned wind/solar features when
   usable (plain otherwise).
7. Backtest over the last 14 complete days: for each target day, train strictly on data before it,
   score the naive baseline, plain SARIMAX and (when features cover every fold) the GBDT on the
   same published hours, pool the squared errors into one RMSE per model. The GBDT backtest also
   turns its out-of-sample residuals into the additive conformal offset (+ floor) applied to the
   primary GBDT band, skipping the forecast day itself when it is already published (post-auction
   run). Fewer than folds + 14 complete days is an error.
8. Recommendation for tomorrow: if every hour of tomorrow is published, find the cheapest 3-hour
   window in those prices (source: day-ahead); otherwise use the forecast for tomorrow (source:
   forecast). If neither covers tomorrow's hours, fail.
9. Build the lower-confidence speculative outlook for the `outlook_days` (3) Berlin days after the
   forecast day by fitting plain SARIMAX on prices before the first outlook hour and slicing those
   days; it is shown mean-only as a dotted line and as a separate per-day table (mean, range,
   cheapest 3-hour window, widest 95% band) labelled lower confidence.
10. Only after all of the above succeeded: build the figure and save it; render the README from
    the template and write it; write `forecast.json`; print the recommendation; exit 0.

Post-auction hourly run: "covered" is tomorrow, so the forecast day is tomorrow — the same day the
recommendation is about. The recommendation is a real published-price read, the chart shows the
model forecast next to the published auction outcome, and the GBDT uses wind/solar/load features
whenever the API has them for the forecast day (otherwise plain SARIMAX with a warning).
Pre-auction run (early morning, before tomorrow's auction results): "covered" is today, the forecast
day is tomorrow, no wind/solar features are available (warning, plain SARIMA), and the forecast
*is* the recommendation. Same code path, derived from the data.

The forecast workflow is the only cloud caller: an hourly UTC cron (`0 * * * *`, at the top of each
hour; Berlin is a whole-hour offset), a push trigger for pipeline inputs (`forecast.py`,
`forecaster/**`, `requirements.txt`, `README.template.md`, this workflow), and manual dispatch,
serialized with a concurrency group so runs do not overlap. Each run: write permission for repo
contents, checkout, Python 3.12 with pip cache, install `requirements.txt`, run pytest, run
`python forecast.py`, commit `forecast.png`, `README.md` and `forecast.json` only if they changed,
`git pull --rebase origin main`, push. The Repository map workflow runs on pushes, after every
successful Hourly price forecast run (`workflow_run`), and manual dispatch: it regenerates maps,
commits changed map files after `git pull --rebase`, and on main deploys `docs/` to Pages whenever
`ENABLE_PAGES=true` and the map job succeeds — even when maps did not change — so static HTML and
README updates ship automatically. GitHub may delay scheduled runs (but never overlapping);
day-ahead auction prices and forecasts republish around the daily auction, so hourly runs refresh
timestamps every hour and incorporate new predictions whenever inputs change.

### Load-bearing decisions

- **Time is owned by `prices.py`.** Every public series — prices and features — is tz-aware
  Europe/Berlin hour-start timestamps; UTC appears only inside parsing (resampling) and inside the
  request-date math, which is in Berlin dates. One conversion point.
- **One unit outside the boundary.** Prices are ct/kWh (EUR/MWh divided by 10 once, in parsing);
  features are GW (MW divided by 1000 once, in parsing).
- **Validate at the boundary, trust inside.** Parsing checks keys, lengths, unit / production type /
  forecast type, deprecated flag, 15-minute alignment and gap length; later functions take the
  series contract as given. Values that can construct an invalid state (forecast band, window)
  check only their own invariant. The model re-checks exogenous alignment strictly.
- **Retry transient fetch failures, fail malformed ones.** Timeouts, connection errors, HTTP 429 and
  5xx are retried with exponential backoff up to the configured attempts; other 4xx, invalid JSON
  and payload-contract violations fail immediately with `DataError`.
- **Repair short gaps, fail long ones.** A missing quarter-hour run of up to 3 hours is filled by
  time interpolation on the 15-minute grid; a longer gap raises `DataError` naming its position and
  length. The parsed series always satisfies the no-gap contract.
- **Published vs unknown is derived.** The complete-days derivation is the single answer to "what
  is real"; forecast day, recommendation source and backtest targets all follow from it. The
  forecast day is the last published day when that is tomorrow (day-ahead features may exist and
  the forecast can be checked against published prices), else the first unpublished day (so the
  recommendation's forecast fallback still works before the auction).
- **Features are optional and aligned.** Wind/solar forecasts are used only when they cover every
  needed hour; otherwise the run warns and falls back to plain SARIMA. GBDT features (calendar,
  lags/day statistics and prior-day volatility/range context from prices strictly before the target
  day, plus day-ahead fundamentals for the target hours) are built without target-day price
  leakage; quantile models supply the raw band width and the rolling 14-fold out-of-sample
  residuals calibrate an additive conformal offset (with a centred ×1.35 fallback).
- **Speculative outlook is clearly marked.** The 3 days after the forecast day have no day-ahead
  wind/solar features, so the outlook is plain SARIMAX, plotted mean-only (dotted violet) and
  listed in a separate per-day table labelled lower confidence with its widening 95% band.
- **Debug panel is browser-local.** The dashboard fetches `forecast.json` to recompute a cheapest
  window and forecast/outlook views under visitor tweaks (window length, avoided hours, priced-from
  source, forecast bias, band scale, outlook damping), shows read-only ground repo values beside
  them, and its inline preview has 6-hour/day ticks, a hover time/value readout and an
  orange-dashed repo-window / green local-window legend. Preferences stay only in `localStorage`;
  repo files and settings are never written.
- **Maps and graph UI are generated/client-side.** `tools/repo-map/repo_map.py --branches` and
  `tools/repo-map/build_project_map.py` regenerate `docs/repo-map*.html` and
  `docs/project-map.html`; the shared template lays the graph out in three columns (code flow in
  the middle, files on the right, tests shown on the left by default with a toggle) with Manhattan orthogonal
  arrows, faint shortcut imports, dashed read arrows, test-count badges and hover edge details; it
  isolates a box and its direct connections on click, double-click or search, keeps that highlight
  while panning the background (clearing it on a repeat or different box click), re-routes arrows
  while dragging, fits the view on a background double-click, and keeps drawings in a browser
  overlay cleared by Reset. None of these tools touch forecast data.
- **No leakage.** Every evaluation trains only on data strictly before its target day; the live
  forecast trains only through the day before the forecast day. Wind/solar/load features are
  day-ahead forecasts known at the same auction as the prices, not realized production.
- **Pure core, thin shell.** Network only in the fetch operations; clock, filesystem and error
  handling only in the CLI; matplotlib isolated in the chart module; prose only in the template.
- **Outputs last, all-or-nothing.** Files are written only after fetch, model, backtest,
  recommendation and figure all succeed, so a failed run leaves the previous README and chart intact.
- **README prose lives in the template.** The renderer fills four named placeholders and refuses to
  emit a document with an unfilled one.
- **Defaults come from rolling benchmarks.** On the 28-fold selection window (2026-11-24 to
  2026-12-21, strictly no-leakage folds over 3 years of cached history), the GBDT with calendar,
  lags, prior-day price context and day-ahead fundamentals scored 5.170 ct/kWh pooled RMSE vs
  5.278 without the price-context features, 9.057 for SARIMAX(60 d)+wind/solar, 9.552 plain
  SARIMAX(60 d) and 11.069 naive. On the 62 earlier held-out days (2026-09-23 to 2026-11-23) the
  same model scored 3.399 vs 3.636 for the previous GBDT and 6.208 naive (better than the previous
  GBDT on 40/62 days); over all 90 days it scored 4.035 vs 4.216 and 8.042. Ensembles (5.275,
  negligible for 3× cost), peak/off-peak splits (5.853), absolute loss (6.166), extra fundamental
  features (6.008/5.765) and SARIMAX blends (5.354+) were rejected. The rolling additive conformal
  calibration (previous 14 out-of-sample days) reached 95.8% coverage at 14.06 ct/kWh mean width
  vs 96.1%/14.43 for the fixed ×1.35 fallback and 88.8% raw; plain SARIMAX's 3-day outlook beat
  naive at days +1/+2/+3 (10.5/12.6/12.9 vs 12.1/16.1/14.9 ct/kWh RMSE). Defaults: 1095 days of
  history, GBDT params max_iter 350 / lr 0.06 / 31 leaves / min leaf 20 / l2 1.0, 14 backtest
  folds, 3 outlook days. Full tables below.

## Synthesis decision

Two shapes were sketched before committing to the one above.

**A. Layered pure-core package (chosen).** The seven modules and thin CLI in Shape: settings, the
time axis and data contracts, the statistics, the window decision, the figure, the text, and the
wiring each have one home; the fetch operations, the CLI and the entry point are the only impure
pieces.

**B. Single-script pipeline with a notebook lab.** One ~250-line `forecast.py` holding constants,
fetch, parse, model, window, chart and wording top to bottom; a `notebooks/explore.ipynb` where
ARIMA orders and residuals are tried interactively; tests importing functions from the script; the
same README template.

A became the base because it passes the ownership tests. Each piece of state has one owner:
tunables in config, time and the published-vs-unknown derivation in prices, forecast and backtest
in model, the window and source rule in recommend, the figure in chart, wording in report, and
nothing outside the CLI touches the clock or the filesystem. Each task has one way to do it: one
fetch per source, one complete-days derivation, one window search, one template render. Callers
need to know least: CI and the user run one command; a notebook or REPL caller asks the pure pieces
for plain values.

From B, keep only the notebook idea: an optional `notebooks/` exploration client added after v1,
outside the package and outside CI, is the right place to try ARIMA ideas without giving the
pipeline a second way to run. Rejected from B: single-file code, which mixes a layer of concerns
into one owner and makes tests import a script; the notebook as the pipeline itself, for the
reasons under Alternatives.

## Ownership boundary

Implementation and operations follow the repo owner's review-first direction: the owner sets goals,
product decisions, review, and acceptance; the coding agent drafts code, tests, prose and automation
for review.

- **Owner:** goals, product decisions, review/acceptance, and final commit/push.
- **Implemented and deployed:** the forecast pipeline, hourly forecast and map workflows, tests,
  generated artifacts and GitHub Pages site.
- **Rule:** changes are reviewed and gate-checked before commit/push; the hourly forecast workflow
  and Repository map workflow keep forecast outputs, maps and Pages current.

## Tradeoffs accepted

- We accept ~7 small modules and a package instead of one script, in exchange for offline-testable
  pure parts and README prose editable without touching Python.
- We accept a plain pandas Series with a documented contract instead of a wrapper type, in exchange
  for pandas-native ergonomics; the contract is enforced only at entry points.
- We accept that post-auction runs forecast the last published day (tomorrow) rather than a
  genuinely unpublished day, in exchange for showing the model's forecast next to the real auction
  outcome; before the auction the forecast targets the first unpublished day so the
  recommendation's forecast fallback still works. Published prices always win over a forecast for
  the recommendation.
- We accept interpolating source gaps up to 3 hours instead of failing the run, in exchange for
  resilience to an occasional missing quarter; longer gaps still fail so the published series never
  contains invented stretches.
- We accept fetching day-ahead features as four extra HTTP requests and falling back to plain
  SARIMA (with a warning) when they are unavailable, in exchange for never failing the forecast over
  a secondary data source.
- We accept that SARIMAX with a 24-h seasonal cycle is fitted up to 16 times per run on a
  60-day training window (14 backtest folds, a fallback primary forecast and the outlook), in
  exchange for a pooled multi-day backtest instead of one noisy holdout; the GBDT uses the full
  1095-day history when features cover the forecast day.
- We accept failing the whole daily run on any data-contract violation (red X, no commit) in
  exchange for never letting invalid prices reach the published recommendation.
- We accept no CLI flags in v1 (tunables only in settings), in exchange for one obvious way to run.
- We accept that `README.md` is overwritten every run; prose that must survive belongs in
  `README.template.md`.
- We accept shipping no notebook in v1, in exchange for one way to run and a narrow CI surface;
  the notebook arrives as an optional exploration client once the pipeline is green.

## Alternatives considered

- **Single-script pipeline with a notebook lab** (Shape B in Synthesis). One file to read top to
  bottom plus an interactive place to learn ARIMA, but network, modeling, plotting and wording
  share one owner and tests import a script. Lost to the package; its notebook survives as an
  optional exploration client.
- **Notebook pipeline** (`analysis.ipynb` run by papermill in CI). Lost: noisy git diffs, harder to
  unit-test, extra CI dependency.
- **Stage pipeline with a mutable shared run context** threaded through fetch → model → render →
  publish. Lost: implicit ordering and shared mutable state for what is a linear ten-step flow;
  explicit wiring in the CLI stays traceable.

## Benchmark and resolved decisions

All five open questions from the first review were answered by the owner and implemented.

- **Forecast horizon story (resolved).** Recommendation for tomorrow comes from published day-ahead
  prices when all of tomorrow's hours are present; otherwise from the forecast. The forecast
  chart/backtest targets the last published day when that is tomorrow (post-auction runs),
  otherwise the first unpublished day (tomorrow). This keeps the recommendation fallback working
  before the auction while letting scheduled runs use day-ahead features whenever the API provides
  them.
- **SARIMAX model settings (resolved by benchmark).** Measured live on 2026-12-21 over 59 complete
  days (2026-10-24 to 2026-12-21), rolling backtest over the last 5 complete days (120 published
  hours), pooled RMSE in ct/kWh, local fit time per model:

  | Spec | Exog | Pooled RMSE | Seconds per fit |
  |---|---|---|---|
  | `(1,1,1)(1,1,1,24)` | none | 3.670 | 3.24 |
  | `(1,1,1)(1,1,1,24)` | wind+solar | 5.025 | 6.35 |
  | `(1,1,1)(0,1,1,24)` | none | 3.693 | 2.09 |
  | `(1,1,1)(0,1,1,24)` | wind+solar | 5.121 | 5.19 |
  | `(1,1,0)(0,1,1,24)` | none | 3.675 | 1.25 |
  | `(1,1,0)(0,1,1,24)` | wind+solar | 5.082 | 3.50 |
  | `(0,1,1)(0,1,1,24)` | none | 3.568 | 1.38 |
  | `(0,1,1)(0,1,1,24)` | wind+solar | 5.071 | 4.25 |

  Second stage on `(0,1,1)(0,1,1,24)` without features: 3 folds → 2.908 (72 h), 5 folds → 3.568
  (120 h), 7 folds → 3.683 (168 h); 30 days of history → 4.449, 45 days → 3.833, 59 days → 3.568.
  Chosen defaults: `(0,1,1)(0,1,1,24)`, 5 folds, wind/solar features on (owner decision);
  history later raised to 1095 days by the GBDT benchmark below. A 14-fold spot check put no-feature
  5.301 vs exog 5.544, so the feature verdict is honest: it helps on some days (2026-12-18:
  6.5 → 2.2; 2026-12-21: 1.6 → 1.2) and overreacts on low-wind days (2026-12-17: 1.7 → 5.8;
  2026-12-20: 2.0 → 8.7).
- **GBDT rolling benchmark and defaults (resolved by benchmark).** Cached 3-year dataset (prices
  2024-01-01 to 2026-12-22, features 2024-01-01 to 2026-12-21), 28 rolling folds (2026-11-24 to
  2026-12-21), training strictly before each target day, pooled hourly RMSE in ct/kWh:

  | Model | 28-day RMSE | 90-day RMSE | Notes |
  |---|---|---|---|
  | naive | 11.069 | 8.041 | repeat yesterday |
  | SARIMAX(60 d), no exog | 9.552 | — | earlier primary baseline |
  | SARIMAX(365 d), no exog | 9.410 | — | |
  | SARIMAX(60 d) + wind/solar | 9.057 | — | better on 15/28 days |
  | GBDT calendar + lags | 9.278 | — | no fundamentals |
  | GBDT + load only | 9.203 | 7.084 | better on 54/90 days |
  | GBDT + wind/solar (no load) | 7.358 | — | |
  | GBDT full, history 365 d | 6.436 | 4.669 | better on 71/90 days |
  | GBDT full, history 730 d | 5.565 | — | |
  | GBDT full, 700 iters (slow) | 5.256 | — | 48.3 s per 28 folds vs 26.9 s |
  | GBDT full, regularized | 5.477 | — | |
  | **GBDT full, history 1095 d** | **5.278** | **4.216** | −52.3% vs naive; better on 23/28 (70/90) days |

  Quantile band: raw 2.5/97.5 quantile models covered 80.4% at mean width 10.5 ct/kWh and were
  off-centre; centring the average half-width on the mean and widening by ×1.35 gives 95.4%
  coverage (mean width 14.2 ct/kWh, 26/28 days ≥ 90%). Chosen defaults: GBDT primary when the
  features cover every needed hour (else SARIMAX(0,1,1)(0,1,1,24) fallback), 1095 days of history,
  GBDT params max_iter 350 / learning rate 0.06 / 31 leaves / min leaf 20 / l2 1.0.
- **Round-2 model, calibration and outlook benchmark (resolved).** On the same 28 folds, then the
  62 earlier held-out days:

  | Model | 28-day RMSE | Held-out 62-day RMSE | Verdict |
  |---|---|---|---|
  | naive | 11.069 | 6.208 | baseline |
  | GBDT (first round) | 5.278 | 3.636 | previous primary |
  | **GBDT + prior-day price context** | **5.170** | **3.399** | **adopted** (same fit count; 40/62 days better) |
  | GBDT slow (700 iters) | 5.256 | — | rejected (0.4% gain, 2× fit time) |
  | GBDT ensemble of 3 | 5.275 | — | rejected (negligible gain, 3× fits) |
  | GBDT peak/off-peak split | 5.853 | — | rejected |
  | GBDT absolute-error loss | 6.166 | — | rejected |
  | GBDT + fundamental aggregates | 6.008 | — | rejected |
  | GBDT + all extra features | 5.765 | — | rejected |
  | GBDT + peak residual correction | 17.848 | — | rejected (in-sample residual overfit) |
  | GBDT + SARIMAX blend (best w=0.95) | 5.354 | — | rejected |

  Combined 90 days: GBDT+price context 4.035, previous GBDT 4.216, naive 8.042 (better than naive
  on 68/90 days, better than previous GBDT on 54/90). Final band validation on the 28 folds with
  the adopted model: raw centred quantile band 88.8% coverage at 10.69 ct/kWh mean width; fixed
  ×1.35 96.1% at 14.43; **rolling additive CQR (previous 14 out-of-sample days) 95.8% at 14.06
  (25/28 days ≥ 90%)**. Outlook skill (22 days, plain SARIMAX 60 d vs naive): day +1 10.529 vs
  12.091 (−12.9%), day +2 12.624 vs 16.061 (−21.4%), day +3 12.884 vs 14.929 (−13.7%). Chosen
  defaults: 14 backtest folds (was 5), 14-fold rolling CQR calibration, 3 speculative outlook
  days (was 2), GBDT + prior-day price context.
- **Hourly schedule (resolved).** The forecast workflow runs every hour (`cron: "0 * * * *"`, UTC;
  Berlin is UTC+1 in winter, UTC+2 in summer), on pushes to pipeline inputs (`forecast.py`,
  `forecaster/**`, `requirements.txt`, `README.template.md`, the workflow itself), and on manual
  dispatch, with a serialized concurrency group (`cancel-in-progress: false`) and
  `git pull --rebase` before push. Each run recalculates the forecast; outputs are committed only
  when they changed (timestamps change hourly, so commits are hourly). The Repository map workflow
  runs on push, manual dispatch and a `workflow_run` trigger so successful forecast runs (which
  push with `GITHUB_TOKEN` and therefore do not trigger `on: push`) still refresh maps; it deploys
  Pages on main whenever the map job succeeds, even when maps did not change, so static HTML and
  README edits ship without waiting for a map delta. Residual risk: GitHub may delay a scheduled
  start; prices/fundamentals only republish around the daily auction, so prediction values change
  when inputs change even though every hourly run refreshes the timestamp.
- **API flakiness and unpublished tails (resolved).** Requests retry timeouts, connection errors,
  HTTP 429 and 5xx with exponential backoff (`request_attempts`, `request_backoff_seconds` in
  Settings); other 4xx and malformed JSON fail immediately. Quarter-hour gaps up to 3 hours are
  repaired by interpolation; longer gaps fail with their position and length. Partial/missing tails
  remain ignored by `complete_days`.
- **Wind/solar features (resolved).** Four day-ahead forecast series (solar, wind onshore, wind
  offshore, load) are fetched as hourly GW columns. When they cover every needed hour the GBDT
  uses them (with calendar, lag/day-stat and prior-day price-context features) as the primary
  forecast and in every backtest fold; SARIMAX(0,1,1)(0,1,1,24) remains the baseline and the
  fallback (with the wind/solar columns as regressors when available, plain otherwise). If the
  forecast day is uncovered the run warns and falls back to plain SARIMAX.
- **Speculative outlook (resolved).** The 3 days after the forecast day are forecast with plain
  SARIMAX because no day-ahead wind/solar forecasts exist for them; the price page plots only the
  mean (violet dotted line) and shows a separate lower-confidence table with each day's mean,
  range, cheapest 3-hour window and widest 95% band.

Remaining risks:

- **Rate limiting.** Rapid repeated calls to the forecast endpoint returned HTTP 429 with a
  non-JSON body; the retry backoff (5 s, 10 s, 20 s by default) covers a ~30 s limit. A run makes
  four requests in sequence.
- **API contract drift.** Unexpected keys, units, production/forecast types or deprecated payloads
  fail the run with a clear `DataError` instead of being guessed at.
- **Wind/solar forecast quality.** The day-ahead forecast is used as-is (no bias correction). On
  the 28-fold benchmark, the GBDT with all fundamentals (5.17) clearly beat wind/solar-only
  (7.36) and load-only (9.20) variants; recent-day jumps remain the main error source (Dec 3
  fold ~22 ct/kWh naive, ~20 ct/kWh GBDT). Forecasts may also end at the current day rather than
  the target day, in which case the run warns and falls back to plain SARIMAX.
- **A forecast against published prices.** After the auction the chart compares the forecast with
  the actual auction outcome; it is an honest sanity check, not a claim about an unknown future day.

## Implementation status and next step

V1.2 plus round-2 model/outlook/calibration, the hourly workflow, live page cleanup, three-column
graph layout with tests shown by default, graph drawing/search and generated maps are implemented and deployed: **108 offline tests
pass** with `python -m pytest -q`, a live `python forecast.py` run generates `README.md`,
`forecast.png` and `forecast.json` from live Energy-Charts or SMARD fallback data, and the Repository map workflow
publishes `docs/` to GitHub Pages on `main`.

Next: iterate on owner requests, keep the gate ledgers and generated maps current, and monitor the
hourly forecast workflow and Pages deployments.
