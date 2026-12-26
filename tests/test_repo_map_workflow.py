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
    forecast_json.write_text(
        json.dumps({"updated_at": "2026-12-26T16:46+01:00"}), encoding="utf-8"
    )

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
    assert "DE-LU day-ahead electricity price forecaster" in project
    assert '<a href="prices.html">Price graph</a>' in project
    assert '<a href="project-map.html">Project map</a>' in project
    assert 'id="stamp"' in project
    assert 'data-updated="2026-12-26T16:46+01:00"' in project
    assert "How the code connects" not in project


def test_generated_artifacts_are_untracked_and_ignored():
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
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (
        "forecast.json",
        "forecast.png",
        "docs/repo-map*.html",
        "docs/project-map.html",
        "_site/",
        "_forecast/",
        ".cache/",
        ".mypy_cache/",
        ".ruff_cache/",
    ):
        assert pattern in ignore, pattern


def test_live_pages_use_same_origin_data_and_dynamic_provenance():
    docs = ROOT / "docs"
    index = (docs / "index.html").read_text(encoding="utf-8")
    prices = (docs / "prices.html").read_text(encoding="utf-8")
    for page in (index, prices):
        assert "raw.githubusercontent.com" not in page
        assert "./forecast.json" in page
        assert "README.md" not in page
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
        assert "GBDT forecast" not in page
    assert "./forecast.png" in index
    assert 'id="debugPanel"' in index
    assert 'id="zoom"' in index and "showModal" in index
    assert 'id="chart"' in prices and "wheel" in prices


def test_live_pages_share_footer_links_and_removed_ui():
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
        assert "(Berlin)" in page and "checked " in page and "Updated " in page
    for name in ("architecture.html", "file-map.html"):
        page = (docs / name).read_text(encoding="utf-8")
        assert "./forecast.json" in page
        assert "raw.githubusercontent.com" not in page
        assert re.search(r'data-updated="\d{4}-\d{2}-\d{2}T\d{2}:\d{2}', page)
    index = (docs / "index.html").read_text(encoding="utf-8")
    prices = (docs / "prices.html").read_text(encoding="utf-8")
    for page in (index, prices):
        assert 'id="status"' not in page
        assert 'class="status"' not in page
        assert "DE-LU day-ahead Â· live" not in page
        assert "setInterval(refresh, POLL_MS)" in page
        assert 'addEventListener("focus", refresh)' in page
        assert "Updated " in page and "checked " in page
    assert "<h2>Debug panel</h2>" in index
    assert "tweak the model for your preferences" not in index
    assert "text-transform: uppercase" not in index
    assert "formatUpdated" in index and "stampText" in index
    assert "localStorage" in index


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


def test_graph_template_uses_bigger_boxes_stage_and_typography():
    template = (TOOLS / "template.html").read_text(encoding="utf-8")

    assert "var W = 242, H = 84, GX = 12, GY = 56, SIDE = 86;" in template
    assert "height: clamp(620px, 80vh, 860px);" in template
    assert "font-size: 19px; font-weight: 640;" in template
    assert "font-size: 14px; font-weight: 500;" in template
    assert "font-size: 16.6px;" in template
    assert 'svgEl("text", { "class": "label", x: 11, y: 28 }, group)' in template
    assert 'svgEl("text", { "class": "dir", x: 11, y: 49 }, group)' in template
    assert 'svgEl("text", { "class": "sub", x: 11, y: 75 }, group)' in template
    assert "cut(node.label, 17)" in template
    assert "cut(nodeDir(node), 31)" in template
    assert "cut(nodeSubtitle(node), 29)" in template
    assert "function nodeDir(node)" in template
    assert "function nodeSubtitle(node)" in template
    assert "var NODES = [], EDGES = [], BY_ID = new Map(), NOTE = {}, GRAPH_META = {};" in template
    assert "GRAPH_META = (DATA.notes && DATA.notes.graph) || {};" in template
    assert "if (meta.git.remote) bits.push" not in template
    assert "repo-map-layout:v6:" in template
    assert "<h2>Code map</h2>" in template
    assert "How the code connects" not in template
    assert "repo-map-layout:v5:" not in template
    assert "repo-map-layout:v4:" not in template
    assert "repo-map-layout:v3:" not in template
    assert "repo-map-layout:v2:" not in template


def test_graph_layout_uses_three_zone_columns_badges_and_shortcuts():
    template = (TOOLS / "template.html").read_text(encoding="utf-8")

    assert "var SHOW_TESTS_BY_DEFAULT = true;" in template
    assert 'var activeKinds = new Set(["import", "write", "read", "ci"]);' in template
    assert 'if (SHOW_TESTS_BY_DEFAULT) activeKinds.add("test");' in template
    assert (
        'label.innerHTML = \'<input type="checkbox"\' + (activeKinds.has(kind) ? " checked" : "") + \' value="\' + kind + \'">\' +'
        in template
    )
    assert "function zoneOf(id)" in template
    assert 'if (kind === "test") return "test";' in template
    assert 'if (kind === "ci") return "ci";' in template
    assert 'return kind === "module" || kind === "entry" ? "code" : "file";' in template
    assert "function edgeKey(edge)" in template
    assert "function primaryTargets()" in template
    assert "function spread(items, gap)" in template
    assert "pool-adjacent-violators" in template
    assert "function computeLayout()" in template
    assert "function boundsOf(positions)" in template
    assert "b.minY -= 64;" in template
    assert (
        r'var titles = { test: "Tests", code: "Code \u00b7 read top to bottom", file: "Files \u00b7 read and written" };'
        in template
    )
    assert "bounds.maxX += 28;" in template
    assert "function addColumnTitles()" in template
    assert "toggle shows or hides the test files" in template
    assert "var spans = {};" in template
    assert (
        "spans[zone].min = Math.min(spans[zone].min, p.x); spans[zone].max = Math.max(spans[zone].max, p.x + p.w);"
        in template
    )
    assert (
        'svgEl("text", { "class": "zone-label", x: (span.min + span.max) / 2, y: layout.bounds.minY + 30 }, svg).textContent = titles[zone];'
        in template
    )
    assert (
        ".zone-label { fill: #8fa8c2; font-family: var(--font-mono, ui-monospace, monospace); font-size: 20px; font-weight: 650; letter-spacing: .08em; text-transform: uppercase; pointer-events: none; text-anchor: middle; }"
        in template
    )
    assert "function addTestBadge(group, position, id)" in template
    assert (
        'svgEl("rect", { "class": "badge", x: position.w - 84, y: position.h - 9, width: 76, height: 18, rx: 9 }, group);'
        in template
    )
    assert "if (!count) return;" in template
    assert (
        ".node rect.badge, .node.k-module rect.badge, .node.k-entry rect.badge { fill: #10251c; stroke: #4ade80; stroke-width: 1.2; }"
        in template
    )
    assert (
        ".node .badge-text { fill: #6fe39b; font: 650 14px var(--font-sans, ui-sans-serif, sans-serif); text-anchor: middle; }"
        in template
    )
    assert "function isShortcut(edge)" in template
    assert (
        'if (edge.kind === "import" && isShortcut(edge)) path.classList.add("shortcut");'
        in template
    )
    assert 'if (edge.kind === "test" && layout.primary.get(edge.from) !== edge.to) {' in template
    assert (
        'if (layout.zone.get(edge.from) === "test" && layout.primary.get(edge.from) !== edge.to) {'
        not in template
    )
    assert 'path.classList.add("secondary");' in template
    assert 'hit.classList.add("secondary");' in template
    assert ".edge-read { stroke-dasharray: 8 4; }" in template
    assert ".edge.shortcut { opacity: .28; }" in template
    assert ".edge.shortcut.dim { opacity: .06; }" in template
    assert ".edge.secondary, .edge-hit.secondary { display: none; }" in template
    assert ".edge.secondary.hot, .edge-hit.secondary.hot { display: inline; }" in template
    assert (
        'svgEl("title", {}, group).textContent = node.id + (node.sub ? "\\n" + node.sub : "");'
        in template
    )
    assert (
        'var MAIN_FILES = new Set(["forecaster/cli.py", "forecaster/prices.py", "forecaster/gbdt.py", "forecaster/model.py"]);'
        in template
    )
    assert 'mainLegend.className = "main-legend";' in template
    assert (
        "mainLegend.innerHTML = '<span class=\"swatch main-swatch\"></span>main files';" in template
    )
    assert 'mainLegend.addEventListener("mouseenter"' in template
    assert 'mainLegend.addEventListener("mouseleave"' in template
    assert 'mainLegend.addEventListener("click"' in template
    assert 'mainLegend.addEventListener("keydown"' in template
    assert "if (MAIN_FILES.has(edge.from) && MAIN_FILES.has(edge.to)) {" in template
    assert 'if (MAIN_FILES.has(id)) group.classList.add("main-file");' in template
    assert ".stage svg.main-hover .node:not(.main-file) { opacity: .16; }" in template
    assert ".stage svg.main-hover .node.main-file { opacity: 1; }" in template
    assert ".stage svg.main-hover .edge:not(.main-edge) { opacity: .06; }" in template
    assert ".stage svg.main-hover .edge.main-edge { opacity: 1; stroke-width: 2.3; }" in template


def test_graph_router_uses_astar_manhattan_ports_and_marker_arrows():
    template = (TOOLS / "template.html").read_text(encoding="utf-8")

    assert "function visibleEdges()" in template
    assert "var MARGIN = 10, STUB = 14;" in template
    assert "function sidesFor(edge, a, b)" in template
    assert "function portsFor(edges)" in template
    assert "function gridLines(values)" in template
    assert "function nearest(lines, value)" in template
    assert "function makeGrid(ports)" in template
    assert "function heapPush(heap, item)" in template
    assert "function heapPop(heap)" in template
    assert "function search(grid, edge, port)" in template
    assert "function routeOne(grid, edge, port)" in template
    assert "function rounded(points)" in template
    assert "function routeEdges(movedId)" in template
    assert "function scheduleRoute(movedId)" in template
    assert (
        'var d = rounded(edge.kind === "read" ? els.points.slice().reverse() : els.points);'
        in template
    )
    assert 'path.setAttribute("marker-end", "url(#arrow-" + edge.kind + ")");' in template
    assert (
        'var marker = svgEl("marker", { id: "arrow-" + kind, viewBox: "0 0 10 10", refX: 9, refY: 5,'
        in template
    )
    assert "function edgeTooltipHtml(edge)" in template
    assert 'edgeTooltip.classList.add("show");' in template
    assert 'if (els) els.path.classList.add("hover");' in template
    assert 'svg.querySelectorAll(".edge.hover")' in template
    assert "scheduleRoute(nodeDrag.id);" in template
    assert "hideEdgeTooltip();\n    if (hit) showEdgeTooltip(hit, event);" in template
    assert "function computeDependencyLayout(ids, edges)" not in template
    assert "var DEP_ROW_Y" not in template
    assert "function depArrowPoints(points)" not in template
    assert 'arrow.setAttribute("class", "edge-arrow edge-arrow-" + edge.kind);' not in template
    assert "data-row" not in template


def test_graph_search_isolates_hit_with_direct_neighbours_and_edges():
    template = (TOOLS / "template.html").read_text(encoding="utf-8")

    assert "var visibleByQuery = new Set();" in template
    assert "hits.forEach(function (id) { visibleByQuery.add(id); });" in template
    assert "if (hits.has(edge.from)) visibleByQuery.add(edge.to);" in template
    assert "if (hits.has(edge.to)) visibleByQuery.add(edge.from);" in template
    assert "(query && !visibleByQuery.has(id))" in template
    assert (
        "var queryEdge = query && (hits.has(path.dataset.from) || hits.has(path.dataset.to));"
        in template
    )
    assert 'path.classList.toggle("hot", !!(selHot || queryEdge));' in template
    assert (
        'path.classList.toggle("dim", !!((selected && !selHot) || (query && !queryEdge)));'
        in template
    )


def test_graph_template_has_simple_drawing_overlay_and_reset_clears_it():
    template = (TOOLS / "template.html").read_text(encoding="utf-8")

    assert '<div class="drawdock" id="drawdock">' in template
    assert (
        '<button id="drawToggle" type="button" aria-expanded="false" aria-controls="drawbar"'
        in template
    )
    assert (
        '<div class="drawbar" id="drawbar" role="toolbar" aria-label="Drawing tools" hidden>'
        in template
    )
    assert ".drawdock { position: absolute; left: 8px; bottom: 8px;" in template
    for tool in ("select", "free", "line", "arrow", "rect", "circle", "rubber"):
        assert f'data-tool="{tool}"' in template
    assert (
        'data-color="#ffffff"' in template
        and 'data-color="#000000"' in template
        and 'data-color="#ef4444"' in template
    )
    assert '<i class="draw-swatch red"></i>Red' in template
    assert ".draw-swatch.red { background: #ef4444; }" in template
    assert 'id="drawWidth" type="number" min="1" max="20" step="1" value="4"' in template
    assert 'id="drawRubber" type="number" min="1" max="20" step="1" value="8"' in template
    assert 'id="zreset" title="Reset moved boxes and clear drawings"' in template
    assert "function shapeElement(shape)" in template
    assert "function eraserElement(shape)" in template
    assert "function maskShell(id, className, inkId)" in template
    assert 'group.setAttribute("mask", "url(#drawMask" + gen + ")");' in template
    assert "function renderDrawings()" in template
    assert 'drawLayer.setAttribute("pointer-events", "none")' in template
    assert "drawings = [];" in template and "erasers = [];" in template
    assert "event.stopImmediatePropagation();" in template
    assert "var drawPanelOpen = false;" in template
    assert "drawBar.hidden = !drawPanelOpen;" in template
    assert "if (!drawPanelOpen) drawTool = null;" in template
    assert "function drawPointsAttr(points)" in template
    assert 'shape.tool === "free"' in template
    assert 'document.createElementNS(NS, "polyline")' in template
    assert "var rubberRadius = 8;" in template
    assert "function sizeValue(value, fallback)" in template
    assert "head = Math.min(len, Math.max(14, width * 2.8));" in template
    assert "wing = head * 0.52;" in template
    assert 'tip.setAttribute("class", "arrowhead");' in template


def test_rubber_eraser_only_masks_existing_drawings():
    template = (TOOLS / "template.html").read_text(encoding="utf-8")

    assert "var drawSeq = 0;" in template
    assert "shape.seq = ++drawSeq;" in template
    assert (
        "while (gen < orderedErasers.length && orderedErasers[gen].seq < shape.seq) gen++;"
        in template
    )
    assert "var remaining = orderedErasers.slice(gen);" in template
    assert "if (remaining.length) {" in template
    assert 'maskShell("drawMaskLive", "draw-live-mask", "drawMaskLiveInk")' in template
    assert 'group.el.setAttribute("mask", "url(#drawMaskLive)");' in template
    assert "erasers = [];\n      drawSeq = 0;\n      drawing = null;" in template


def test_graph_drag_suppresses_text_selection():
    template = (TOOLS / "template.html").read_text(encoding="utf-8")

    assert ".stage svg, .stage svg * { -webkit-user-select: none; user-select: none; }" in template
    assert template.count("if (window.getSelection) window.getSelection().removeAllRanges();") == 2
    assert 'group.addEventListener("pointerdown"' in template
    assert 'svg.addEventListener("pointerdown"' in template
    assert "event.preventDefault();" in template


def test_graph_double_click_isolates_box_and_fits_background():
    template = (TOOLS / "template.html").read_text(encoding="utf-8")

    assert 'group.addEventListener("dblclick"' in template
    assert 'svg.addEventListener("dblclick"' in template
    assert "if (event.detail > 1) return;" in template
    assert (
        "if (!nodeDrag.moved && Math.abs(event.clientX - nodeDrag.startX) + Math.abs(event.clientY - nodeDrag.startY) > 3) {"
        in template
    )
    assert (
        "nodeDrag.moved = true;\n        try { svg.setPointerCapture(event.pointerId); } catch (err) {}"
        in template
    )
    assert "if (drawTool !== null || drawing) return;" in template
    assert "double-click the background to fit" in template


def test_graph_background_pan_keeps_box_highlight():
    template = (TOOLS / "template.html").read_text(encoding="utf-8")

    assert "select(null)" not in template
    assert "select(selected === id ? null : id);" in template
    assert "select(id);" in template
    click_start = template.index('svg.addEventListener("click"')
    dbl_start = template.index('svg.addEventListener("dblclick"')
    click_handler = template[click_start:dbl_start]
    assert "select(" not in click_handler
    assert "if (suppressClick) { suppressClick = false; }" in click_handler
    assert "panning the background" in template
