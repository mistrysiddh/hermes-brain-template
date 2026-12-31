#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Sandi Metz Skill.

Discussion #40 (refactoring frameworks), Sandi Metz row:
"deterministic abstraction discovery from duplication" (POODR, 99 Bottles of OOP).

Two read-only analyses built on the stdlib `ast` module:

  rules         Metz's "rules for developers", checked on Python source:
                  classes no longer than 100 lines
                  methods/functions no longer than 5 lines
                  no more than 4 parameters
  duplication   groups structurally similar functions across files and applies her heuristic:
                  2 copies -> WAIT (duplication is far cheaper than the wrong abstraction)
                  3+ copies -> the shape is now visible; an abstraction is a candidate

HONEST LIMITS
  * These are Metz's own GUIDELINES ("break them only if you can convince your pair"), so every
    finding is a review candidate, never a failure. Exit code is 0 regardless of findings.
  * Lines are counted as non-blank, non-comment lines; a method's docstring is not counted.
  * `*args` / `**kwargs` each count as one parameter. `self`/`cls` are not counted.
  * Her Rails rule ("controllers instantiate only one object") does not apply to these scripts.
  * NOT automated on purpose: the Flocking Rules from 99 Bottles (select the things most alike,
    find the smallest difference, make the simplest change that removes it). That is a human
    refactoring process; this file does not pretend to run it.
  * "Same shape" means identical structure after normalising names and literals. It does not
    prove the two functions mean the same thing; a human decides whether they share an idea.
    "IDENTICAL code" means the parsed code is equal; comments, quote style and whitespace are
    ignored, so such copies can still differ as text.

Multi-harness compliant: --vault, --dry-run default (prints only), --apply (also writes a
markdown report into the vault), stdlib-only, --test.
"""

from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import shutil
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_metz"

MAX_CLASS_LINES = 100
MAX_METHOD_LINES = 5
MAX_PARAMS = 4
MIN_DUP_STATEMENTS = 3  # ignore trivial functions when looking for duplication
RULE_OF_THREE = 3


@dataclass
class Finding:
    rule: str  # class-lines | method-lines | params | parse
    file: str
    line: int
    symbol: str
    value: int
    limit: int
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


def _body_lines(fn: Any, lines: list[str]) -> int:
    """Code lines in a function body, excluding the signature and a leading docstring."""
    body = fn.body[1:] if _has_docstring(fn) else fn.body
    if not body:
        return 0
    return _code_lines(lines, body[0].lineno, fn.end_lineno)


def _param_count(fn: Any, is_method: bool) -> int:
    a = fn.args
    positional = list(a.posonlyargs) + list(a.args)
    if is_method and positional and positional[0].arg in {"self", "cls"}:
        positional = positional[1:]
    return len(positional) + len(a.kwonlyargs) + (1 if a.vararg else 0) + (1 if a.kwarg else 0)


# ── rules ────────────────────────────────────────────────────────────────────

def check_rules(path: str, text: str) -> list[Finding]:
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0, f"could not parse: {exc.msg}")]
    lines = text.splitlines()
    out: list[Finding] = []
    method_ids = {id(n) for c in ast.walk(tree) if isinstance(c, ast.ClassDef)
                  for n in c.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            n = _code_lines(lines, node.lineno, node.end_lineno or node.lineno)
            if n > MAX_CLASS_LINES:
                out.append(Finding("class-lines", path, node.lineno, node.name, n, MAX_CLASS_LINES,
                                   f"class is {n} lines (limit {MAX_CLASS_LINES})"))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            n = _body_lines(node, lines)
            if n > MAX_METHOD_LINES:
                out.append(Finding("method-lines", path, node.lineno, node.name, n, MAX_METHOD_LINES,
                                   f"body is {n} lines (limit {MAX_METHOD_LINES})"))
            p = _param_count(node, id(node) in method_ids)
            if p > MAX_PARAMS:
                out.append(Finding("params", path, node.lineno, node.name, p, MAX_PARAMS,
                                   f"{p} parameters (limit {MAX_PARAMS})"))
    return sorted(out, key=lambda f: (f.file, f.line))


def rules_for_path(path: Path) -> list[Finding]:
    findings: list[Finding] = []
    for f in _py_files(path):
        try:
            findings.extend(check_rules(str(f), f.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError) as exc:
            findings.append(Finding("parse", str(f), 0, "<module>", 0, 0, f"unreadable: {exc}"))
    return findings


# ── duplication ──────────────────────────────────────────────────────────────

class _Normalise(ast.NodeTransformer):
    """Erase names and literal values so only STRUCTURE remains."""

    def visit_Name(self, node: ast.Name) -> ast.AST:
        return ast.copy_location(ast.Name(id="_", ctx=node.ctx), node)

    def visit_arg(self, node: ast.arg) -> ast.AST:
        return ast.copy_location(ast.arg(arg="_", annotation=None), node)

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        return ast.copy_location(ast.Constant(value=type(node.value).__name__), node)

    def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
        self.generic_visit(node)
        node.attr = "_"
        return node


def _strip_docstring(fn: Any) -> list[ast.stmt]:
    return fn.body[1:] if _has_docstring(fn) else fn.body


def _stmt_count(stmts: list[ast.stmt]) -> int:
    return sum(1 for s in stmts for n in ast.walk(s) if isinstance(n, ast.stmt))


def _fingerprints(fn: Any) -> tuple[str, str]:
    """(exact, shape) digests of a function body (docstring and function name ignored)."""
    body = _strip_docstring(fn)
    exact = "\n".join(ast.dump(s, annotate_fields=False) for s in body)
    shaped = [_Normalise().visit(copy.deepcopy(s)) for s in body]
    shape = "\n".join(ast.dump(s, annotate_fields=False) for s in shaped)
    return hashlib.sha256(exact.encode()).hexdigest(), hashlib.sha256(shape.encode()).hexdigest()


def find_duplicates(sources: dict[str, str]) -> list[dict[str, Any]]:
    """Group same-shaped functions across the given {path: source} files."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for path, text in sources.items():
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            body = _strip_docstring(node)
            if _stmt_count(body) < MIN_DUP_STATEMENTS:
                continue
            exact, shape = _fingerprints(node)
            groups.setdefault(shape, []).append({"file": path, "line": node.lineno, "name": node.name,
                                                 "exact": exact})
    out = []
    for members in groups.values():
        if len(members) < 2:
            continue
        identical = len({m["exact"] for m in members}) == 1
        n = len(members)
        out.append({
            "count": n,
            "identical": identical,
            "verdict": ("abstraction candidate (rule of three reached)" if n >= RULE_OF_THREE
                        else "wait for a third copy (wrong abstraction costs more than duplication)"),
            "members": sorted(({k: v for k, v in m.items() if k != "exact"} for m in members),
                              key=lambda m: (m["file"], m["line"])),
        })
    return sorted(out, key=lambda g: (-g["count"], g["members"][0]["file"], g["members"][0]["line"]))


def duplicates_for_path(path: Path) -> list[dict[str, Any]]:
    sources: dict[str, str] = {}
    for f in _py_files(path):
        try:
            sources[str(f)] = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
    return find_duplicates(sources)


# ── reporting ────────────────────────────────────────────────────────────────

def render_rules(findings: list[Finding], limit: int) -> str:
    if not findings:
        return "No Metz-rule review candidates found.\n"
    by: dict[str, int] = {}
    for f in findings:
        by[f.rule] = by.get(f.rule, 0) + 1
    head = ", ".join(f"{k}={v}" for k, v in sorted(by.items()))
    worst = sorted(findings, key=lambda f: -(f.value - f.limit))[:limit]
    lines = [f"Summary: {head}  (guidelines, not failures)", f"Worst {len(worst)} by overage:", ""]
    lines += [f"[{f.rule}] {f.file}:{f.line} {f.symbol} — {f.message}" for f in worst]
    if len(findings) > limit:
        lines.append(f"... {len(findings) - limit} more (raise --limit or use --json)")
    return "\n".join(lines) + "\n"


def render_duplicates(groups: list[dict[str, Any]], limit: int) -> str:
    if not groups:
        return "No same-shaped function groups found.\n"
    three = sum(1 for g in groups if g["count"] >= RULE_OF_THREE)
    lines = [f"Groups: {len(groups)}  (rule of three reached: {three}; waiting on a third copy: {len(groups) - three})", ""]
    for g in groups[:limit]:
        kind = "IDENTICAL code (comments/formatting ignored)" if g["identical"] else "same shape"
        lines.append(f"{g['count']} copies, {kind} — {g['verdict']}")
        lines += [f"    {m['file']}:{m['line']} {m['name']}" for m in g["members"]]
    if len(groups) > limit:
        lines.append(f"... {len(groups) - limit} more groups (raise --limit or use --json)")
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Metz {kind} report ({stamp})\n\n```\n{body}```\n", encoding="utf-8")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PM Best Practices: Sandi Metz (rules + duplication)")
    p.add_argument("--vault", default=None, help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True, help="Print only (default)")
    p.add_argument("--apply", action="store_true", help="Also write a markdown report into the vault")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")
    for name, helptext in (("rules", "Check class/method/parameter size rules"),
                           ("duplication", "Group same-shaped functions; apply the rule of three")):
        s = sub.add_parser(name, help=helptext)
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
    print("PM Best Practices: metz — Self-Test Suite")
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
        return {(f.rule, f.symbol) for f in check_rules("t.py", src)}

    def cls_with(n: int) -> str:  # class whose span is exactly n code lines (header + n-1 body lines)
        return "class C:\n" + "\n".join(f"    x{i} = {i}" for i in range(n - 1)) + "\n"

    tmp = Path(tempfile.mkdtemp(prefix="metz_test_"))
    try:
        def t_class_boundary():
            assert ("class-lines", "C") not in rules(cls_with(100)), "exactly 100 lines is allowed"
            assert ("class-lines", "C") in rules(cls_with(101)), "101 lines must flag"

        def t_method_boundary():
            five = "def f():\n" + "".join(f"    a{i} = {i}\n" for i in range(5))
            six = "def g():\n" + "".join(f"    a{i} = {i}\n" for i in range(6))
            assert ("method-lines", "f") not in rules(five), "5 lines is allowed"
            assert ("method-lines", "g") in rules(six), "6 lines must flag"

        def t_blank_comment_docstring_not_counted():
            src = ('def f():\n    """doc\n    string\n    here"""\n\n    # a comment\n'
                   "    a = 1\n    b = 2\n\n    # another\n    c = 3\n    d = 4\n    e = 5\n")
            assert ("method-lines", "f") not in rules(src), "5 real lines + docstring/blank/comments is fine"

        def t_params():
            ok = "def f(a, b, c, d): pass\n"
            bad = "def g(a, b, c, d, e): pass\n"
            meth = "class K:\n    def m(self, a, b, c, d): pass\n    def n(self, a, b, c, d, e): pass\n"
            star = "def h(a, b, c, *args, **kw): pass\n"  # 3 + 1 + 1 = 5
            assert ("params", "f") not in rules(ok)
            assert ("params", "g") in rules(bad)
            r = rules(meth)
            assert ("params", "m") not in r and ("params", "n") in r, "self must not be counted"
            assert ("params", "h") in rules(star), "*args/**kwargs count as one each"

        def t_parse_error():
            f = check_rules("bad.py", "def (:\n")
            assert f and f[0].rule == "parse"

        def dup(name: str, extra: str = "") -> str:
            return (f"def {name}(items):\n    total = 0\n    for item in items:\n"
                    f"        total = total + item.price * 2{extra}\n    return total\n")

        def t_dup_rule_of_three():
            src = {"a.py": dup("calc_a") + dup("calc_b"), "b.py": dup("calc_c")}
            groups = find_duplicates(src)
            assert len(groups) == 1 and groups[0]["count"] == 3, groups
            assert "rule of three" in groups[0]["verdict"] and groups[0]["identical"] is True

        def t_dup_wait_for_third():
            groups = find_duplicates({"a.py": dup("one"), "b.py": dup("two")})
            assert len(groups) == 1 and groups[0]["count"] == 2
            assert groups[0]["verdict"].startswith("wait for a third copy")

        def t_dup_same_shape_not_identical():
            a = "def f(xs):\n    t = 0\n    for x in xs:\n        t = t + x.price * 2\n    return t\n"
            b = "def g(rows):\n    s = 0\n    for r in rows:\n        s = s + r.cost * 9\n    return s\n"
            groups = find_duplicates({"a.py": a, "b.py": b})
            assert len(groups) == 1 and groups[0]["identical"] is False, groups

        def t_dup_different_structure_and_trivial():
            diff = "def f(xs):\n    t = 0\n    for x in xs:\n        t = t + x\n    return t\n"
            other = "def g(xs):\n    t = 0\n    while xs:\n        t = t + xs.pop()\n    return t\n"
            tiny1, tiny2 = "def a():\n    return 1\n", "def b():\n    return 2\n"
            assert find_duplicates({"a.py": diff, "b.py": other}) == []
            assert find_duplicates({"a.py": tiny1, "b.py": tiny2}) == [], "trivial functions are ignored"

        def t_dup_docstring_and_name_ignored():
            a = 'def f(xs):\n    """one"""\n    t = 0\n    for x in xs:\n        t = t + x\n    return t\n'
            b = 'def completely_different_name(xs):\n    """two"""\n    t = 0\n    for x in xs:\n        t = t + x\n    return t\n'
            assert len(find_duplicates({"a.py": a, "b.py": b})) == 1

        def t_report_writer():
            vault = tmp / "vault"
            vault.mkdir()
            out = write_report(vault, "rules", "body\n")
            assert out.exists() and "body" in out.read_text()

        def t_self_analysis_runs():
            assert isinstance(rules_for_path(Path(__file__)), list)
            assert isinstance(duplicates_for_path(Path(__file__)), list)

        def t_json_stdout_is_pure():
            import subprocess
            f = tmp / "x.py"
            f.write_text("def f(a, b, c, d, e):\n    pass\n")
            for cmd in ("rules", "duplication"):
                r = subprocess.run([sys.executable, __file__, "--vault", str(tmp), cmd, "--path", str(f), "--json"],
                                   capture_output=True, text=True)
                assert r.returncode == 0, r.stderr
                json.loads(r.stdout)  # raises if any human-readable note leaked into stdout

        def t_adr():
            rec = ADRecord(id=_record_id("adr", "t"), title="Adopt Metz rules", status="proposed")
            _save_json(_skill_dir(tmp / "v2") / "adrs.json", [rec.to_dict()])
            assert _load_json(_skill_dir(tmp / "v2") / "adrs.json")[0]["title"] == "Adopt Metz rules"

        check("rules: class limit boundary (100 ok, 101 flags)", t_class_boundary)
        check("rules: method limit boundary (5 ok, 6 flags)", t_method_boundary)
        check("rules: blank lines, comments and docstring are not counted", t_blank_comment_docstring_not_counted)
        check("rules: parameter limit (self excluded, *args/**kwargs counted)", t_params)
        check("unparseable file -> parse finding, no crash", t_parse_error)
        check("duplication: 3 copies across files -> rule of three, identical", t_dup_rule_of_three)
        check("duplication: 2 copies -> wait for a third", t_dup_wait_for_third)
        check("duplication: renamed vars/literals -> same shape, not identical", t_dup_same_shape_not_identical)
        check("duplication: different structure and trivial functions not grouped", t_dup_different_structure_and_trivial)
        check("duplication: function name and docstring are ignored", t_dup_docstring_and_name_ignored)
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
        print("No command specified. Use: rules, duplication, adr, stats, or --test.")
        return 1
    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command in {"rules", "duplication"}:
        target = Path(args.path).expanduser()
        if not target.exists():
            print(f"Error: path not found: {target}")
            return 1
        if args.command == "rules":
            findings = rules_for_path(target)
            body = (json.dumps([f.to_dict() for f in findings], indent=2) + "\n" if args.json
                    else render_rules(findings, args.limit))
        else:
            groups = duplicates_for_path(target)
            body = json.dumps(groups, indent=2) + "\n" if args.json else render_duplicates(groups, args.limit)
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
                          "limits": {"class_lines": MAX_CLASS_LINES, "method_lines": MAX_METHOD_LINES,
                                     "params": MAX_PARAMS, "min_dup_statements": MIN_DUP_STATEMENTS,
                                     "rule_of_three": RULE_OF_THREE}}, indent=2))
        return 0

    print("Unknown command.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
