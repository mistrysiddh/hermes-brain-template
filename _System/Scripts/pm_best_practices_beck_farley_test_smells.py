#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Kent Beck / Martin Fowler Test Smell Detector (issue #87).

Read-only static analysis of Python test files for test smells.

Checks:
  1. Assert roulette: too many assert calls in a single test function.
  2. Giant test: test function too many lines.
  3. Mystery guest: test uses unexplained literals/magic numbers instead of
     named constants or fixtures.
  4. Empty test: test function with only pass/ellipsis/no body statements.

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

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_beck_farley_test_smells"

MAX_ASSERTS = 5
MAX_TEST_LINES = 40
MAX_MAGIC_LITERALS = 3


@dataclass
class Finding:
    rule: str   # assert-roulette | giant-test | mystery-guest | empty-test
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


# ── rule 1: assert roulette ────────────────────────────────────────────────

def check_assert_roulette(path: str, text: str) -> list[Finding]:
    """Find test functions with too many assert calls."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]

    out: list[Finding] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("test_"):
                continue
            n_asserts = 0
            for child in ast.walk(node):
                if isinstance(child, ast.Assert):
                    n_asserts += 1
            if n_asserts > MAX_ASSERTS:
                out.append(Finding("assert-roulette", path, node.lineno,
                                   node.name, n_asserts, MAX_ASSERTS,
                                   f"{n_asserts} asserts in one test "
                                   f"(> {MAX_ASSERTS})",
                                   True))
    return out


# ── rule 2: giant test ─────────────────────────────────────────────────────

def check_giant_test(path: str, text: str) -> list[Finding]:
    """Find test functions that are too long."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]

    lines = text.splitlines()
    out: list[Finding] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("test_"):
                continue
            n_lines = _code_lines(lines, node.lineno,
                                  node.end_lineno or node.lineno)
            if n_lines > MAX_TEST_LINES:
                out.append(Finding("giant-test", path, node.lineno,
                                   node.name, n_lines, MAX_TEST_LINES,
                                   f"{n_lines} lines (> {MAX_TEST_LINES})",
                                   True))
    return out


def _code_lines(lines: list[str], start: int, end: int) -> int:
    count = 0
    for raw in lines[start - 1:end]:
        s = raw.strip()
        if s and not s.startswith("#"):
            count += 1
    return count


# ── rule 3: mystery guest ──────────────────────────────────────────────────

def check_mystery_guest(path: str, text: str) -> list[Finding]:
    """Find test functions with unexplained numeric/string literals."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]

    out: list[Finding] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("test_"):
                continue
            magic = 0
            for child in ast.walk(node):
                if isinstance(child, ast.Constant):
                    if isinstance(child.value, (int, float, str)):
                        # Skip small numbers, empty strings, booleans, None
                        if isinstance(child.value, bool) or child.value is None:
                            continue
                        if isinstance(child.value, (int, float)):
                            if abs(child.value) <= 1:
                                continue
                        if isinstance(child.value, str) and len(child.value) == 0:
                            continue
                        magic += 1
            if magic > MAX_MAGIC_LITERALS:
                out.append(Finding("mystery-guest", path, node.lineno,
                                   node.name, magic, MAX_MAGIC_LITERALS,
                                   f"{magic} unexplained literals "
                                   f"(> {MAX_MAGIC_LITERALS})",
                                   True))
    return out


# ── rule 4: empty test ─────────────────────────────────────────────────────

def check_empty_test(path: str, text: str) -> list[Finding]:
    """Find test functions with no real body (only pass/ellipsis/docstring)."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]

    out: list[Finding] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("test_"):
                continue
            body = node.body[1:] if _has_docstring(node) else node.body
            if not body:
                out.append(Finding("empty-test", path, node.lineno,
                                   node.name, 0, 1,
                                   "test has no body statements",
                                   True))
            elif len(body) == 1:
                stmt = body[0]
                if isinstance(stmt, ast.Pass):
                    out.append(Finding("empty-test", path, node.lineno,
                                       node.name, 0, 1,
                                       "test body is only pass",
                                       True))
                elif isinstance(stmt, ast.Expr):
                    val = stmt.value
                    if isinstance(val, ast.Constant) and val.value is Ellipsis:
                        out.append(Finding("empty-test", path, node.lineno,
                                           node.name, 0, 1,
                                           "test body is only ...",
                                           True))
                    elif isinstance(val, ast.Constant) and val.value is None:
                        out.append(Finding("empty-test", path, node.lineno,
                                           node.name, 0, 1,
                                           "test body is only None",
                                           True))
    return out


def _has_docstring(node: ast.AST) -> bool:
    body = getattr(node, "body", None)
    if body:
        return (isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str))
    return False


# ── reporting ───────────────────────────────────────────────────────────────

def render_findings(findings: list[Finding], limit: int = 15) -> str:
    if not findings:
        return "No test smells found.\n"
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
    out.write_text(f"# Test Smell Detector {kind} report ({stamp})\n\n"
                   f"```\n{body}```\n", encoding="utf-8")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────

ALL_RULES = (check_assert_roulette, check_giant_test,
             check_mystery_guest, check_empty_test)


def check_all(path: str, text: str) -> list[Finding]:
    out: list[Finding] = []
    for fn in ALL_RULES:
        out.extend(fn(path, text))
    return sorted(out, key=lambda f: (f.file, f.line))


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="PM Best Practices: Beck/Farley — test smell detector")
    p.add_argument("--vault", default=None,
                   help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True,
                   help="Print only (default)")
    p.add_argument("--apply", action="store_true",
                   help="Also write records into the vault")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")
    s = sub.add_parser("rules",
                       help="Check test smells on Python source")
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
    print("PM Best Practices: beck/farley test smells — Self-Test Suite")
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

    def t_clean_test():
        src = ("def test_add():\n    assert 1 + 1 == 2\n")
        fs = check_all("t.py", src)
        assert not fs, [f.rule for f in fs]

    def t_assert_roulette():
        src = ("def test_foo():\n"
               + "\n".join(f"    assert {i} == {i}" for i in range(MAX_ASSERTS + 3))
               + "\n")
        fs = check_all("t.py", src)
        assert any(f.rule == "assert-roulette" for f in fs), \
            [f.rule for f in fs]

    def t_giant_test():
        body = "\n".join(f"    x{i} = {i}" for i in range(MAX_TEST_LINES + 5))
        src = f"def test_big():\n{body}\n"
        fs = check_all("t.py", src)
        assert any(f.rule == "giant-test" for f in fs), \
            [f.rule for f in fs]

    def t_mystery_guest():
        src = ("def test_weird():\n"
               "    x = 42\n"
               "    y = 3.14\n"
               "    z = \"hello\"\n"
               "    w = 99\n")
        fs = check_all("t.py", src)
        assert any(f.rule == "mystery-guest" for f in fs), \
            [f.rule for f in fs]

    def t_empty_test_pass():
        src = ("def test_nothing():\n    pass\n")
        fs = check_all("t.py", src)
        assert any(f.rule == "empty-test" for f in fs), \
            [f.rule for f in fs]

    def t_empty_test_ellipsis():
        src = ("def test_nothing():\n    ...\n")
        fs = check_all("t.py", src)
        assert any(f.rule == "empty-test" for f in fs), \
            [f.rule for f in fs]

    def t_non_test_function_ignored():
        src = ("def helper():\n    assert 1 == 1\n    assert 2 == 2\n    assert 3 == 3\n    assert 4 == 4\n    assert 5 == 5\n    assert 6 == 6\n")
        fs = check_all("t.py", src)
        assert not any(f.rule == "assert-roulette" for f in fs), \
            [f.rule for f in fs]

    def t_unparseable():
        fs = check_all("bad.py", "def (:\n")
        assert fs and fs[0].rule == "parse"

    def t_report_writer():
        import tempfile, shutil
        vault = Path(tempfile.mkdtemp(prefix="test_smell_test_"))
        try:
            out = write_report(vault, "rules", "test body\n")
            assert out.exists() and "test body" in out.read_text()
        finally:
            shutil.rmtree(vault, ignore_errors=True)

    def t_self_analysis_runs():
        assert isinstance(check_all(__file__, Path(__file__).read_text()), list)

    check("clean test passes", t_clean_test)
    check("assert roulette flagged", t_assert_roulette)
    check("giant test flagged", t_giant_test)
    check("mystery guest flagged", t_mystery_guest)
    check("empty test (pass) flagged", t_empty_test_pass)
    check("empty test (...) flagged", t_empty_test_ellipsis)
    check("non-test function ignored", t_non_test_function_ignored)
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
        print(f"Max asserts per test: {MAX_ASSERTS}")
        print(f"Max test lines: {MAX_TEST_LINES}")
        print(f"Max magic literals: {MAX_MAGIC_LITERALS}")
        return 0

    print(f"Unknown command: {args.command}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
