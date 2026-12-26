#!/usr/bin/env python3
"""repo-map: inventory a repository and render one self-contained HTML map.

    python repo_map.py --root . --out docs/repo-map.html
    python repo_map.py --root . --json          # facts only

Stdlib only. Reads the repository and writes the map; never edits source files.
Every edge in the output is backed by a parsed import, a literal file write, a
CI step or a test import. Anything guessed is marked ``inferred``.
"""

from __future__ import annotations

import argparse
import ast
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE_PATH = HERE / "template.html"

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "bower_components",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    "dist",
    "build",
    "target",
    "coverage",
    "htmlcov",
    ".next",
    ".nuxt",
    ".cache",
    ".idea",
    ".vscode",
    "site-packages",
    ".eggs",
    ".ipynb_checkpoints",
    "_site",
    "_forecast",
    "benchmark-results",
}
KEEP_DOT_DIRS = {".github", ".gitlab", ".circleci", ".devcontainer"}

LANGS = {
    ".py": "Python",
    ".pyi": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".rb": "Ruby",
    ".php": "PHP",
    ".c": "C",
    ".h": "C",
    ".cc": "C++",
    ".cpp": "C++",
    ".hpp": "C++",
    ".cs": "C#",
    ".swift": "Swift",
    ".sh": "Shell",
    ".bash": "Shell",
    ".ps1": "PowerShell",
    ".sql": "SQL",
    ".md": "Markdown",
    ".rst": "reStructuredText",
    ".txt": "Text",
    ".json": "JSON",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".toml": "TOML",
    ".ini": "INI",
    ".cfg": "INI",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "CSS",
    ".ipynb": "Notebook",
    ".svg": "SVG",
    ".png": "Image",
    ".jpg": "Image",
    ".jpeg": "Image",
    ".gif": "Image",
    ".pdf": "PDF",
    ".lock": "Lockfile",
    ".csv": "Data",
    ".parquet": "Data",
}

CODE_EXTS = {
    ".py",
    ".pyi",
    ".js",
    ".mjs",
    ".cjs",
    ".jsx",
    ".ts",
    ".tsx",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".rb",
    ".php",
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".hpp",
    ".cs",
    ".swift",
    ".sh",
    ".bash",
    ".ps1",
    ".sql",
}

CONFIG_NAMES = {
    "requirements.txt",
    "requirements-dev.txt",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "Makefile",
    "tsconfig.json",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "Gemfile",
    "composer.json",
    ".gitignore",
    ".gitattributes",
    "tox.ini",
    "pytest.ini",
    "mypy.ini",
    ".pre-commit-config.yaml",
    "ruff.toml",
    ".editorconfig",
}

ARTIFACT_EXTS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".pdf",
    ".csv",
    ".parquet",
    ".pkl",
    ".joblib",
    ".xlsx",
    ".npy",
    ".npz",
}

RECEIVER_WRITE = {"write_text", "write_bytes"}
ARG_WRITE = {
    "savefig",
    "to_csv",
    "to_json",
    "to_parquet",
    "to_excel",
    "to_html",
    "to_markdown",
    "to_pickle",
    "to_feather",
}
RECEIVER_READ = {"read_text", "read_bytes"}

SECRET_PATTERNS = [
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("openai-key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")),
]

URL_RE = re.compile(r"https?://([A-Za-z0-9][A-Za-z0-9._-]*(?::\d+)?)")
ENV_RE = re.compile(
    r"""os\.(?:environ\.get|getenv|environ\[)\s*\(?\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]"""
)
JS_IMPORT_RE = re.compile(
    r"""(?:import\s+(?:[^'";]*?\s+from\s+)?|require\s*\(\s*|import\s*\(\s*)['"]([^'"]+)['"]"""
)
IGNORED_HOSTS = {
    "www.w3.org",
    "schemas.xmlsoap.org",
    "json-schema.org",
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
    "example.com",
    "www.example.com",
    "example.org",
}


# --------------------------------------------------------------------------- #
# filesystem
# --------------------------------------------------------------------------- #


def collect_files(root: Path):
    files, skipped = [], []
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        keep = []
        for name in sorted(dirnames):
            if name in SKIP_DIRS:
                skipped.append(name)
                continue
            if name.startswith(".") and name not in KEEP_DOT_DIRS:
                continue
            keep.append(name)
        dirnames[:] = keep
        for name in sorted(filenames):
            if name == ".git":
                continue  # worktree gitdir pointer file
            path = here / name
            try:
                size = path.stat().st_size
            except OSError:
                continue
            files.append(
                {
                    "abs": path,
                    "rel": path.relative_to(root).as_posix(),
                    "size": size,
                }
            )
    return files, sorted(set(skipped))


def count_lines(path: Path) -> int:
    try:
        data = path.read_bytes()
    except OSError:
        return 0
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def literal(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def filename_literal(value):
    if not isinstance(value, str) or len(value) > 160 or "\n" in value:
        return None
    name = value.replace("\\", "/").rsplit("/", 1)[-1]
    if "." not in name or name.startswith("."):
        return None
    return name


def eval_path(node, consts, params=frozenset()):
    """Best-effort ``(basename, anchored)`` for a path expression.

    ``anchored`` means the literal hangs off the repo root (a module constant
    or a bare string) rather than off a caller-supplied directory.
    """
    if node is None:
        return None, False
    if isinstance(node, ast.Constant):
        name = filename_literal(node.value)
        return name, bool(name)
    if isinstance(node, ast.Name):
        return consts.get(node.id, (None, False))
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Div):
            left, left_anchored = eval_path(node.left, consts, params)
            right, right_anchored = eval_path(node.right, consts, params)
            if right:
                if isinstance(node.left, ast.Name):
                    if node.left.id in params:
                        return right, False
                    known = consts.get(node.left.id)
                    if known is not None:
                        return right, right_anchored and known[1]
                return right, right_anchored
            if left:
                return left, left_anchored
            return None, False
        if isinstance(node.op, ast.Add):
            left, left_anchored = eval_path(node.left, consts, params)
            right, right_anchored = eval_path(node.right, consts, params)
            if left:
                return left, left_anchored
            if right:
                return right, right_anchored
            return None, False
        return None, False
    if isinstance(node, ast.Call):
        for argument in node.args:
            found, anchored = eval_path(argument, consts, params)
            if found:
                return found, anchored
        if isinstance(node.func, ast.Attribute):
            return eval_path(node.func.value, consts, params)
    return None, False


def collect_path_consts(tree):
    params = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            arguments = node.args
            for group in (arguments.posonlyargs, arguments.args, arguments.kwonlyargs):
                for argument in group:
                    params.add(argument.arg)
            if arguments.vararg:
                params.add(arguments.vararg.arg)
            if arguments.kwarg:
                params.add(arguments.kwarg.arg)

    consts = {}
    assigns = [node for node in ast.walk(tree) if isinstance(node, ast.Assign)]
    for node in sorted(assigns, key=lambda item: item.lineno):
        value, anchored = eval_path(node.value, consts, params)
        if not value:
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                consts[target.id] = (value, anchored)
    return consts, params


def call_name(func) -> str:
    parts = []
    while isinstance(func, ast.Attribute):
        parts.append(func.attr)
        func = func.value
    if isinstance(func, ast.Name):
        parts.append(func.id)
    elif isinstance(func, ast.Call):
        parts.append(call_name(func.func))
    return ".".join(reversed(parts))


# --------------------------------------------------------------------------- #
# python analysis
# --------------------------------------------------------------------------- #


def analyse_python(path: Path, rel: str, text: str):
    info = {
        "imports": [],
        "defs": [],
        "has_main": False,
        "doc": "",
        "writes": [],
        "reads": [],
        "urls": [],
        "env": [],
        "todos": 0,
        "test_functions": 0,
        "parse_error": None,
    }
    for number, line in enumerate(text.splitlines(), 1):
        for host in URL_RE.findall(line):
            if host.lower() not in IGNORED_HOSTS:
                info["urls"].append({"host": host.lower(), "line": number})
        for name in ENV_RE.findall(line):
            info["env"].append({"name": name, "line": number})

    info["todos"] = _todo_comment_count(text)

    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        info["parse_error"] = f"{exc.msg} (line {exc.lineno})"
        return info

    info["doc"] = (ast.get_docstring(tree) or "").strip().splitlines()[0:1]
    info["doc"] = info["doc"][0] if info["doc"] else ""

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            info["defs"].append(node.name)
        elif isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
            left = node.test.left
            if isinstance(left, ast.Name) and left.id == "__name__":
                info["has_main"] = True
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            _record_import(node, info)

    consts, params = collect_path_consts(tree)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test"):
                info["test_functions"] += 1
        if not isinstance(node, ast.Call):
            continue
        _record_io(node, info, consts, params)
    return info


def _todo_comment_count(text: str) -> int:
    """Count TODO/FIXME markers in real comment tokens, never in string literals."""
    count = 0
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type == tokenize.COMMENT and (
                "TODO" in token.string or "FIXME" in token.string
            ):
                count += 1
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    return count


def _record_import(node, info):
    if isinstance(node, ast.Import):
        for alias in node.names:
            info["imports"].append(
                {
                    "module": alias.name,
                    "names": [],
                    "level": 0,
                    "line": node.lineno,
                }
            )
    else:
        info["imports"].append(
            {
                "module": node.module or "",
                "names": [alias.name for alias in node.names],
                "level": node.level or 0,
                "line": node.lineno,
            }
        )


def _record_io(node, info, consts, params):
    name = call_name(node.func)
    tail = name.split(".")[-1]

    def resolve(argument):
        if argument is None:
            return None, False
        if isinstance(argument, ast.Name):
            return consts.get(argument.id, (None, False))
        found, anchored = eval_path(argument, consts, params)
        if found:
            return found, anchored
        try:
            source = ast.unparse(argument)
        except Exception:
            source = ""
        match = re.search(r"""['"]([^'"]+\.[A-Za-z0-9]{1,6})['"]""", source)
        return (match.group(1), False) if match else (None, False)

    def record(bucket, target, anchored):
        if target:
            info[bucket].append(
                {
                    "target": target,
                    "line": node.lineno,
                    "anchored": anchored,
                }
            )

    receiver = node.func.value if isinstance(node.func, ast.Attribute) else None

    if tail == "open" or name in {"open", "io.open"}:
        mode = ""
        if len(node.args) > 1:
            mode = literal(node.args[1]) or ""
        for keyword in node.keywords:
            if keyword.arg == "mode":
                mode = literal(keyword.value) or mode
        target, anchored = resolve(node.args[0]) if node.args else (None, False)
        record("writes" if any(flag in mode for flag in "wax") else "reads", target, anchored)
        return

    if tail in RECEIVER_WRITE:
        target, anchored = resolve(receiver)
        record("writes", target, anchored)
        return

    if tail in ARG_WRITE:
        target, anchored = resolve(node.args[0]) if node.args else (None, False)
        if target is None:
            target, anchored = resolve(receiver)
        record("writes", target, anchored)
        return

    if tail in RECEIVER_READ:
        target, anchored = resolve(receiver)
        record("reads", target, anchored)


# --------------------------------------------------------------------------- #
# import resolution
# --------------------------------------------------------------------------- #


def module_index(py_rels):
    index = {}
    for rel in py_rels:
        parts = rel[:-3].split("/")
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        if parts:
            index[".".join(parts)] = rel
    return index


def resolve_import(rel, spec, index):
    parts = rel[:-3].split("/")
    package = parts[:-1]
    level = spec["level"]
    module = spec["module"]
    names = spec["names"]

    if level:
        drop = level - 1
        base = package[: len(package) - drop] if drop else list(package)
        root = base + (module.split(".") if module else [])
        # `from pkg import name` prefers pkg/name.py over pkg/__init__.py.
        candidates = [".".join(root + [name]) for name in names]
        candidates.append(".".join(root))
    else:
        candidates = []
        if module:
            candidates += [f"{module}.{name}" for name in names]
            candidates.append(module)
            segments = module.split(".")
            for cut in range(len(segments) - 1, 0, -1):
                candidates.append(".".join(segments[:cut]))

    for candidate in candidates:
        if candidate in index:
            return index[candidate]

    for candidate in candidates:
        if not candidate:
            continue
        hits = [value for key, value in index.items() if key.endswith("." + candidate)]
        if len(hits) == 1:
            return hits[0]
    return None


def resolve_js_import(rel, spec, all_rels):
    if not spec.startswith("."):
        return None
    base = Path(rel).parent
    target = (base / spec).as_posix()
    normalised = Path(os.path.normpath(target)).as_posix()
    for suffix in ("", ".js", ".ts", ".tsx", ".jsx", ".mjs", ".cjs", "/index.js", "/index.ts"):
        candidate = normalised + suffix
        if candidate in all_rels:
            return candidate
    return None


# --------------------------------------------------------------------------- #
# git
# --------------------------------------------------------------------------- #


def run_git(root: Path, *args):
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def list_branches(root: Path):
    """Return local and remote-tracking branches with local names preferred."""
    current = run_git(root, "rev-parse", "--abbrev-ref", "HEAD")
    entries = []
    local_names = set()
    local = run_git(root, "for-each-ref", "--format=%(refname)", "refs/heads") or ""
    for ref in local.splitlines():
        ref = ref.strip()
        if not ref.startswith("refs/heads/"):
            continue
        name = ref[len("refs/heads/") :]
        local_names.add(name)
        entries.append({"name": name, "ref": ref, "local": True, "current": name == current})
    remote = run_git(root, "for-each-ref", "--format=%(refname)\t%(symref)", "refs/remotes") or ""
    for line in remote.splitlines():
        parts = line.split("\t")
        ref = parts[0].strip()
        symref = parts[1].strip() if len(parts) > 1 else ""
        if not ref.startswith("refs/remotes/") or symref:
            continue  # skip origin/HEAD and other symbolic refs
        name = ref[len("refs/remotes/") :]
        local_name = name.split("/", 1)[1] if "/" in name else name
        if local_name in local_names:
            continue  # local branch is canonical; skip origin/<name> duplicate
        entries.append({"name": name, "ref": ref, "local": False, "current": False})
    return entries


def git_info(root: Path):
    head = run_git(root, "rev-parse", "--short", "HEAD")
    if head is None:
        return None
    porcelain = run_git(root, "status", "--porcelain") or ""
    untracked = [line[3:].strip() for line in porcelain.splitlines() if line.startswith("??")]
    return {
        "branch": run_git(root, "rev-parse", "--abbrev-ref", "HEAD"),
        "head": head,
        "remote": run_git(root, "remote", "get-url", "origin"),
        "dirty": bool(porcelain),
        "untracked": untracked,
        "branches": list_branches(root),
    }


# --------------------------------------------------------------------------- #
# workflows
# --------------------------------------------------------------------------- #


def parse_workflows(root: Path, files):
    workflows = []
    for entry in files:
        rel = entry["rel"]
        if not (rel.startswith(".github/workflows/") and rel.endswith((".yml", ".yaml"))):
            continue
        text = read_text(entry["abs"])
        triggers, runs = _workflow_regex(text)
        name = ""
        for line in text.splitlines():
            match = re.match(r"^\s*name:\s*(.+)$", line)
            if match:
                name = match.group(1).strip().strip("'\"")
                break
        workflows.append(
            {
                "file": rel,
                "name": name or Path(rel).stem,
                "triggers": triggers,
                "runs": runs,
            }
        )
    return workflows


def _workflow_regex(text):
    triggers, runs = [], []
    block_indent = None
    for raw in text.splitlines():
        indent = len(raw) - len(raw.lstrip(" "))
        if block_indent is not None:
            if not raw.strip():
                continue
            if indent > block_indent:
                command = raw.strip()
                if not command.startswith("#"):
                    runs.append(command)
                continue
            block_indent = None
        stripped = raw.strip()
        cron = re.match(r"^-\s*cron:\s*(.+)$|^cron:\s*(.+)$", stripped)
        if cron:
            value = (cron.group(1) or cron.group(2)).strip()
            if value[:1] in {"'", '"'}:
                quote = value[0]
                end = value.find(quote, 1)
                value = value[1:end] if end != -1 else value[1:]
            value = re.sub(r"\s+#.*$", "", value).strip()
            if value:
                triggers.append("cron " + value)
            continue
        if re.match(r"^on:\s*\[", stripped):
            for item in re.findall(r"[A-Za-z_]+", stripped.split("[", 1)[1]):
                triggers.append(item)
            continue
        if re.match(
            r"^(push|pull_request|schedule|workflow_dispatch|workflow_run|release|issues):",
            stripped,
        ):
            triggers.append(stripped.split(":", 1)[0])
            continue
        run = re.match(r"^-?\s*run:\s*(.*)$", stripped)
        if run:
            command = run.group(1).strip()
            if re.fullmatch(r"[|>][+-]?\d*", command):
                block_indent = indent
                continue
            command = command.strip("'\"|")
            if command:
                runs.append(command)
    return sorted(set(triggers)), runs


def workflow_edges(workflows, all_rels):
    edges = []
    for workflow in workflows:
        for command in workflow["runs"]:
            for token in re.findall(r"[A-Za-z0-9_./-]+\.[A-Za-z0-9]+", command):
                candidate = Path(os.path.normpath(token)).as_posix()
                if candidate in all_rels:
                    edges.append(
                        {
                            "from": workflow["file"],
                            "to": candidate,
                            "kind": "ci",
                            "line": None,
                            "inferred": False,
                        }
                    )
    return edges


# --------------------------------------------------------------------------- #
# entry points
# --------------------------------------------------------------------------- #


def entrypoints(root: Path, files, python_info):
    entries = []
    for rel, info in python_info.items():
        if info["has_main"]:
            entries.append({"path": rel, "how": "`__main__` guard"})

    for entry in files:
        rel = entry["rel"]
        if rel == "pyproject.toml":
            entries.extend(_pyproject_scripts(read_text(entry["abs"]), rel))
        elif rel == "package.json":
            entries.extend(_package_scripts(read_text(entry["abs"]), rel))
        elif Path(rel).name == "Makefile":
            entries.extend(_make_targets(read_text(entry["abs"]), rel))
        elif Path(rel).name == "Dockerfile":
            entries.extend(_dockerfile(read_text(entry["abs"]), rel))
    return entries


def _pyproject_scripts(text, rel):
    found, inside = [], False
    for line in text.splitlines():
        if re.match(r"^\s*\[", line):
            inside = "scripts" in line
            continue
        if inside:
            match = re.match(r"""^\s*([A-Za-z0-9_.-]+)\s*=\s*["']([^"']+)["']""", line)
            if match:
                found.append(
                    {
                        "path": rel,
                        "how": f"console script `{match.group(1)}` -> `{match.group(2)}`",
                    }
                )
    return found


def _package_scripts(text, rel):
    found = []
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return found
    scripts = data.get("scripts") or {}
    if isinstance(scripts, dict):
        for name, command in scripts.items():
            found.append({"path": rel, "how": f"npm script `{name}`: {command}"})
    return found


def _make_targets(text, rel):
    found = []
    for line in text.splitlines():
        match = re.match(r"^([A-Za-z0-9_.-]+):(?!=)", line)
        if match and not match.group(1).startswith("."):
            found.append({"path": rel, "how": f"make target `{match.group(1)}`"})
    return found


def _dockerfile(text, rel):
    found = []
    for line in text.splitlines():
        match = re.match(r"^\s*(ENTRYPOINT|CMD)\s+(.+)$", line)
        if match:
            found.append({"path": rel, "how": f"{match.group(1)} {match.group(2).strip()}"})
    return found


# --------------------------------------------------------------------------- #
# facts
# --------------------------------------------------------------------------- #


def build_facts(root: Path, title=None, max_graph_nodes=120):
    files, skipped = collect_files(root)
    by_rel = {entry["rel"]: entry for entry in files}
    all_rels = set(by_rel)

    python_info, js_imports = {}, {}
    for entry in files:
        rel, suffix = entry["rel"], Path(entry["rel"]).suffix.lower()
        if suffix not in CODE_EXTS:
            continue
        text = read_text(entry["abs"])
        if suffix == ".py":
            python_info[rel] = analyse_python(entry["abs"], rel, text)
        elif suffix in {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"}:
            js_imports[rel] = JS_IMPORT_RE.findall(text)

    index = module_index([rel for rel in python_info])

    # ---- edges -----------------------------------------------------------
    edges, seen = [], set()

    def add_edge(source, target, kind, line=None, inferred=False, names=None):
        if source == target or target not in all_rels:
            return
        key = (source, target, kind)
        if key in seen:
            return
        seen.add(key)
        edge = {"from": source, "to": target, "kind": kind, "line": line, "inferred": inferred}
        if names:
            edge["names"] = names
        edges.append(edge)

    for rel, info in python_info.items():
        is_test = is_test_path(rel)
        for spec in info["imports"]:
            target = resolve_import(rel, spec, index)
            if target:
                names = ", ".join(spec["names"]) if spec["names"] else None
                add_edge(rel, target, "test" if is_test else "import", spec["line"], names=names)

    for rel, specs in js_imports.items():
        for spec in specs:
            target = resolve_js_import(rel, spec, all_rels)
            if target:
                add_edge(rel, target, "test" if is_test_path(rel) else "import", None, True)

    write_targets = defaultdict(list)
    for rel, info in python_info.items():
        for write in info["writes"]:
            for candidate in target_candidates(write["target"], rel, write.get("anchored")):
                if candidate in all_rels:
                    add_edge(rel, candidate, "write", write["line"])
                    write_targets[candidate].append(rel)
                    break
        for read in info["reads"]:
            for candidate in target_candidates(read["target"], rel, read.get("anchored")):
                if candidate in all_rels:
                    add_edge(rel, candidate, "read", read["line"])
                    break

    workflows = parse_workflows(root, files)
    for edge in workflow_edges(workflows, all_rels):
        add_edge(edge["from"], edge["to"], edge["kind"])

    # ---- nodes -----------------------------------------------------------
    write_set = set(write_targets)
    entry_set = {entry["path"] for entry in entrypoints(root, files, python_info)}

    nodes = []
    for entry in files:
        rel = entry["rel"]
        info = python_info.get(rel, {})
        kind = classify(rel, write_set, entry_set)
        nodes.append(
            {
                "id": rel,
                "label": Path(rel).name,
                "dir": rel.rsplit("/", 1)[0] + "/" if "/" in rel else "",
                "kind": kind,
                "lang": LANGS.get(Path(rel).suffix.lower(), "Other"),
                "bytes": entry["size"],
                "lines": count_lines(entry["abs"]) if Path(rel).suffix.lower() in LANGS else 0,
                "sub": subtitle(rel, kind, info, write_targets, workflows),
                "defs": info.get("defs", [])[:8],
                "has_main": bool(info.get("has_main")),
                "tests": info.get("test_functions") or None,
                "note": "",
            }
        )
    node_by_id = {node["id"]: node for node in nodes}

    # ---- tests -----------------------------------------------------------
    tests = []
    for rel, info in python_info.items():
        if not is_test_path(rel):
            continue
        covers = sorted(
            {edge["to"] for edge in edges if edge["from"] == rel and edge["kind"] == "test"}
        )
        tests.append({"file": rel, "functions": info["test_functions"], "covers": covers})

    # ---- external --------------------------------------------------------
    host_map, env_map = defaultdict(set), defaultdict(set)
    for rel, info in python_info.items():
        for url in info["urls"]:
            host_map[url["host"]].add(rel)
        for variable in info["env"]:
            env_map[variable["name"]].add(rel)
    hosts = [
        {"host": host, "from": sorted(sources), "count": len(sources)}
        for host, sources in sorted(host_map.items())
    ]
    env = [{"name": name, "from": sorted(sources)} for name, sources in sorted(env_map.items())]

    # ---- flags -----------------------------------------------------------
    flags = []
    tested = {edge["to"] for edge in edges if edge["kind"] == "test"}
    test_source = "".join(
        read_text(by_rel[rel]["abs"]).lower() for rel in python_info if is_test_path(rel)
    )
    inbound = Counter(edge["to"] for edge in edges if edge["kind"] in {"import", "test"})
    for rel, info in python_info.items():
        if info["parse_error"]:
            flags.append({"kind": "parse-error", "path": rel, "detail": info["parse_error"]})
        if is_test_path(rel):
            continue
        name = Path(rel).name
        stem = Path(rel).stem.lower()
        if name != "__init__.py" and rel not in tested and stem not in test_source:
            flags.append(
                {"kind": "untested", "path": rel, "detail": "no test imports or names this module"}
            )
        if name != "__init__.py" and inbound[rel] == 0 and rel not in entry_set:
            flags.append(
                {
                    "kind": "orphan",
                    "path": rel,
                    "detail": "nothing imports it and it is not an entry point",
                }
            )
        if info["todos"]:
            flags.append(
                {"kind": "todo", "path": rel, "detail": f"{info['todos']} TODO/FIXME marker(s)"}
            )
    for entry in files:
        rel = entry["rel"]
        if entry["size"] > 40_000 and Path(rel).suffix.lower() in CODE_EXTS:
            flags.append(
                {"kind": "large", "path": rel, "detail": f"{entry['size'] // 1024} KB source file"}
            )
        name = Path(rel).name
        if (
            Path(rel).suffix.lower() in CODE_EXTS | {".yml", ".yaml", ".json"}
            or name == ".env"
            or name.startswith(".env.")
        ) and not is_test_path(rel):
            flags.extend(_secret_flags(rel, read_text(entry["abs"])))

    git = git_info(root)
    if git:
        untracked = []
        for path in git["untracked"]:
            normalised = Path(os.path.normpath(path)).as_posix()
            if normalised in all_rels:
                untracked.append(normalised)
        if len(untracked) <= 8:
            for path in untracked:
                flags.append(
                    {
                        "kind": "untracked",
                        "path": path,
                        "detail": "present on disk, not committed yet",
                    }
                )
        elif untracked:
            shown = ", ".join(untracked[:6])
            flags.append(
                {
                    "kind": "untracked",
                    "path": f"{len(untracked)} uncommitted files",
                    "detail": shown + (" …" if len(untracked) > 6 else ""),
                }
            )

    # ---- graph subset ----------------------------------------------------
    degree = Counter()
    for edge in edges:
        degree[edge["from"]] += 1
        degree[edge["to"]] += 1
    graph_ids = {
        node["id"]
        for node in nodes
        if degree[node["id"]] or node["kind"] in {"entry", "ci", "output"}
    }
    truncated = len(graph_ids) > max_graph_nodes
    if truncated:
        ranked = sorted(graph_ids, key=lambda node_id: (-degree[node_id], node_id))
        graph_ids = set(ranked[:max_graph_nodes])

    languages = Counter()
    language_bytes = Counter()
    total_lines = 0
    for entry in files:
        lang = LANGS.get(Path(entry["rel"]).suffix.lower(), "Other")
        languages[lang] += 1
        language_bytes[lang] += entry["size"]
    for node in nodes:
        total_lines += node["lines"]

    facts = {
        "meta": {
            "root": str(root),
            "name": root.name,
            "title": title or root.name,
            "generated": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
            "git": git,
            "counts": {
                "files": len(files),
                "python": len(python_info),
                "lines": total_lines,
                "bytes": sum(entry["size"] for entry in files),
                "edges": len(edges),
            },
            "languages": [
                {"lang": lang, "files": count, "bytes": language_bytes[lang]}
                for lang, count in languages.most_common()
            ],
            "skipped": skipped,
        },
        "nodes": nodes,
        "edges": edges,
        "entrypoints": entrypoints(root, files, python_info),
        "workflows": workflows,
        "external": {"hosts": hosts, "env": env},
        "tests": tests,
        "flags": flags,
        "graph": {
            "ids": sorted(graph_ids),
            "truncated": truncated,
            "max": max_graph_nodes,
        },
        "notes": load_notes(root),
    }
    return facts, node_by_id


def target_candidates(target: str, source_rel: str, anchored=False):
    """A literal is relative to the source file, or to the repo root when anchored."""
    target = target.replace("\\", "/")
    if not target or os.path.isabs(target):
        return []
    base = Path(source_rel).parent.as_posix()
    local = (base + "/" + target) if base != "." else target
    rooted = Path(os.path.normpath(target)).as_posix()
    relative = Path(os.path.normpath(local)).as_posix()
    order = [rooted, relative] if anchored else [relative]
    candidates = []
    for item in order:
        if item not in candidates:
            candidates.append(item)
    return candidates


def is_test_path(rel: str) -> bool:
    if Path(rel).suffix.lower() not in CODE_EXTS:
        return False
    name = Path(rel).name
    return (
        name.startswith("test_")
        or name.endswith("_test.py")
        or name == "conftest.py"
        or rel.startswith("tests/")
        or "/tests/" in rel
        or "/__tests__/" in rel
    )


def classify(rel: str, write_set, entry_set) -> str:
    name = Path(rel).name
    suffix = Path(rel).suffix.lower()
    if rel.startswith(".github/workflows/") or name in {".gitlab-ci.yml", ".travis.yml"}:
        return "ci"
    if is_test_path(rel):
        return "test"
    if name in CONFIG_NAMES or name.startswith(".env") or suffix in {".lock"}:
        return "config"
    if rel in write_set:
        return "output"
    if suffix in ARTIFACT_EXTS:
        return "output"
    if rel in entry_set:
        return "entry"
    if suffix == ".py":
        return "module"
    if suffix in {".md", ".rst"} or (suffix == ".html" and rel.startswith("docs/")):
        return "doc"
    if suffix in {".yml", ".yaml", ".toml", ".json", ".ini", ".cfg"}:
        return "config"
    return "other"


def subtitle(rel, kind, info, write_targets, workflows) -> str:
    if kind == "ci":
        for workflow in workflows:
            if workflow["file"] == rel:
                return " · ".join(workflow["triggers"][:2]) or "workflow"
        return "workflow"
    if kind == "test":
        count = info.get("test_functions") or 0
        return f"{count} test function{'s' if count != 1 else ''}" if count else "test file"
    if kind == "output":
        writers = write_targets.get(rel) or []
        return "written by " + Path(writers[0]).name if writers else "generated artifact"
    if kind == "entry":
        return "entry point"
    if kind == "config":
        return "configuration"
    if kind == "doc":
        return "documentation"
    if kind == "module":
        doc = info.get("doc") or ""
        if doc:
            return doc[:70]
        defs = info.get("defs") or []
        return f"{len(defs)} definition{'s' if len(defs) != 1 else ''}" if defs else "module"
    return ""


def _secret_flags(rel, text):
    found = []
    for label, pattern in SECRET_PATTERNS:
        for number, line in enumerate(text.splitlines(), 1):
            if pattern.search(line):
                found.append(
                    {"kind": "secret", "path": rel, "detail": f"possible {label} at line {number}"}
                )
                break
    return found


def load_notes(root: Path):
    for candidate in (root / "docs" / "repo-map.notes.json", root / "repo-map.notes.json"):
        if candidate.exists():
            try:
                return json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return {}
    return {}


# --------------------------------------------------------------------------- #
# render
# --------------------------------------------------------------------------- #


def forecast_updated_at(out: Path) -> str:
    for candidate in (out.parent / "forecast.json", out.parent.parent / "forecast.json"):
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        value = data.get("updated_at")
        if isinstance(value, str) and value:
            return value
    return ""


def render(facts, out: Path):
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    payload = json.dumps(facts, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("</", "<\\/")
    html = (
        template.replace("__REPO_MAP_TITLE__", escape(facts["meta"]["title"]))
        .replace("__REPO_MAP_UPDATED_AT__", escape(forecast_updated_at(out)))
        .replace("__REPO_MAP_DATA__", payload)
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8", newline="\n")
    return out


def escape(text: str) -> str:
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


def ensure_notes(root: Path, out: Path):
    target = out.with_suffix(".notes.json")
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    starter = {
        "title": "",
        "intro": "One or two sentences: what this repo does and what the map is for.",
        "reading_order": [],
        "per_file": {},
        "sections": [],
    }
    target.write_text(json.dumps(starter, indent=2) + "\n", encoding="utf-8", newline="\n")
    return target


def _safe_branch_suffix(name: str) -> str:
    kept = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-")
    return kept or "branch"


def branch_page_path(out: Path, name: str) -> Path:
    """Sibling path for one branch page: docs/repo-map.<branch>.html."""
    return out.with_name(f"{out.stem}.{_safe_branch_suffix(name)}{out.suffix}")


def _run_git_worktree(root, *args):
    try:
        return subprocess.run(
            ["git", *args],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return subprocess.CompletedProcess(["git", *args], 1, "", str(exc))


def _worktree_facts(root, branch, *, title, max_graph_nodes, primary_branches, primary_notes):
    """Scan one branch in a clean temporary worktree and remove it afterwards."""
    tmp = tempfile.mkdtemp(prefix="repo-map-branch-")
    worktree = Path(tmp) / "tree"
    try:
        add = _run_git_worktree(
            root, "worktree", "add", "--detach", "--quiet", str(worktree), branch["ref"]
        )
        if add.returncode != 0 or not worktree.is_dir():
            detail = (add.stderr or add.stdout or "").strip()
            print(f"warning: could not read branch {branch['name']}: {detail}", file=sys.stderr)
            return None
        facts, _ = build_facts(worktree, title=title, max_graph_nodes=max_graph_nodes)
        git = facts["meta"].get("git") or {}
        git["branch"] = branch["name"]
        git["dirty"] = False
        git["untracked"] = []
        git["branches"] = primary_branches
        facts["meta"]["git"] = git
        facts["meta"]["root"] = str(root)
        if not facts.get("notes"):
            facts["notes"] = primary_notes
        return facts
    finally:
        _run_git_worktree(root, "worktree", "remove", "--force", str(worktree))
        shutil.rmtree(tmp, ignore_errors=True)


def collect_branch_facts(root, branches, primary_facts, *, title, max_graph_nodes):
    """Map branch name -> facts; the checked-out branch reuses primary_facts."""
    primary_git = primary_facts["meta"].get("git") or {}
    current_name = primary_git.get("branch")
    primary_branches = primary_git.get("branches") or []
    primary_notes = primary_facts.get("notes") or {}
    collected = {}
    for branch in branches:
        name = branch["name"]
        if branch.get("local") and name == current_name:
            collected[name] = primary_facts
            continue
        snapshot = _worktree_facts(
            root,
            branch,
            title=title or primary_facts["meta"].get("title"),
            max_graph_nodes=max_graph_nodes,
            primary_branches=primary_branches,
            primary_notes=primary_notes,
        )
        if snapshot is not None:
            collected[name] = snapshot
    return collected


def summarise(facts):
    meta = facts["meta"]
    counts = meta["counts"]
    kinds = Counter(node["kind"] for node in facts["nodes"])
    lines = [
        f"files={counts['files']} python={counts['python']} "
        f"edges={counts['edges']} graph={len(facts['graph']['ids'])}",
        "kinds: " + " ".join(f"{kind}={count}" for kind, count in kinds.most_common()),
        f"tests={len(facts['tests'])} workflows={len(facts['workflows'])} "
        f"entrypoints={len(facts['entrypoints'])} flags={len(facts['flags'])}",
    ]
    if facts["graph"]["truncated"]:
        lines.append(f"WARN graph truncated to {facts['graph']['max']} nodes by degree")
    for flag in facts["flags"]:
        if flag["kind"] in {"parse-error", "secret"}:
            lines.append(f"WARN {flag['kind']}: {flag['path']} - {flag['detail']}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Render an interactive repository map.")
    parser.add_argument("--root", default=".", help="repository root (default: .)")
    parser.add_argument(
        "--out",
        default="docs/repo-map.html",
        help="output HTML path, relative to root (default: docs/repo-map.html)",
    )
    parser.add_argument("--title", default=None, help="page title (default: folder name)")
    parser.add_argument("--json", action="store_true", help="print facts JSON instead of rendering")
    parser.add_argument("--no-notes", action="store_true", help="skip creating the notes sidecar")
    parser.add_argument(
        "--max-graph-nodes",
        type=int,
        default=120,
        help="cap on graph nodes, highest degree kept (default: 120)",
    )
    parser.add_argument(
        "--branches",
        action="store_true",
        help="also render one page per git branch and add a branch selector to the main page",
    )
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    if not root.is_dir():
        parser.error(f"not a directory: {root}")
    if not TEMPLATE_PATH.exists():
        parser.error(f"template missing: {TEMPLATE_PATH}")

    facts, _ = build_facts(root, title=args.title, max_graph_nodes=args.max_graph_nodes)

    if args.json:
        print(json.dumps(facts, indent=2, ensure_ascii=False))
        return 0

    out = Path(args.out)
    if not out.is_absolute():
        out = root / out

    notes = None if args.no_notes else ensure_notes(root, out)

    branch_facts = {}
    if args.branches:
        branches = list_branches(root)
        if branches:
            branch_facts = collect_branch_facts(
                root,
                branches,
                facts,
                title=args.title,
                max_graph_nodes=args.max_graph_nodes,
            )

    payload = facts
    if len(branch_facts) > 1:
        current = (facts["meta"].get("git") or {}).get("branch")
        payload = dict(facts)
        payload["branches"] = branch_facts
        payload["current_branch"] = current if current in branch_facts else next(iter(branch_facts))
    render(payload, out)

    branch_targets = []
    for name, branch_data in branch_facts.items():
        target = branch_page_path(out, name)
        render(branch_data, target)
        branch_targets.append(target)

    print(f"wrote {out}")
    for target in branch_targets:
        print(f"wrote {target}")
    if notes:
        print(f"notes {notes}")
    if len(branch_facts) > 1:
        print(f"branches: {', '.join(branch_facts)} (selector in {out.name})")
    print(summarise(facts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
