#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Kent Beck Coupling Checker (issue #88).

Read-only static analysis of Python source for coupling smells.

Checks:
  1. Import fan-out: counts unique modules imported per file — high fan-out
     indicates a file that knows too much about the rest of the system.
  2. Cross-class references: counts how many other classes a class references
     — tight coupling between classes.
  3. External call density: counts calls to functions outside the current
     class/module — many external calls = high coupling.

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

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_beck_coupling"

MAX_IMPORTS = 10
MAX_CLASS_REFS = 5
MAX_EXTERNAL_CALLS = 15


@dataclass
class Finding:
    rule: str   # import-fanout | class-coupling | external-call-density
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


# ── rule 1: import fan-out ──────────────────────────────────────────────────

def check_import_fanout(path: str, text: str) -> list[Finding]:
    """Count unique modules imported per file."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]

    imports: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.add(node.module.split(".")[0])

    n = len(imports)
    if n > MAX_IMPORTS:
        return [Finding("import-fanout", path, 1, "<module>",
                        n, MAX_IMPORTS,
                        f"{n} unique modules imported (> {MAX_IMPORTS})",
                        True)]
    return []


# ── rule 2: class coupling ─────────────────────────────────────────────────

def check_class_coupling(path: str, text: str) -> list[Finding]:
    """Count how many other classes each class references."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]

    out: list[Finding] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            refs: set[str] = set()
            for child in ast.walk(node):
                if isinstance(child, ast.Name) and child.id[0].isupper():
                    refs.add(child.id)
            # Remove self-reference
            refs.discard(node.name)
            n = len(refs)
            if n > MAX_CLASS_REFS:
                out.append(Finding("class-coupling", path, node.lineno,
                                   node.name, n, MAX_CLASS_REFS,
                                   f"{n} other classes referenced (> {MAX_CLASS_REFS})",
                                   True))
    return out


# ── rule 3: external call density ──────────────────────────────────────────

def check_external_calls(path: str, text: str) -> list[Finding]:
    """Count calls to functions outside the current class/module per class."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Finding("parse", path, exc.lineno or 0, "<module>", 0, 0,
                        f"could not parse: {exc.msg}", False)]

    out: list[Finding] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            external = 0
            for child in ast.walk(node):
                if isinstance(child, ast.Call):
                    func = child.func
                    if isinstance(func, ast.Name):
                        if func.id[0].isupper():
                            external += 1  # class constructor call
                    elif isinstance(func, ast.Attribute):
                        external += 1  # method call on some object
            if external > MAX_EXTERNAL_CALLS:
                out.append(Finding("external-call-density", path, node.lineno,
                                   node.name, external, MAX_EXTERNAL_CALLS,
                                   f"{external} external calls (> {MAX_EXTERNAL_CALLS})",
                                   True))
    return out


# ── reporting ───────────────────────────────────────────────────────────────

def render_findings(findings: list[Finding], limit: int = 15) -> str:
    if not findings:
        return "No coupling smells found.\n"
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
    out.write_text(f"# Coupling Checker {kind} report ({stamp})\n\n"
                   f"```\n{body}```\n", encoding="utf-8")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────

ALL_RULES = (check_import_fanout, check_class_coupling, check_external_calls)


def check_all(path: str, text: str) -> list[Finding]:
    out: list[Finding] = []
    for fn in ALL_RULES:
        out.extend(fn(path, text))
    return sorted(out, key=lambda f: (f.file, f.line))


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="PM Best Practices: Beck — coupling checker")
    p.add_argument("--vault", default=None,
                   help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True,
                   help="Print only (default)")
    p.add_argument("--apply", action="store_true",
                   help="Also write records into the vault")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")
    s = sub.add_parser("rules",
                       help="Check coupling smells on Python source")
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
    print("PM Best Practices: beck coupling — Self-Test Suite")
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

    def t_low_imports():
        src = ("import os\nimport sys\n")
        fs = check_all("t.py", src)
        assert not any(f.rule == "import-fanout" for f in fs), \
            [f.rule for f in fs]

    def t_high_imports():
        src = "\n".join(f"import mod{i}\n" for i in range(MAX_IMPORTS + 5))
        fs = check_all("t.py", src)
        assert any(f.rule == "import-fanout" for f in fs), \
            [f.rule for f in fs]

    def t_low_class_coupling():
        src = ("class A:\n    pass\n")
        fs = check_all("t.py", src)
        assert not any(f.rule == "class-coupling" for f in fs), \
            [f.rule for f in fs]

    def t_high_class_coupling():
        src = ("class A:\n    pass\n"
               "class B:\n    pass\n"
               "class C:\n    pass\n"
               "class D:\n    pass\n"
               "class E:\n    pass\n"
               "class F:\n    pass\n"
               "class G:\n    def m(self):\n        a = A()\n        b = B()\n        c = C()\n        d = D()\n        e = E()\n        f = F()\n")
        fs = check_all("t.py", src)
        assert any(f.rule == "class-coupling" for f in fs), \
            [f.rule for f in fs]

    def t_no_external_calls():
        src = ("class A:\n    def m(self):\n        x = 1\n")
        fs = check_all("t.py", src)
        assert not any(f.rule == "external-call-density" for f in fs), \
            [f.rule for f in fs]

    def t_unparseable():
        fs = check_all("bad.py", "def (:\n")
        assert fs and fs[0].rule == "parse"

    def t_report_writer():
        import tempfile, shutil
        vault = Path(tempfile.mkdtemp(prefix="coupling_test_"))
        try:
            out = write_report(vault, "rules", "test body\n")
            assert out.exists() and "test body" in out.read_text()
        finally:
            shutil.rmtree(vault, ignore_errors=True)

    def t_self_analysis_runs():
        assert isinstance(check_all(__file__, Path(__file__).read_text()), list)

    check("low imports not flagged", t_low_imports)
    check("high imports flagged", t_high_imports)
    check("low class coupling not flagged", t_low_class_coupling)
    check("high class coupling flagged", t_high_class_coupling)
    check("no external calls not flagged", t_no_external_calls)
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
        print(f"Max imports: {MAX_IMPORTS}")
        print(f"Max class refs: {MAX_CLASS_REFS}")
        print(f"Max external calls: {MAX_EXTERNAL_CALLS}")
        return 0

    print(f"Unknown command: {args.command}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
