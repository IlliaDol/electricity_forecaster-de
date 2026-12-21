# Architecture — DE-LU electricity price forecaster

Status: v1 implemented and extended after the owner's review of the open questions (review-first:
agent-drafted, owner-reviewed before acceptance). Visual overview: `docs/architecture.html`
(dark-mode HTML).

## Problem

Once a day, unattended (GitHub Actions), turn free DE-LU day-ahead electricity prices and day-ahead
wind/solar forecasts into two outputs committed back to the repo: (a) a "cheapest 3-hour window
tomorrow" recommendation, and (b) a 24 h SARIMA forecast chart — compared against the published
prices of the forecast day — plus a backtest against a naive baseline, for the README.

What makes the shape non-obvious is the data source, verified live on 2026-12-20 and 2026-12-21:

- `GET https://api.energy-charts.info/price?bzn=DE-LU&start=YYYY-MM-DD&end=YYYY-MM-DD`, no API key.
  Response carries `unix_seconds` (UTC epoch), `price` (EUR/MWh), `unit` (`"EUR / MWh"`),
  `deprecated`, `license_info`.
- `GET https://api.energy-charts.info/public_power_forecast?country=de&production_type=solar|wind_onshore|wind_offshore&forecast_type=day-ahead&start=YYYY-MM-DD&end=YYYY-MM-DD`,
  no API key. Response carries `unix_seconds`, `forecast_values` (MW), `production_type`,
  `forecast_type`, `deprecated`. 60 days of day-ahead history, zero nulls observed.
- Both endpoints use **15-minute resolution**, not hourly: 96 points per Berlin day (100 on the
  October DST day, 92 on the March DST day), resampled to hourly.
- `start` and `end` are **Europe/Berlin calendar dates, both inclusive**; `end` may be in the future.
- Values can be negative (prices); 60 days held zero nulls and no gaps.
- The tail of the price response is *published future*: at 18:00 CET the day-ahead auction has already
  published **tomorrow** through 23:45 CET.
- **The wind/solar day-ahead forecasts end at the same quarter-hour as the prices.** A wind/solar
  forecast therefore exists only for days whose prices are already published, and the day after
  tomorrow never has one.

So one fetched series mixes history and already-known tomorrow. Which day is published, which day
is forecast, and what the recommendation rests on must be **derived** from the data, never assumed
("last 24 rows = tomorrow" is wrong half the day).

Systems the design touches: the Energy-Charts price and public-power-forecast APIs (the only
external runtime dependencies), the GitHub Actions runner (UTC crons, git push), the repo's
`README.md` and `forecast.png` as published artifacts, and the local Python environment (3.12 in CI,
3.14 locally; requests, pandas, numpy, statsmodels, matplotlib, pytest).

## Usage (caller's view)

What anyone runs:

- `python forecast.py` — fetch, model, overwrite `forecast.png` and `README.md`, print the
  recommendation line. The only command CI and the user need.
- `python -m pytest -q` — offline test suite, no network.

What the README reader sees: the recommendation line (day, cheapest 3-hour window, average ct/kWh,
and whether it rests on published prices or the forecast), the backtest table (naive vs SARIMA
RMSE), and `forecast.png`: the last 48 h of published prices, the 24 h SARIMA forecast with its
95 % band (and the published prices of the forecast day overlaid when they exist), with the
recommended window shaded.

What a later explorer (REPL or notebook) can do without touching files: import the package, fetch
one price series and/or the wind/solar features, ask the same pieces for a forecast, a cheapest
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
7. Ship it: CLI, README template, chart, scheduled workflow — the README updates itself at 18:00
   Berlin time, summer and winter.

## Shape

### Core concepts and their invariants

| Concept | Meaning | Invariant |
|---|---|---|
| Settings | The tunables: bidding zone DE-LU, timezone Europe/Berlin, 60 days of history, 3-hour window, 5 backtest folds, 95 % band, Energy-Charts price and renewables URLs, retry attempts/backoff, renewables toggle. Immutable, one owner of every constant. | Created once with defaults; nothing else hard-codes these numbers; retry attempts >= 1 and backoff >= 0. |
| Price series | Hourly prices in **ct/kWh**, indexed by Europe/Berlin hour-start timestamps. | Float, sorted, unique hours, no gaps, no NaNs. Only the parsing step creates one; gaps up to 3 h in the source are interpolated, longer gaps fail. |
| Renewable features | Day-ahead wind/solar forecasts in **GW**, hourly, same Europe/Berlin index: `solar_gw`, `wind_onshore_gw`, `wind_offshore_gw`. | Benchmarked as SARIMAX exogenous regressors; aligned exactly to training and target hours or not used at all (fallback with a visible warning). |
| Model spec | The ARIMA and seasonal ARIMA orders as an explicit value. | Default is `(0,1,1)(0,1,1,24)`; tests and experiments can use other orders. |
| Forecast | Mean plus lower and upper band on the future hourly index. | Three aligned series on one index starting the hour after training data ends; lower ≤ mean ≤ upper, checked when the value is created. |
| Window | Start (inclusive), end (exclusive), average ct/kWh. | End is exclusive so a 13:00–16:00 window reads naturally. |
| Recommendation | A Window plus its source: published day-ahead prices, or the forecast. | Source is part of the value, never inferred later from timestamps. |
| Backtest result | One score per model: model label and pooled RMSE in ct/kWh, plus folds and hours evaluated. | Naive and SARIMA scored on the same target hours; every fold trains strictly before its target day. |

### Repo layout

```
electricity_forecaster-de/
├── forecast.py                 entry point: python forecast.py
├── README.template.md          prose with placeholders
├── README.md                   GENERATED every run (do not hand-edit)
├── forecast.png                GENERATED every run
├── requirements.txt            + pytest (single dependency file for CI and dev)
├── forecaster/
│   ├── __init__.py
│   ├── config.py               tunables only
│   ├── prices.py               time axis + data contracts; only module doing network
│   ├── model.py                naive, SARIMA with optional features, backtest; no I/O
│   ├── recommend.py            window + recommendation decision; no I/O
│   ├── chart.py                matplotlib figure; no I/O
│   ├── report.py               markdown text; no I/O
│   └── cli.py                  wiring only: clock -> fetch -> model -> recommend -> write files
├── tests/
│   ├── fixtures/price_response.json    trimmed real payload (a few hours, 15-min)
│   ├── test_prices.py          validation, units, gaps, retries, renewables, DST day
│   ├── test_model.py           naive mapping, forecast invariants, exog alignment, backtest
│   ├── test_recommend.py       cheapest window, tie-break, day-ahead vs forecast source
│   ├── test_report.py          placeholders filled, leftover placeholder refused
│   ├── test_chart.py           history, forecast band, published outcome, shaded window
│   ├── test_cli.py             offline wiring, feature fallback, file writes, exit code
│   └── test_workflow.py        two UTC crons + Europe/Berlin 18:00 guard
├── .github/workflows/daily_forecast.yml
├── .gitignore
└── docs/
    ├── architecture.md         this design
    ├── architecture.html       dark-mode visual overview
    ├── file-map.html           visual map of files, imports, tests and workflow
    ├── repo-map.html           generated interactive repository map
    └── repo-map.notes.json     notes sidecar embedded by the repo map
```

### What each module owns

| Module | Owns | Does not |
|---|---|---|
| `config.py` | The settings value and its defaults, including retry and renewables settings. | Any logic. |
| `prices.py` | The time axis and the data contracts. Validates raw payloads (keys, equal lengths, unit / production type / forecast type, deprecated flag), converts prices from EUR/MWh to ct/kWh and forecasts from MW to GW, resamples 15-minute points to hourly in UTC and converts to Berlin time, raises the one data-error type on contract violations and gaps longer than 3 h, interpolates shorter quarter-hour gaps, retries transient fetch failures (timeouts, connection errors, HTTP 429 and 5xx) with exponential backoff, and builds the hourly wind/solar feature frame. Also knows what "a Berlin day's hours" means (23, 24 or 25) and derives the contiguous run of fully published Berlin days from a series. Fetching prices and features is its one network-using area. | Modeling, decisions, files. |
| `model.py` | Everything statistical: the naive baseline, the SARIMAX forecast with its band and optional aligned exogenous features, the rolling-origin backtest (with the same features, sliced per fold). | Network, files, formatting. |
| `recommend.py` | The cheapest 3-hour window over a contiguous hourly run (ties to the earliest), and the rule for tomorrow: published prices if all of tomorrow's hours are present, otherwise the forecast. | Fetching, modeling, formatting. |
| `chart.py` | Turning the price history, forecast and recommendation into a matplotlib figure containing the last 48 observed hours, the forecast mean and band, the published outcome of the forecast day when complete, and a shaded span over the recommended window. | Saving files (the CLI saves). |
| `report.py` | Formatting the recommendation line and the score table, and filling `README.template.md`'s placeholders (`updated_at`, `recommendation`, `backtest_table`, `forecast_day`). Refuses to emit text with an unfilled placeholder left. | Reading templates from disk (the CLI passes the text in). |
| `cli.py` | The run itself: read the clock once, call the modules in order, fetch features with fallback, write `forecast.png` and `README.md` to the repo root (independent of working directory), print the recommendation, handle expected failures (API/data errors become a message and exit code 1). | Any domain logic. |
| `forecast.py` | Entry point only: hand control to the CLI. | Everything else. |

### Data flow of one run

1. Read the clock once in Europe/Berlin time.
2. Fetch the last 60 Berlin calendar days ending tomorrow (both dates inclusive, as
   the API defines them) from the price API. Transient request failures are retried with exponential
   backoff; gaps up to 3 hours are repaired by time interpolation on the 15-minute grid; longer
   gaps fail the run.
3. Derive the contiguous run of fully published Berlin days from the fetched series; the last one is
   "covered". Nothing else decides what is real.
4. Pick the forecast day from "covered" and tomorrow:
   - If covered is tomorrow (the normal post-auction run; the 18:00 Berlin workflow): the forecast
     day is **covered**, the last published day. Wind/solar day-ahead forecasts exist for it.
   - Otherwise (before the auction publishes tomorrow): the forecast day is **covered + 1**, the
     first unpublished day, which is tomorrow. No wind/solar forecast exists for it yet.

   Training data is everything strictly before the forecast day; the model predicts that day's own
   hour count (23, 24 or 25). The returned forecast index must match those hours or the run fails.
5. Fetch the day-ahead wind/solar forecasts for the same date range (three requests: solar,
   wind_onshore, wind_offshore; same retry/gap policy; hourly GW). Use them as features only if
   they cover every hour of training and the forecast day; otherwise print a warning and run without
   them. Before the auction the forecast day is unpublished, so features are absent by construction.
6. Fit SARIMAX on the training prices — with the aligned training features and the aligned target
   features when usable — and forecast the target hours.
7. Backtest over the last 5 complete days: for each target day, train strictly on data
   before it, score the naive baseline and SARIMA (same features, sliced to that fold's training and
   target hours) on the same published hours, pool the squared errors into one RMSE per model.
   Fewer than folds + 14 complete days is an error.
8. Recommendation for tomorrow: if every hour of tomorrow is published, find the cheapest 3-hour
   window in those prices (source: day-ahead); otherwise use the forecast for tomorrow (source:
   forecast). If neither covers tomorrow's hours, fail.
9. Only after all of the above succeeded: build the figure and save it; render the README from the
   template and write it; print the recommendation; exit 0.

Normal 18:00 Berlin run: "covered" is tomorrow, so the forecast day is tomorrow — the same day the
recommendation is about. The recommendation is a real published-price read, the wind/solar features
are available, and the chart shows the model forecast next to the published auction outcome.
Pre-auction run (early morning or late-auction): "covered" is today, the forecast day is tomorrow,
no wind/solar features are available (warning, plain SARIMA), and the forecast *is* the
recommendation. Same code path, derived from the data.

The workflow is the only cloud caller: two crons, `0 16 * * *` (18:00 CEST in summer) and
`0 17 * * *` (18:00 CET in winter), plus manual dispatch. The first step computes the
Europe/Berlin local hour and sets `run=true` only at local hour 18 (always for manual dispatch);
every later step is conditional on it, so each day exactly one cron runs. Then: write permission for
repo contents, checkout, Python 3.12 with pip cache, install `requirements.txt`, run pytest, run
`python forecast.py`, commit `forecast.png` and `README.md` only if they changed, push.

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
  forecast day is the last published day when that is tomorrow (so wind/solar features exist and
  the forecast can be checked against published prices), else the first unpublished day (so the
  recommendation's forecast fallback still works before the auction).
- **Features are optional and aligned.** Wind/solar forecasts are used only when they cover every
  needed hour; otherwise the run warns and falls back to plain SARIMA. Inside the model, training
  and future features must match the training and forecast indexes exactly, with equal columns and
  no NaNs.
- **No leakage.** Every evaluation trains only on data strictly before its target day; the live
  forecast trains only through the day before the forecast day. Wind/solar features are day-ahead
  forecasts known at the same auction as the prices, not realized production.
- **Pure core, thin shell.** Network only in the fetch operations; clock, filesystem and error
  handling only in the CLI; matplotlib isolated in the chart module; prose only in the template.
- **Outputs last, all-or-nothing.** Files are written only after fetch, model, backtest,
  recommendation and figure all succeed, so a failed run leaves the previous README and chart intact.
- **README prose lives in the template.** The renderer fills four named placeholders and refuses to
  emit a document with an unfilled one.
- **Defaults come from a live benchmark.** On live DE-LU data (59 complete days, 2026-10-24 to
  2026-12-21, 5 rolling folds, 120 evaluated hours; naive RMSE 3.511 ct/kWh), the simplest spec
  `(0,1,1)(0,1,1,24)` had the lowest no-feature pooled RMSE (3.568) and near-fastest fits
  (1.38 s); `folds=5` and the 60-day history were kept (fold counts 3 and 7 and histories 30/45
  scored no better or are not comparable across fold counts). Wind/solar features worsened pooled
  RMSE on this short sample (5.07 vs 3.57) and roughly tripled fit time, but the owner kept them on
  because two weeks is a small weather sample and day-ahead wind/solar forecasts are the standard
  price drivers; the README backtest reports the live numbers as measured.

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

Review-first mode: the repo owner sets the goals, product decisions, review, and final commit; the
coding agent drafts code, tests, prose, and automation for the owner to review.

- **Owner:** goals, the open product decisions, review/acceptance, and final commit/push.
- **Agent-drafted for review:** all current implementation (`forecaster/`, `forecast.py`,
  `README.template.md`, `tests/`, workflow, generated artifacts) under the owner's direction.
- **Rule:** nothing is pushed without owner review; review comments are resolved in the draft
  before acceptance.

## Tradeoffs accepted

- We accept ~7 small modules and a package instead of one script, in exchange for offline-testable
  pure parts and README prose editable without touching Python.
- We accept a plain pandas Series with a documented contract instead of a wrapper type, in exchange
  for pandas-native ergonomics; the contract is enforced only at entry points.
- We accept that the 18:00 run forecasts the last published day (tomorrow) rather than a genuinely
  unpublished day, in exchange for wind/solar day-ahead features being available and for showing
  the model's forecast next to the real auction outcome; before the auction the forecast targets the
  first unpublished day so the recommendation's forecast fallback still works. Published prices
  always win over a forecast for the recommendation.
- We accept interpolating source gaps up to 3 hours instead of failing the run, in exchange for
  resilience to an occasional missing quarter; longer gaps still fail so the published series never
  contains invented stretches.
- We accept fetching wind/solar features as three extra HTTP requests and falling back to plain
  SARIMA (with a warning) when they are unavailable, in exchange for never failing the forecast over
  a secondary data source.
- We accept that SARIMA with a 24-h seasonal cycle is fitted folds + 1 times per run (≈1.4 s per
  fit without features, ≈4.3 s with them on live data, so ≈10 s or ≈30 s per run), in exchange for
  a pooled multi-day backtest instead of one noisy holdout.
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
  prices when all of tomorrow's hours are present; otherwise from the forecast. The SARIMA
  chart/backtest targets the last published day when that is tomorrow (the 18:00 run), otherwise
  the first unpublished day (tomorrow) without wind/solar features. This keeps the recommendation
  fallback working before the auction while using wind/solar features in the scheduled run.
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
  Chosen defaults: `(0,1,1)(0,1,1,24)`, 60-day history, 5 folds, wind/solar features on (owner
  decision). A 14-fold spot check put no-feature 5.301 vs exog 5.544, so the feature verdict is
  honest: it helps on some days (2026-12-18: 6.5 → 2.2; 2026-12-21: 1.6 → 1.2) and overreacts on
  low-wind days (2026-12-17: 1.7 → 5.8; 2026-12-20: 2.0 → 8.7).
- **Cron is UTC (resolved).** Two crons — `0 16 * * *` for 18:00 CEST and `0 17 * * *` for 18:00
  CET — with a first-step guard that runs only when the Europe/Berlin local hour is 18 (or on
  manual dispatch). Each day exactly one cron passes the guard. Residual risk: a GitHub Actions
  cron delayed by more than an hour would arrive at local hour 19 and be skipped.
- **API flakiness and unpublished tails (resolved).** Requests retry timeouts, connection errors,
  HTTP 429 and 5xx with exponential backoff (`request_attempts`, `request_backoff_seconds` in
  Settings); other 4xx and malformed JSON fail immediately. Quarter-hour gaps up to 3 hours are
  repaired by interpolation; longer gaps fail with their position and length. Partial/missing tails
  remain ignored by `complete_days`.
- **Wind/solar features (resolved).** Three day-ahead forecast series (solar, wind onshore, wind
  offshore) are fetched as hourly GW columns and passed to SARIMAX as exogenous regressors in the
  live forecast and in every backtest fold. They are used only when they cover every needed hour;
  otherwise the run warns and falls back to plain SARIMA.

Remaining risks:

- **Rate limiting.** Rapid repeated calls to the forecast endpoint returned HTTP 429 with a
  non-JSON body; the retry backoff (5 s, 10 s, 20 s by default) covers a ~30 s limit. A run makes
  four requests in sequence.
- **API contract drift.** Unexpected keys, units, production/forecast types or deprecated payloads
  fail the run with a clear `DataError` instead of being guessed at.
- **Wind/solar forecast quality.** The day-ahead forecast is used as-is (no bias correction). On
  the live 5-fold benchmark (2026-12-17 to 2026-12-21) the features improved some days and
  overreacted on low-wind days, worsening pooled RMSE relative to no-feature SARIMAX; kept on by
  owner decision, and the README backtest reports the measured numbers honestly.
- **A forecast against published prices.** After the auction the chart compares the forecast with
  the actual auction outcome; it is an honest sanity check, not a claim about an unknown future day.

## Implementation status and next step

V1 plus the owner-requested extensions is implemented and verified offline: 80 tests pass
with `python -m pytest -q`, and a live `python forecast.py` run generated `README.md` and
`forecast.png` from live Energy-Charts data.

Next: owner review of the updated draft. Read the modules, run `python -m pytest -q` and
`python forecast.py`, and request changes. After acceptance, commit/push and let the daily workflow
run.
