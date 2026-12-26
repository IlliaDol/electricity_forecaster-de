"""Reproducible rolling-origin benchmark for DE-LU day-ahead forecasting.

Run from the repository root with:

    uv run python scripts/benchmark.py --folds 14 --cache-dir .cache/api

Data comes from cached/live Energy-Charts (with SMARD fallback) or from a local
CSV/JSON snapshot. The script evaluates naive, SARIMAX, raw-quantile GBDT and
rolling asymmetric vs symmetric conformalized quantile regression (CQR), then
prints and writes Markdown + JSON summaries.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from forecaster.config import DEFAULT_TIMEZONE, Settings  # noqa: E402
from forecaster.gbdt import (  # noqa: E402
    ConformalCalibration,
    apply_band,
    calibrate_band,
    gbdt_raw_predictions,
)
from forecaster.model import (  # noqa: E402
    DEFAULT_SPEC,
    ModelScore,
    naive_forecast,
    sarimax_forecast,
    sarimax_window,
    score_predictions,
)
from forecaster.prices import (  # noqa: E402
    DataError,
    berlin_day_hours,
    complete_days,
    fetch_prices,
    fetch_prices_smard,
    fetch_renewables,
    fetch_renewables_smard,
)

REQUIRED_FEATURES = ("solar_gw", "wind_onshore_gw", "wind_offshore_gw", "load_gw")
DEFAULT_CALIBRATION_DAYS = 14


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Benchmark naive, SARIMAX and GBDT/CQR forecasts reproducibly."
    )
    parser.add_argument("--folds", type=int, default=14, help="rolling test folds (default: 14)")
    parser.add_argument(
        "--calibration-days",
        type=int,
        default=DEFAULT_CALIBRATION_DAYS,
        help="prior fold days used for rolling CQR calibration (default: 14)",
    )
    parser.add_argument(
        "--history-days",
        type=int,
        default=1095,
        help="days of live history to fetch when no snapshot is given",
    )
    parser.add_argument("--timezone", type=str, default=DEFAULT_TIMEZONE)
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="optional raw API response cache directory for live data",
    )
    parser.add_argument(
        "--snapshot",
        type=Path,
        default=None,
        help="local CSV or JSON snapshot instead of fetching live API data",
    )
    parser.add_argument(
        "--no-features",
        action="store_true",
        help="skip day-ahead fundamentals and GBDT evaluation",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("benchmark-results"),
        help="directory for benchmark-summary.md and benchmark-summary.json",
    )
    return parser


def _parse_timestamps(values: list[object], timezone: str) -> pd.DatetimeIndex:
    if not values:
        raise ValueError("snapshot series is empty")
    first = values[0]
    if isinstance(first, (int, float)) and not isinstance(first, bool):
        numeric: list[float] = []
        for value in values:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("snapshot epoch timestamps must be numeric")
            numeric.append(float(value))
        unit = "ms" if max(numeric) > 1e11 else "s"
        index = pd.to_datetime(numeric, unit=unit, utc=True)
    else:
        index = pd.to_datetime(values, utc=True)
    if index.isna().any():
        raise ValueError("snapshot timestamps contain nulls")
    return index.tz_convert(timezone)


def _pairs_to_series(pairs: list[object], name: str, timezone: str) -> pd.Series:
    timestamps: list[object] = []
    values: list[float] = []
    for item in pairs:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValueError(f"snapshot {name} rows must be [timestamp, value] pairs")
        value = item[1]
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError(f"snapshot {name} values must be numeric")
        timestamps.append(item[0])
        values.append(float(value))
    index = _parse_timestamps(timestamps, timezone)
    return pd.Series(values, index=index, name=name).sort_index()


def load_snapshot(path: Path, timezone: str) -> tuple[pd.Series, pd.DataFrame | None]:
    """Load prices and optional features from a CSV or canonical JSON snapshot."""
    suffix = path.suffix.lower()
    if suffix == ".json":
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("JSON snapshot must be an object")
        price_key = "prices" if "prices" in raw else "history"
        if price_key not in raw or not isinstance(raw[price_key], list):
            raise ValueError("JSON snapshot needs a prices or history list")
        prices = _pairs_to_series(raw[price_key], "ct_kwh", timezone)
        features_raw = raw.get("features")
        features = None
        if isinstance(features_raw, dict):
            columns: dict[str, pd.Series] = {}
            for column in REQUIRED_FEATURES:
                pairs = features_raw.get(column)
                if isinstance(pairs, list):
                    columns[column] = _pairs_to_series(pairs, column, timezone)
            if len(columns) == len(REQUIRED_FEATURES):
                features = pd.DataFrame(columns).sort_index()
        return prices, features
    if suffix == ".csv":
        frame = pd.read_csv(path)
        timestamp_col = next(
            (name for name in ("timestamp", "time", "date") if name in frame.columns),
            None,
        )
        price_col = next(
            (name for name in ("price", "ct_kwh", "price_ct_kwh") if name in frame.columns),
            None,
        )
        if timestamp_col is None or price_col is None:
            raise ValueError("CSV snapshot needs timestamp and price columns")
        index = _parse_timestamps(frame[timestamp_col].tolist(), timezone)
        prices = pd.Series(
            frame[price_col].to_numpy(dtype=float), index=index, name="ct_kwh"
        ).sort_index()
        if all(column in frame.columns for column in REQUIRED_FEATURES):
            features_frame = pd.DataFrame(
                {column: frame[column].to_numpy(dtype=float) for column in REQUIRED_FEATURES},
                index=index,
            ).sort_index()
        else:
            features_frame = None
        return prices, features_frame
    raise ValueError(f"unsupported snapshot format: {path.suffix!r} (use .csv or .json)")


def load_live_data(
    settings: Settings, now: datetime
) -> tuple[pd.Series, str, pd.DataFrame | None, str]:
    notes: list[str] = []
    try:
        prices = fetch_prices(settings, now=now)
        price_source = "Energy-Charts"
    except DataError as exc:
        notes.append(f"Energy-Charts prices unavailable ({exc}); using SMARD")
        prices = fetch_prices_smard(settings, now=now)
        price_source = "SMARD"
    if not settings.use_renewables:
        return prices, price_source, None, "none"
    try:
        features = fetch_renewables(settings, now=now)
        features_source = "Energy-Charts"
    except DataError as exc:
        notes.append(f"Energy-Charts features unavailable ({exc}); trying SMARD")
        try:
            features = fetch_renewables_smard(settings, now=now)
            features_source = "SMARD"
        except DataError as fallback_exc:
            notes.append(f"SMARD features unavailable ({fallback_exc})")
            features = None
            features_source = "none"
    if features is not None:
        for note in notes:
            print(f"warning: {note}", file=sys.stderr)
    return prices, price_source, features, features_source


def _score_dict(score: ModelScore, hours: int) -> dict[str, object]:
    return {
        "hours": hours,
        "rmse_ct_kwh": round(score.rmse_ct_kwh, 4),
        "mae_ct_kwh": round(score.mae_ct_kwh, 4),
        "pinball_loss_ct_kwh": (
            None if score.pinball_loss_ct_kwh is None else round(score.pinball_loss_ct_kwh, 4)
        ),
        "coverage_95": (None if score.coverage_95 is None else round(score.coverage_95, 4)),
        "mean_width_ct_kwh": (
            None if score.mean_width_ct_kwh is None else round(score.mean_width_ct_kwh, 4)
        ),
    }


def _concat(parts: list[np.ndarray]) -> np.ndarray:
    return np.concatenate(parts)


def evaluate(
    prices: pd.Series,
    features: pd.DataFrame | None,
    *,
    folds: int,
    calibration_days: int,
    timezone: str,
) -> dict[str, dict[str, object]]:
    if folds < 1:
        raise ValueError("folds must be positive")
    if calibration_days < 0:
        raise ValueError("calibration-days must not be negative")
    days = complete_days(prices, timezone)
    if len(days) < folds + 14:
        raise ValueError("not enough complete days for the benchmark folds")
    target_days = days[-folds:]

    actuals: list[np.ndarray] = []
    naive_parts: list[np.ndarray] = []
    sarima_parts: list[np.ndarray] = []
    sarima_lowers: list[np.ndarray] = []
    sarima_uppers: list[np.ndarray] = []
    for day in target_days:
        target_hours = berlin_day_hours(day, timezone)
        actual = prices.reindex(target_hours)
        if actual.isna().any():
            raise ValueError(f"missing prices for benchmark day {day.isoformat()}")
        train = sarimax_window(prices, target_hours[0], timezone=timezone)
        naive = naive_forecast(train, len(target_hours))
        sarima = sarimax_forecast(train, len(target_hours), spec=DEFAULT_SPEC, confidence=0.95)
        actuals.append(actual.to_numpy(dtype=float))
        naive_parts.append(naive.to_numpy(dtype=float))
        sarima_parts.append(sarima.mean.to_numpy(dtype=float))
        sarima_lowers.append(sarima.lower.to_numpy(dtype=float))
        sarima_uppers.append(sarima.upper.to_numpy(dtype=float))

    actual_all = _concat(actuals)
    results: dict[str, dict[str, object]] = {}
    naive_score = score_predictions("naive", actual_all, _concat(naive_parts))
    sarima_score = score_predictions(
        "SARIMAX",
        actual_all,
        _concat(sarima_parts),
        lower=_concat(sarima_lowers),
        upper=_concat(sarima_uppers),
    )
    results["naive"] = _score_dict(naive_score, len(actual_all))
    results["SARIMAX"] = _score_dict(sarima_score, len(actual_all))

    if features is None:
        return results

    fit_history_days = min(len(days), folds + calibration_days)
    fit_days = days[-fit_history_days:]
    records: list[dict[str, object]] = []
    for day in fit_days:
        target_hours = berlin_day_hours(day, timezone)
        actual = prices.reindex(target_hours).to_numpy(dtype=float)
        if np.isnan(actual).any():
            raise ValueError(f"missing prices for benchmark day {day.isoformat()}")
        train_prices = prices.loc[prices.index < target_hours[0]]
        try:
            target_hours, mean, lower_raw, upper_raw = gbdt_raw_predictions(
                train_prices,
                features,
                target_hours,
                confidence=0.95,
                max_train_days=None,
                params=None,
                feature_columns=None,
                timezone=timezone,
            )
        except ValueError:
            continue
        records.append(
            {
                "day": day,
                "actual": actual,
                "mean": mean,
                "lower_raw": lower_raw,
                "upper_raw": upper_raw,
                "lower_scores": lower_raw - actual,
                "upper_scores": actual - upper_raw,
            }
        )

    by_day = {record["day"]: index for index, record in enumerate(records)}
    row_actual: dict[str, list[np.ndarray]] = {
        "GBDT raw quantiles": [],
        "GBDT asymmetric CQR": [],
        "GBDT symmetric CQR": [],
    }
    row_mean: dict[str, list[np.ndarray]] = {key: [] for key in row_actual}
    row_lower: dict[str, list[np.ndarray]] = {key: [] for key in row_actual}
    row_upper: dict[str, list[np.ndarray]] = {key: [] for key in row_actual}

    for day in target_days:
        if day not in by_day:
            continue
        index = int(by_day[day])
        record = records[index]
        actual = np.asarray(record["actual"], dtype=float)
        mean = np.asarray(record["mean"], dtype=float)
        lower_raw = np.asarray(record["lower_raw"], dtype=float)
        upper_raw = np.asarray(record["upper_raw"], dtype=float)

        prior = records[max(0, index - calibration_days) : index] if calibration_days else []
        lower_scores = (
            _concat([np.asarray(item["lower_scores"], dtype=float) for item in prior])
            if prior
            else np.array([], dtype=float)
        )
        upper_scores = (
            _concat([np.asarray(item["upper_scores"], dtype=float) for item in prior])
            if prior
            else np.array([], dtype=float)
        )
        asymmetric: ConformalCalibration | None = calibrate_band(
            lower_scores, upper_scores, confidence=0.95, mode="asymmetric"
        )
        symmetric: ConformalCalibration | None = calibrate_band(
            lower_scores, upper_scores, confidence=0.95, mode="symmetric"
        )
        asym_lower, asym_upper = apply_band(mean, lower_raw, upper_raw, calibration=asymmetric)
        sym_lower, sym_upper = apply_band(mean, lower_raw, upper_raw, calibration=symmetric)
        bands = {
            "GBDT raw quantiles": (lower_raw, upper_raw),
            "GBDT asymmetric CQR": (asym_lower, asym_upper),
            "GBDT symmetric CQR": (sym_lower, sym_upper),
        }
        for label, (lower, upper) in bands.items():
            row_actual[label].append(actual)
            row_mean[label].append(mean)
            row_lower[label].append(lower)
            row_upper[label].append(upper)

    for label in row_actual:
        if not row_actual[label]:
            continue
        actual = _concat(row_actual[label])
        mean = _concat(row_mean[label])
        score = score_predictions(
            label,
            actual,
            mean,
            lower=_concat(row_lower[label]),
            upper=_concat(row_upper[label]),
        )
        results[label] = _score_dict(score, len(actual))
    return results


def render_markdown(summary: dict[str, object]) -> str:
    config = summary["config"]
    assert isinstance(config, dict)
    results = summary["results"]
    assert isinstance(results, dict)
    lines = [
        "# DE-LU day-ahead forecast benchmark",
        "",
        f"- folds: {config['folds']}",
        f"- calibration days: {config['calibration_days']}",
        f"- price source: {config['price_source']}",
        f"- features source: {config['features_source']}",
        f"- generated: {summary['generated_at']}",
        "",
        "| Model | Hours | RMSE (ct/kWh) | MAE (ct/kWh) | Pinball (ct/kWh) | 95% coverage | Mean width (ct/kWh) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]

    def metric(value: object, *, percent: bool = False) -> str:
        if value is None:
            return "—"
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("benchmark metric must be numeric")
        if percent:
            return f"{float(value) * 100:.1f}%"
        return f"{float(value):.2f}"

    for name, row in results.items():
        if not isinstance(row, dict):
            continue
        lines.append(
            f"| {name} | {row['hours']} | {metric(row['rmse_ct_kwh'])} "
            f"| {metric(row['mae_ct_kwh'])} | {metric(row['pinball_loss_ct_kwh'])} "
            f"| {metric(row['coverage_95'], percent=True)} "
            f"| {metric(row['mean_width_ct_kwh'])} |"
        )
    notes = summary.get("notes")
    if isinstance(notes, list) and notes:
        lines.extend(["", "## Notes", ""])
        for note in notes:
            lines.append(f"- {note}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings(
        history_days=args.history_days,
        timezone=args.timezone,
        cache_dir=str(args.cache_dir) if args.cache_dir is not None else None,
        use_renewables=not args.no_features,
    )
    notes: list[str] = []
    if args.snapshot is not None:
        prices, features = load_snapshot(args.snapshot, settings.timezone)
        price_source = f"snapshot:{args.snapshot}"
        features_source = "snapshot" if features is not None else "none"
    else:
        now = datetime.now(ZoneInfo(settings.timezone))
        prices, price_source, features, features_source = load_live_data(settings, now)
        if features is None and not args.no_features:
            notes.append("GBDT rows omitted because day-ahead features were unavailable")
    if features is None and not args.no_features and args.snapshot is not None:
        notes.append("GBDT rows omitted because the snapshot has no complete feature columns")

    results = evaluate(
        prices,
        features,
        folds=args.folds,
        calibration_days=args.calibration_days,
        timezone=settings.timezone,
    )
    summary: dict[str, object] = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "config": {
            "folds": args.folds,
            "calibration_days": args.calibration_days,
            "history_days": args.history_days,
            "timezone": settings.timezone,
            "price_source": price_source,
            "features_source": features_source,
            "snapshot": str(args.snapshot) if args.snapshot is not None else None,
        },
        "results": results,
        "notes": notes,
    }
    markdown = render_markdown(summary)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "benchmark-summary.md").write_text(markdown, encoding="utf-8")
    (args.output_dir / "benchmark-summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
