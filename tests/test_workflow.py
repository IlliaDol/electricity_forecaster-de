"""Contract tests for ci.yml and forecast.yml — offline YAML text checks."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
CI = WORKFLOWS / "ci.yml"
FORECAST = WORKFLOWS / "forecast.yml"
SHA_PIN = re.compile(r"uses:\s+([\w.-]+/[\w.-]+)@([0-9a-f]{40})\s+#\s+\S+")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_old_workflows_removed_and_new_workflows_present():
    assert not (WORKFLOWS / "daily_forecast.yml").exists()
    assert not (WORKFLOWS / "repo-map.yml").exists()
    assert CI.exists()
    assert FORECAST.exists()


def test_ci_triggers_permissions_and_toolchain_steps():
    text = read(CI)
    assert text.startswith("name: CI\n")
    assert "pull_request:" in text
    assert 'push:\n    branches: ["main"]' in text
    assert "permissions:\n  contents: read" in text
    assert "contents: write" not in text
    for needed in (
        "uv sync --locked",
        "uv run ruff check .",
        "uv run ruff format --check .",
        "uv run mypy forecaster scripts",
        "uv run pytest -q -W error::FutureWarning -W error::DeprecationWarning",
    ):
        assert needed in text, needed
    assert "uv sync --locked --no-dev" not in text
    assert "timeout-minutes: 15" in text


def test_forecast_triggers_schedule_permissions_and_no_commit_path():
    text = read(FORECAST)
    assert text.startswith("name: Forecast and GitHub Pages\n")
    crons = re.findall(r'cron:\s*"([^"]+)"', text)
    assert crons == ["0 5,12,13,17 * * *"]
    assert 'branches: ["main"]' in text
    assert "workflow_dispatch:" in text
    assert "contents: read" in text
    assert "pages: write" in text
    assert "id-token: write" in text
    assert "contents: write" not in text
    assert "github-actions[bot]" not in text
    assert "git commit" not in text
    assert "git push" not in text
    assert "concurrency:" in text and "cancel-in-progress: false" in text
    assert "timeout-minutes: 30" in text


def test_forecast_caches_api_runs_pipeline_and_builds_site():
    text = read(FORECAST)
    assert "uses: actions/cache@" in text
    assert "path: .cache/api" in text
    assert "steps.cache-week.outputs.week" in text
    assert "restore-keys:" in text
    assert "date -u +%G-W%V" in text
    assert "uv run python forecast.py --output-dir _forecast --cache-dir .cache/api" in text
    assert "cp -a docs/. _site/" in text
    assert "rm -f _site/repo-map*.html _site/project-map.html" in text
    assert "cp _forecast/forecast.json _forecast/forecast.png _site/" in text
    assert (
        "python3 tools/repo-map/repo_map.py --root . --out _site/repo-map.html --branches --no-notes"
        in text
    )
    assert (
        "python3 tools/repo-map/build_project_map.py --docs-dir _site --out _site/project-map.html --forecast-json _site/forecast.json"
        in text
    )


def test_forecast_sanity_check_covers_pages_routes_and_forecast_schema():
    text = read(FORECAST)
    for asset in (
        '"index.html"',
        '"prices.html"',
        '"architecture.html"',
        '"architecture.md"',
        '"file-map.html"',
        '"project-map.html"',
        '"repo-map.html"',
        '"repo-map.main.html"',
        '"forecast.json"',
        '"forecast.png"',
    ):
        assert asset in text, asset
    assert "repo-map.origin-main.html" in text
    for key in ("model_used", "price_source", "features_source", "degraded", "warnings"):
        assert f'"{key}"' in text, key
    for metric in (
        "rmse_ct_kwh",
        "mae_ct_kwh",
        "pinball_loss_ct_kwh",
        "coverage_95",
        "mean_width_ct_kwh",
    ):
        assert metric in text, metric
    assert "Pages site verified" in text


def test_forecast_deploys_pages_artifact_from_site():
    text = read(FORECAST)
    assert "environment:\n      name: github-pages" in text
    assert "url: ${{ steps.deployment.outputs.page_url }}" in text
    assert "uses: actions/configure-pages@" in text
    assert "uses: actions/upload-pages-artifact@" in text
    assert "uses: actions/deploy-pages@" in text
    assert "path: _site" in text
    assert "id: deployment" in text
    assert text.index("actions/upload-pages-artifact@") < text.index("actions/deploy-pages@")


def test_all_workflow_actions_are_sha_pinned_with_version_comments():
    for path in (CI, FORECAST):
        text = read(path)
        uses_lines = [
            line.strip() for line in text.splitlines() if line.strip().startswith("uses:")
        ]
        assert uses_lines, path
        for line in uses_lines:
            assert SHA_PIN.match(line), f"{path.name}: not SHA-pinned: {line}"
        assert "actions/checkout@" in text
        assert "astral-sh/setup-uv@" in text
        assert "actions/setup-python@" not in text
        assert "pip install" not in text
        assert "requirements.txt" not in text


def test_workflow_shas_are_real_40_hex_commit_pins():
    expected_prefixes = {
        "actions/checkout": "3d3c42e5",
        "astral-sh/setup-uv": "36300bab",
        "actions/cache": "55cc8345",
        "actions/configure-pages": "45bfe019",
        "actions/upload-pages-artifact": "184611a9",
        "actions/deploy-pages": "368f8252",
    }
    combined = read(CI) + "\n" + read(FORECAST)
    for action, prefix in expected_prefixes.items():
        matches = re.findall(rf"uses:\s+{re.escape(action)}@([0-9a-f]{{40}})", combined)
        assert matches, action
        assert all(sha.startswith(prefix) for sha in matches), (action, matches)
