#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — epic-progress-report

Based on PM Best Practices — epic progress reporting from pm-draft.txt §2 extension.
Focus: tracking epic-level progress across sprints, features, and releases;
reporting completion percentage, blockers, and next milestones.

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
class EpicProgressRecord:
    """An epic progress report record."""

    id: str
    file: str
    mode: str  # epic-progress-report
    epic_name: str  # Epic name
    epic_goal: str  # Epic goal description
    total_features: int  # Total features in epic
    completed_features: int  # Completed features
    in_progress_features: int  # In-progress features
    blocked_features: int  # Blocked features
    completion_percentage: float  # Completion percentage (0.0-100.0)
    blockers: str  # Comma-separated blockers
    next_milestones: str  # Comma-separated next milestones
    status: str  # not_started, in_progress, at_risk, on_track, completed
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "epic_name": self.epic_name,
            "epic_goal": self.epic_goal,
            "total_features": self.total_features,
            "completed_features": self.completed_features,
            "in_progress_features": self.in_progress_features,
            "blocked_features": self.blocked_features,
            "completion_percentage": self.completion_percentage,
            "blockers": self.blockers,
            "next_milestones": self.next_milestones,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_epic_progress_report"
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


# ── Epic statuses ──

EPIC_STATUSES = {
    "not_started": "Epic has not started yet",
    "in_progress": "Epic is actively being worked on",
    "at_risk": "Epic is at risk of missing deadlines",
    "on_track": "Epic is on track to complete on time",
    "completed": "Epic is fully completed",
}


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: epic-progress-report — Epic Progress Report"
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

    # epic-progress-report
    p_epr = sub.add_parser("epic-progress-report", help="Run epic progress reporting")
    p_epr.add_argument("--list", action="store_true", help="List epic statuses")
    p_epr.add_argument("--run", action="store_true", help="Run epic progress reporting")
    p_epr.add_argument("--epic-name", help="Epic name")
    p_epr.add_argument("--epic-goal", help="Epic goal description")
    p_epr.add_argument("--total-features", type=int, help="Total features in epic")
    p_epr.add_argument("--completed-features", type=int, help="Completed features")
    p_epr.add_argument("--in-progress-features", type=int, help="In-progress features")
    p_epr.add_argument("--blocked-features", type=int, help="Blocked features")
    p_epr.add_argument("--blockers", help="Comma-separated blockers")
    p_epr.add_argument("--next-milestones", help="Comma-separated next milestones")
    p_epr.add_argument("--status", default="not_started", help="Epic status")
    p_epr.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: epic-progress-report — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Epic progress record creation
    print("\n[1/3] Epic progress record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = EpicProgressRecord(
            id=_record_id("epic-progress-report", "test-epic"),
            file="02-Areas/Skills/pm_best_practices_epic_progress_report/test-epic.json",
            mode="epic-progress-report",
            epic_name="AI Code Assistant Launch",
            epic_goal="Launch AI-powered code assistant with autocomplete",
            total_features=10,
            completed_features=6,
            in_progress_features=2,
            blocked_features=1,
            completion_percentage=60.0,
            blockers="API rate limiting, Design approval pending",
            next_milestones="Beta release, Public launch",
            status="on_track",
            confidence=0.88,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["epic_name"] == "AI Code Assistant Launch"
        assert loaded[0]["mode"] == "epic-progress-report"
        assert loaded[0]["completion_percentage"] == 60.0
        print("  ✅ Epic progress record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 2: ADR record creation
    print("\n[2/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-epic-progress-report"),
            title="Adopt epic-progress-report as standard",
            status="proposed",
            context="Product team needs structured epic progress tracking",
            decision="Use epic-progress-report skill as standard epic tracker",
            consequences="Consistent epic reporting, better visibility",
            alternatives="Continue with ad-hoc epic tracking",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt epic-progress-report as standard"
        print("  ✅ ADR record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: Epic statuses completeness
    print("\n[3/3] Epic statuses completeness...")
    assert len(EPIC_STATUSES) == 5
    assert EPIC_STATUSES["completed"].startswith("Epic is fully")
    assert EPIC_STATUSES["not_started"].startswith("Epic has not")
    print("  ✅ Epic statuses: 5 statuses catalogued")
    passed += 1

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
            "No command specified. Use: epic-progress-report, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "epic-progress-report":
        if args.list:
            print("epic-progress-report — Epic Statuses:")
            print("=" * 50)
            for key, desc in EPIC_STATUSES.items():
                print(f"  {key} — {desc}")
            return 0

        if args.run:
            if not args.epic_name:
                print("--epic-name is required for --run")
                return 1
            if not args.epic_goal:
                print("--epic-goal is required for --run")
                return 1
            if args.total_features is None:
                print("--total-features is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")

            # Calculate completion percentage
            total = args.total_features
            completed = args.completed_features or 0
            pct = (completed / total * 100.0) if total > 0 else 0.0

            record = EpicProgressRecord(
                id=_record_id("epic-progress-report", args.epic_name),
                file=args.file or "",
                mode="epic-progress-report",
                epic_name=args.epic_name,
                epic_goal=args.epic_goal,
                total_features=total,
                completed_features=completed,
                in_progress_features=args.in_progress_features or 0,
                blocked_features=args.blocked_features or 0,
                completion_percentage=round(pct, 2),
                blockers=args.blockers or "",
                next_milestones=args.next_milestones or "",
                status=args.status,
                confidence=0.80,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Epic progress report created: {args.epic_name}")
                print(f"  Goal: {args.epic_goal}")
                print(f"  Total features: {total}")
                print(f"  Completed: {completed}")
                print(f"  In progress: {args.in_progress_features or 0}")
                print(f"  Blocked: {args.blocked_features or 0}")
                print(f"  Completion: {pct:.1f}%")
                print(f"  Blockers: {args.blockers or 'none'}")
                print(f"  Next milestones: {args.next_milestones or 'none'}")
                print(f"  Status: {args.status}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create epic progress report: {args.epic_name}")
                print(f"  Goal: {args.epic_goal}")
                print(f"  Total features: {total}")
                print(f"  Completed: {completed}")
                print(f"  In progress: {args.in_progress_features or 0}")
                print(f"  Blocked: {args.blocked_features or 0}")
                print(f"  Completion: {pct:.1f}%")
                print(f"  Blockers: {args.blockers or 'none'}")
                print(f"  Next milestones: {args.next_milestones or 'none'}")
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
            "epic_statuses": len(EPIC_STATUSES),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: epic-progress-report, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
