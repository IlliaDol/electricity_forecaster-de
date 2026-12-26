"""Contract tests for the hourly GitHub Actions workflow — offline, reads the YAML text."""

from __future__ import annotations

import re
from pathlib import Path

WORKFLOW = Path(__file__).parents[1] / ".github" / "workflows" / "daily_forecast.yml"


def load_text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def test_workflow_schedules_hourly_and_allows_manual_dispatch():
    text = load_text()

    crons = re.findall(r'cron:\s*"([^"]+)"', text)

    assert text.startswith("name: Hourly price forecast\n")
    assert crons == ["0 * * * *"]
    assert "workflow_dispatch:" in text
    assert "timeout-minutes: 30" in text
    assert "concurrency:" in text and "cancel-in-progress: false" in text


def test_workflow_reruns_automatically_when_pipeline_inputs_change():
    text = load_text()

    assert re.search(r"on:\s*\n\s*push:", text)
    assert 'branches: ["main"]' in text
    for path in (
        "forecast.py",
        "forecaster/**",
        "requirements.txt",
        "README.template.md",
        ".github/workflows/daily_forecast.yml",
    ):
        assert f'      - "{path}"' in text
    assert "docs/" not in text.split("jobs:", 1)[0]


def test_workflow_runs_every_hour_without_a_guard():
    text = load_text()

    assert "guard" not in text.lower()
    assert "if: steps." not in text
    assert "TZ=Europe/Berlin" not in text
    assert "python -m pytest -q" in text
    assert "python forecast.py" in text
    assert text.index("python -m pytest -q") < text.index("python forecast.py")


def test_workflow_commits_all_outputs_and_rebases_before_push():
    text = load_text()

    assert "git add forecast.png README.md forecast.json" in text
    assert "git diff --cached --quiet" in text
    assert 'git commit -m "chore: update hourly forecast"' in text
    assert "git pull --rebase origin main" in text
    assert 'git push origin "HEAD:${GITHUB_REF_NAME}"' in text
    assert "github-actions[bot]" in text
    assert text.index("git pull --rebase origin main") < text.index(
        'git push origin "HEAD:${GITHUB_REF_NAME}"'
    )
