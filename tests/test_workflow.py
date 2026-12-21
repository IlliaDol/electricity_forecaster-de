"""Contract tests for the GitHub Actions workflow — offline, reads the YAML text."""

from __future__ import annotations

from pathlib import Path
import re

WORKFLOW = Path(__file__).parents[1] / ".github" / "workflows" / "daily_forecast.yml"


def load_text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def test_workflow_schedules_summer_and_winter_berlin_evening_crons():
    text = load_text()

    crons = re.findall(r'cron:\s*"([^"]+)"', text)

    assert crons == ["0 16 * * *", "0 17 * * *"]
    assert "workflow_dispatch:" in text


def test_workflow_guard_allows_only_berlin_18_or_manual_dispatch():
    text = load_text()
    guard_start = text.index("id: guard")
    guard_end = text.index("- name:", guard_start)
    guard = text[guard_start:guard_end]

    assert "TZ=Europe/Berlin date +%H" in guard
    assert '= "18"' in guard
    assert "workflow_dispatch" in guard
    assert "run=true" in guard and "run=false" in guard


def test_every_step_after_the_guard_is_conditional_on_it():
    text = load_text()
    steps = text.split("\n      - ")
    step_names = [block.splitlines()[0] for block in steps[1:]]

    assert step_names[0] == "name: Check Europe/Berlin local hour"
    later_steps = steps[2:]
    assert len(later_steps) >= 6
    for block in later_steps:
        assert "if: steps.guard.outputs.run == 'true'" in block, block.splitlines()[0]


def test_workflow_commits_machine_readable_forecast_with_the_other_outputs():
    text = load_text()

    assert "git add forecast.png README.md forecast.json" in text
