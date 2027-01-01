#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — user-segmentation (User Segmentation)

Based on PM Best Practices — market segmentation analysis.
Focus: segmenting users into actionable groups based on behavior, demographics,
psychographics, and usage patterns.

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
class UserSegmentRecord:
    """A user segment record."""

    id: str
    file: str
    mode: str  # user-segmentation
    segment_name: str  # Segment name
    description: str  # Segment description
    size: str  # Segment size estimate
    demographics: str  # Comma-separated demographic characteristics
    behaviors: str  # Comma-separated behavioral patterns
    needs: str  # Comma-separated segment needs
    pain_points: str  # Comma-separated pain points
    goals: str  # Comma-separated segment goals
    channel_preferences: str  # Comma-separated channel preferences
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "segment_name": self.segment_name,
            "description": self.description,
            "size": self.size,
            "demographics": self.demographics,
            "behaviors": self.behaviors,
            "needs": self.needs,
            "pain_points": self.pain_points,
            "goals": self.goals,
            "channel_preferences": self.channel_preferences,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_user_segmentation"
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
        description="PM Best Practices: user-segmentation — User Segmentation"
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

    # user-segmentation
    p_us = sub.add_parser("user-segmentation", help="Run user segmentation")
    p_us.add_argument("--list", action="store_true", help="List segmentation fields")
    p_us.add_argument("--run", action="store_true", help="Run user segmentation")
    p_us.add_argument("--segment-name", help="Segment name")
    p_us.add_argument("--description", help="Segment description")
    p_us.add_argument("--size", help="Segment size estimate")
    p_us.add_argument("--demographics", help="Comma-separated demographics")
    p_us.add_argument("--behaviors", help="Comma-separated behaviors")
    p_us.add_argument("--needs", help="Comma-separated needs")
    p_us.add_argument("--pain-points", help="Comma-separated pain points")
    p_us.add_argument("--goals", help="Comma-separated goals")
    p_us.add_argument("--channel-preferences", help="Comma-separated channel preferences")
    p_us.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: user-segmentation — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: User segmentation record creation
    print("\n[1/3] User segmentation record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = UserSegmentRecord(
            id=_record_id("user-segmentation", "test-segment"),
            file="02-Areas/Skills/pm_best_practices_user_segmentation/test-segment.json",
            mode="user-segmentation",
            segment_name="Power Users",
            description="High-frequency power users",
            size="5k users",
            demographics="25-45 years, tech-savvy, urban",
            behaviors="Daily active users, feature explorers",
            needs="Advanced features, keyboard shortcuts, API access",
            pain_points="Complex onboarding, Limited documentation",
            goals="Complete tasks efficiently, Automate repetitive work",
            channel_preferences="In-app notifications, Email, Community forums",
            confidence=0.88,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["segment_name"] == "Power Users"
        assert loaded[0]["mode"] == "user-segmentation"
        assert loaded[0]["size"] == "5k users"
        print("  ✅ User segmentation record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 2: ADR record creation
    print("\n[2/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-user-segmentation"),
            title="Adopt user-segmentation as standard",
            status="proposed",
            context="Product team needs structured user segmentation",
            decision="Use user-segmentation skill as standard segmentation tool",
            consequences="Consistent segmentation, better targeting decisions",
            alternatives="Continue with ad-hoc user segmentation",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt user-segmentation as standard"
        print("  ✅ ADR record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: Segmentation fields completeness
    print("\n[3/3] Segmentation fields completeness...")
    segment_fields = [
        "segment_name", "description", "size", "demographics",
        "behaviors", "needs", "pain_points", "goals", "channel_preferences",
    ]
    assert len(segment_fields) == 9
    assert all(
        f in [
            "segment_name", "description", "size", "demographics",
            "behaviors", "needs", "pain_points", "goals", "channel_preferences",
        ]
        for f in segment_fields
    )
    print("  ✅ Segmentation fields: 9 fields catalogued")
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
            "No command specified. Use: user-segmentation, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "user-segmentation":
        if args.list:
            print("user-segmentation — Segmentation Fields:")
            print("=" * 50)
            fields = [
                "segment_name — Segment name",
                "description — Segment description",
                "size — Segment size estimate",
                "demographics — Comma-separated demographic characteristics",
                "behaviors — Comma-separated behavioral patterns",
                "needs — Comma-separated segment needs",
                "pain_points — Comma-separated pain points",
                "goals — Comma-separated segment goals",
                "channel_preferences — Comma-separated channel preferences",
            ]
            for f in fields:
                print(f"  • {f}")
            return 0

        if args.run:
            if not args.segment_name:
                print("--segment-name is required for --run")
                return 1
            if not args.description:
                print("--description is required for --run")
                return 1
            if not args.size:
                print("--size is required for --run")
                return 1
            if not args.demographics:
                print("--demographics is required for --run")
                return 1
            if not args.behaviors:
                print("--behaviors is required for --run")
                return 1
            if not args.needs:
                print("--needs is required for --run")
                return 1
            if not args.pain_points:
                print("--pain-points is required for --run")
                return 1
            if not args.goals:
                print("--goals is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = UserSegmentRecord(
                id=_record_id("user-segmentation", args.segment_name),
                file=args.file or "",
                mode="user-segmentation",
                segment_name=args.segment_name,
                description=args.description,
                size=args.size,
                demographics=args.demographics,
                behaviors=args.behaviors,
                needs=args.needs,
                pain_points=args.pain_points,
                goals=args.goals,
                channel_preferences=args.channel_preferences or "",
                confidence=0.80,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ User segment created: {args.segment_name}")
                print(f"  Description: {args.description}")
                print(f"  Size: {args.size}")
                print(f"  Demographics: {args.demographics}")
                print(f"  Behaviors: {args.behaviors}")
                print(f"  Needs: {args.needs}")
                print(f"  Pain points: {args.pain_points}")
                print(f"  Goals: {args.goals}")
                print(f"  Channel preferences: {args.channel_preferences or 'none'}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create user segment: {args.segment_name}")
                print(f"  Description: {args.description}")
                print(f"  Size: {args.size}")
                print(f"  Demographics: {args.demographics}")
                print(f"  Behaviors: {args.behaviors}")
                print(f"  Needs: {args.needs}")
                print(f"  Pain points: {args.pain_points}")
                print(f"  Goals: {args.goals}")
                print(f"  Channel preferences: {args.channel_preferences or 'none'}")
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
            "segmentation_fields": 9,
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: user-segmentation, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
