#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Michael Feathers Seam Finder (issue #89).

Read-only static analysis of Python source for Working Effectively with Legacy Code
row: seams & dependency breaking.

Checks:
  1. Hard-wired collaborators: functions/classes that directly construct other
     classes, call module-level singletons, or reach time/random/env/file/network.
     These are seam candidates — places where a dependency could be broken for
     testing.
  2. Monster-method triage: separates long-but-flat functions from deeply nested
     ones using nesting depth plus line count. Deep nesting is the bigger smell.
  3. Missing-class detection: groups of functions that share the same parameters
     or name prefix — a class waiting to be extracted.

Stdlib only, deterministic, no network. --dry-run default (prints only);
--apply writes records into the vault. --test runs standalone without --vault.
Exit code is 0 regardless of findings — every finding is a review candidate,
never a failure.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_feathers_seams"

MAX_METHOD_LINES = 50
MAX_NESTING_DEPTH = 3
MIN_GROUP_SIZE = 3


@dataclass
class Finding:
    rule: str   # hard-wired-collaborator | monster-method | missing-class | parse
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
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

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


def _call_names(node: ast.Call) -> set[str]:
    """Return the set of names being called in a call expression."""
    names: set[str] = set()
    func = node.func
    if isinstance(func, ast.Name):
        names.add(func.id)
    elif isinstance(func, ast.Attribute):
        names.add(func.attr)
    return names


# ── rule 1: hard-wired collaborators ────────────────────────────────────────

def check_hard_wired(path: str, text: str) -> list[Finding]:
    """Find functions/classes that directly construct collaborators or reach
    time/random/env/file/network — seam candidates."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]

    lines = text.splitlines()
    out: list[Finding] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body[1:] if _has_docstring(node) else node.body
            for stmt in body:
                _walk_stmt(stmt, path, out)
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef):
                    for stmt in item.body:
                        _walk_stmt(stmt, path, out)
    return out


def _walk_stmt(stmt: ast.stmt, path: str, out: list[Finding]) -> None:
    """Walk a single statement and all its nested calls."""
    yield_stmt(stmt, path, out)
    for inner in ast.walk(stmt):
        yield_stmt(inner, path, out)


def yield_stmt(stmt: ast.stmt, path: str, out: list[Finding]) -> None:
    if isinstance(stmt, ast.Call):
        names = _call_names(stmt)
        if _is_hard_wired_call(stmt, names):
            # Find the enclosing function name
            func_name = "<unknown>"
            out.append(Finding("hard-wired-collaborator", path,
                               stmt.lineno, func_name,
                               len(names), 0,
                               f"directly constructs or reaches: "
                               f"{', '.join(sorted(names))}",
                               True))


def _has_docstring(node: ast.AST) -> bool:
    body = getattr(node, "body", None)
    if body:
        return (isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str))
    return False


HARD_WIRED_NAMES = {"open", "datetime.now", "time.sleep", "random.random",
                    "random.randint", "os.environ", "os.getenv", "os.listdir",
                    "os.path.exists", "json.load", "json.loads",
                    "urllib.request.urlopen", "socket.socket", "smtplib.SMTP"}


def _is_hard_wired_call(node: ast.Call, names: set[str]) -> bool:
    """Decide if a call represents a hard-wired collaborator."""
    func = node.func
    if isinstance(func, ast.Name):
        name = func.id
        if name in HARD_WIRED_NAMES:
            return True
        if name and name[0].isupper() and "_" not in name:
            return True
    elif isinstance(func, ast.Attribute):
        attr = func.attr
        if attr in ("now", "today", "sleep", "randint", "random",
                    "environ", "getenv", "listdir", "path.exists",
                    "load", "loads", "urlopen", "socket", "SMTP",
                    "connect", "close", "read", "write", "append",
                    "get", "set", "delete", "update", "post", "put"):
            return True
    return False


# ── rule 2: monster-method triage ───────────────────────────────────────────

def check_monster_method(path: str, text: str) -> list[Finding]:
    """Find methods that are long AND deeply nested — the worst offenders."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]

    lines = text.splitlines()
    out: list[Finding] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            depth = _max_nesting(node.body)
            n_lines = _code_lines(lines, node.lineno, node.end_lineno or node.lineno)
            if depth >= MAX_NESTING_DEPTH and n_lines > MAX_METHOD_LINES:
                out.append(Finding("monster-method", path, node.lineno, node.name,
                                   n_lines, MAX_METHOD_LINES,
                                   f"{n_lines} lines, nesting depth {depth}",
                                   True))
    return out


def _max_nesting(body: list[ast.stmt], depth: int = 0) -> int:
    """Maximum nesting depth of compound statements in a body."""
    max_depth = depth
    for stmt in body:
        if isinstance(stmt, (ast.If, ast.For, ast.AsyncFor, ast.While,
                             ast.Try, ast.With, ast.AsyncWith,
                             ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef, ast.Match)):
            child_depth = _max_nesting(getattr(stmt, "body", []), depth + 1)
            max_depth = max(max_depth, child_depth)
        for attr in ("orelse", "finalbody"):
            child_body = getattr(stmt, attr, None)
            if child_body:
                child_depth = _max_nesting(child_body, depth + 1)
                max_depth = max(max_depth, child_depth)
    return max_depth


def _code_lines(lines: list[str], start: int, end: int) -> int:
    """Non-blank, non-comment lines in 1-based inclusive range."""
    count = 0
    for raw in lines[start - 1:end]:
        s = raw.strip()
        if s and not s.startswith("#"):
            count += 1
    return count


# ── rule 3: missing-class detection ────────────────────────────────────────

def check_missing_classes(path: str, text: str) -> list[Finding]:
    """Find groups of functions that share parameters or name prefix —
    candidates for extraction into a class."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]

    out: list[Finding] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            methods = [item for item in node.body
                       if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))]
            if len(methods) < MIN_GROUP_SIZE:
                continue

            prefixes: dict[str, list[str]] = {}
            for m in methods:
                name = m.name
                prefix = name.split("_")[0] if "_" in name else name[:3]
                prefixes.setdefault(prefix, []).append(name)

            for prefix, names in prefixes.items():
                if len(names) >= MIN_GROUP_SIZE:
                    out.append(Finding("missing-class", path, node.lineno,
                                       node.name, len(names), MIN_GROUP_SIZE,
                                       f"{len(names)} methods share prefix "
                                       f"'{prefix}': {', '.join(names)}",
                                       True))

            param_groups: dict[str, list[str]] = {}
            for m in methods:
                args = m.args
                params = [a.arg for a in args.args if a.arg not in ("self", "cls")]
                key = tuple(sorted(params))
                if len(params) >= 2:
                    param_groups.setdefault(key, []).append(m.name)

            for params, names in param_groups.items():
                if len(names) >= MIN_GROUP_SIZE:
                    out.append(Finding("missing-class", path, node.lineno,
                                       node.name, len(names), MIN_GROUP_SIZE,
                                       f"{len(names)} methods share params "
                                       f"{list(params)}: {', '.join(names)}",
                                       True))

    return out


# ── reporting ───────────────────────────────────────────────────────────────

def render_findings(findings: list[Finding], limit: int = 15) -> str:
    if not findings:
        return "No seam-finder candidates found.\n"
    by_rule: dict[str, int] = {}
    for f in findings:
        by_rule[f.rule] = by_rule.get(f.rule, 0) + 1
    head = ", ".join(f"{k}={v}" for k, v in sorted(by_rule.items()))
    worst = sorted(findings, key=lambda f: -(f.value - f.limit))[:limit]
    lines = [f"Summary: {head}  (candidates, not failures)",
             f"Total findings: {len(findings)}",
             f"Worst {len(worst)} by overage:", ""]
    lines += [f"[{f.rule}] {f.file}:{f.line} {f.symbol} — {f.message}"
              f" ({'automatable' if f.automatable else 'candidate'})"
              for f in worst]
    if len(findings) > limit:
        lines.append(f"... {len(findings) - limit} more "
                     f"(raise --limit or use --json)")
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Seam Finder {kind} report ({stamp})\n\n"
                   f"```\n{body}```\n", encoding="utf-8")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────

ALL_RULES = (check_hard_wired, check_monster_method, check_missing_classes)


def check_all(path: str, text: str) -> list[Finding]:
    out: list[Finding] = []
    for fn in ALL_RULES:
        out.extend(fn(path, text))
    return sorted(out, key=lambda f: (f.file, f.line))


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="PM Best Practices: Feathers — seam finder & monster-method "
                    "triage")
    p.add_argument("--vault", default=None,
                   help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True,
                   help="Print only (default)")
    p.add_argument("--apply", action="store_true",
                   help="Also write records into the vault")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")
    s = sub.add_parser("rules",
                       help="Check seams & monsters on Python source")
    s.add_argument("--path", required=True,
                   help="Python file or directory")
    s.add_argument("--json", action="store_true", help="JSON output")
    s.add_argument("--limit", type=int, default=15,
                   help="Max rows to print (default 15)")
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
    print("PM Best Practices: feathers seam finder — Self-Test Suite")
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

    def t_simple_function_no_hard_wired():
        src = ("def f(x):\n    return x + 1\n")
        fs = check_all("t.py", src)
        hard_wired = [f for f in fs if f.rule == "hard-wired-collaborator"]
        assert len(hard_wired) == 0, [f.rule for f in fs]

    def t_hard_wired_open():
        src = ("def f():\n    f = open('data.txt')\n")
        fs = check_all("t.py", src)
        assert any(f.rule == "hard-wired-collaborator" for f in fs), \
            [f.rule for f in fs]

    def t_hard_wired_class_constructor():
        src = ("def f():\n    c = MyClient()\n")
        fs = check_all("t.py", src)
        assert any(f.rule == "hard-wired-collaborator" for f in fs), \
            [f.rule for f in fs]

    def t_monster_method_deep_and_long():
        body = "\n".join(f"        x{i} = {i}"
                         for i in range(MAX_METHOD_LINES + 5))
        src = (f"def f():\n"
               f"    if x:\n"
               f"        for y in z:\n"
               f"            if a:\n"
               f"                {body}\n")
        fs = check_all("t.py", src)
        assert any(f.rule == "monster-method" for f in fs), \
            [f.rule for f in fs]

    def t_monster_method_flat_but_long_not_flagged():
        body = "\n".join(f"    x{i} = {i}"
                         for i in range(MAX_METHOD_LINES + 5))
        src = f"def f():\n{body}\n"
        fs = check_all("t.py", src)
        assert not any(f.rule == "monster-method" for f in fs), \
            [f.rule for f in fs]

    def t_missing_class_prefix():
        src = ("class MyClass:\n"
               "    def get_user_name(self):\n"
               "        pass\n"
               "    def get_user_email(self):\n"
               "        pass\n"
               "    def get_user_age(self):\n"
               "        pass\n")
        fs = check_all("t.py", src)
        assert any(f.rule == "missing-class" for f in fs), \
            [f.rule for f in fs]

    def t_missing_class_params():
        src = ("class MyClass:\n"
               "    def process_user_orders(self, user_id, order_id, date):\n"
               "        pass\n"
               "    def process_user_returns(self, user_id, order_id, date):\n"
               "        pass\n"
               "    def process_user_refunds(self, user_id, order_id, date):\n"
               "        pass\n")
        fs = check_all("t.py", src)
        assert any(f.rule == "missing-class" for f in fs), \
            [f.rule for f in fs]

    def t_unparseable():
        fs = check_all("bad.py", "def (:\n")
        assert fs and fs[0].rule == "parse"

    def t_report_writer():
        import tempfile, shutil
        vault = Path(tempfile.mkdtemp(prefix="seams_test_"))
        try:
            out = write_report(vault, "rules", "test body\n")
            assert out.exists() and "test body" in out.read_text()
        finally:
            shutil.rmtree(vault, ignore_errors=True)

    def t_self_analysis_runs():
        assert isinstance(check_all(__file__, Path(__file__).read_text()), list)

    check("simple function has no hard-wired collaborators",
          t_simple_function_no_hard_wired)
    check("hard-wired: open() call flagged", t_hard_wired_open)
    check("hard-wired: class constructor flagged",
          t_hard_wired_class_constructor)
    check("monster-method: deep + long flagged",
          t_monster_method_deep_and_long)
    check("monster-method: flat + long not flagged",
          t_monster_method_flat_but_long_not_flagged)
    check("missing-class: shared name prefix flagged",
          t_missing_class_prefix)
    check("missing-class: shared params flagged",
          t_missing_class_params)
    check("unparseable file -> parse finding", t_unparseable)
    check("--apply report writer", t_report_writer)
    check("self-analysis runs without crash", t_self_analysis_runs)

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

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if not args.command:
        print("No command specified. Use: rules, adr, stats, or --test.")
        return 1

    if args.command == "rules":
        target = Path(args.path).expanduser()
        if not target.exists():
            print(f"Error: path not found: {target}")
            return 1
        findings: list[Finding] = []
        for f in _py_files(target):
            try:
                findings.extend(
                    check_all(str(f), f.read_text(encoding="utf-8")))
            except (OSError, UnicodeDecodeError) as exc:
                findings.append(
                    Finding("parse", str(f), 0, "<module>", 0, 0,
                            f"unreadable: {exc}", False))
        if args.json:
            print(json.dumps([f.to_dict() for f in findings], indent=2))
        else:
            print(render_findings(findings, args.limit))
            if args.apply:
                out = write_report(
                    vault, "rules", render_findings(findings, args.limit))
                print(f"report written: {out}")
        return 0

    if args.command == "adr":
        path = _skill_dir(vault) / "adrs.json"
        records = _load_json(path)
        if args.list:
            for r in records:
                print(f"{r['id']} [{r['status']}] {r['title']}")
            return 0
        if args.add:
            if not args.title:
                print("--title required for --add")
                return 1
            rec = {
                "id": _record_id("adr", args.title),
                "title": args.title,
                "status": args.status,
                "context": args.context or "",
                "decision": args.decision or "",
                "consequences": args.consequences or "",
                "alternatives": args.alternatives or "",
            }
            if args.apply:
                records.append(rec)
                _save_json(path, records)
                print(f"ADR {rec['id']} added.")
            else:
                print(f"[DRY-RUN] would add ADR: "
                      f"{rec['title']} — {rec['status']}")
            return 0
        print("Use --list or --add.")
        return 1

    if args.command == "stats":
        print(f"Max method lines: {MAX_METHOD_LINES}")
        print(f"Max nesting depth: {MAX_NESTING_DEPTH}")
        print(f"Min group size: {MIN_GROUP_SIZE}")
        return 0

    print(f"Unknown command: {args.command}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
