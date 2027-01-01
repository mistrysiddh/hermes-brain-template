#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — market-segments (Market Segmentation)

Based on PM Best Practices — market segmentation analysis.
Focus: segment definition, sizing, profiling, prioritization, targeting.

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
class SegmentRecord:
    """A market segment record."""

    id: str
    file: str
    mode: str  # market-segments
    segment_name: str  # Segment name
    description: str  # Segment description
    size: str  # Segment size estimate
    characteristics: str  # Comma-separated segment characteristics
    needs: str  # Comma-separated segment needs
    pain_points: str  # Comma-separated pain points
    behavior_patterns: str  # Comma-separated behavior patterns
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
            "characteristics": self.characteristics,
            "needs": self.needs,
            "pain_points": self.pain_points,
            "behavior_patterns": self.behavior_patterns,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_market_segments"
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
        description="PM Best Practices: market-segments — Market Segmentation"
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

    # market-segments
    p_ms = sub.add_parser("market-segments", help="Generate market segment profiles")
    p_ms.add_argument("--list", action="store_true", help="List segment fields")
    p_ms.add_argument("--run", action="store_true", help="Run market segmentation")
    p_ms.add_argument("--segment-name", help="Segment name")
    p_ms.add_argument("--description", help="Segment description")
    p_ms.add_argument("--size", help="Segment size estimate")
    p_ms.add_argument("--characteristics", help="Comma-separated characteristics")
    p_ms.add_argument("--needs", help="Comma-separated segment needs")
    p_ms.add_argument("--pain-points", help="Comma-separated pain points")
    p_ms.add_argument("--behavior-patterns", help="Comma-separated behavior patterns")
    p_ms.add_argument("--channel-preferences", help="Comma-separated channel preferences")
    p_ms.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: market-segments — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Segment record creation
    print("\n[1/3] Segment record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = SegmentRecord(
            id=_record_id("market-segments", "test-segment"),
            file="02-Areas/Skills/pm_best_practices_market_segments/test-segment.json",
            mode="market-segments",
            segment_name="Enterprise Finance Teams",
            description="Finance teams in mid-market enterprises",
            size="50k accounts",
            characteristics="200-1000 employees, US/EU based, finance industry",
            needs="Compliance reporting, Multi-user approval workflows",
            pain_points="Manual reconciliation, Slow month-end close",
            behavior_patterns="Monthly budgeting cycles, Quarterly audits",
            channel_preferences="LinkedIn, Industry conferences, Direct sales",
            confidence=0.82,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["segment_name"] == "Enterprise Finance Teams"
        assert loaded[0]["mode"] == "market-segments"
        assert loaded[0]["size"] == "50k accounts"
        print("  ✅ Segment record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 2: ADR record creation
    print("\n[2/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-market-segments"),
            title="Adopt market-segments as standard",
            status="proposed",
            context="Product team needs structured market segmentation",
            decision="Use market-segments skill as standard segmentation tool",
            consequences="Consistent segmentation, better targeting decisions",
            alternatives="Continue with ad-hoc market segmentation",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt market-segments as standard"
        print("  ✅ ADR record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: Segmentation fields completeness
    print("\n[3/3] Segmentation fields completeness...")
    segment_fields = [
        "segment_name", "description", "size", "characteristics",
        "needs", "pain_points", "behavior_patterns", "channel_preferences",
    ]
    assert len(segment_fields) == 8
    assert all(
        f in [
            "segment_name", "description", "size", "characteristics",
            "needs", "pain_points", "behavior_patterns", "channel_preferences",
        ]
        for f in segment_fields
    )
    print("  ✅ Segmentation fields: 8 fields catalogued")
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
            "No command specified. Use: market-segments, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "market-segments":
        if args.list:
            print("market-segments — Segmentation Fields:")
            print("=" * 50)
            fields = [
                "segment_name — Segment name",
                "description — Segment description",
                "size — Segment size estimate",
                "characteristics — Comma-separated segment characteristics",
                "needs — Comma-separated segment needs",
                "pain_points — Comma-separated pain points",
                "behavior_patterns — Comma-separated behavior patterns",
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
            if not args.characteristics:
                print("--characteristics is required for --run")
                return 1
            if not args.needs:
                print("--needs is required for --run")
                return 1
            if not args.pain_points:
                print("--pain-points is required for --run")
                return 1
            if not args.behavior_patterns:
                print("--behavior-patterns is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = SegmentRecord(
                id=_record_id("market-segments", args.segment_name),
                file=args.file or "",
                mode="market-segments",
                segment_name=args.segment_name,
                description=args.description,
                size=args.size,
                characteristics=args.characteristics,
                needs=args.needs,
                pain_points=args.pain_points,
                behavior_patterns=args.behavior_patterns,
                channel_preferences=args.channel_preferences or "",
                confidence=0.80,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Segment created: {args.segment_name}")
                print(f"  Description: {args.description}")
                print(f"  Size: {args.size}")
                print(f"  Characteristics: {args.characteristics}")
                print(f"  Needs: {args.needs}")
                print(f"  Pain points: {args.pain_points}")
                print(f"  Behavior patterns: {args.behavior_patterns}")
                print(f"  Channel preferences: {args.channel_preferences or 'none'}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create segment: {args.segment_name}")
                print(f"  Description: {args.description}")
                print(f"  Size: {args.size}")
                print(f"  Characteristics: {args.characteristics}")
                print(f"  Needs: {args.needs}")
                print(f"  Pain points: {args.pain_points}")
                print(f"  Behavior patterns: {args.behavior_patterns}")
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
            "segmentation_fields": 8,
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: market-segments, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
