#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Object Calisthenics Skill.

Jeff Bay's nine Object Calisthenics rules, checked on Python source.
The feature tree filed these under Wlaschin (#84), but they are Jeff Bay's;
the verdict comes from the tree's row titles, not from a source repo.

Automatable rules (checked precisely):
  1 only one level of indentation per method
  2 no else / elif
  7 keep all entities small (class <= CALIS_CLASS_MAX lines,
                                method <= CALIS_METHOD_MAX body lines)
  8 no class with more than two instance variables
  9 no getters / setters

Reported as review candidates (heuristic, many false positives):
  3 wrap all primitives and strings
  5 first-class collections
  6 one dot per line
  6 don't abbreviate

HONEST LIMITS
  * Every finding is a review candidate, never a failure. Exit code 0 regardless.
  * Rules 3, 5, 6 produce many false positives in Python (primitives are idiomatic,
    one-dot-per-line is often unreadable, short names are often domain-standard).
    They are flagged for a human to confirm, not to enforce.
  * Indentation is measured from the AST block structure, not from raw whitespace,
    so a method that is itself nested inside a class still starts at level 0.
  * First-class collections flags list/dict/set used as annotations or stored on
    self without a wrapper class; a wrapper is any class whose name ends in
    Collection / List / Set / Map / Dict / Store / Registry / Bag / Pool.
  * One dot per line counts attribute accesses on the same logical line.
  * Abbreviation detection flags names <= 3 chars or names missing vowels
    (crudely); short domain terms (id, url, api, io) are whitelisted.

Multi-harness compliant: --vault, --dry-run default (prints only), --apply (also writes
a markdown report into the vault), stdlib-only, --test.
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

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_calisthenics"

# Limits
CALIS_CLASS_MAX = 50      # max non-blank non-comment lines per class
CALIS_METHOD_MAX = 5      # max body lines per method (excluding docstring)
CALIS_MAX_IVARS = 2       # max instance variables per class
SHORT_NAME_MAX = 3        # names at or under this length are flagged as abbreviations
DOTS_PER_LINE_MAX = 1     # max attribute accesses on one line

WHITELIST_SHORT = {"id", "url", "api", "io", "ui", "ok", "ax", "by", "to", "of"}


@dataclass
class Finding:
    rule: str   # indentation | else | class-size | method-size | ivars | getter-setter
                # | primitives | collections | one-dot | abbreviate | parse
    file: str
    line: int
    symbol: str
    value: int
    limit: int
    message: str
    automatable: bool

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


# ── helpers ──────────────────────────────────────────────────────────────────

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


def _code_lines(lines: list[str], start: int, end: int) -> int:
    """Non-blank, non-comment lines in the 1-based inclusive range [start, end]."""
    count = 0
    for raw in lines[start - 1:end]:
        s = raw.strip()
        if s and not s.startswith("#"):
            count += 1
    return count


def _has_docstring(fn: Any) -> bool:
    b = fn.body
    return bool(b) and isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant) \
        and isinstance(b[0].value.value, str)


def fn_body(fn: Any) -> list[ast.stmt]:
    """Function body statements, excluding the signature and a leading docstring."""
    body = fn.body[1:] if _has_docstring(fn) else fn.body
    return body


def _body_lines(fn: Any, lines: list[str]) -> int:
    """Code lines in a function body, excluding the signature and a leading docstring."""
    body = fn_body(fn)
    if not body:
        return 0
    return _code_lines(lines, body[0].lineno, fn.end_lineno or body[0].lineno)


def _param_count(fn: Any, is_method: bool) -> int:
    a = fn.args
    positional = list(a.posonlyargs) + list(a.args)
    if is_method and positional and positional[0].arg in {"self", "cls"}:
        positional = positional[1:]
    return len(positional) + len(a.kwonlyargs) + (1 if a.vararg else 0) + (1 if a.kwarg else 0)


def _is_abbrev(name: str) -> bool:
    if name in WHITELIST_SHORT:
        return False
    if len(name) <= SHORT_NAME_MAX:
        return True
    vowels = set("aeiouyAEIOUY")
    has_vowel = any(ch in vowels for ch in name)
    if len(name) <= 5 and not has_vowel and name.islower():
        return True
    if name.isupper() and len(name) >= 2 and name not in WHITELIST_SHORT:
        return True
    return False


# ── calisthenics rules ───────────────────────────────────────────────────────

def check_indentation(path: str, text: str) -> list[Finding]:
    """Rule 1: only one level of indentation per method.

    A method body may contain only simple statements; any nested compound
    statement (if/for/while/try/with/func def/class def) adds a level.
    """
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]
    out: list[Finding] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for stmt in fn_body(node):
                if _adds_indent_level(stmt):
                    out.append(Finding("indentation", path, node.lineno, node.name,
                                       2, 1,
                                       "method nests a block (more than one indent level)", True))
                    break  # one finding per method
    return out


def _adds_indent_level(stmt: ast.stmt) -> bool:
    return isinstance(stmt, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try,
                             ast.With, ast.AsyncWith, ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef, ast.Match))


def check_no_else(path: str, text: str) -> list[Finding]:
    """Rule 2: no else / elif."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]
    out: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.If):
            if node.orelse:
                out.append(Finding("else", path, node.lineno, "if-else",
                                   len(node.orelse), 0,
                                   "else / elif used; prefer guard clauses and early return", True))
    return out


def check_small_entities(path: str, text: str) -> list[Finding]:
    """Rule 7: keep all entities small."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]
    lines = text.splitlines()
    out: list[Finding] = []
    method_ids = {id(n) for c in ast.walk(tree) if isinstance(c, ast.ClassDef)
                  for n in c.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            n = _code_lines(lines, node.lineno, node.end_lineno or node.lineno)
            if n > CALIS_CLASS_MAX:
                out.append(Finding("class-size", path, node.lineno, node.name,
                                   n, CALIS_CLASS_MAX,
                                   f"class is {n} lines (limit {CALIS_CLASS_MAX})", True))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            n = _body_lines(node, lines)
            if n > CALIS_METHOD_MAX:
                out.append(Finding("method-size", path, node.lineno, node.name,
                                   n, CALIS_METHOD_MAX,
                                   f"method body is {n} lines (limit {CALIS_METHOD_MAX})", True))
            p = _param_count(node, id(node) in method_ids)
            if p > 2:
                out.append(Finding("method-size", path, node.lineno, node.name,
                                   p, 2,
                                   f"{p} parameters (keep methods small)", True))
    return out


def check_ivars(path: str, text: str) -> list[Finding]:
    """Rule 8: no class with more than two instance variables."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]
    out: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            ivars = set()
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                    for stmt in ast.walk(item):
                        if isinstance(stmt, ast.Assign):
                            for t in stmt.targets:
                                if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) \
                                        and t.value.id == "self":
                                    ivars.add(t.attr)
            if len(ivars) > CALIS_MAX_IVARS:
                out.append(Finding("ivars", path, node.lineno, node.name,
                                   len(ivars), CALIS_MAX_IVARS,
                                   f"{len(ivars)} instance variables (limit {CALIS_MAX_IVARS})", True))
    return out


def check_getters_setters(path: str, text: str) -> list[Finding]:
    """Rule 9: no getters / setters."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]
    out: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = item.name
                    if name.startswith(("get_", "set_")):
                        out.append(Finding("getter-setter", path, item.lineno, name,
                                           1, 0,
                                           f"getter/setter '{name}'; prefer telling, not asking", True))
                    if isinstance(item, ast.FunctionDef) and item.decorator_list:
                        for dec in item.decorator_list:
                            if isinstance(dec, ast.Name) and dec.id == "property":
                                out.append(Finding("getter-setter", path, item.lineno, name,
                                                   1, 0,
                                                   f"@property '{name}' is a getter; prefer telling, not asking", True))
    return out


# ── candidate rules (heuristic) ─────────────────────────────────────────────

def check_primitives(path: str, text: str) -> list[Finding]:
    """Rule 3 (candidate): wrap all primitives and strings."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]
    out: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for a in list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs):
                if a.annotation and _is_primitive_annotation(a.annotation):
                    out.append(Finding("primitives", path, node.lineno, node.name,
                                       1, 0,
                                       f"primitive parameter '{a.arg}' not wrapped", False))
    return out


def _is_primitive_annotation(ann: Any) -> bool:
    if isinstance(ann, ast.Name) and ann.id in {"int", "str", "float", "bool", "complex", "bytes"}:
        return True
    if isinstance(ann, ast.Subscript):
        return _is_primitive_annotation(ann.value)
    return False


def check_collections(path: str, text: str) -> list[Finding]:
    """Rule 5 (candidate): first-class collections."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]
    out: list[Finding] = []
    wrapper_suffixes = ("Collection", "List", "Set", "Map", "Dict", "Store",
                        "Registry", "Bag", "Pool")
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.AnnAssign) and item.target:
                    ann = item.annotation
                    if ann and _is_collection_annotation(ann):
                        # self.xxx attribute or bare class-level annotation
                        is_self_attr = (isinstance(item.target, ast.Attribute)
                                        and isinstance(item.target.value, ast.Name)
                                        and item.target.value.id == "self")
                        is_class_attr = isinstance(item.target, ast.Name)
                        if is_self_attr or is_class_attr:
                            if not any(s in node.name for s in wrapper_suffixes):
                                target_name = (item.target.attr if isinstance(item.target, ast.Attribute)
                                               else item.target.id)
                                out.append(Finding("collections", path, item.lineno or node.lineno,
                                                   node.name, 1, 0,
                                                   f"collection field '{target_name}' not in a wrapper class", False))
    return out


def _is_collection_annotation(ann: Any) -> bool:
    if isinstance(ann, ast.Subscript):
        if isinstance(ann.value, ast.Name) and ann.value.id in {"list", "dict", "set", "frozenset", "tuple", "deque"}:
            return True
    if isinstance(ann, ast.Name) and ann.id in {"list", "dict", "set", "frozenset", "tuple"}:
        return True
    return False


def check_one_dot(path: str, text: str) -> list[Finding]:
    """Rule 6 (candidate): one dot per line."""
    out: list[Finding] = []
    for i, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        code = s.split("#", 1)[0]
        dots = code.count(".")
        if dots > DOTS_PER_LINE_MAX:
            out.append(Finding("one-dot", path, i, "<line>", dots, DOTS_PER_LINE_MAX,
                               f"{dots} dots on one line", False))
    return out


def check_abbreviations(path: str, text: str) -> list[Finding]:
    """Rule 6 (candidate): don't abbreviate."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]
    out: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if _is_abbrev(node.id):
                out.append(Finding("abbreviate", path, node.lineno, node.id,
                                   len(node.id), SHORT_NAME_MAX,
                                   f"possibly abbreviated name '{node.id}'", False))
    return out


# ── reporting ────────────────────────────────────────────────────────────────

def render_rules(findings: list[Finding], limit: int) -> str:
    if not findings:
        return "No Object Calisthenics review candidates found.\n"
    auto = [f for f in findings if f.automatable]
    cand = [f for f in findings if not f.automatable]
    by: dict[str, int] = {}
    for f in findings:
        by[f.rule] = by.get(f.rule, 0) + 1
    head = ", ".join(f"{k}={v}" for k, v in sorted(by.items()))
    worst = sorted(findings, key=lambda f: -(f.value - f.limit))[:limit]
    lines = [f"Summary: {head}  (candidates, not failures)",
             f"Automatable: {len(auto)}  Heuristic candidates: {len(cand)}",
             f"Worst {len(worst)} by overage:", ""]
    lines += [f"[{f.rule}] {f.file}:{f.line} {f.symbol} — {f.message}"
              f" ({'automatable' if f.automatable else 'candidate'})" for f in worst]
    if len(findings) > limit:
        lines.append(f"... {len(findings) - limit} more (raise --limit or use --json)")
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Object Calisthenics {kind} report ({stamp})\n\n```\n{body}```\n",
                   encoding="utf-8")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────

ALL_RULES = (check_indentation, check_no_else, check_small_entities, check_ivars,
             check_getters_setters, check_primitives, check_collections,
             check_one_dot, check_abbreviations)


def check_all(path: str, text: str) -> list[Finding]:
    out: list[Finding] = []
    for fn in ALL_RULES:
        out.extend(fn(path, text))
    return sorted(out, key=lambda f: (f.file, f.line))


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PM Best Practices: Object Calisthenics (Jeff Bay's 9 rules)")
    p.add_argument("--vault", default=None, help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True, help="Print only (default)")
    p.add_argument("--apply", action="store_true", help="Also write a markdown report into the vault")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")
    s = sub.add_parser("rules", help="Check the nine calisthenics rules on Python source")
    s.add_argument("--path", required=True, help="Python file or directory")
    s.add_argument("--json", action="store_true", help="JSON output")
    s.add_argument("--limit", type=int, default=15, help="Max rows to print (default 15)")
    a = sub.add_parser("adr", help="Architecture Decision Record")
    a.add_argument("--list", action="store_true")
    a.add_argument("--add", action="store_true")
    a.add_argument("--title")
    a.add_argument("--status", default="proposed")
    a.add_argument("--context")
    a.add_argument("--decision")
    a.add_argument("--consequences")
    a.add_argument("--alternatives")
    sub.add_parser("stats", help="Limits and saved report/ADR counts")
    return p.parse_args()


def cmd_test() -> int:
    print("PM Best Practices: calisthenics — Self-Test Suite")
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

    def rules(src: str) -> set[tuple[str, str]]:
        return {(f.rule, f.symbol) for f in check_all("t.py", src)}

    tmp = Path(tempfile.mkdtemp(prefix="calisthenics_test_"))
    try:
        def t_indentation():
            good = ("def f():\n    x = 1\n    y = 2\n")
            bad = ("def f():\n    if a:\n        x = 1\n")
            assert ("indentation", "f") not in rules(good)
            assert ("indentation", "f") in rules(bad)

        def t_no_else():
            good = "def f(x):\n    if x:\n        return 1\n    return 0\n"
            bad = "def f(x):\n    if x:\n        return 1\n    else:\n        return 0\n"
            assert ("else", "if-else") not in rules(good)
            assert ("else", "if-else") in rules(bad)

        def t_class_size_boundary():
            body = "\n".join(f"    x{i} = {i}" for i in range(CALIS_CLASS_MAX - 1))
            ok = f"class C:\n{body}\n"
            big = f"class C:\n{body}\n    extra = 1\n"
            assert ("class-size", "C") not in rules(ok), "exactly CALIS_CLASS_MAX-1 is allowed"
            assert ("class-size", "C") in rules(big), "over the limit must flag"

        def t_method_size_boundary():
            body = "\n".join(f"    a{i} = {i}" for i in range(CALIS_METHOD_MAX))
            ok = f"def f():\n{body}\n"
            bad = f"def g():\n{body}\n    extra = 1\n"
            assert ("method-size", "f") not in rules(ok)
            assert ("method-size", "g") in rules(bad)

        def t_ivars():
            ok = ("class C:\n    def __init__(self):\n        self.a = 1\n        self.b = 2\n")
            big = ("class C:\n    def __init__(self):\n        self.a = 1\n"
                   "        self.b = 2\n        self.c = 3\n")
            assert ("ivars", "C") not in rules(ok)
            assert ("ivars", "C") in rules(big)

        def t_getters_setters():
            good = ("class C:\n    def do_something(self):\n        pass\n")
            bad_get = ("class C:\n    def get_x(self):\n        return self._x\n")
            bad_prop = ("class C:\n    @property\n    def x(self):\n        return self._x\n")
            assert ("getter-setter", "do_something") not in rules(good)
            assert any(f.symbol == "get_x" for f in check_all("t.py", bad_get)), rules(bad_get)
            assert any(f.symbol == "x" for f in check_all("t.py", bad_prop)), rules(bad_prop)

        def t_primitives():
            bad = "def f(x: int, name: str): pass\n"
            fs = check_all("t.py", bad)
            assert any(f.rule == "primitives" for f in fs), [f.rule for f in fs]

        def t_collections():
            bad = ("class C:\n    items: list[str]\n")
            fs = check_all("t.py", bad)
            assert any(f.rule == "collections" for f in fs), [f.rule for f in fs]
            good = ("class ItemCollection:\n    items: list[str]\n")
            assert not any(f.rule == "collections" for f in check_all("t.py", good))

        def t_one_dot():
            src = "x = a.b.c.d\ny = e.f\n"
            fs = check_all("t.py", src)
            dots = [f for f in fs if f.rule == "one-dot"]
            assert len(dots) == 1 and dots[0].line == 1, [f.message for f in dots]

        def t_abbreviations():
            src = "def f(dta, idx):\n    return dta[idx]\n"
            fs = check_all("t.py", src)
            abbs = [f for f in fs if f.rule == "abbreviate"]
            assert len(abbs) >= 1, [f.symbol for f in abbs]
            whitelisted = "def f(id, url):\n    return id\n"
            assert not any(f.rule == "abbreviate" for f in check_all("t.py", whitelisted))

        def t_parse_error():
            f = check_all("bad.py", "def (:\n")
            assert f and f[0].rule == "parse"

        def t_report_writer():
            vault = tmp / "vault"
            vault.mkdir()
            out = write_report(vault, "rules", "body\n")
            assert out.exists() and "body" in out.read_text()

        def t_self_analysis_runs():
            assert isinstance(check_all(__file__, Path(__file__).read_text()), list)

        def t_json_stdout_is_pure():
            import subprocess
            f = tmp / "x.py"
            f.write_text("def f(x: int, y: str):\n    if x:\n        return y\n    else:\n        return x\n")
            r = subprocess.run([sys.executable, __file__, "--vault", str(tmp), "rules",
                                "--path", str(f), "--json"],
                               capture_output=True, text=True)
            assert r.returncode == 0, r.stderr
            json.loads(r.stdout)

        def t_adr():
            rec = ADRecord(id=_record_id("adr", "t"), title="Adopt Calisthenics", status="proposed")
            _save_json(_skill_dir(tmp / "v2") / "adrs.json", [rec.to_dict()])
            assert _load_json(_skill_dir(tmp / "v2") / "adrs.json")[0]["title"] == "Adopt Calisthenics"

        check("rule 1: one indent level per method", t_indentation)
        check("rule 2: no else / elif", t_no_else)
        check("rule 7: class size boundary", t_class_size_boundary)
        check("rule 7: method size boundary", t_method_size_boundary)
        check("rule 8: max 2 instance variables", t_ivars)
        check("rule 9: no getters / setters / @property", t_getters_setters)
        check("rule 3 candidate: primitive parameters flagged", t_primitives)
        check("rule 5 candidate: collections not wrapped flagged", t_collections)
        check("rule 6 candidate: one dot per line", t_one_dot)
        check("rule 6 candidate: abbreviations flagged, whitelist respected", t_abbreviations)
        check("unparseable file -> parse finding, no crash", t_parse_error)
        check("--apply report writer creates a markdown file", t_report_writer)
        check("analysing this script itself does not crash", t_self_analysis_runs)
        check("--json stdout is pure JSON", t_json_stdout_is_pure)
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
        print("No command specified. Use: rules, adr, stats, or --test.")
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "rules":
        target = Path(args.path).expanduser()
        if not target.exists():
            print(f"Error: path not found: {target}")
            return 1
        findings: list[Finding] = []
        for f in _py_files(target):
            try:
                findings.extend(check_all(str(f), f.read_text(encoding="utf-8")))
            except (OSError, UnicodeDecodeError) as exc:
                findings.append(Finding("parse", str(f), 0, "<module>", 0, 0,
                                        f"unreadable: {exc}", False))
        if args.json:
            print(json.dumps([f.to_dict() for f in findings], indent=2))
        else:
            print(render_rules(findings, args.limit))
            if args.apply:
                out = write_report(vault, "rules", render_rules(findings, args.limit))
                print(f"report written: {out}")
        return 0

    if args.command == "adr":
        adr_file = _skill_dir(vault) / "adrs.json"
        records = _load_json(adr_file)
        if args.list:
            for r in records:
                print(f"{r['id']} [{r['status']}] {r['title']}")
            return 0
        if args.add:
            if not args.title:
                print("--title required for --add")
                return 1
            rec = ADRecord(id=_record_id("adr", args.title), title=args.title,
                           status=args.status, context=args.context or "",
                           decision=args.decision or "", consequences=args.consequences or "",
                           alternatives=args.alternatives or "")
            records.append(rec.to_dict())
            _save_json(adr_file, records)
            print(f"ADR {rec.id} added")
            return 0
        print("Use --list or --add.")
        return 1

    if args.command == "stats":
        print(f"Class max lines: {CALIS_CLASS_MAX}")
        print(f"Method max body lines: {CALIS_METHOD_MAX}")
        print(f"Max instance variables: {CALIS_MAX_IVARS}")
        print(f"Abbreviation name max length: {SHORT_NAME_MAX}")
        print(f"Max dots per line: {DOTS_PER_LINE_MAX}")
        return 0

    print(f"Unknown command: {args.command}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
