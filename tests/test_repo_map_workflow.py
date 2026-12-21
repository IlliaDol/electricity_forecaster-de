"""Contract tests for the repository-map workflow and its vendored tools."""

from __future__ import annotations

from pathlib import Path
import re

ROOT = Path(__file__).parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "repo-map.yml"
TOOLS = ROOT / "tools" / "repo-map"


def load_text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def test_workflow_runs_on_pushes_to_every_branch_and_manual_dispatch():
    text = load_text()

    assert re.search(r"on:\s*\n\s*push:", text)
    assert 'branches: ["**"]' in text
    assert "workflow_dispatch:" in text
    ignored = re.findall(r'-\s+"([^"]+\.html)"', text)
    assert ignored == [
        "docs/repo-map.html",
        "docs/repo-map.*.html",
        "docs/project-map.html",
    ], ignored
    assert "permissions:\n  contents: write" in text
    assert "concurrency:" in text
    assert "timeout-minutes: 20" in text


def test_workflow_fetches_all_branches_and_uses_the_vendored_tools():
    text = load_text()

    assert "fetch-depth: 0" in text
    assert "git fetch origin '+refs/heads/*:refs/remotes/origin/*'" in text
    assert "python tools/repo-map/repo_map.py --root . --out docs/repo-map.html --branches" in text
    assert "python tools/repo-map/build_project_map.py" in text
    assert "python-version: \"3.12\"" in text
    assert "pip install" not in text  # generator and builder are stdlib only


def test_workflow_commits_only_generated_maps_and_pushes_if_changed():
    text = load_text()

    assert "git add docs/repo-map.html docs/repo-map.*.html docs/project-map.html" in text
    assert "git diff --cached --quiet" in text
    assert "github-actions[bot]" in text
    assert 'git commit -m "chore: update repository maps"' in text
    assert text.rstrip().splitlines()[-1].strip() == "git push"


def test_vendored_tools_are_self_contained():
    script = (TOOLS / "repo_map.py").read_text(encoding="utf-8")
    builder = (TOOLS / "build_project_map.py").read_text(encoding="utf-8")

    assert 'TEMPLATE_PATH = HERE / "template.html"' in script
    assert (TOOLS / "template.html").exists()
    assert "HERE = pathlib.Path(__file__).resolve().parent" in builder
    assert "ROOT = HERE.parents[1]" in builder
    assert 'TEMPLATE = HERE / "template.html"' in builder
    for text in (script, builder):
        lowered = text.lower()
        assert "c:\\users" not in lowered
        assert "appdata\\local\\temp" not in lowered
