"""Contract tests for repo-map tooling, generated-output separation and live pages."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
TOOLS = ROOT / "tools" / "repo-map"


def load_repo_map():
    spec = importlib.util.spec_from_file_location("repo_map_contract", TOOLS / "repo_map.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_list_branches_skips_remote_tracking_duplicate_when_local_exists(monkeypatch):
    module = load_repo_map()

    def fake_run_git(root, *args):
        if args == ("rev-parse", "--abbrev-ref", "HEAD"):
            return "main"
        if args == ("for-each-ref", "--format=%(refname)", "refs/heads"):
            return "refs/heads/main\nrefs/heads/feature-x"
        if args == ("for-each-ref", "--format=%(refname)\t%(symref)", "refs/remotes"):
            return (
                "refs/remotes/origin/main\t\n"
                "refs/remotes/origin/HEAD\trefs/remotes/origin/main\n"
                "refs/remotes/origin/feature-x\t\n"
                "refs/remotes/origin/other\t"
            )
        return ""

    monkeypatch.setattr(module, "run_git", fake_run_git)
    branches = module.list_branches(Path("."))
    assert [branch["name"] for branch in branches] == [
        "main",
        "feature-x",
        "origin/other",
    ]
    assert branches[0]["local"] is True and branches[0]["current"] is True
    assert branches[-1]["local"] is False


def test_repo_map_and_project_map_write_directly_into_site_dir(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    for name in ("file-map.html", "architecture.html", "index.html", "prices.html"):
        shutil.copy2(ROOT / "docs" / name, site / name)

    built_map = subprocess.run(
        [
            sys.executable,
            str(TOOLS / "repo_map.py"),
            "--root",
            str(ROOT),
            "--out",
            str(site / "repo-map.html"),
            "--no-notes",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert built_map.returncode == 0, built_map.stderr
    assert (site / "repo-map.html").exists()
    assert not (site / "repo-map.origin-main.html").exists()
    assert not (ROOT / "docs" / "repo-map.html").exists()
    forecast_json = site / "forecast.json"
    forecast_json.write_text(json.dumps({"updated_at": "2026-12-26T16:46+01:00"}), encoding="utf-8")

    built_project = subprocess.run(
        [
            sys.executable,
            str(TOOLS / "build_project_map.py"),
            "--docs-dir",
            str(site),
            "--out",
            str(site / "project-map.html"),
            "--forecast-json",
            str(forecast_json),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert built_project.returncode == 0, built_project.stderr
    assert (site / "project-map.html").exists()
    project = (site / "project-map.html").read_text(encoding="utf-8")
    assert 'id="stamp"' in project
    assert 'data-updated="2026-12-26T16:46+01:00"' in project


def test_generated_artifacts_are_untracked():
    tracked = set(
        subprocess.run(
            ["git", "ls-files"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
    )
    for path in (
        "forecast.json",
        "forecast.png",
        "docs/repo-map.html",
        "docs/repo-map.main.html",
        "docs/repo-map.origin-main.html",
        "docs/project-map.html",
        "README.template.md",
        "GATES.md",
        "GATES-repo-map.md",
        "requirements.txt",
    ):
        assert path not in tracked, path


def test_live_pages_use_same_origin_data_and_dynamic_provenance():
    docs = ROOT / "docs"
    index = (docs / "index.html").read_text(encoding="utf-8")
    prices = (docs / "prices.html").read_text(encoding="utf-8")
    for page in (index, prices):
        assert "raw.githubusercontent.com" not in page
        assert "./forecast.json" in page
        for needle in (
            "model_used",
            "price_source",
            "features_source",
            "degraded",
            "warnings",
            "degradedBanner",
            "backtestRows",
            "RMSE",
            "MAE",
            "Pinball",
            "95% coverage",
            "Mean width",
        ):
            assert needle in page, needle
        assert 'id="degradedBanner"' in page
        assert 'id="provenance"' in page
        assert 'id="backtestRows"' in page
    assert "./forecast.png" in index


def test_live_pages_share_footer_links_and_refresh():
    docs = ROOT / "docs"
    expected_links = [
        '<a href="index.html">Summary</a>',
        '<a href="prices.html">Price graph</a>',
        '<a href="architecture.html">Architecture</a>',
        '<a href="architecture.md">Architecture notes</a>',
        '<a href="file-map.html">File map</a>',
        '<a href="project-map.html">Project map</a>',
        '<a href="repo-map.html">Repository map</a>',
        '<a href="repo-map.main.html">Main branch map</a>',
        '<a href="https://github.com/IlliaDol/electricity_forecaster-de" rel="noopener">GitHub</a>',
    ]
    for name in ("index.html", "prices.html", "architecture.html", "file-map.html"):
        page = (docs / name).read_text(encoding="utf-8")
        assert '<footer class="foot">' in page, f"{name}: shared footer missing"
        assert '<span id="stamp"' in page, f"{name}: footer stamp missing"
        positions = [page.index(link) for link in expected_links]
        assert positions == sorted(positions), f"{name}: footer link order"
    for name in ("architecture.html", "file-map.html"):
        page = (docs / name).read_text(encoding="utf-8")
        assert re.search(r'data-updated="\d{4}-\d{2}-\d{2}T\d{2}:\d{2}', page)
    index = (docs / "index.html").read_text(encoding="utf-8")
    prices = (docs / "prices.html").read_text(encoding="utf-8")
    for page in (index, prices):
        assert "setInterval(refresh, POLL_MS)" in page
        assert 'addEventListener("focus", refresh)' in page


def test_docs_describe_turnaround_and_runtime_flow():
    docs = ROOT / "docs"
    architecture_md = (docs / "architecture.md").read_text(encoding="utf-8")
    architecture_html = (docs / "architecture.html").read_text(encoding="utf-8")
    file_map = (docs / "file-map.html").read_text(encoding="utf-8")
    for text in (architecture_md, architecture_html):
        for needle in (
            "asymmetric",
            "model_used",
            "price_source",
            "features_source",
            "degraded",
            "warnings",
            "scripts/benchmark.py",
            "pyproject.toml",
            "forecast.yml",
            "ci.yml",
            "_site/",
        ):
            assert needle in text, needle
    for needle in (
        "0 5,12,13,17 * * *",
        "forecast.yml",
        "ci.yml",
        ".cache/api",
        "forecast.json",
        "_site/",
        "asymmetric CQR",
        "model_used",
        "maintained by hand in <code>docs/file-map.html</code>",
    ):
        assert needle in file_map, needle
    for stale in (
        "requirements.txt",
        "README.template.md",
        "GATES.md",
        "GATES-repo-map.md",
        "daily_forecast.yml",
        "repo-map.yml",
        "ENABLE_PAGES",
    ):
        assert stale not in file_map, stale
    for stale in (
        "108 offline tests",
        "v1.2 + round-2 + live maps implemented",
        "README.template.md",
        "requirements.txt",
        "ENABLE_PAGES",
        "daily_forecast.yml",
        "repo-map.yml",
    ):
        assert stale not in architecture_md, stale
        assert stale not in architecture_html, stale
    notes = json.loads((docs / "repo-map.notes.json").read_text(encoding="utf-8"))
    assert notes["graph"]["forecaster/cli.py"]
    assert notes["intro"]
