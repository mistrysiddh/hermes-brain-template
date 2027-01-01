#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Kent Beck / Bertrand Meyer Cohesion Analyzer (issue #86).

Read-only static analysis of Python classes for cohesion (LCOM - Lack of
Cohesion of Methods).

Checks:
  1. LCOM1: For each class, counts method pairs that share instance variables
     vs. those that don't. LCOM1 = |P - Q| where P = pairs that share no
     instance variables, Q = pairs that share at least one. Positive LCOM1
     indicates low cohesion.
  2. Tight class: class with many methods but few shared instance variables.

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

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_beck_meyer_cohesion"

MAX_LCOM1 = 3
MIN_METHODS_FOR_LCOM = 3


@dataclass
class Finding:
    rule: str   # high-lcom | low-cohesion-class | parse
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


# ── rule: LCOM cohesion ─────────────────────────────────────────────────────

def check_cohesion(path: str, text: str) -> list[Finding]:
    """Compute LCOM1 for each class in the file."""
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
            if len(methods) < MIN_METHODS_FOR_LCOM:
                continue

            # Collect instance variables accessed per method (self.xxx)
            method_ivars: dict[str, set[str]] = {}
            for m in methods:
                ivars: set[str] = set()
                for child in ast.walk(m):
                    if isinstance(child, ast.Attribute):
                        if isinstance(child.value, ast.Name) and child.value.id == "self":
                            ivars.add(child.attr)
                method_ivars[m.name] = ivars

            # Compute LCOM1: |P - Q| where
            # P = method pairs sharing no instance variables
            # Q = method pairs sharing at least one instance variable
            method_names = list(method_ivars.keys())
            p_count = 0  # pairs sharing no ivars
            q_count = 0  # pairs sharing at least one ivar
            for i in range(len(method_names)):
                for j in range(i + 1, len(method_names)):
                    ivars_i = method_ivars[method_names[i]]
                    ivars_j = method_ivars[method_names[j]]
                    if ivars_i & ivars_j:
                        q_count += 1
                    else:
                        p_count += 1

            lcom1 = p_count - q_count
            if lcom1 >= MAX_LCOM1:
                out.append(Finding("high-lcom", path, node.lineno,
                                   node.name, lcom1, MAX_LCOM1,
                                   f"LCOM1={lcom1} (> {MAX_LCOM1}) — low cohesion",
                                   True))

            # Also flag tight classes: many methods, few shared ivars
            total_pairs = len(method_names) * (len(method_names) - 1) // 2
            if total_pairs > 0 and q_count == 0 and len(method_names) >= 3:
                out.append(Finding("low-cohesion-class", path, node.lineno,
                                   node.name, len(method_names), MIN_METHODS_FOR_LCOM,
                                   f"{len(method_names)} methods, zero shared ivars",
                                   True))

    return out


# ── reporting ───────────────────────────────────────────────────────────────

def render_findings(findings: list[Finding], limit: int = 15) -> str:
    if not findings:
        return "No cohesion issues found.\n"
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
    out.write_text(f"# Cohesion Analyzer {kind} report ({stamp})\n\n"
                   f"```\n{body}```\n", encoding="utf-8")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────

ALL_RULES = (check_cohesion,)


def check_all(path: str, text: str) -> list[Finding]:
    out: list[Finding] = []
    for fn in ALL_RULES:
        out.extend(fn(path, text))
    return sorted(out, key=lambda f: (f.file, f.line))


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="PM Best Practices: Beck/Meyer — cohesion analyzer")
    p.add_argument("--vault", default=None,
                   help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True,
                   help="Print only (default)")
    p.add_argument("--apply", action="store_true",
                   help="Also write records into the vault")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")
    s = sub.add_parser("rules",
                       help="Check cohesion on Python source")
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
    print("PM Best Practices: beck/meyer cohesion — Self-Test Suite")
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

    def t_cohesive_class():
        src = ("class Point:\n"
               "    def __init__(self):\n"
               "        self.x = 0\n"
               "        self.y = 0\n"
               "    def move(self, dx, dy):\n"
               "        self.x += dx\n"
               "        self.y += dy\n"
               "    def distance(self):\n"
               "        return (self.x ** 2 + self.y ** 2) ** 0.5\n")
        fs = check_all("t.py", src)
        assert not any(f.rule == "high-lcom" for f in fs), \
            [f.rule for f in fs]

    def t_incohesive_class():
        src = ("class Incohesive:\n"
               "    def method_a(self):\n"
               "        self.a = 1\n"
               "    def method_b(self):\n"
               "        self.b = 2\n"
               "    def method_c(self):\n"
               "        self.c = 3\n")
        fs = check_all("t.py", src)
        assert any(f.rule == "high-lcom" for f in fs), \
            [f.rule for f in fs]

    def t_low_cohesion_class():
        src = ("class Loose:\n"
               "    def m1(self):\n"
               "        self.x = 1\n"
               "    def m2(self):\n"
               "        self.y = 2\n"
               "    def m3(self):\n"
               "        self.z = 3\n")
        fs = check_all("t.py", src)
        assert any(f.rule == "low-cohesion-class" for f in fs), \
            [f.rule for f in fs]

    def t_single_method_class():
        src = ("class Simple:\n"
               "    def only_method(self):\n"
               "        self.x = 1\n")
        fs = check_all("t.py", src)
        assert not fs, [f.rule for f in fs]

    def t_unparseable():
        fs = check_all("bad.py", "def (:\n")
        assert fs and fs[0].rule == "parse"

    def t_report_writer():
        import tempfile, shutil
        vault = Path(tempfile.mkdtemp(prefix="cohesion_test_"))
        try:
            out = write_report(vault, "rules", "test body\n")
            assert out.exists() and "test body" in out.read_text()
        finally:
            shutil.rmtree(vault, ignore_errors=True)

    def t_self_analysis_runs():
        assert isinstance(check_all(__file__, Path(__file__).read_text()), list)

    check("cohesive class passes", t_cohesive_class)
    check("incohesive class flagged (high-lcom)", t_incohesive_class)
    check("low-cohesion class flagged", t_low_cohesion_class)
    check("single-method class not flagged", t_single_method_class)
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
        print(f"Max LCOM1: {MAX_LCOM1}")
        print(f"Min methods for LCOM: {MIN_METHODS_FOR_LCOM}")
        return 0

    print(f"Unknown command: {args.command}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
