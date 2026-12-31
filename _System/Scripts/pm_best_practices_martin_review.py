#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Robert C. Martin — Code Review (SOLID + layering).

Discussion #40 (refactoring frameworks), Robert C. Martin row:
"macro-dependency layering and class hygiene".

COMPLEMENTS pm_best_practices_martin.py, which is a reference catalogue (Clean Code, SOLID,
Clean Architecture, ADRs recorded as data). This file adds ANALYSIS of real code, using only
the stdlib `ast` module. Both are read-only analyses:

  solid-review  per-file HEURISTIC review for SRP, OCP, LSP, ISP
  layering      import-graph review across a directory (macro level):
                cycles (Acyclic Dependencies), instability I = Ce/(Ca+Ce),
                Stable Dependencies violations (depending on something less stable)

HONEST LIMITS
  * Findings are review CANDIDATES from fixed-threshold heuristics, not proven violations.
    Nothing here gates a build; the exit code is 0 regardless of findings.
  * DIP cannot be detected reliably per function from syntax alone, so it is NOT checked in
    `solid-review`. Its module-level form is what `layering` (Stable Dependencies) measures.
  * LSP only compares classes that live in the SAME file.
  * Only Python sources are analysed. Layering nodes are keyed by relative path; imports are
    resolved conservatively (relative imports exactly; absolute imports by the importer's own
    directory). Ambiguous matches are skipped AND reported, never guessed. Dynamic imports
    (importlib, runpy) are invisible to a static graph.

Multi-harness compliant: --vault, --dry-run default (prints only), --apply (also writes a
markdown report into the vault), stdlib-only, --test.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import shutil
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_martin_review"

# Fixed heuristic thresholds (review candidates, not rules).
SRP_CLASS_PUBLIC_METHODS = 15
SRP_CLASS_LINES = 300
SRP_MODULE_DEFS = 25
OCP_MIN_BRANCHES = 4
ISP_MAX_ABSTRACT = 5
SDP_MIN_GAP = 0.2  # instability gap needed to report a Stable Dependencies violation


@dataclass
class Finding:
    principle: str  # SRP | OCP | LSP | ISP | parse
    file: str
    line: int
    symbol: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ADRecord:
    id: str
    title: str
    status: str
    context: str = ""
    decision: str = ""
    consequences: str = ""
    alternatives: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ── generic helpers ──────────────────────────────────────────────────────────

def _record_id(*parts: str) -> str:
    return hashlib.sha256(":".join(parts).encode()).hexdigest()[:12]


def _skill_dir(vault: Path) -> Path:
    return vault / SKILL_DIR


def _load_json(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _save_json(path: Path, data: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _py_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path] if path.suffix == ".py" else []
    return sorted(p for p in path.rglob("*.py") if "__pycache__" not in p.parts)


def _span(node: Any) -> int:
    end = getattr(node, "end_lineno", None) or node.lineno
    return end - node.lineno + 1


# ── SOLID heuristics ─────────────────────────────────────────────────────────

def _methods(cls: ast.ClassDef) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    return [n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _decorator_names(fn: ast.AST) -> set[str]:
    names: set[str] = set()
    for d in getattr(fn, "decorator_list", []):
        if isinstance(d, ast.Name):
            names.add(d.id)
        elif isinstance(d, ast.Attribute):
            names.add(d.attr)
    return names


def _base_names(cls: ast.ClassDef) -> list[str]:
    out = []
    for b in cls.bases:
        if isinstance(b, ast.Name):
            out.append(b.id)
        elif isinstance(b, ast.Attribute):
            out.append(b.attr)
    return out


def _only_not_implemented(fn: Any) -> bool:
    body = [n for n in fn.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    if len(body) != 1 or not isinstance(body[0], ast.Raise):
        return False
    exc = body[0].exc
    if isinstance(exc, ast.Call):
        exc = exc.func
    return isinstance(exc, ast.Name) and exc.id == "NotImplementedError"


def _arity(fn: Any) -> tuple[int, int, bool]:
    """(required positional, total positional, accepts *args) excluding self/cls."""
    a = fn.args
    pos = list(a.posonlyargs) + list(a.args)
    if pos and pos[0].arg in {"self", "cls"}:
        pos = pos[1:]
    return len(pos) - len(a.defaults), len(pos), a.vararg is not None


def _owner_map(tree: ast.AST) -> dict[int, str]:
    owner: dict[int, str] = {}
    for fn in ast.walk(tree):  # BFS: outer functions first, inner ones override
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for child in ast.walk(fn):
                owner[id(child)] = fn.name
    return owner


def _branch_subject(test: ast.expr) -> str | None:
    """Name being switched on by one `if` test, e.g. `kind == 'a'` or `isinstance(x, T)`."""
    if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], (ast.Eq, ast.Is)):
        if isinstance(test.left, ast.Name) and isinstance(test.comparators[0], ast.Constant):
            return test.left.id
    if isinstance(test, ast.Call) and isinstance(test.func, ast.Name) and test.func.id == "isinstance":
        if test.args and isinstance(test.args[0], ast.Name):
            return test.args[0].id
    return None


def analyze_source(path: str, text: str) -> list[Finding]:
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", f"could not parse: {exc.msg}")]

    out: list[Finding] = []
    classes = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}

    # SRP — module and class size
    top_defs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    if len(top_defs) > SRP_MODULE_DEFS:
        out.append(Finding("SRP", path, 1, "<module>",
                           f"module has {len(top_defs)} top-level definitions (> {SRP_MODULE_DEFS}); "
                           "consider splitting by responsibility"))
    for cls in classes.values():
        public = [m for m in _methods(cls) if not m.name.startswith("_")]
        if len(public) > SRP_CLASS_PUBLIC_METHODS or _span(cls) > SRP_CLASS_LINES:
            out.append(Finding("SRP", path, cls.lineno, cls.name,
                               f"{len(public)} public methods over {_span(cls)} lines "
                               f"(thresholds: {SRP_CLASS_PUBLIC_METHODS} methods / {SRP_CLASS_LINES} lines)"))

    # OCP — long if/elif chains switching on one name
    owner = _owner_map(tree)
    elif_children = {id(n.orelse[0]) for n in ast.walk(tree)
                     if isinstance(n, ast.If) and len(n.orelse) == 1 and isinstance(n.orelse[0], ast.If)}
    for node in ast.walk(tree):
        if not isinstance(node, ast.If) or id(node) in elif_children:
            continue
        chain, cur = [node], node
        while len(cur.orelse) == 1 and isinstance(cur.orelse[0], ast.If):
            cur = cur.orelse[0]
            chain.append(cur)
        subjects = {_branch_subject(b.test) for b in chain}
        if len(chain) >= OCP_MIN_BRANCHES and len(subjects) == 1 and None not in subjects:
            out.append(Finding("OCP", path, node.lineno, owner.get(id(node), "<module>"),
                               f"{len(chain)}-branch if/elif switching on {subjects.pop()!r}; "
                               "adding a case means editing this code (consider a dispatch table or polymorphism)"))

    # LSP — same-file overrides that narrow or refuse the base contract
    for cls in classes.values():
        for base_name in _base_names(cls):
            base = classes.get(base_name)
            if base is None:
                continue
            base_methods = {m.name: m for m in _methods(base)}
            for m in _methods(cls):
                bm = base_methods.get(m.name)
                if bm is None or m.name.startswith("__"):
                    continue
                if _only_not_implemented(m) and not _only_not_implemented(bm):
                    out.append(Finding("LSP", path, m.lineno, f"{cls.name}.{m.name}",
                                       f"overrides {base_name}.{m.name} but only raises NotImplementedError "
                                       "(refused bequest)"))
                    continue
                b_req, b_tot, b_var = _arity(bm)
                s_req, s_tot, s_var = _arity(m)
                if s_req > b_req:
                    out.append(Finding("LSP", path, m.lineno, f"{cls.name}.{m.name}",
                                       f"requires {s_req} positional args, base {base_name}.{m.name} requires "
                                       f"{b_req} (strengthened precondition)"))
                elif s_tot < b_tot and not s_var:
                    out.append(Finding("LSP", path, m.lineno, f"{cls.name}.{m.name}",
                                       f"accepts {s_tot} positional args, base accepts {b_tot} "
                                       "(callers of the base signature would break)"))

    # ISP — fat abstract interfaces
    for cls in classes.values():
        bases = set(_base_names(cls))
        if "Protocol" in bases:
            size = len([m for m in _methods(cls) if not m.name.startswith("_")])
        elif "ABC" in bases or "ABCMeta" in bases:
            size = len([m for m in _methods(cls) if "abstractmethod" in _decorator_names(m)])
        else:
            continue
        if size > ISP_MAX_ABSTRACT:
            out.append(Finding("ISP", path, cls.lineno, cls.name,
                               f"interface with {size} required methods (> {ISP_MAX_ABSTRACT}); "
                               "clients may be forced to depend on methods they don't use"))
    return sorted(out, key=lambda f: (f.file, f.line))


def analyze_path(path: Path) -> list[Finding]:
    findings: list[Finding] = []
    for f in _py_files(path):
        try:
            text = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            findings.append(Finding("parse", str(f), 0, "<module>", f"unreadable: {exc}"))
            continue
        findings.extend(analyze_source(str(f), text))
    return findings


# ── layering (macro dependencies) ────────────────────────────────────────────

def _dir_of(key: str) -> str:
    return key.rsplit("/", 1)[0] if "/" in key else ""


def build_graph_ex(directory: Path) -> tuple[dict[str, set[str]], int]:
    """Graph keyed by path relative to `directory` (e.g. 'features/beginner/promote_memory').

    Resolution (deliberately conservative — never guesses):
      * relative import (`from .x import y`) -> sibling/ancestor package module, exact path
      * absolute import -> the module with that stem in the IMPORTER'S directory (script-dir
        semantics), else the single one at the analysis root, else skipped and COUNTED as ambiguous
      * `__init__.py` files are package markers and are not nodes
    Returns (graph, ambiguous_import_count).
    """
    root = directory.resolve()
    files: dict[str, Path] = {}
    for f in _py_files(directory):
        rel = f.resolve().relative_to(root).with_suffix("")
        if rel.name == "__init__":
            continue
        files["/".join(rel.parts)] = f
    by_stem: dict[str, list[str]] = {}
    for key in files:
        by_stem.setdefault(key.rsplit("/", 1)[-1], []).append(key)

    graph: dict[str, set[str]] = {k: set() for k in files}
    ambiguous = 0
    for key, f in files.items():
        here = _dir_of(key)
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except (SyntaxError, OSError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            refs: list[tuple[int, str]] = []
            if isinstance(node, ast.Import):
                refs = [(0, a.name.split(".")[0]) for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    refs = [(node.level, node.module.split(".")[0])]
                elif node.level > 0:  # `from . import x`
                    refs = [(node.level, a.name) for a in node.names]
            for level, name in refs:
                if level > 0:
                    base = here
                    for _ in range(level - 1):
                        base = _dir_of(base)
                    cand = f"{base}/{name}" if base else name
                    if cand in files and cand != key:
                        graph[key].add(cand)
                    continue
                cands = [c for c in by_stem.get(name, []) if c != key]
                if not cands:
                    continue
                pick = [c for c in cands if _dir_of(c) == here] or [c for c in cands if _dir_of(c) == ""]
                if len(pick) == 1:
                    graph[key].add(pick[0])
                elif len(cands) == 1:
                    graph[key].add(cands[0])
                else:
                    ambiguous += 1
    return graph, ambiguous


def build_graph(directory: Path) -> dict[str, set[str]]:
    return build_graph_ex(directory)[0]


def find_cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """Strongly connected components with >1 node (Tarjan)."""
    sys.setrecursionlimit(max(1000, 2 * len(graph) + 100))
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    counter = [0]
    sccs: list[list[str]] = []

    def visit(v: str) -> None:
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in sorted(graph[v]):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on_stack.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                sccs.append(sorted(comp))

    for v in sorted(graph):
        if v not in index:
            visit(v)
    return sorted(sccs)


def instability(graph: dict[str, set[str]]) -> dict[str, dict[str, float]]:
    ca = {n: 0 for n in graph}
    for deps in graph.values():
        for d in deps:
            ca[d] += 1
    out = {}
    for n, deps in graph.items():
        ce = len(deps)
        total = ca[n] + ce
        out[n] = {"Ca": ca[n], "Ce": ce, "I": (ce / total) if total else 0.0}
    return out


def sdp_violations(graph: dict[str, set[str]], metrics: dict[str, dict[str, float]]) -> list[dict[str, Any]]:
    """Edges A->B where B is notably LESS stable than A (should depend toward stability)."""
    out = []
    for a, deps in graph.items():
        for b in deps:
            gap = metrics[b]["I"] - metrics[a]["I"]
            if gap > SDP_MIN_GAP:
                out.append({"from": a, "to": b, "I_from": round(metrics[a]["I"], 2),
                            "I_to": round(metrics[b]["I"], 2), "gap": round(gap, 2)})
    return sorted(out, key=lambda e: -e["gap"])


def analyze_layering(directory: Path) -> dict[str, Any]:
    graph, ambiguous = build_graph_ex(directory)
    metrics = instability(graph)
    return {
        "modules": len(graph),
        "edges": sum(len(v) for v in graph.values()),
        "ambiguous_imports_skipped": ambiguous,
        "cycles": find_cycles(graph),
        "sdp_violations": sdp_violations(graph, metrics),
        "metrics": {k: {**v, "I": round(v["I"], 2)} for k, v in metrics.items()},
    }


# ── reporting ────────────────────────────────────────────────────────────────

def render_solid(findings: list[Finding]) -> str:
    if not findings:
        return "No SOLID review candidates found.\n"
    by: dict[str, int] = {}
    for f in findings:
        by[f.principle] = by.get(f.principle, 0) + 1
    lines = ["Summary: " + ", ".join(f"{k}={v}" for k, v in sorted(by.items())) + "  (heuristic candidates)", ""]
    for f in findings:
        lines.append(f"[{f.principle}] {f.file}:{f.line} {f.symbol} — {f.message}")
    return "\n".join(lines) + "\n"


def render_layering(rep: dict[str, Any]) -> str:
    lines = [f"Modules: {rep['modules']}  Edges: {rep['edges']}",
             f"Dependency cycles: {len(rep['cycles'])}"]
    if rep.get("ambiguous_imports_skipped"):
        lines.insert(1, f"WARNING: {rep['ambiguous_imports_skipped']} import(s) matched several same-named modules "
                        "and were skipped (not guessed); the graph may be missing those edges")
    for c in rep["cycles"]:
        lines.append("  cycle: " + " <-> ".join(c))
    lines.append(f"Stable Dependencies violations (gap > {SDP_MIN_GAP}): {len(rep['sdp_violations'])}")
    for v in rep["sdp_violations"][:25]:
        lines.append(f"  {v['from']} (I={v['I_from']}) -> {v['to']} (I={v['I_to']})  gap {v['gap']}")
    if len(rep["sdp_violations"]) > 25:
        lines.append(f"  ... and {len(rep['sdp_violations']) - 25} more (use --json)")
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Martin {kind} report ({stamp})\n\n```\n{body}```\n", encoding="utf-8")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PM Best Practices: Robert C. Martin code review (SOLID + dependency layering)")
    p.add_argument("--vault", default=None, help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True, help="Print only (default)")
    p.add_argument("--apply", action="store_true", help="Also write a markdown report into the vault")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")

    s = sub.add_parser("solid-review", help="Heuristic SRP/OCP/LSP/ISP review of Python files")
    s.add_argument("--path", required=True, help="Python file or directory")
    s.add_argument("--json", action="store_true", help="JSON output")

    lay = sub.add_parser("layering", help="Import-graph cycles, instability, Stable Dependencies")
    lay.add_argument("--path", required=True, help="Directory of Python modules")
    lay.add_argument("--json", action="store_true", help="JSON output")

    a = sub.add_parser("adr", help="Architecture Decision Record")
    a.add_argument("--list", action="store_true")
    a.add_argument("--add", action="store_true")
    a.add_argument("--title")
    a.add_argument("--status", default="proposed")
    a.add_argument("--context")
    a.add_argument("--decision")
    a.add_argument("--consequences")
    a.add_argument("--alternatives")
    sub.add_parser("stats", help="Thresholds and saved report/ADR counts")
    return p.parse_args()


def cmd_test() -> int:
    print("PM Best Practices: martin_review — Self-Test Suite")
    print("=" * 50)
    passed = failed = 0

    def check(name: str, fn) -> None:
        nonlocal passed, failed
        try:
            fn()
            print(f"  ✅ {name}")
            passed += 1
        except Exception as exc:  # noqa: BLE001
            print(f"  ❌ {name}: {type(exc).__name__}: {exc}")
            failed += 1

    def principles(src: str) -> list[tuple[str, str]]:
        return [(f.principle, f.symbol) for f in analyze_source("t.py", src)]

    tmp = Path(tempfile.mkdtemp(prefix="martin_test_"))
    try:
        def t_srp():
            fat = "class Fat:\n" + "\n".join(f"    def m{i}(self): pass" for i in range(16))
            ok = "class Slim:\n" + "\n".join(f"    def m{i}(self): pass" for i in range(5))
            assert ("SRP", "Fat") in principles(fat)
            assert not [p for p in principles(ok) if p[0] == "SRP"]

        def t_ocp():
            chain = "def f(kind):\n    if kind == 'a': pass\n    elif kind == 'b': pass\n    elif kind == 'c': pass\n    elif kind == 'd': pass\n"
            short = "def g(kind):\n    if kind == 'a': pass\n    elif kind == 'b': pass\n    elif kind == 'c': pass\n"
            mixed = "def h(a, b):\n    if a == 1: pass\n    elif b == 2: pass\n    elif a == 3: pass\n    elif b == 4: pass\n"
            isi = "def i(x):\n    if isinstance(x, int): pass\n    elif isinstance(x, str): pass\n    elif isinstance(x, list): pass\n    elif isinstance(x, dict): pass\n"
            assert ("OCP", "f") in principles(chain)
            assert ("OCP", "i") in principles(isi)
            assert not [p for p in principles(short) if p[0] == "OCP"], "3 branches must not flag"
            assert not [p for p in principles(mixed) if p[0] == "OCP"], "different subjects must not flag"

        def t_lsp():
            src = (
                "class Base:\n    def run(self, a): pass\n    def go(self, a): pass\n    def ok(self, a): pass\n    def fin(self, a): pass\n"
                "class Narrow(Base):\n    def run(self, a, b): pass\n"
                "class Fewer(Base):\n    def go(self): pass\n"
                "class Refuse(Base):\n    def fin(self, a):\n        raise NotImplementedError\n"
                "class Fine(Base):\n    def ok(self, a, extra=None): pass\n"
            )
            got = {s for p, s in principles(src) if p == "LSP"}
            assert got == {"Narrow.run", "Fewer.go", "Refuse.fin"}, got

        def t_isp():
            fat = ("from abc import ABC, abstractmethod\nclass Big(ABC):\n" +
                   "".join(f"    @abstractmethod\n    def m{i}(self): ...\n" for i in range(6)))
            small = ("from abc import ABC, abstractmethod\nclass Small(ABC):\n" +
                     "".join(f"    @abstractmethod\n    def m{i}(self): ...\n" for i in range(2)))
            assert ("ISP", "Big") in principles(fat)
            assert not [p for p in principles(small) if p[0] == "ISP"]

        def t_parse_error():
            f = analyze_source("bad.py", "def (:\n")
            assert f and f[0].principle == "parse"

        def t_layering():
            d = tmp / "mods"
            d.mkdir()
            files = {
                "a": "import b\nimport c_unused_external\n", "b": "import c\n", "c": "import a\n",  # cycle a-b-c
                "d": "import a\n", "e": "x = 1\n",
                "s": "import u\n", "x": "import s\n", "y": "import s\n", "z": "import s\n",
                "u": "import p\nimport q\nimport r\n", "p": "", "q": "", "r": "",
            }
            for n, src in files.items():
                (d / f"{n}.py").write_text(src)
            rep = analyze_layering(d)
            assert rep["cycles"] == [["a", "b", "c"]], rep["cycles"]
            assert rep["metrics"]["e"]["I"] == 0.0 and rep["metrics"]["d"]["I"] == 1.0
            viol = {(v["from"], v["to"]) for v in rep["sdp_violations"]}
            assert ("s", "u") in viol, viol
            assert ("d", "a") not in viol, "depending toward stability is fine"

        def t_layering_same_stem():
            d = tmp / "pkg"
            for sub in ("p1", "p2"):
                (d / sub).mkdir(parents=True)
                (d / sub / "models.py").write_text("x = 1\n")
            (d / "p1" / "user.py").write_text("from .models import x\n")      # relative -> p1/models
            (d / "p2" / "user2.py").write_text("import models\n")            # script-dir -> p2/models
            (d / "top.py").write_text("import models\n")                      # ambiguous: 2 candidates, none local
            (d / "p1" / "__init__.py").write_text("")
            graph, amb = build_graph_ex(d)
            assert "p1/models" in graph and "p2/models" in graph, sorted(graph)   # NOT merged into one node
            assert "p1/__init__" not in graph
            assert graph["p1/user"] == {"p1/models"}, graph["p1/user"]
            assert graph["p2/user2"] == {"p2/models"}, graph["p2/user2"]
            assert graph["top"] == set() and amb == 1, (graph["top"], amb)

        def t_no_cycle_clean():
            d = tmp / "clean"
            d.mkdir()
            (d / "m1.py").write_text("import m2\n")
            (d / "m2.py").write_text("x = 1\n")
            assert analyze_layering(d)["cycles"] == []

        def t_report_writer():
            vault = tmp / "vault"
            vault.mkdir()
            assert not _skill_dir(vault).exists()
            out = write_report(vault, "solid-review", "body\n")
            assert out.exists() and "body" in out.read_text()

        def t_self_analysis_runs():
            assert isinstance(analyze_path(Path(__file__)), list)  # must not crash on this very file

        def t_json_stdout_is_pure():
            import subprocess
            f = tmp / "x.py"
            f.write_text("def f(x):\n    if x == 1: pass\n")
            d = tmp / "jd"
            d.mkdir(exist_ok=True)
            (d / "a.py").write_text("import b\n")
            (d / "b.py").write_text("x = 1\n")
            for argv in (["solid-review", "--path", str(f)], ["layering", "--path", str(d)]):
                r = subprocess.run([sys.executable, __file__, "--vault", str(tmp), *argv, "--json"],
                                   capture_output=True, text=True)
                assert r.returncode == 0, r.stderr
                json.loads(r.stdout)  # raises if any human-readable note leaked into stdout

        def t_adr():
            rec = ADRecord(id=_record_id("adr", "t"), title="Adopt SOLID heuristics", status="proposed")
            _save_json(_skill_dir(tmp / "v2") / "adrs.json", [rec.to_dict()])
            assert _load_json(_skill_dir(tmp / "v2") / "adrs.json")[0]["title"] == "Adopt SOLID heuristics"

        check("SRP: fat class flagged, slim class not", t_srp)
        check("OCP: 4+ branch chain on one name flagged; 3-branch / mixed not", t_ocp)
        check("LSP: narrowed / fewer / refused overrides flagged; compatible not", t_lsp)
        check("ISP: fat ABC flagged, small ABC not", t_isp)
        check("unparseable file -> parse finding, no crash", t_parse_error)
        check("layering: cycle, instability, SDP violation (and no false positive)", t_layering)
        check("layering: same-named modules in different dirs stay separate; relative/ambiguous imports", t_layering_same_stem)
        check("layering: acyclic graph reports no cycles", t_no_cycle_clean)
        check("--apply report writer creates a markdown file", t_report_writer)
        check("analysing this script itself does not crash", t_self_analysis_runs)
        check("--json stdout is pure JSON (no human notes leaked in)", t_json_stdout_is_pure)
        check("ADR record round-trip", t_adr)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{'=' * 50}\nResults: {passed}/{passed + failed} passed, {failed} failed")
    print("✅ ALL TESTS PASSED" if failed == 0 else "❌ SOME TESTS FAILED")
    return 0 if failed == 0 else 1


def main() -> int:
    args = parse_args()
    if args.test:
        return cmd_test()

    if not args.vault:
        print("Error: --vault required (not needed for --test)")
        return 1

    if not args.command:
        print("No command specified. Use: solid-review, layering, adr, stats, or --test.")
        return 1
    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command in {"solid-review", "layering"}:
        target = Path(args.path).expanduser()
        if not target.exists():
            print(f"Error: path not found: {target}")
            return 1
        if args.command == "solid-review":
            findings = analyze_path(target)
            body = json.dumps([f.to_dict() for f in findings], indent=2) + "\n" if args.json else render_solid(findings)
        else:
            if not target.is_dir():
                print("Error: layering needs a directory")
                return 1
            rep = analyze_layering(target)
            body = json.dumps(rep, indent=2) + "\n" if args.json else render_layering(rep)
        print(body, end="")
        note_to = sys.stderr if args.json else sys.stdout  # keep --json stdout machine-parseable
        if args.apply:
            print(f"report written: {write_report(vault, args.command, body)}", file=note_to)
        else:
            print("(dry-run: nothing written; add --apply to save a report in the vault)", file=note_to)
        return 0

    if args.command == "adr":
        path = _skill_dir(vault) / "adrs.json"
        if args.list:
            data = _load_json(path)
            print(f"ADR records ({len(data)}):")
            for r in data:
                print(f"  {r['id']}: {r['title']} — {r['status']}")
            return 0
        if args.add:
            if not args.title:
                print("--title is required for --add")
                return 1
            rec = ADRecord(id=_record_id("adr", args.title), title=args.title, status=args.status,
                           context=args.context or "", decision=args.decision or "",
                           consequences=args.consequences or "", alternatives=args.alternatives or "")
            if args.apply:
                _save_json(path, _load_json(path) + [rec.to_dict()])
            print(f"{'' if args.apply else '[DRY-RUN] '}ADR {rec.id}: {rec.title} — {rec.status}")
            return 0
        print("No action specified. Use --list or --add.")
        return 1

    if args.command == "stats":
        reports_dir = _skill_dir(vault) / "reports"
        reports = list(reports_dir.glob("*.md")) if reports_dir.exists() else []
        print(json.dumps({"reports": len(reports), "adrs": len(_load_json(_skill_dir(vault) / "adrs.json")),
                          "thresholds": {"srp_class_public_methods": SRP_CLASS_PUBLIC_METHODS,
                                         "srp_class_lines": SRP_CLASS_LINES, "srp_module_defs": SRP_MODULE_DEFS,
                                         "ocp_min_branches": OCP_MIN_BRANCHES, "isp_max_abstract": ISP_MAX_ABSTRACT,
                                         "sdp_min_gap": SDP_MIN_GAP}}, indent=2))
        return 0

    print("Unknown command.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
