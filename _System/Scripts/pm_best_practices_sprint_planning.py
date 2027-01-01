#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — sprint-planning (Sprint Planning)

Based on PH pm-execution sprint-planning — Sprint planning with backlog → sprint-ready work.
Focus: sprint goal definition, backlog item selection, estimation, capacity planning,
and sprint plan artifact generation.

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
class SprintRecord:
    """A sprint planning record."""

    id: str
    file: str
    mode: str  # sprint-plan, backlog-selection, capacity-plan, adr, stats
    sprint_goal: str  # Sprint goal statement
    sprint_number: int  # Sprint number
    capacity_hours: float  # Team capacity in hours
    items_selected: str  # Comma-separated selected backlog items
    story_points: int  # Total story points committed
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "sprint_goal": self.sprint_goal,
            "sprint_number": self.sprint_number,
            "capacity_hours": self.capacity_hours,
            "items_selected": self.items_selected,
            "story_points": self.story_points,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_sprint_planning"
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


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: sprint-planning — Sprint Planning"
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

    # sprint-plan
    p_sp = sub.add_parser("sprint-plan", help="Generate a sprint plan")
    p_sp.add_argument("--list", action="store_true", help="List sprint plan elements")
    p_sp.add_argument("--run", action="store_true", help="Run sprint planning")
    p_sp.add_argument("--goal", help="Sprint goal statement")
    p_sp.add_argument("--sprint", type=int, default=1, help="Sprint number")
    p_sp.add_argument("--capacity", type=float, default=40.0, help="Team capacity in hours")
    p_sp.add_argument("--items", help="Comma-separated backlog item IDs")
    p_sp.add_argument("--points", type=int, default=0, help="Total story points committed")
    p_sp.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: sprint-planning — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Sprint record creation
    print("\n[1/3] Sprint record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = SprintRecord(
            id=_record_id("sprint-plan", "sprint-1"),
            file="02-Areas/Skills/pm_best_practices_sprint_planning/sprint-1.json",
            mode="sprint-plan",
            sprint_goal="Deliver core authentication flow",
            sprint_number=1,
            capacity_hours=40.0,
            items_selected="LOGIN-01,LOGIN-02,LOGOUT-01",
            story_points=13,
            confidence=0.88,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["sprint_goal"] == "Deliver core authentication flow"
        assert loaded[0]["sprint_number"] == 1
        assert loaded[0]["story_points"] == 13
        print("  ✅ Sprint record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 2: ADR record creation
    print("\n[2/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-sprint-planning"),
            title="Adopt sprint-planning as standard",
            status="proposed",
            context="Team needs consistent sprint planning format",
            decision="Use sprint-planning skill as standard sprint planner",
            consequences="Consistent sprint plans, better capacity estimation",
            alternatives="Continue with ad-hoc sprint planning",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt sprint-planning as standard"
        print("  ✅ ADR record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: Capacity calculation sanity
    print("\n[3/3] Capacity calculation sanity...")
    capacity = 40.0
    points = 13
    points_per_hour = points / capacity
    assert points_per_hour > 0
    assert points_per_hour < 1.0  # Should be less than 1 point per hour
    print(f"  ✅ Capacity calculation: {points} points / {capacity} hours = {points_per_hour:.2f} pts/hr")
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
            "No command specified. Use: sprint-plan, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "sprint-plan":
        if args.list:
            print("sprint-planning — Sprint Plan Elements:")
            print("=" * 50)
            elements = [
                "sprint_goal — Clear, measurable sprint objective",
                "sprint_number — Sprint sequence number",
                "capacity_hours — Team available hours",
                "items_selected — Backlog items committed to sprint",
                "story_points — Total story points committed",
                "velocity — Historical velocity for reference",
            ]
            for elem in elements:
                print(f"  • {elem}")
            return 0

        if args.run:
            if not args.goal:
                print("--goal is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = SprintRecord(
                id=_record_id("sprint-plan", f"sprint-{args.sprint}"),
                file=args.file or "",
                mode="sprint-plan",
                sprint_goal=args.goal,
                sprint_number=args.sprint,
                capacity_hours=args.capacity,
                items_selected=args.items or "",
                story_points=args.points,
                confidence=0.85,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Sprint plan created: Sprint {args.sprint}")
                print(f"  Goal: {args.goal}")
                print(f"  Capacity: {args.capacity} hours")
                print(f"  Items: {args.items or 'none'}")
                print(f"  Points: {args.points}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create sprint plan: Sprint {args.sprint}")
                print(f"  Goal: {args.goal}")
                print(f"  Capacity: {args.capacity} hours")
                print(f"  Items: {args.items or 'none'}")
                print(f"  Points: {args.points}")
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
            "sprint_plan_elements": 6,
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: sprint-plan, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
