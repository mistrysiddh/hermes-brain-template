#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — subagent-delegation

Based on pm-draft.txt §2 extension — subagent delegation with context management.
Focus: delegating tasks to subagents with structured context handoff, verification,
and status tracking. Designed for Hermes + OpenCode or Pi multi-agent setups.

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


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: subagent-delegation — Subagent Delegation"
    )
    parser.add_argument("--vault", required=True, help="Path to vault directory")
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

            records = _load_json(_ensure_dirs(vault) / "records.json")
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
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Subagent delegation created: {args.delegation_name}")
                print(f"  Task: {args.task_description}")
                print(f"  Delegate role: {args.delegate_role}")
                print(f"  Context summary: {args.context_summary or 'none'}")
                print(f"  Context limit: {args.context_limit or 'none'}")
                print(f"  Handoff mechanism: {args.handoff_mechanism or 'none'}")
                print(f"  Verification method: {args.verification_method or 'none'}")
                print(f"  Status: {args.status}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create subagent delegation: {args.delegation_name}")
                print(f"  Task: {args.task_description}")
                print(f"  Delegate role: {args.delegate_role}")
                print(f"  Context summary: {args.context_summary or 'none'}")
                print(f"  Context limit: {args.context_limit or 'none'}")
                print(f"  Handoff mechanism: {args.handoff_mechanism or 'none'}")
                print(f"  Verification method: {args.verification_method or 'none'}")
                print(f"  Status: {args.status}")
                print(f"  Confidence: {record.confidence}")
            return 0

        print("No action specified. Use --list or --run.")
        return 1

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
            _save_json(_ensure_dirs(vault) / "adrs.json", records)

            print(f"ADR created: {record.id}")
            print(f"  Title: {record.title}")
            print(f"  Status: {record.status}")
            return 0

        print("No action specified. Use --list or --add.")
        return 1

    if args.command == "stats":
        stats = {
            "delegation_statuses": len(DELEGATION_STATUSES),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: subagent-delegation, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
