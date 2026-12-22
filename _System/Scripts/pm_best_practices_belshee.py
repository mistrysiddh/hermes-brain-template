#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Arlo Belshee Skill.

Discussion #40, Belshee row (Tom's description: "zero-test AST micro-refactoring and progressive naming").
Python `ast` analyser. DETECT AND PROPOSE ONLY: this tool NEVER modifies source files.

  names        naming-quality candidates (his "Naming as a Process" starts from "missing / nonsense"
               and climbs toward honest, complete, intention-revealing names):
                 placeholder-name   data, info, tmp, foo, obj, ...
                 generic-name       Manager / Helper / Util / Utils / Misc / Common / Processor in a class
                                    or function name; utils/helpers/common/misc module names
                 short-name         single lowercase letter for a parameter or local (loop/comprehension/
                                    lambda targets and `_` are exempt)
                 numbered-name      foo2 when foo also exists in the same file
                 misleading-name    is_/has_ that returns no value or is annotated non-bool;
                                    get_ that never returns a value
                 compound-name      `_and_` / `_or_` in a function name (maybe two jobs)
  proposals    micro-refactoring CANDIDATES, never applied:
                 extract-method     long function with several explanatory comments (each is a name
                                    waiting to be extracted)
                 inline-variable    `x = expr` immediately followed by `return x`, x used nowhere else
  rename-plan  for --old NAME --new NAME: every AST site a rename would touch, text-only mentions an AST
               rename would miss (strings, comments, docs), and name collisions. Lists, never edits.
  adr, stats

Findings are review CANDIDATES, never verdicts; the exit code is 0 (invalid arguments exit 1).

HONEST LIMITS
  * "Zero-test" refactoring means making changes safe without a test suite. THIS TOOL DOES NOT PROVE
    ANY CHANGE SAFE and therefore never makes one. rename-plan is a checklist, not a refactoring engine.
  * Attribute names cannot be resolved to a class without type inference: `x.get` may be a different
    `get`. rename-plan reports attribute sites separately for exactly that reason.
  * Whether a name is GOOD is judgement. The word lists are English and my choice; a domain may
    legitimately have a `Manager`. Belshee's seven-step naming ladder itself is not mechanically checkable.
  * Dynamic access (getattr, strings, serialisation keys, reflection) is invisible to rename-plan except
    as text-only mentions.
  * Python only; no cross-file import resolution.

Multi-harness compliant: --vault, --dry-run default, --apply, stdlib-only, --test.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import keyword
import re
import shutil
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_belshee"
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "build", "dist", ".tox"}
PLACEHOLDERS = {"data", "info", "tmp", "temp", "foo", "bar", "baz", "stuff", "thing", "things", "obj", "var",
                "ret", "retval", "blah", "dummy", "misc"}
GENERIC_PARTS = {"manager", "helper", "helpers", "util", "utils", "utility", "misc", "common", "processor"}
GENERIC_MODULES = {"utils", "util", "helpers", "helper", "common", "misc", "stuff"}
IGNORED_COMMENT = re.compile(r"#\s*(noqa|type:|pragma|pylint|fmt:|todo|fixme|mypy|ruff|isort|!|-\*-)", re.I)
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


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


def _skill_dir(vault: Path) -> Path:
    return vault / SKILL_DIR


def _load_json(path: Path) -> list[dict[str, Any]]:
    try:
        d = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        return d if isinstance(d, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def collect(root: Path, include_tests: bool) -> list[Path]:
    files = [root] if root.is_file() else sorted(root.rglob("*.py"))
    out = []
    for f in files:
        parts = set(f.relative_to(root).parts) if root.is_dir() else set()
        if parts & SKIP_DIRS:
            continue
        if not include_tests and (("tests" in parts) or ("test" in parts) or f.stem in {"tests", "test", "conftest"}
                                  or f.name.startswith("test_") or f.name.endswith("_test.py")):
            continue
        out.append(f)
    return out


def parse(path: Path) -> tuple[ast.Module | None, str]:
    try:
        src = path.read_text(encoding="utf-8")
        return ast.parse(src), src
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
        return None, ""


def rel(f: Path, root: Path) -> str:
    return f.relative_to(root).as_posix() if root.is_dir() else f.name


def words(name: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return [w.lower() for w in spaced.split("_") if w]


def _own(fn: ast.AST):
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        yield n
        stack.extend(ast.iter_child_nodes(n))


def _is_stub(fn: ast.AST) -> bool:
    body = [s for s in fn.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    return not body or all(isinstance(s, (ast.Pass, ast.Raise)) or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
                           for s in body)


def returns_value(fn: ast.AST) -> bool:
    return any(isinstance(n, ast.Return) and n.value is not None and not (isinstance(n.value, ast.Constant) and n.value.value is None)
               for n in _own(fn)) or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in _own(fn))


def analyse_names(files: list[Path], root: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in files:
        tree, _ = parse(f)
        if tree is None:
            continue
        r = rel(f, root)

        def add(rule: str, line: int, name: str, msg: str) -> None:
            out.append({"rule": rule, "path": r, "line": line, "name": name, "message": msg})

        if f.stem in GENERIC_MODULES:
            add("generic-name", 1, f.stem, "module name says nothing about what it contains; what is it really for?")
        all_names: set[str] = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                all_names.add(n.name)
            elif isinstance(n, ast.Name):
                all_names.add(n.id)
            elif isinstance(n, ast.arg):
                all_names.add(n.arg)
        reported_numbered: set[tuple[str, int]] = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if GENERIC_PARTS & set(words(n.name)):
                    add("generic-name", n.lineno, n.name, "generic word in the name; what does it actually do, in domain terms?")
                if isinstance(n, ast.ClassDef):
                    continue
                if "and" in words(n.name)[1:-1] or "or" in words(n.name)[1:-1]:
                    add("compound-name", n.lineno, n.name, "name joins two actions; two responsibilities, or an honest complete name?")
                first = words(n.name)[0] if words(n.name) else ""
                ann = ast.unparse(n.returns) if n.returns is not None else ""
                if first in {"is", "has"} and not n.name.startswith("__"):
                    if (ann and "bool" not in ann) or (not ann and not returns_value(n) and not _is_stub(n)):
                        add("misleading-name", n.lineno, n.name, f"`{first}_` suggests a yes/no answer but "
                            + ("the return type is " + ann if ann and "bool" not in ann else "it returns no value"))
                elif first == "get" and not _is_stub(n) and not returns_value(n):
                    add("misleading-name", n.lineno, n.name, "`get_` suggests it returns something, but it never returns a value")
                params = [p for p in n.args.posonlyargs + n.args.args + n.args.kwonlyargs]
                for p in params:
                    if p.arg not in ("self", "cls", "_"):
                        _check_var(p.arg, p.lineno, add)
                for st in _own(n):
                    if isinstance(st, ast.Name) and isinstance(st.ctx, ast.Store):
                        if _in_loop_target(n, st):
                            continue
                        _check_var(st.id, st.lineno, add)
            if isinstance(n, (ast.Name, ast.arg, ast.FunctionDef, ast.AsyncFunctionDef)):
                nm = n.id if isinstance(n, ast.Name) else (n.arg if isinstance(n, ast.arg) else n.name)
                m = re.fullmatch(r"([A-Za-z_][A-Za-z_]*[A-Za-z])(\d{1,2})", nm)
                if m and m.group(1) in all_names and len(m.group(1)) >= 3 and (nm, n.lineno) not in reported_numbered:
                    reported_numbered.add((nm, n.lineno))
                    add("numbered-name", n.lineno, nm, f"`{m.group(1)}` also exists in this file; what distinguishes `{nm}` from it?")
    seen: dict[tuple, dict[str, Any]] = {}
    for x in out:
        once = x["rule"] in {"placeholder-name", "short-name", "numbered-name"}
        k = (x["rule"], x["path"], x["name"]) if once else (x["rule"], x["path"], x["line"], x["name"])
        if k in seen:
            seen[k]["uses"] = seen[k].get("uses", 1) + 1
        else:
            seen[k] = dict(x)
    uniq = []
    for x in seen.values():
        if x.get("uses", 1) > 1:
            x["message"] += f" (used on {x['uses']} lines; first shown)"
        uniq.append(x)
    return sorted(uniq, key=lambda x: (x["rule"], x["path"], x["line"]))


def _check_var(name: str, line: int, add) -> None:
    if name in PLACEHOLDERS:
        add("placeholder-name", line, name, "placeholder; what is it, specifically?")
    elif len(name) == 1 and name.islower():
        add("short-name", line, name, "single-letter name outside a loop/comprehension/lambda")


def _in_loop_target(fn: ast.AST, name_node: ast.Name) -> bool:
    for n in _own(fn):
        if isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)):
            if any(x is name_node for x in ast.walk(n.target)):
                return True
        if isinstance(n, (ast.With, ast.AsyncWith)):
            for item in n.items:
                if item.optional_vars is not None and any(x is name_node for x in ast.walk(item.optional_vars)):
                    return True
        if isinstance(n, ast.ExceptHandler) and n.name == name_node.id:
            return True
    return False


def analyse_proposals(files: list[Path], root: Path, min_lines: int, min_comments: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in files:
        tree, src = parse(f)
        if tree is None:
            continue
        lines = src.splitlines()
        r = rel(f, root)
        for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            end = fn.end_lineno or fn.lineno
            size = end - fn.lineno + 1
            if size >= min_lines:
                body_start = fn.body[0].lineno if fn.body else fn.lineno
                cm = [(i + 1, lines[i].strip()) for i in range(body_start - 1, min(end, len(lines)))
                      if lines[i].strip().startswith("#") and not IGNORED_COMMENT.match(lines[i].strip())]
                cm = [c for c in cm if len(c[1].lstrip("# ")) >= 8]
                if len(cm) >= min_comments:
                    out.append({"rule": "extract-method", "path": r, "line": fn.lineno, "name": fn.name,
                                "message": f"{len(cm)} explanatory comments in a {size}-line function; each block may want to be a "
                                           f"named function. First: line {cm[0][0]} “{cm[0][1][:60]}”"})
            body = fn.body
            for a, b in zip(body, body[1:]):
                if (isinstance(a, ast.Assign) and len(a.targets) == 1 and isinstance(a.targets[0], ast.Name)
                        and isinstance(b, ast.Return) and isinstance(b.value, ast.Name) and b.value.id == a.targets[0].id):
                    nm = a.targets[0].id
                    uses = sum(1 for n in _own(fn) if isinstance(n, ast.Name) and n.id == nm)
                    if uses == 2:  # one store + the return
                        out.append({"rule": "inline-variable", "path": r, "line": a.lineno, "name": nm,
                                    "message": f"`{nm} = ...` immediately returned; return the expression directly, "
                                               "unless the name explains something"})
    return sorted(out, key=lambda x: (x["rule"], x["path"], x["line"]))


def rename_plan(files: list[Path], root: Path, old: str, new: str) -> dict[str, Any]:
    if not IDENT.match(old) or not IDENT.match(new) or keyword.iskeyword(new):
        return {"error": f"--old/--new must be valid identifiers and --new must not be a keyword (got {old!r} -> {new!r})"}
    if old == new:
        return {"error": "--old and --new are identical"}
    wb = re.compile(rf"\b{re.escape(old)}\b")
    sites: list[dict[str, Any]] = []
    attrs: list[dict[str, Any]] = []
    text_only: list[dict[str, Any]] = []
    collisions: list[dict[str, Any]] = []
    for f in files:
        tree, src = parse(f)
        if tree is None:
            continue
        r = rel(f, root)
        site_lines: set[int] = set()
        for n in ast.walk(tree):
            kind = None
            if isinstance(n, ast.Name) and n.id == old:
                kind = "name"
            elif isinstance(n, ast.arg) and n.arg == old:
                kind = "parameter"
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == old:
                kind = "function"
            elif isinstance(n, ast.ClassDef) and n.name == old:
                kind = "class"
            elif isinstance(n, ast.keyword) and n.arg == old:
                kind = "keyword-argument"
            elif isinstance(n, ast.alias) and (n.name == old or n.asname == old):
                kind = "import"
            elif isinstance(n, (ast.Global, ast.Nonlocal)) and old in n.names:
                kind = "global/nonlocal"
            elif isinstance(n, ast.Attribute) and n.attr == old:
                attrs.append({"path": r, "line": n.lineno, "kind": "attribute"})
                site_lines.add(n.lineno)
                continue
            if kind:
                ln = getattr(n, "lineno", 0)
                sites.append({"path": r, "line": ln, "kind": kind})
                site_lines.add(ln)
        for i, line in enumerate(src.splitlines(), 1):
            if i not in site_lines and wb.search(line):
                text_only.append({"path": r, "line": i, "text": line.strip()[:90]})
        ids = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)} \
            | {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))} \
            | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        if new in ids:
            collisions.append({"path": r, "message": f"`{new}` already exists in this file"})
    return {"old": old, "new": new, "sites": sites, "attribute_sites": attrs, "text_only_mentions": text_only,
            "collisions": collisions, "files_scanned": len(files)}


def render_rows(rows: list[dict[str, Any]], title: str, top: int) -> str:
    if not rows:
        return f"{title}: no review candidates found.\n"
    lines = [f"{title}: {len(rows)} review candidate(s) (guidelines, not failures; nothing is modified)", ""]
    lines += [f"[{r['rule']}] {r['path']}:{r['line']} {r['name']} — {r['message']}" for r in rows[:top]]
    if len(rows) > top:
        lines.append(f"... {len(rows) - top} more (raise --top or use --json)")
    return "\n".join(lines) + "\n"


def render_plan(p: dict[str, Any], top: int) -> str:
    if "error" in p:
        return f"Error: {p['error']}\n"
    lines = [f"Rename plan {p['old']} -> {p['new']} ({p['files_scanned']} files). NOTHING IS CHANGED; this is a checklist.", ""]
    lines.append(f"Definite AST sites: {len(p['sites'])}")
    lines += [f"  {s['path']}:{s['line']} ({s['kind']})" for s in p["sites"][:top]]
    lines.append(f"Attribute sites (receiver type unknown; may be an unrelated `{p['old']}`): {len(p['attribute_sites'])}")
    lines += [f"  {s['path']}:{s['line']}" for s in p["attribute_sites"][:top]]
    lines.append(f"Text-only mentions an AST rename would MISS (strings, comments, docs): {len(p['text_only_mentions'])}")
    lines += [f"  {s['path']}:{s['line']}  {s['text']}" for s in p["text_only_mentions"][:top]]
    if p["collisions"]:
        lines.append("COLLISIONS: the new name is already used:")
        lines += [f"  {c['path']}: {c['message']}" for c in p["collisions"]]
    else:
        lines.append("No collision: the new name is not used in the scanned files.")
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Belshee {kind} report ({stamp})\n\n```\n{body}```\n", encoding="utf-8")
    return out


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PM Best Practices: Arlo Belshee (naming; detect and propose only)")
    p.add_argument("--vault", required=True)
    p.add_argument("--dry-run", action="store_true", default=True)
    p.add_argument("--apply", action="store_true", help="Save a report in the vault (never edits source files)")
    p.add_argument("--test", action="store_true")
    sub = p.add_subparsers(dest="command")
    for name in ("names", "proposals", "rename-plan"):
        s = sub.add_parser(name)
        s.add_argument("--path", required=True)
        s.add_argument("--include-tests", action="store_true")
        s.add_argument("--top", type=int, default=20)
        s.add_argument("--json", action="store_true")
        if name == "proposals":
            s.add_argument("--min-lines", type=int, default=15)
            s.add_argument("--min-comments", type=int, default=2)
        if name == "rename-plan":
            s.add_argument("--old", required=True)
            s.add_argument("--new", required=True)
    a = sub.add_parser("adr")
    a.add_argument("--list", action="store_true")
    a.add_argument("--add", action="store_true")
    a.add_argument("--title")
    a.add_argument("--status", default="proposed")
    a.add_argument("--context")
    a.add_argument("--decision")
    a.add_argument("--consequences")
    a.add_argument("--alternatives")
    sub.add_parser("stats")
    return p.parse_args()


def cmd_test() -> int:
    print("PM Best Practices: belshee — Self-Test Suite")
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

    tmp = Path(tempfile.mkdtemp(prefix="belshee_test_"))

    def tree(files: dict[str, str]) -> Path:
        d = Path(tempfile.mkdtemp(dir=tmp))
        for n, s in files.items():
            (d / n).parent.mkdir(parents=True, exist_ok=True)
            (d / n).write_text(s)
        return d

    def nm(src: str, fname: str = "m.py"):
        d = tree({fname: src})
        return {(r["rule"], r["name"]) for r in analyse_names(collect(d, False), d)}

    try:
        def t_placeholder_short():
            got = nm("def f(data, x, n_items):\n    tmp = 1\n    q = 2\n    for i in range(3):\n        pass\n"
                     "    ys = [k for k in range(3)]\n    with open('f') as fh:\n        pass\n"
                     "    try:\n        pass\n    except OSError as e:\n        pass\n    return lambda z: z\n")
            assert ("placeholder-name", "data") in got and ("placeholder-name", "tmp") in got, got
            assert ("short-name", "x") in got and ("short-name", "q") in got, got
            assert not any(n in {"i", "k", "fh", "e", "z"} for _, n in got), f"loop/comprehension/with/except/lambda targets exempt: {got}"

        def t_generic():
            got = nm("class UserManager: pass\ndef parse_helper(): pass\nclass Order: pass\nclass TimeUtils: pass\n")
            assert {n for r, n in got if r == "generic-name"} == {"UserManager", "parse_helper", "TimeUtils"}, got
            assert ("generic-name", "utils") in nm("x = 1\n", "utils.py")
            assert not any(r == "generic-name" for r, _ in nm("x = 1\n", "orders.py"))

        def t_numbered():
            got = nm("def run(config, config2):\n    return config, config2\ndef lonely(sha256):\n    return sha256\n")
            assert ("numbered-name", "config2") in got and not any(n == "sha256" for _, n in got), got

        def t_misleading():
            got = nm("def is_ready():\n    print(1)\n"
                     "def is_ok() -> str:\n    return 'x'\n"
                     "def is_fine() -> bool:\n    return True\n"
                     "def get_total():\n    print(1)\n"
                     "def get_ok():\n    return 1\n"
                     "def get_abstract():\n    raise NotImplementedError\n"
                     "def has_stub():\n    pass\n")
            mis = {n for r, n in got if r == "misleading-name"}
            assert mis == {"is_ready", "is_ok", "get_total"}, mis

        def t_compound():
            got = nm("def read_and_parse(): pass\ndef read(): pass\ndef and_then(): pass\ndef save_or_update(): pass\n")
            assert {n for r, n in got if r == "compound-name"} == {"read_and_parse", "save_or_update"}, got

        def t_proposals():
            comments = "".join(f"    # step {i}: do the thing number {i}\n    a{i} = {i}\n" for i in range(8))
            src = "def big():\n" + comments + "    return a0\n" \
                  "def small():\n    # step one does something\n    # step two does more things\n    return 1\n" \
                  "def inl():\n    value = compute()\n    return value\n" \
                  "def keep():\n    value = compute()\n    print(value)\n    return value\n" \
                  "def pragma():\n" + "    # noqa: this is ignored text\n" * 3 + "    x = 1\n" * 12 + "    return x\n"
            d = tree({"m.py": src})
            rows = analyse_proposals(collect(d, False), d, 15, 2)
            got = {(r["rule"], r["name"]) for r in rows}
            assert ("extract-method", "big") in got, got
            assert ("extract-method", "small") not in got, "short functions are not proposed"
            assert not any(n == "pragma" for _, n in got), "noqa/pragma comments do not count"
            assert ("inline-variable", "value") in got and sum(1 for r, n in got if r == "inline-variable") == 1, got

        def t_rename_plan():
            d = tree({"a.py": "def calc(total):\n    # total is in cents\n    return total + 1\nx = calc(total=1)\n"
                              "s = 'total'\nclass C:\n    def m(self):\n        return self.total\n",
                      "b.py": "from a import calc\nsum_all = 0\n"})
            p = rename_plan(collect(d, False), d, "total", "amount")
            kinds = sorted(s["kind"] for s in p["sites"])
            assert kinds == ["keyword-argument", "name", "parameter"], kinds
            assert len(p["attribute_sites"]) == 1, p["attribute_sites"]
            assert {t["line"] for t in p["text_only_mentions"]} == {2, 5}, p["text_only_mentions"]
            assert p["collisions"] == []
            col = rename_plan(collect(d, False), d, "total", "sum_all")
            assert [c["path"] for c in col["collisions"]] == ["b.py"], col["collisions"]
            for bad in (("1x", "y"), ("x", "class"), ("x", "x")):
                assert "error" in rename_plan(collect(d, False), d, *bad), bad

        def t_never_modifies():
            src = "def f(data):\n    # first explain\n    # second explain\n" + "    pass\n" * 14
            d = tree({"m.py": src})
            before = (d / "m.py").read_text()
            analyse_names(collect(d, False), d)
            analyse_proposals(collect(d, False), d, 5, 1)
            rename_plan(collect(d, False), d, "data", "payload")
            assert (d / "m.py").read_text() == before

        def t_tests_syntax():
            d = tree({"tests/test_x.py": "def f(data): pass\n", "bad.py": "def (:\n", "ok.py": "def f(data): pass\n",
                      "tests.py": "def f(data): pass\n"})
            assert {r["path"] for r in analyse_names(collect(d, False), d)} == {"ok.py"}, "tests.py is skipped too"

        def t_repeats_collapsed():
            got = analyse_names(collect(d := tree({"m.py": "def f():\n    data = 1\n    data = 2\n    data = 3\n    return data\n"}), False), d)
            rows = [r for r in got if r["name"] == "data"]
            assert len(rows) == 1 and "used on 3 lines" in rows[0]["message"], rows

        def t_cli():
            import subprocess
            d = tree({"m.py": "def f(data):\n    value = g(data)\n    return value\n"})
            v = tmp / "vault"
            v.mkdir(exist_ok=True)
            base = [sys.executable, __file__, "--vault", str(v)]
            for argv in (["names"], ["proposals"], ["rename-plan", "--old", "data", "--new", "payload"]):
                r = subprocess.run(base + argv[:1] + ["--path", str(d), "--json"] + argv[1:], capture_output=True, text=True)
                assert r.returncode == 0, r.stderr
                json.loads(r.stdout)
            bad = subprocess.run(base + ["rename-plan", "--path", str(d), "--old", "data", "--new", "class"], capture_output=True, text=True)
            assert bad.returncode == 1 and "valid identifiers" in bad.stdout, bad.stdout
            ok = subprocess.run(base[:5] + ["--apply", "names", "--path", str(d)], capture_output=True, text=True)
            assert ok.returncode == 0 and list((_skill_dir(v) / "reports").glob("*.md")), ok.stdout + ok.stderr

        def t_self():
            assert isinstance(analyse_names([Path(__file__)], Path(__file__).parent), list)

        check("names: placeholders and short names; loop/with/except/lambda targets exempt", t_placeholder_short)
        check("names: generic Manager/Helper/Utils words and module names", t_generic)
        check("names: numbered only when the unnumbered name exists (sha256 left alone)", t_numbered)
        check("names: misleading is_/has_/get_ (stubs and honest bool exempt)", t_misleading)
        check("names: compound _and_/_or_ only in the middle", t_compound)
        check("proposals: extract-method and inline-variable, noqa ignored, short fn skipped", t_proposals)
        check("rename-plan: AST sites, attribute sites, text-only mentions, collisions, bad args", t_rename_plan)
        check("NEVER modifies source files", t_never_modifies)
        check("tests skipped, syntax errors tolerated", t_tests_syntax)
        check("repeated uses of one bad name collapse into one finding with a count", t_repeats_collapsed)
        check("CLI: --json pure, bad rename args exit 1, --apply writes report only", t_cli)
        check("analyses its own source", t_self)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'=' * 50}\nResults: {passed}/{passed + failed} passed, {failed} failed")
    print("✅ ALL TESTS PASSED" if failed == 0 else "❌ SOME TESTS FAILED")
    return 0 if failed == 0 else 1


def main() -> int:
    args = parse_args()
    if args.test:
        return cmd_test()
    if not args.command:
        print("No command specified. Use: names, proposals, rename-plan, adr, stats, or --test.")
        return 1
    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1
    if args.command in {"names", "proposals", "rename-plan"}:
        root = Path(args.path).expanduser()
        if not root.exists():
            print(f"Error: path not found: {root}")
            return 1
        files = collect(root, args.include_tests)
        if args.command == "names":
            res: Any = analyse_names(files, root)
            text = render_rows(res, f"names ({len(files)} files)", args.top)
        elif args.command == "proposals":
            res = analyse_proposals(files, root, args.min_lines, args.min_comments)
            text = render_rows(res, f"proposals ({len(files)} files)", args.top)
        else:
            res = rename_plan(files, root, args.old, args.new)
            text = render_plan(res, args.top)
        print(json.dumps(res, indent=2) if args.json else text, end="\n" if args.json else "")
        note = sys.stderr if args.json else sys.stdout
        if args.apply and "error" not in res:
            print(f"report written: {write_report(vault, args.command, render_plan(res, 10**6) if args.command == 'rename-plan' else render_rows(res, args.command, 10**6))}", file=note)
        elif "error" not in res:
            print("(dry-run: nothing written; add --apply to save a report in the vault. Source files are never modified.)", file=note)
        return 1 if isinstance(res, dict) and "error" in res else 0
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
            rec = ADRecord(id=hashlib.sha256(f"adr:{args.title}".encode()).hexdigest()[:12], title=args.title,
                           status=args.status, context=args.context or "", decision=args.decision or "",
                           consequences=args.consequences or "", alternatives=args.alternatives or "")
            if args.apply:
                _save_json(path, _load_json(path) + [rec.to_dict()])
            print(f"{'' if args.apply else '[DRY-RUN] '}ADR {rec.id}: {rec.title} — {rec.status}")
            return 0
        print("No action specified. Use --list or --add.")
        return 1
    rd = _skill_dir(vault) / "reports"
    print(json.dumps({"reports": len(list(rd.glob("*.md"))) if rd.exists() else 0,
                      "adrs": len(_load_json(_skill_dir(vault) / "adrs.json"))}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
