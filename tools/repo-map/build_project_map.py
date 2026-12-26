"""Build docs/project-map.html: repo-map base + file-map runtime flow + architecture.

Reads (does not modify) docs/repo-map.html, docs/file-map.html, docs/architecture.html
and the repo-map template. Writes one new self-contained HTML file.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PARSER = argparse.ArgumentParser(description="Build docs/project-map.html.")
PARSER.add_argument(
    "--docs-dir",
    type=pathlib.Path,
    default=ROOT / "docs",
    help="source directory containing repo-map.html, file-map.html and architecture.html",
)
PARSER.add_argument(
    "--out",
    type=pathlib.Path,
    default=None,
    help="output HTML path (default: <docs-dir>/project-map.html)",
)
PARSER.add_argument(
    "--forecast-json",
    type=pathlib.Path,
    default=None,
    help="forecast.json used for the footer timestamp fallback (default: <docs-dir>/forecast.json)",
)
ARGS = PARSER.parse_args()
DOCS = ARGS.docs_dir if ARGS.docs_dir.is_absolute() else ARGS.docs_dir.resolve()
FORECAST_JSON = (
    ARGS.forecast_json if ARGS.forecast_json is not None else DOCS / "forecast.json"
)
if not FORECAST_JSON.is_absolute():
    FORECAST_JSON = FORECAST_JSON.resolve()
TEMPLATE = HERE / "template.html"

repo_map_html = (DOCS / "repo-map.html").read_text(encoding="utf-8")
file_map_html = (DOCS / "file-map.html").read_text(encoding="utf-8")
arch_html = (DOCS / "architecture.html").read_text(encoding="utf-8")
template_html = TEMPLATE.read_text(encoding="utf-8")


def between(text: str, start: str, end: str, from_index: int = 0) -> str:
    i = text.index(start, from_index) + len(start)
    j = text.index(end, i)
    return text[i:j]


# --------------------------------------------------------------------------- #
# CSS extraction + scoping
# --------------------------------------------------------------------------- #


def strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def split_rules(css: str):
    rules = []
    i, n = 0, len(css)
    while i < n:
        while i < n and css[i].isspace():
            i += 1
        if i >= n:
            break
        j = i
        paren = 0
        while j < n:
            ch = css[j]
            if ch == "(":
                paren += 1
            elif ch == ")":
                paren -= 1
            elif ch == "{" and paren == 0:
                break
            j += 1
        if j >= n:
            break
        prelude = css[i:j].strip()
        depth = 0
        k = j
        while k < n:
            if css[k] == "{":
                depth += 1
            elif css[k] == "}":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        rules.append((prelude, css[j + 1 : k]))
        i = k + 1
    return rules


def split_selectors(prelude: str):
    parts, depth, cur = [], 0, ""
    for ch in prelude:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    return parts


SKIP_SELECTORS = {":root", "html", "body", "html, body", "*"}


def scope_css(css: str, scope: str) -> str:
    out = []
    for prelude, body in split_rules(strip_comments(css)):
        if prelude.startswith("@"):
            name = prelude.split()[0].lower()
            if name in ("@media", "@supports", "@container", "@layer"):
                inner = scope_css(body, scope)
                if inner.strip():
                    out.append(f"{prelude} {{\n{inner}\n}}")
            else:
                out.append(f"{prelude} {{{body}}}")
            continue
        sels = []
        for sel in split_selectors(prelude):
            sel = sel.strip()
            norm = re.sub(r"\s+", " ", sel).lower()
            if norm in SKIP_SELECTORS or norm.startswith(":root"):
                continue
            sels.append(f"{scope} {sel}")
        if sels:
            out.append(",\n".join(sels) + " {\n" + body.strip() + "\n}")
    return "\n".join(out)


rm_css_raw = between(template_html, "<style>", "</style>")
flow_css_raw = between(file_map_html, "<style>", "</style>")
arch_css_raw = between(arch_html, "<style>", "</style>")

rm_scoped = scope_css(rm_css_raw, ".rm-scope")
flow_scoped = scope_css(flow_css_raw, ".flow-scope")
arch_scoped = scope_css(arch_css_raw, ".arch-scope")

# --------------------------------------------------------------------------- #
# Extract markup
# --------------------------------------------------------------------------- #


def extract_section(text: str, sec_id: str) -> str:
    start = text.index(f'<section id="{sec_id}"')
    content_start = text.index(">", start) + 1
    end = text.index("</section>", content_start)
    return text[content_start:end].strip("\n")


graph_content = extract_section(template_html, "tab-graph")
files_content = extract_section(template_html, "tab-files")
health_content = extract_section(template_html, "tab-health")
notes_content = extract_section(template_html, "tab-notes")

# repo-map data JSON
JSON_START = '<script id="repo-map-data" type="application/json">'
json_start = repo_map_html.index(JSON_START) + len(JSON_START)
json_end = repo_map_html.index("</script>", json_start)
repo_json = repo_map_html[json_start:json_end]
assert "</script" not in repo_json

# --------------------------------------------------------------------------- #
# file-map: runtime flow + folders
# --------------------------------------------------------------------------- #

fm_body = between(file_map_html, "<body>", "</body>")
legend_match = re.search(r'<div class="legend"[^>]*>.*?</div>', fm_body, re.S)
assert legend_match, "legend not found"
legend_html = legend_match.group(0)


def fm_section(heading: str) -> str:
    heading_idx = fm_body.index(heading)
    start = fm_body.rindex('<section class="card', 0, heading_idx)
    end = fm_body.index("</section>", heading_idx) + len("</section>")
    return fm_body[start:end]


flow_section_1 = fm_section("<h2>1 · Runtime flow")
flow_section_2 = fm_section("<h2>2 · Imports, tests and automation")
flow_section_3 = fm_section("<h2>3 · Every folder and file")


def strip_section_numbers(html: str) -> str:
    return re.sub(r"<h2>[123] · ", "<h2>", html)


runtime_sections = strip_section_numbers(flow_section_1 + "\n\n" + flow_section_2)
flow_section_3 = strip_section_numbers(flow_section_3)

# --------------------------------------------------------------------------- #
# architecture: stats + sections 01..11
# --------------------------------------------------------------------------- #

arch_body = between(arch_html, "<body>", "</body>")
stats_idx = arch_body.index('<div class="stats">')
foot_idx = arch_body.index('<footer class="foot">')
arch_sections = arch_body[stats_idx:foot_idx].rstrip()
assert "<!-- 11 -->" in arch_sections and "Implementation status" in arch_sections

lede_match = re.search(r'<p class="lede">(.*?)</p>', arch_body, re.S)
assert lede_match
lede_html = lede_match.group(1)

# --------------------------------------------------------------------------- #
# repo-map JS (native drag + branch switching live in the template)
# --------------------------------------------------------------------------- #

JS_MARKER = '<script>\n(function () {\n  "use strict";'
js_start = template_html.index(JS_MARKER) + len("<script>")
js_end = template_html.index("</script>", js_start)
js = template_html[js_start:js_end].strip("\n")
assert "renderBranchBar" in js and "nodeDrag" in js

# --------------------------------------------------------------------------- #
# Global CSS + page chrome CSS
# --------------------------------------------------------------------------- #

ROOT_CSS = """  :root {
    color-scheme: dark;
    --background: #0a0f18;
    --foreground: #e6edf6;
    --card: #101827;
    --card-foreground: #e6edf6;
    --popover: #101827;
    --popover-foreground: #e6edf6;
    --primary: #5b9bff;
    --primary-foreground: #07101f;
    --secondary: #182235;
    --secondary-foreground: #e6edf6;
    --muted: #162033;
    --muted-foreground: #93a4bc;
    --accent: #a78bfa;
    --accent-foreground: #0a0f18;
    --destructive: #ff6b6b;
    --destructive-foreground: #1f0606;
    --border: #243149;
    --input: #243149;
    --ring: #5b9bff;
    --info: #5db0ff;
    --success: #3dd68c;
    --warning: #eab354;
    --chart-1: #5b9bff;
    --chart-2: #38bdf8;
    --chart-3: #a78bfa;
    --chart-4: #f0b35e;
    --chart-5: #f472b6;
    --chart-6: #4ade80;
    --code-background: #0d1524;
    --radius: 10px;
    --ink-muted: var(--muted-foreground, color-mix(in srgb, var(--foreground) 62%, transparent));
    --tint: color-mix(in srgb, var(--foreground) 5%, transparent);
    --hair: color-mix(in srgb, var(--border) 72%, transparent);
    --font-sans: ui-sans-serif, system-ui, "Segoe UI", sans-serif;
    --font-mono: ui-monospace, "Cascadia Code", Consolas, monospace;
  }
"""

BASE_CSS = """  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; }
  html { background: var(--background); }
  body {
    color: var(--foreground);
    font-family: var(--font-sans);
    font-size: 14px;
    line-height: 1.5;
    -webkit-font-smoothing: antialiased;
    background: var(--background);
  }
  [hidden] { display: none !important; }
"""

PAGE_CSS = """  #project-map { display: flex; flex-direction: column; gap: 16px; width: 100%; max-width: 1260px; margin: 0 auto; padding: 22px 20px 40px; }

  .pm-head { display: flex; flex-direction: column; gap: 8px; }
  .pm-eyebrow { font-size: 10.5px; letter-spacing: .09em; text-transform: uppercase; font-weight: 650; color: var(--ink-muted); }
  .pm-head h1 { margin: 0; font-size: 28px; line-height: 1.12; letter-spacing: -.02em; font-weight: 690; }
  .pm-lede { margin: 0; font-size: 13.5px; color: var(--ink-muted); max-width: none; line-height: 1.55; }
  .pm-meta { display: flex; flex-wrap: wrap; gap: 6px 14px; color: var(--muted-foreground); font-size: 12px; }
  .pm-meta b { color: var(--foreground); font-weight: 600; }
  .pm-meta .pill { border: 1px solid var(--border); background: var(--secondary); border-radius: 999px; padding: 1px 9px; font-size: 11px; }
  .pm-branchbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 12px; color: var(--muted-foreground); }
  .pm-branchbar label { display: inline-flex; align-items: center; gap: 6px; }
  .pm-branchbar select { background: var(--card); color: var(--foreground); border: 1px solid var(--border); border-radius: 7px; padding: 4px 8px; font: inherit; font-size: 12px; }
  .pm-branchbar .hint { font-size: 11px; color: var(--muted-foreground); }
  .pm-searchrow { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
  .pm-searchrow input { flex: 1 1 280px; min-width: 200px; background: var(--card); color: var(--foreground); border: 1px solid var(--border); border-radius: 8px; padding: 8px 11px; font: inherit; font-size: 13px; outline: none; }
  .pm-searchrow input:focus { border-color: var(--primary, var(--chart-1)); }
  .pm-hint { color: var(--muted-foreground); font-size: 11.5px; }
  .pm-hint code { font-family: var(--font-mono); font-size: .93em; background: var(--code-background); padding: 1px 5px; border-radius: 4px; }

  .pm-tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--border); flex-wrap: wrap; position: sticky; top: 0; z-index: 5; background: color-mix(in srgb, var(--background) 92%, transparent); backdrop-filter: blur(6px); padding-top: 4px; }
  .pm-tabs button { appearance: none; background: none; border: 0; border-bottom: 2px solid transparent; color: var(--muted-foreground); font: inherit; font-size: 13px; font-weight: 600; padding: 8px 12px; cursor: pointer; border-radius: 6px 6px 0 0; }
  .pm-tabs button:hover { color: var(--foreground); background: var(--secondary); }
  .pm-tabs button.on { color: var(--foreground); border-bottom-color: var(--chart-1); }
  .pm-tabs .count { font-size: 10.5px; color: var(--muted-foreground); background: var(--secondary); border-radius: 999px; padding: 0 6px; margin-left: 6px; }

  .pm-views { display: flex; flex-direction: column; }
  .pm-view { display: block; }
  .pm-foot { margin: 0; color: var(--muted-foreground); font-size: 11.5px; }
  .pm-foot code { font-family: var(--font-mono); background: var(--code-background); padding: 1px 4px; border-radius: 4px; }
  footer.foot { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: center; color: var(--muted-foreground); font-size: 11.5px; padding-bottom: 4px; }
  footer.foot .fine { margin: 0; color: var(--muted-foreground); font-size: 11.5px; }
  footer.foot nav { display: flex; gap: 14px; flex-wrap: wrap; }
  footer.foot a { color: var(--chart-1, #5b9bff); text-decoration: none; font-size: 12px; }
  footer.foot a:hover { text-decoration: underline; }
"""

# --------------------------------------------------------------------------- #
# Assemble
# --------------------------------------------------------------------------- #


def forecast_updated_at() -> str:
    try:
        data = json.loads(FORECAST_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    value = data.get("updated_at")
    return value if isinstance(value, str) else ""


updated_at = (
    forecast_updated_at()
    .replace("&", "&amp;")
    .replace("<", "&lt;")
    .replace(">", "&gt;")
    .replace('"', "&quot;")
)

doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DE-LU electricity price forecaster — project map</title>
<style>
{ROOT_CSS}
{BASE_CSS}
{arch_scoped}
{flow_scoped}
{rm_scoped}
{PAGE_CSS}
</style>
</head>
<body>
<div id="project-map">

  <header class="pm-head">
    <div class="pm-eyebrow">Project map · architecture, runtime flow and code connections</div>
    <h1 id="title">electricity_forecaster-de</h1>
    <p class="pm-lede">{lede_html}</p>
    <div class="pm-meta" id="meta"></div>
    <div class="pm-branchbar" id="branchbar" hidden></div>
    <div class="pm-searchrow">
      <input id="q" type="search" placeholder="Filter the graph and file index by file, folder or definition…" autocomplete="off" spellcheck="false">
      <span class="pm-hint">Press <code>/</code> to search, <code>Esc</code> to clear</span>
    </div>
  </header>

  <nav class="pm-tabs" id="tabs">
    <button data-tab="graph" class="on">Code map</button>
    <button data-tab="runtime">Runtime flow — how one run moves through the repo</button>
    <button data-tab="architecture">Architecture at a glance</button>
    <button data-tab="folders">Every folder and file</button>
    <button data-tab="files">File index <span class="count" id="c-files"></span></button>
    <button data-tab="health">Health <span class="count" id="c-health"></span></button>
    <button data-tab="notes">Notes</button>
  </nav>

  <main class="pm-views">
    <section id="tab-graph" class="pm-view">
      <div class="rm-scope">
{graph_content}
      </div>
    </section>

    <section id="tab-runtime" class="pm-view" hidden>
      <div class="flow-scope">
        <div id="map">
{legend_html}
{runtime_sections}
        </div>
      </div>
    </section>

    <section id="tab-architecture" class="pm-view" hidden>
      <div class="arch-scope">
        <div id="viz">
{arch_sections}
        </div>
      </div>
    </section>

    <section id="tab-folders" class="pm-view" hidden>
      <div class="flow-scope">
{flow_section_3}
      </div>
    </section>

    <section id="tab-files" class="pm-view" hidden>
      <div class="rm-scope">
{files_content}
      </div>
    </section>

    <section id="tab-health" class="pm-view" hidden>
      <div class="rm-scope">
{health_content}
      </div>
    </section>

    <section id="tab-notes" class="pm-view" hidden>
      <div class="rm-scope">
{notes_content}
      </div>
    </section>
  </main>

  <footer class="foot">
    <span id="stamp" class="fine" data-updated="{updated_at}">-</span>
    <nav>
      <a href="index.html">Summary</a>
      <a href="prices.html">Price graph</a>
      <a href="architecture.html">Architecture</a>
      <a href="architecture.md">Architecture notes</a>
      <a href="file-map.html">File map</a>
      <a href="project-map.html">Project map</a>
      <a href="repo-map.html">Repository map</a>
      <a href="repo-map.main.html">Main branch map</a>
      <a href="https://github.com/IlliaDol/electricity_forecaster-de" rel="noopener">GitHub</a>
    </nav>
  </footer>
</div>

<script id="repo-map-data" type="application/json">{repo_json}</script>
<script>
{js}
</script>
</body>
</html>
"""

out = ARGS.out if ARGS.out is not None else DOCS / "project-map.html"
if not out.is_absolute():
    out = out.resolve()
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(doc, encoding="utf-8", newline="\n")
print("wrote", out, len(doc), "chars")
print("sections:", doc.count("<section"), doc.count("</section>"))
print("style blocks:", doc.count("<style>"), doc.count("</style>"))
print("scripts:", doc.count("<script"), doc.count("</script>"))
