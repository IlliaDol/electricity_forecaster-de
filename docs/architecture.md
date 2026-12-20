# Architecture — DE-LU electricity price forecaster

Status: implementation starting. Ownership is split between the repo owner (`prices.py`, `model.py`,
`recommend.py`, `README.template.md` and the product decisions — hand-written and understood cold)
and the coding agent (`config.py`, `chart.py`, `report.py`, `cli.py`, `forecast.py`, `tests/`, the
workflow and review comments — owner-reviewed before acceptance). Visual overview:
`docs/architecture.html` (dark-mode HTML).

## Problem

Once a day, unattended (GitHub Actions), turn free DE-LU day-ahead electricity prices into two
outputs committed back to the repo: (a) a "cheapest 3-hour window tomorrow" recommendation, and
(b) a 24 h SARIMA forecast chart plus a backtest against a naive baseline, for the README.

What makes the shape non-obvious is the data source, verified live on 2026-12-20:

- `GET https://api.energy-charts.info/price?bzn=DE-LU&start=YYYY-MM-DD&end=YYYY-MM-DD`, no API key.
  Response carries `unix_seconds` (UTC epoch), `price` (EUR/MWh), `unit` (`"EUR / MWh"`),
  `deprecated`, `license_info`.
- **15-minute resolution**, not hourly: 96 points per Berlin day (100 on the October DST day).
- `start` and `end` are **Europe/Berlin calendar dates, both inclusive**; `end` may be in the future.
- Values can be negative; 60 days held zero nulls and no gaps.
- The tail of the response is *published future*: at 18:00 CET the day-ahead auction has already
  published **tomorrow** through 23:45 CET. The next genuinely unknown 24 h is the **day after tomorrow**.

So one fetched series mixes history and already-known tomorrow. Which day is published, which day
is forecast, and what the recommendation rests on must be **derived** from the data, never assumed
("last 24 rows = tomorrow" is wrong half the day).

Systems the design touches: the Energy-Charts price API (only external runtime dependency), the
GitHub Actions runner (UTC cron, git push), the repo's `README.md` and `forecast.png` as published
artifacts, and the local Python environment (3.12 in CI, 3.14 locally; requests, pandas, numpy,
statsmodels, matplotlib, pytest).

## Usage (caller's view)

What anyone runs:

- `python forecast.py` — fetch, model, overwrite `forecast.png` and `README.md`, print the
  recommendation line. The only command CI and the user need.
- `python -m pytest -q` — offline test suite, no network.

What the README reader sees: the recommendation line (day, cheapest 3-hour window, average ct/kWh,
and whether it rests on published prices or the forecast), the backtest table (naive vs SARIMA
RMSE), and `forecast.png`: the last 48 h of published prices, then the 24 h SARIMA forecast with
its 95 % band, with the recommended window shaded.

What a later explorer (REPL or notebook) can do without touching files: import the package, fetch
one price series, ask the same pieces for a forecast, a cheapest window, or a backtest, and get
plain values back — the pure parts never write files and never read the clock.

## What you learn by building it

The build order is also the ARIMA learning path; each step adds one visible part of the repo:

1. Look at the data: one fetched series, resampled to hours and plotted for a week — daily double
   peak, weekend dip, midday solar trough, the occasional negative price.
2. Beat the naive baseline first: positional repeat of the last 24 h, scored by the same backtest
   SARIMA will face.
3. Plain ARIMA: fit without seasonality and see the residual autocorrelation still spike at 24 h.
4. SARIMA: add the 24 h seasonal order, read the forecast mean and its 95 % band from the fitted
   model's own interval.
5. Honest evaluation: rolling-origin folds that train strictly before each target day, pooled
   squared errors, naive versus SARIMA on the same hours.
6. Ship it: CLI, README template, chart, scheduled workflow — tomorrow's README updates itself.

## Shape

### Core concepts and their invariants

| Concept | Meaning | Invariant |
|---|---|---|
| Settings | The tunables: bidding zone DE-LU, timezone Europe/Berlin, 60 days of history, 3-hour window, 5 backtest folds, 95 % band, API URL. Immutable, one owner of every constant. | Created once with defaults; nothing else hard-codes these numbers. |
| Price series | Hourly prices in **ct/kWh**, indexed by Europe/Berlin hour-start timestamps. | Float, sorted, unique hours, no gaps, no NaNs. Only the parsing step creates one. |
| Model spec | The ARIMA and seasonal ARIMA orders as an explicit value. | Lets tests and experiments use cheaper orders than the default (1,1,1)(1,1,1,24). |
| Forecast | Mean plus lower and upper band on the future hourly index. | Three aligned series on one index starting the hour after training data ends; lower ≤ mean ≤ upper, checked when the value is created. |
| Window | Start (inclusive), end (exclusive), average ct/kWh. | End is exclusive so a 13:00–16:00 window reads naturally. |
| Recommendation | A Window plus its source: published day-ahead prices, or the forecast. | Source is part of the value, never inferred later from timestamps. |
| Backtest result | One score per model: model label and pooled RMSE in ct/kWh, plus folds and hours evaluated. | Naive and SARIMA scored on the same target hours. |

### Repo layout

```
electricity_forecaster-de/
├── forecast.py                 entry point: python forecast.py
├── README.template.md          hand-written prose with placeholders
├── README.md                   GENERATED every run (do not hand-edit)
├── forecast.png                GENERATED every run
├── requirements.txt            + pytest (single dependency file for CI and dev)
├── forecaster/
│   ├── __init__.py
│   ├── config.py               tunables only
│   ├── prices.py               time axis + data contract; only module doing network
│   ├── model.py                naive, SARIMA, backtest; no I/O
│   ├── recommend.py            window + recommendation decision; no I/O
│   ├── chart.py                matplotlib figure; no I/O
│   ├── report.py               markdown text; no I/O
│   └── cli.py                  wiring only: clock -> fetch -> model -> recommend -> write files
├── tests/
│   ├── fixtures/price_response.json    trimmed real payload (a few hours, 15-min)
│   ├── test_prices.py          validation, unit, lengths, timezone, DST day
│   ├── test_model.py           naive mapping, forecast invariants, small-spec backtest
│   ├── test_recommend.py       cheapest window, tie-break, day-ahead vs forecast source
│   └── test_report.py          placeholders filled, leftover placeholder refused
├── .github/workflows/daily_forecast.yml
├── .gitignore
└── docs/
    ├── architecture.md         this design
    └── architecture.html       dark-mode visual overview
```

### What each module owns

| Module | Owns | Does not |
|---|---|---|
| `config.py` | The settings value and its defaults. | Any logic. |
| `prices.py` | The time axis and the data contract. Validates the raw payload (keys, equal lengths, unit, deprecated flag), converts EUR/MWh to ct/kWh, resamples 15-minute points to hourly in UTC and converts to Berlin time, raises the one data-error type on gaps or contract violations. Also knows what "a Berlin day's hours" means (23, 24 or 25) and derives the contiguous run of fully published Berlin days from a series. Fetching is its one network-using operation. | Modeling, decisions, files. |
| `model.py` | Everything statistical: the naive baseline, the SARIMA forecast with its band, the rolling-origin backtest. | Network, files, formatting. |
| `recommend.py` | The cheapest 3-hour window over a contiguous hourly run (ties to the earliest), and the rule for tomorrow: published prices if all of tomorrow's hours are present, otherwise the forecast. | Fetching, modeling, formatting. |
| `chart.py` | Turning the price history, forecast and recommendation into a matplotlib figure containing the last 48 observed hours, the forecast mean and band, and a shaded span over the recommended window. | Saving files (the CLI saves). |
| `report.py` | Formatting the recommendation line and the score table, and filling `README.template.md`'s placeholders (`updated_at`, `recommendation`, `backtest_table`, `forecast_day`). Refuses to emit text with an unfilled placeholder left. | Reading templates from disk (the CLI passes the text in). |
| `cli.py` | The run itself: read the clock once, call the modules in order, write `forecast.png` and `README.md` to the repo root (independent of working directory), print the recommendation, handle expected failures (API/data errors become a message and exit code 1). | Any domain logic. |
| `forecast.py` | Entry point only: hand control to the CLI. | Everything else. |

### Data flow of one run

1. Read the clock once in Europe/Berlin time.
2. Fetch the last 60 Berlin calendar days ending tomorrow (both dates inclusive, as the API defines them).
3. Derive the contiguous run of fully published Berlin days from the fetched series; the last one is
   "covered". Nothing else decides what is real.
4. The forecast day is the day after "covered". Training data is everything strictly before it; the
   model predicts that day's own hour count (23, 24 or 25). The returned forecast index must match
   those hours or the run fails.
5. Backtest over the last N complete days: for each target day, train strictly on data before it,
   score the naive baseline and SARIMA on the same published hours, pool the squared errors into one
   RMSE per model. Fewer than folds + 14 complete days is an error.
6. Recommendation for tomorrow: if every hour of tomorrow is published, find the cheapest 3-hour
   window in those prices (source: day-ahead); otherwise use the forecast for tomorrow (source:
   forecast). If neither covers tomorrow's hours, fail.
7. Only after all of the above succeeded: build the figure and save it; render the README from the
   template and write it; print the recommendation; exit 0.

Normal 18:00 run: "covered" is tomorrow, so the recommendation is a real published-price read and
the forecast targets the day after tomorrow, contiguous with the published history on the chart.
Early-morning or late-auction case: "covered" is today, the forecast targets tomorrow and *is* the
recommendation. Same code path, no special cases.

The workflow is the only cloud caller: cron `0 17 * * *` plus manual dispatch, write permission for
repo contents, checkout, Python 3.12 with pip cache, install `requirements.txt`, run pytest, run
`python forecast.py`, commit `forecast.png` and `README.md` only if they changed, push.

### Load-bearing decisions

- **Time is owned by `prices.py`.** Every public series is tz-aware Europe/Berlin hour-start
  timestamps; UTC appears only inside parsing (resampling) and inside the request-date math, which
  is in Berlin dates. One conversion point.
- **One unit outside the boundary: ct/kWh.** EUR/MWh is divided by 10 once, in parsing.
- **Validate at the boundary, trust inside.** Parsing checks keys, lengths, unit, deprecated flag,
  and gap-freeness of the hourly result; later functions take the price-series contract as given.
  Values that can construct an invalid state (forecast band, window) check only their own invariant.
- **Published vs unknown is derived.** The complete-days derivation is the single answer to "what
  is real"; forecast day, recommendation source and backtest targets all follow from it.
- **No leakage.** Every evaluation trains only on data strictly before its target day; the live
  forecast trains only through "covered".
- **Pure core, thin shell.** Network only in the fetch operation; clock, filesystem and error
  handling only in the CLI; matplotlib isolated in the chart module; prose only in the template.
- **Outputs last, all-or-nothing.** Files are written only after fetch, model, backtest,
  recommendation and figure all succeed, so a failed run leaves the previous README and chart intact.
- **README prose lives in the template.** The renderer fills four named placeholders and refuses to
  emit a document with an unfilled one.

## Synthesis decision

Two shapes were sketched before committing to the one above.

**A. Layered pure-core package (chosen).** The seven modules and thin CLI in Shape: settings, the
time axis and data contract, the statistics, the window decision, the figure, the text, and the
wiring each have one home; the fetch operation, the CLI and the entry point are the only impure
pieces.

**B. Single-script pipeline with a notebook lab.** One ~250-line `forecast.py` holding constants,
fetch, parse, model, window, chart and wording top to bottom; a `notebooks/explore.ipynb` where
ARIMA orders and residuals are tried interactively; tests importing functions from the script; the
same README template.

A became the base because it passes the ownership tests. Each piece of state has one owner:
tunables in config, time and the published-vs-unknown derivation in prices, forecast and backtest
in model, the window and source rule in recommend, the figure in chart, wording in report, and
nothing outside the CLI touches the clock or the filesystem. Each task has one way to do it: one
fetch, one complete-days derivation, one window search, one template render. Callers need to know
least: CI and the user run one command; a notebook or REPL caller asks the pure pieces for plain
values.

From B, keep only the notebook idea: an optional `notebooks/` exploration client added after v1,
outside the package and outside CI, is the right place to try ARIMA ideas without giving the
pipeline a second way to run. Rejected from B: single-file code, which mixes a layer of concerns
into one owner and makes tests import a script; the notebook as the pipeline itself, for the
reasons under Alternatives.

## Ownership boundary

Commits stay under the owner's identity. The split keeps the explainable core in the owner's hands
and delegates the shell, tests and automation to the agent.

- **Owner, hand-written and understood cold:** `forecaster/prices.py`, `forecaster/model.py`,
  `forecaster/recommend.py`, `README.template.md`, the answers to the open questions, and final
  review/commit of every change.
- **Agent-written, owner-reviewed before acceptance:** `forecaster/config.py`, `forecaster/chart.py`,
  `forecaster/report.py`, `forecaster/cli.py`, `forecast.py`, `tests/` (fixture and contract tests),
  `.github/workflows/daily_forecast.yml`, plus review comments on the owner's core modules.
- **Rule:** the agent reviews core code but does not edit it; the owner reads, runs and can explain
  every agent module before merging it.

## Tradeoffs accepted

- We accept ~7 small modules and a package instead of one script, in exchange for offline-testable
  pure parts and README prose editable without touching Python.
- We accept a plain pandas Series with a documented contract instead of a wrapper type, in exchange
  for pandas-native ergonomics; the contract is enforced only at entry points.
- We accept two meanings of "tomorrow" (recommendation from published prices for tomorrow; forecast
  for the first unpublished day, normally the day after tomorrow), in exchange for never showing a
  forecast where a real published price exists and keeping the chart's forecast honest.
- We accept that SARIMA with a 24-h seasonal cycle is fitted folds + 1 times per run (runtime
  measured in Milestone 2), in exchange for a pooled multi-day backtest instead of one noisy holdout.
- We accept failing the whole daily run on any data-contract violation (red X, no commit) in
  exchange for never letting filled or partial prices reach the published recommendation.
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

## Open questions and risks

- **Forecast horizon story.** Confirm you want the recommendation for tomorrow from published
  day-ahead prices and the SARIMA chart/backtest for the first unpublished day (normally the day
  after tomorrow) — as opposed to always forecasting tomorrow even though its published price exists.
- **SARIMAX runtime.** Five backtest folds mean six fits of a (1,1,1)(1,1,1,24) model on ~1,400
  hourly points per run; if a fit is slow, lower folds (e.g. 3) or shorten history. Measure before
  choosing the default.
- **Cron is UTC.** `0 17 * * *` is 18:00 CET in winter but 19:00 CEST in summer. Keep fixed (still
  after the ~13:00 auction publication) or add a summer cron?
- **API flakiness and unpublished tails.** The API timed out intermittently from this machine during
  design, and behavior when `end` is past the last published slot (e.g. a manual morning run) was
  not verified. Mitigations in the shape: timeout and status check on fetch, and the complete-days
  derivation tolerates missing or partial tails by falling back to the forecast. A gap in the middle
  of the history fails the run. Confirm that policy and whether one retry is worth adding.
- **SARIMAX with exog is out of v1.** When wind/solar forecasts are added, the forecast and backtest
  operations gain optional train/future exog inputs and fetching gains a second source. Confirm that
  lands as a later milestone once the core pipeline is green.

## Next implementation step

The agent's first slice is on disk: package skeleton, `forecaster/config.py`,
`tests/fixtures/price_response.json` and failing `tests/test_prices.py`. The owner writes
`forecaster/prices.py` — parsing, validation, Berlin day hours and complete-days derivation — until
the contract tests pass; fetching follows with the next agent test batch.
