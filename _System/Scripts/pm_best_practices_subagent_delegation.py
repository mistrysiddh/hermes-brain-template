#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — subagent-delegation

Based on pm-draft.txt §2 extension — subagent delegation with context management.
Focus: delegating tasks to subagents with structured context handoff, verification,
and status tracking. Designed for Hermes + OpenCode or Pi multi-agent setups.

Caps (added after reading "Recursive Language Models", arXiv 2512.24601, discussion #28):
the paper reports exploding sub-call counts and a heavy cost tail as an open problem. A
delegation can now record --max-subcalls, --max-cost-usd and --max-depth, record usage
(`usage`), and be gated (`check`).

HONEST LIMIT: THIS SKILL SPAWNS NOTHING, SO IT CANNOT ENFORCE A CAP. It records the limits
and tells you, with an exit code, whether one more sub-call is allowed. Whoever actually
launches subagents must call `check` first and obey it, and must report real usage via
`usage`. A cap nobody consults is only a number on a page. Counts and costs here are what
you report, not what was measured.

Multi-harness compliant: --vault, --dry-run default, --apply, stdlib-only, --test.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import hashlib
import json


@dataclass
class DelegationRecord:
    """A subagent delegation record with context management."""

    id: str
    file: str
    mode: str  # subagent-delegation
    delegation_name: str  # Name of the delegation
    task_description: str  # What task is being delegated
    delegate_role: str  # Role of the subagent (researcher, coder, reviewer, etc.)
    context_summary: str  # Summary of context passed to subagent
    context_limit: str  # Token/context limit for subagent
    handoff_mechanism: str  # How handoff happens (shared file, message, memory, etc.)
    verification_method: str  # How results are verified
    status: str  # draft, active, completed, failed
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    # Caps (None = no cap). Older records without these keys load as uncapped.
    max_subcalls: int | None = None
    max_cost_usd: float | None = None
    max_depth: int | None = None
    subcalls_used: int = 0
    cost_used_usd: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "delegation_name": self.delegation_name,
            "task_description": self.task_description,
            "delegate_role": self.delegate_role,
            "context_summary": self.context_summary,
            "context_limit": self.context_limit,
            "handoff_mechanism": self.handoff_mechanism,
            "verification_method": self.verification_method,
            "status": self.status,
            "confidence": self.confidence,
            "created_at": self.created_at,
            "max_subcalls": self.max_subcalls,
            "max_cost_usd": self.max_cost_usd,
            "max_depth": self.max_depth,
            "subcalls_used": self.subcalls_used,
            "cost_used_usd": self.cost_used_usd,
        }


@dataclass
class ADRecord:
    """An Architecture Decision Record."""

    id: str
    title: str
    status: str  # proposed, accepted, rejected, superseded
    context: str = ""
    decision: str = ""
    consequences: str = ""
    alternatives: str = ""
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status,
            "context": self.context,
            "decision": self.decision,
            "consequences": self.consequences,
            "alternatives": self.alternatives,
            "created_at": self.created_at,
        }


# ── Helpers ──────────────────────────────────────────────────────────────────

def _record_id(prefix: str, text: str) -> str:
    h = hashlib.sha256(f"{prefix}:{text}".encode()).hexdigest()[:12]
    return f"{prefix}:{h}"


def _ensure_dirs(vault: Path) -> Path:
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_subagent_delegation"
    dir_path.mkdir(parents=True, exist_ok=True)
    return dir_path


def _load_json(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
        return []
    except (json.JSONDecodeError, OSError):
        return []


def _save_json(path: Path, data: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


# ── Delegation statuses ──

DELEGATION_STATUSES = {
    "draft": "Delegation is planned but not yet assigned",
    "active": "Subagent is actively working on the task",
    "completed": "Task completed and results verified",
    "failed": "Task failed or could not be completed",
}


# ── Caps ─────────────────────────────────────────────────────────────────────

import math  # noqa: E402


def parse_cap_int(label: str, value: Any, minimum: int) -> int | None:
    """None stays None (no cap). Otherwise an integer >= minimum, or ValueError."""
    if value is None:
        return None
    try:
        n = int(str(value).strip())
    except ValueError:
        raise ValueError(f"{label} must be an integer, got {value!r}") from None
    if n < minimum:
        raise ValueError(f"{label} must be at least {minimum}, got {n}")
    return n


def parse_cap_cost(label: str, value: Any, allow_zero: bool = False) -> float | None:
    if value is None:
        return None
    try:
        x = float(str(value).strip())
    except ValueError:
        raise ValueError(f"{label} must be a number, got {value!r}") from None
    if math.isnan(x) or math.isinf(x) or x < 0 or (x == 0 and not allow_zero):
        raise ValueError(f"{label} must be a finite number {'>= 0' if allow_zero else '> 0'}, got {value!r}")
    return x


def evaluate_cap(rec: dict[str, Any], depth: int | None = None) -> dict[str, Any]:
    """Decide whether ONE MORE sub-call is allowed. Older records without cap keys count as uncapped.

    status: no-cap | within-cap | at-cap | over-cap | depth-exceeded
    allowed is True only for no-cap and within-cap.
    """
    ms, mc, md = rec.get("max_subcalls"), rec.get("max_cost_usd"), rec.get("max_depth")
    used, spent = int(rec.get("subcalls_used") or 0), float(rec.get("cost_used_usd") or 0.0)
    reasons: list[str] = []
    status = "no-cap" if ms is None and mc is None and md is None else "within-cap"
    if depth is not None and md is not None and depth > md:
        status = "depth-exceeded"
        reasons.append(f"depth {depth} exceeds max depth {md}")
    for label, now, cap, fmt in (("sub-calls", used, ms, "{:d}"), ("cost", spent, mc, "${:.4f}")):
        if cap is None:
            continue
        if now > cap:
            status = "over-cap" if status != "depth-exceeded" else status
            reasons.append(f"{label} {fmt.format(now)} is over the cap {fmt.format(cap)}")
        elif now == cap:
            status = "at-cap" if status in {"within-cap"} else status
            reasons.append(f"{label} {fmt.format(now)} has reached the cap {fmt.format(cap)}")
    return {"name": rec.get("delegation_name"), "status": status, "allowed": status in {"no-cap", "within-cap"},
            "subcalls_used": used, "max_subcalls": ms, "cost_used_usd": spent, "max_cost_usd": mc,
            "max_depth": md, "reasons": reasons}


def find_record(records: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    rid = _record_id("subagent-delegation", name)
    return next((r for r in records if r.get("id") == rid), None)


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: subagent-delegation — Subagent Delegation"
    )
    parser.add_argument("--vault", default=None, help="Path to vault directory (not needed for --test)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Dry run mode (default)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply changes (overrides --dry-run)",
    )
    parser.add_argument("--test", action="store_true", help="Run self-test suite")

    sub = parser.add_subparsers(dest="command")

    # subagent-delegation
    p_dl = sub.add_parser("subagent-delegation", help="Run subagent delegation")
    p_dl.add_argument("--list", action="store_true", help="List delegation statuses")
    p_dl.add_argument("--run", action="store_true", help="Run subagent delegation")
    p_dl.add_argument("--delegation-name", help="Delegation name")
    p_dl.add_argument("--task-description", help="Task being delegated")
    p_dl.add_argument("--delegate-role", help="Subagent role (researcher, coder, reviewer, etc.)")
    p_dl.add_argument("--context-summary", help="Summary of context passed to subagent")
    p_dl.add_argument("--context-limit", help="Token/context limit for subagent")
    p_dl.add_argument("--handoff-mechanism", help="Handoff mechanism (shared file, message, memory, etc.)")
    p_dl.add_argument("--verification-method", help="How results are verified")
    p_dl.add_argument("--status", default="draft", help="draft/active/completed/failed")
    p_dl.add_argument("--file", help="Output file path (relative to vault)")
    p_dl.add_argument("--max-subcalls", help="Cap on sub-calls (integer >= 1)")
    p_dl.add_argument("--max-cost-usd", help="Cap on spend in USD (number > 0)")
    p_dl.add_argument("--max-depth", help="Cap on recursion depth (integer >= 0; 0 = no sub-calls)")

    # usage
    p_us = sub.add_parser("usage", help="Report sub-calls and spend used by a delegation")
    p_us.add_argument("--delegation-name", required=True)
    p_us.add_argument("--add-subcalls", default="0", help="Sub-calls to add to the running total")
    p_us.add_argument("--add-cost-usd", default="0", help="Spend in USD to add to the running total")

    # check
    p_ck = sub.add_parser("check", help="Gate: exit 0 only if ONE MORE sub-call is allowed")
    p_ck.add_argument("--delegation-name", required=True)
    p_ck.add_argument("--depth", help="Recursion depth of the sub-call about to be made")
    p_ck.add_argument("--json", action="store_true")

    # adr
    p_adr = sub.add_parser("adr", help="Architecture Decision Record")
    p_adr.add_argument("--list", action="store_true", help="List ADRs")
    p_adr.add_argument("--add", action="store_true", help="Add an ADR")
    p_adr.add_argument("--title", help="ADR title")
    p_adr.add_argument("--status", default="proposed", help="proposed/accepted/rejected/superseded")
    p_adr.add_argument("--context", help="Context")
    p_adr.add_argument("--decision", help="Decision")
    p_adr.add_argument("--consequences", help="Consequences")
    p_adr.add_argument("--alternatives", help="Alternatives considered")

    # stats
    sub.add_parser("stats", help="Show PM best practices stats")

    return parser.parse_args()


def cmd_test() -> int:
    """Run self-test suite."""
    print("PM Best Practices: subagent-delegation — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Delegation statuses catalog
    print("\n[1/3] Delegation statuses catalog...")
    assert len(DELEGATION_STATUSES) == 4
    assert DELEGATION_STATUSES["completed"].startswith("Task completed")
    assert DELEGATION_STATUSES["draft"].startswith("Delegation is planned")
    print("  ✅ Delegation statuses: 4 statuses catalogued")
    passed += 1

    # Test 2: Delegation record creation
    print("\n[2/3] Delegation record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = DelegationRecord(
            id=_record_id("subagent-delegation", "test-delegation"),
            file="02-Areas/Skills/pm_best_practices_subagent_delegation/test-delegation.json",
            mode="subagent-delegation",
            delegation_name="Research Market Segments",
            task_description="Research competitive market segments for AI code assistant",
            delegate_role="researcher",
            context_summary="Product requirements, target users, competitor list",
            context_limit="4000 tokens",
            handoff_mechanism="shared JSON context file",
            verification_method="cross-check results against source data",
            status="active",
            confidence=0.85,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["delegation_name"] == "Research Market Segments"
        assert loaded[0]["mode"] == "subagent-delegation"
        assert loaded[0]["delegate_role"] == "researcher"
        assert loaded[0]["status"] == "active"
        print("  ✅ Delegation record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: ADR record creation
    print("\n[3/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-subagent-delegation"),
            title="Adopt subagent-delegation as standard",
            status="proposed",
            context="Hermes + OpenCode/Pi multi-agent setup needs structured delegation",
            decision="Use subagent-delegation skill as standard delegation tool",
            consequences="Consistent delegation, better context management",
            alternatives="Continue with ad-hoc subagent delegation",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt subagent-delegation as standard"
        print("  ✅ ADR record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # ── Cap field tests (added with the cap feature) ──
    import subprocess

    def check(label: str, fn) -> None:
        nonlocal passed, failed
        try:
            fn()
            print(f"  ✅ {label}")
            passed += 1
        except Exception as exc:  # noqa: BLE001
            print(f"  ❌ {label}: {type(exc).__name__}: {exc}")
            failed += 1

    print("\n[caps] cap field tests...")
    tdir = tempfile.mkdtemp()
    recs_rel = Path("02-Areas") / "Skills" / "pm_best_practices_subagent_delegation" / "records.json"

    def cli(vault_dir: str, *argv: str, apply: bool = False) -> subprocess.CompletedProcess:
        pre = [sys.executable, __file__, "--vault", vault_dir] + (["--apply"] if apply else [])
        return subprocess.run(pre + list(argv), capture_output=True, text=True, timeout=60)

    def fresh() -> str:
        return tempfile.mkdtemp(dir=tdir)

    RUN = ["subagent-delegation", "--run", "--delegation-name", "d1", "--task-description", "t", "--delegate-role", "coder"]

    def t_evaluate():
        base = {"delegation_name": "x"}
        assert evaluate_cap(base)["status"] == "no-cap" and evaluate_cap(base)["allowed"], "legacy record = uncapped"
        r = {**base, "max_subcalls": 3, "subcalls_used": 2}
        assert evaluate_cap(r)["status"] == "within-cap" and evaluate_cap(r)["allowed"]
        assert evaluate_cap({**r, "subcalls_used": 3})["status"] == "at-cap"
        assert not evaluate_cap({**r, "subcalls_used": 3})["allowed"], "at the cap: no further call"
        assert evaluate_cap({**r, "subcalls_used": 4})["status"] == "over-cap"
        c = {**base, "max_cost_usd": 1.0, "cost_used_usd": 1.0}
        assert evaluate_cap(c)["status"] == "at-cap" and not evaluate_cap(c)["allowed"]
        d = {**base, "max_depth": 0}
        assert evaluate_cap(d, depth=1)["status"] == "depth-exceeded" and not evaluate_cap(d, depth=1)["allowed"]
        assert evaluate_cap(d, depth=0)["allowed"], "depth equal to the cap is fine"
        both = {**base, "max_subcalls": 1, "subcalls_used": 1, "max_cost_usd": 1.0, "cost_used_usd": 2.0}
        assert evaluate_cap(both)["status"] == "over-cap", "the worse condition wins"

    def t_validation():
        for fn, args in ((parse_cap_int, ("x", "0", 1)), (parse_cap_int, ("x", "abc", 1)), (parse_cap_int, ("x", "2.5", 0)),
                         (parse_cap_int, ("x", "-1", 0)), (parse_cap_cost, ("x", "0")), (parse_cap_cost, ("x", "-3")),
                         (parse_cap_cost, ("x", "nan")), (parse_cap_cost, ("x", "inf")), (parse_cap_cost, ("x", "abc"))):
            try:
                fn(*args)
            except ValueError:
                continue
            raise AssertionError(f"accepted {args}")
        assert parse_cap_int("x", None, 1) is None and parse_cap_int("x", "0", 0) == 0
        assert parse_cap_cost("x", "0", allow_zero=True) == 0.0 and parse_cap_cost("x", "0.5") == 0.5

    def t_dry_run_writes_nothing():
        v = fresh()
        r = cli(v, *RUN, "--max-subcalls", "5")
        assert r.returncode == 0 and "[DRY-RUN]" in r.stdout and "nothing written" in r.stdout, r.stdout
        assert not (Path(v) / recs_rel).exists(), "dry-run --run must not write"
        cli(v, *RUN, apply=True)
        assert (Path(v) / recs_rel).exists()
        before = (Path(v) / recs_rel).read_text()
        cli(v, "usage", "--delegation-name", "d1", "--add-subcalls", "9")
        assert (Path(v) / recs_rel).read_text() == before, "dry-run usage must not write"
        a = cli(v, "adr", "--add", "--title", "T")
        assert "[DRY-RUN]" in a.stdout and not (Path(v) / recs_rel.parent / "adrs.json").exists(), "dry-run adr must not write"
        cli(v, "adr", "--add", "--title", "T", apply=True)
        assert (Path(v) / recs_rel.parent / "adrs.json").exists()

    def t_upsert_keeps_usage():
        v = fresh()
        cli(v, *RUN, "--max-subcalls", "5", apply=True)
        cli(v, "usage", "--delegation-name", "d1", "--add-subcalls", "2", "--add-cost-usd", "0.25", apply=True)
        cli(v, *RUN, "--max-subcalls", "9", apply=True)
        data = json.loads((Path(v) / recs_rel).read_text())
        assert len(data) == 1, f"re-running the same name must not duplicate: {len(data)}"
        assert data[0]["max_subcalls"] == 9 and data[0]["subcalls_used"] == 2 and data[0]["cost_used_usd"] == 0.25, data[0]

    def t_gate_flow():
        v = fresh()
        cli(v, *RUN, "--max-subcalls", "2", apply=True)
        assert cli(v, "check", "--delegation-name", "d1").returncode == 0
        cli(v, "usage", "--delegation-name", "d1", "--add-subcalls", "1", apply=True)
        assert cli(v, "check", "--delegation-name", "d1").returncode == 0, "1 of 2 used: one more allowed"
        cli(v, "usage", "--delegation-name", "d1", "--add-subcalls", "1", apply=True)
        r = cli(v, "check", "--delegation-name", "d1")
        assert r.returncode == 1 and "do NOT" in r.stdout and "reached" in r.stdout, r.stdout
        cli(v, "usage", "--delegation-name", "d1", "--add-subcalls", "1", apply=True)
        assert "over-cap" in cli(v, "check", "--delegation-name", "d1").stdout
        v2 = fresh()
        cli(v2, *RUN, "--max-depth", "0", apply=True)
        assert cli(v2, "check", "--delegation-name", "d1", "--depth", "1").returncode == 1
        assert cli(v2, "check", "--delegation-name", "d1", "--depth", "0").returncode == 0

    def t_errors_and_warning():
        v = fresh()
        r = cli(v, *RUN)
        assert "WARNING: no cap set" in r.stdout, "uncapped delegation is called out"
        assert "WARNING" not in cli(v, *RUN, "--max-cost-usd", "1.5").stdout
        for bad in (["--max-subcalls", "0"], ["--max-cost-usd", "-1"], ["--max-depth", "x"]):
            b = cli(v, *RUN, *bad)
            assert b.returncode == 1 and "Error:" in b.stdout, (bad, b.stdout)
        assert cli(v, "check", "--delegation-name", "nope").returncode == 1
        cli(v, *RUN, "--max-subcalls", "3", apply=True)
        assert cli(v, "usage", "--delegation-name", "d1", "--add-subcalls", "-2").returncode == 1
        js = cli(v, "check", "--delegation-name", "d1", "--json")
        assert json.loads(js.stdout)["status"] == "within-cap"
        nc = fresh()
        cli(nc, *RUN, apply=True)
        assert "cannot stop anything" in cli(nc, "check", "--delegation-name", "d1").stdout

    def t_legacy_records():
        v = fresh()
        p = Path(v) / recs_rel
        p.parent.mkdir(parents=True)
        legacy = {"id": _record_id("subagent-delegation", "old"), "file": "", "mode": "subagent-delegation",
                  "delegation_name": "old", "task_description": "t", "delegate_role": "coder", "context_summary": "",
                  "context_limit": "", "handoff_mechanism": "", "verification_method": "", "status": "active",
                  "confidence": 0.8, "created_at": "2026-01-01T00:00:00+00:00"}
        p.write_text(json.dumps([legacy]))
        r = cli(v, "check", "--delegation-name", "old")
        assert r.returncode == 0 and "no-cap" in r.stdout, r.stdout
        assert cli(v, "usage", "--delegation-name", "old", "--add-subcalls", "2", apply=True).returncode == 0
        assert json.loads(p.read_text())[0]["subcalls_used"] == 2

    try:
        check("evaluate_cap: all states, legacy = uncapped, worst condition wins", t_evaluate)
        check("cap values validated (rejects 0, negatives, nan, inf, text, decimals)", t_validation)
        check("dry-run writes NOTHING (run, usage, adr); --apply does", t_dry_run_writes_nothing)
        check("re-running a name upserts and keeps reported usage", t_upsert_keeps_usage)
        check("gate flow: allowed -> at-cap exit 1 -> over-cap; depth cap", t_gate_flow)
        check("bad caps exit 1; uncapped warns; unknown name and negative usage rejected; --json pure", t_errors_and_warning)
        check("legacy records without cap keys still load", t_legacy_records)
    finally:
        shutil.rmtree(tdir, ignore_errors=True)

    total = passed + failed
    print(f"\n{'=' * 50}")
    print(f"Results: {passed}/{total} passed, {failed} failed")
    if failed == 0:
        print("✅ ALL TESTS PASSED")
        return 0
    else:
        print("❌ SOME TESTS FAILED")
        return 1


def main() -> int:
    args = parse_args()

    if args.test:
        return cmd_test()

    if not args.command:
        print(
            "No command specified. Use: subagent-delegation, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "subagent-delegation":
        if args.list:
            print("subagent-delegation — Delegation Statuses:")
            print("=" * 50)
            for key, desc in DELEGATION_STATUSES.items():
                print(f"  {key} — {desc}")
            return 0

        if args.run:
            if not args.delegation_name:
                print("--delegation-name is required for --run")
                return 1
            if not args.task_description:
                print("--task-description is required for --run")
                return 1
            if not args.delegate_role:
                print("--delegate-role is required for --run")
                return 1

            try:
                max_subcalls = parse_cap_int("--max-subcalls", args.max_subcalls, 1)
                max_cost = parse_cap_cost("--max-cost-usd", args.max_cost_usd)
                max_depth = parse_cap_int("--max-depth", args.max_depth, 0)
            except ValueError as exc:
                print(f"Error: {exc}")
                return 1

            records_path = vault / "02-Areas" / "Skills" / "pm_best_practices_subagent_delegation" / "records.json"
            records = _load_json(records_path)
            record = DelegationRecord(
                id=_record_id("subagent-delegation", args.delegation_name),
                file=args.file or "",
                mode="subagent-delegation",
                delegation_name=args.delegation_name,
                task_description=args.task_description,
                delegate_role=args.delegate_role,
                context_summary=args.context_summary or "",
                context_limit=args.context_limit or "",
                handoff_mechanism=args.handoff_mechanism or "",
                verification_method=args.verification_method or "",
                status=args.status,
                confidence=0.80,
                max_subcalls=max_subcalls,
                max_cost_usd=max_cost,
                max_depth=max_depth,
            )
            previous = find_record(records, args.delegation_name)
            if previous is not None:  # re-running the same name updates it and keeps the reported usage
                record.subcalls_used = int(previous.get("subcalls_used") or 0)
                record.cost_used_usd = float(previous.get("cost_used_usd") or 0.0)
                record.created_at = previous.get("created_at", record.created_at)
            if args.apply:
                records = [r for r in records if r.get("id") != record.id] + [record.to_dict()]
                _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Subagent delegation {'updated' if previous else 'created'}: {args.delegation_name}")
                print(f"  Task: {args.task_description}")
                print(f"  Delegate role: {args.delegate_role}")
                print(f"  Context summary: {args.context_summary or 'none'}")
                print(f"  Context limit: {args.context_limit or 'none'}")
                print(f"  Handoff mechanism: {args.handoff_mechanism or 'none'}")
                print(f"  Verification method: {args.verification_method or 'none'}")
                print(f"  Status: {args.status}")
                print(f"  Confidence: {record.confidence}")
                print(f"  Caps: sub-calls={max_subcalls or 'none'} cost_usd={max_cost or 'none'} depth={'none' if max_depth is None else max_depth}")
            else:
                print(f"[DRY-RUN] Would {'update' if previous else 'create'} subagent delegation: {args.delegation_name} (nothing written)")
                print(f"  Task: {args.task_description}")
                print(f"  Delegate role: {args.delegate_role}")
                print(f"  Context summary: {args.context_summary or 'none'}")
                print(f"  Context limit: {args.context_limit or 'none'}")
                print(f"  Handoff mechanism: {args.handoff_mechanism or 'none'}")
                print(f"  Verification method: {args.verification_method or 'none'}")
                print(f"  Status: {args.status}")
                print(f"  Confidence: {record.confidence}")
                print(f"  Caps: sub-calls={max_subcalls or 'none'} cost_usd={max_cost or 'none'} depth={'none' if max_depth is None else max_depth}")
            if max_subcalls is None and max_cost is None and max_depth is None:
                print("  WARNING: no cap set. Uncapped delegation can fan out into many sub-calls "
                      "(see discussion #28); consider --max-subcalls / --max-cost-usd.")
            return 0

        print("No action specified. Use --list or --run.")
        return 1

    if args.command in {"usage", "check"}:
        records_path = vault / "02-Areas" / "Skills" / "pm_best_practices_subagent_delegation" / "records.json"
        records = _load_json(records_path)
        rec = find_record(records, args.delegation_name)
        if rec is None:
            print(f"Error: no delegation named {args.delegation_name!r}; create it with subagent-delegation --run first")
            return 1
        if args.command == "usage":
            try:
                add_n = parse_cap_int("--add-subcalls", args.add_subcalls, 0) or 0
                add_c = parse_cap_cost("--add-cost-usd", args.add_cost_usd, allow_zero=True) or 0.0
            except ValueError as exc:
                print(f"Error: {exc}")
                return 1
            updated = {**rec, "subcalls_used": int(rec.get("subcalls_used") or 0) + add_n,
                       "cost_used_usd": round(float(rec.get("cost_used_usd") or 0.0) + add_c, 6)}
            res = evaluate_cap(updated)
            if args.apply:
                _save_json(records_path, [updated if r.get("id") == rec["id"] else r for r in records])
            print(f"{'' if args.apply else '[DRY-RUN] '}{args.delegation_name}: sub-calls {res['subcalls_used']}"
                  f"/{res['max_subcalls'] or '-'}, cost ${res['cost_used_usd']:.4f}/{res['max_cost_usd'] or '-'} -> {res['status']}"
                  + ("" if args.apply else " (not saved; add --apply)"))
            for reason in res["reasons"]:
                print(f"  {reason}")
            return 0
        try:
            depth = parse_cap_int("--depth", args.depth, 0)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        res = evaluate_cap(rec, depth)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(f"{args.delegation_name}: {res['status']} — "
                  + ("ONE MORE sub-call is allowed" if res["allowed"] else "do NOT make another sub-call"))
            for reason in res["reasons"]:
                print(f"  {reason}")
            if res["status"] == "no-cap":
                print("  (no cap set: this check cannot stop anything)")
        return 0 if res["allowed"] else 1

    if args.command == "adr":
        vault = Path(args.vault)
        if not vault.exists():
            print(f"Error: vault not found: {vault}")
            return 1

        if args.list:
            data = _load_json(_ensure_dirs(vault) / "adrs.json")
            print(f"ADR records ({len(data)}):")
            for r in data:
                print(f"  {r['id']}: {r['title']} — {r['status']}")
            return 0

        if args.add:
            if not args.title:
                print("--title is required for --add")
                return 1
            records = _load_json(_ensure_dirs(vault) / "adrs.json")
            record = ADRecord(
                id=_record_id("adr", args.title),
                title=args.title,
                status=args.status,
                context=args.context or "",
                decision=args.decision or "",
                consequences=args.consequences or "",
                alternatives=args.alternatives or "",
            )
            records.append(record.to_dict())
            if args.apply:
                _save_json(_ensure_dirs(vault) / "adrs.json", records)

            print(f"{'ADR created' if args.apply else '[DRY-RUN] Would create ADR (nothing written)'}: {record.id}")
            print(f"  Title: {record.title}")
            print(f"  Status: {record.status}")
            return 0

        print("No action specified. Use --list or --add.")
        return 1

    if args.command == "stats":
        stats = {
            "delegation_statuses": len(DELEGATION_STATUSES),
            "cap_fields": ["max_subcalls", "max_cost_usd", "max_depth"],
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: subagent-delegation, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
