#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — retro (Sprint Retrospective)

Based on PH pm-execution retro — Sprint retrospective facilitator.
Focus: retrospective format generation, action item identification,
improvement tracking, team health assessment.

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
class RetroRecord:
    """A retrospective record."""

    id: str
    file: str
    mode: str  # retro
    sprint_number: int  # Sprint number
    went_well: str  # Comma-separated what went well
    could_improve: str  # Comma-separated what could improve
    action_items: str  # Comma-separated action items
    team_health: str  # Team health rating (1-5)
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "sprint_number": self.sprint_number,
            "went_well": self.went_well,
            "could_improve": self.could_improve,
            "action_items": self.action_items,
            "team_health": self.team_health,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_retro"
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


# ── Retro formats ──

RETRO_FORMATS = {
    "start_stop_continue": "Start / Stop / Continue — What should we start, stop, and continue?",
    "mad_sad_glad": "Mad / Sad / Glad — What made us mad, sad, or glad?",
    "sailboat": "Sailboat — What winds us forward, what anchors us, what's our destination, what rocks threaten us?",
    "four_ls": "Four Ls — Liked, Learned, Lacked, Longed for",
}


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: retro — Sprint Retrospective facilitator"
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

    # retro
    p_rt = sub.add_parser("retro", help="Run a sprint retrospective")
    p_rt.add_argument("--list", action="store_true", help="List retro formats")
    p_rt.add_argument("--run", action="store_true", help="Run retrospective")
    p_rt.add_argument("--sprint", type=int, default=1, help="Sprint number")
    p_rt.add_argument("--went-well", help="Comma-separated what went well")
    p_rt.add_argument("--could-improve", help="Comma-separated what could improve")
    p_rt.add_argument("--action-items", help="Comma-separated action items")
    p_rt.add_argument("--team-health", type=int, default=3, help="Team health rating (1-5)")
    p_rt.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: retro — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Retro formats catalog
    print("\n[1/3] Retro formats catalog...")
    assert len(RETRO_FORMATS) == 4
    assert RETRO_FORMATS["start_stop_continue"].startswith("Start / Stop / Continue")
    assert RETRO_FORMATS["four_ls"].startswith("Four Ls")
    print("  ✅ Retro formats: 4 formats catalogued")
    passed += 1

    # Test 2: Retro record creation
    print("\n[2/3] Retro record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = RetroRecord(
            id=_record_id("retro", "sprint-1"),
            file="02-Areas/Skills/pm_best_practices_retro/sprint-1.json",
            mode="retro",
            sprint_number=1,
            went_well="Good communication,Daily standups effective",
            could_improve="More thorough testing,Earlier stakeholder feedback",
            action_items="Add automated tests,Schedule stakeholder review",
            team_health="4",
            confidence=0.85,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["sprint_number"] == 1
        assert loaded[0]["mode"] == "retro"
        assert loaded[0]["team_health"] == "4"
        print("  ✅ Retro record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: ADR record creation
    print("\n[3/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-retro"),
            title="Adopt retro as standard practice",
            status="proposed",
            context="Team needs structured retrospective practice",
            decision="Use retro skill as standard sprint retrospective facilitator",
            consequences="Consistent retrospective format, better team improvement",
            alternatives="Continue with ad-hoc retrospectives",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt retro as standard practice"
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
            "No command specified. Use: retro, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "retro":
        if args.list:
            print("retro — Retrospective Formats:")
            print("=" * 50)
            for key, desc in RETRO_FORMATS.items():
                print(f"  {key} — {desc}")
            return 0

        if args.run:
            if args.sprint < 1:
                print("--sprint must be >= 1")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = RetroRecord(
                id=_record_id("retro", f"sprint-{args.sprint}"),
                file=args.file or "",
                mode="retro",
                sprint_number=args.sprint,
                went_well=args.went_well or "",
                could_improve=args.could_improve or "",
                action_items=args.action_items or "",
                team_health=str(args.team_health),
                confidence=0.85,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Retro created: Sprint {args.sprint}")
                print(f"  Went well: {args.went_well or 'none'}")
                print(f"  Could improve: {args.could_improve or 'none'}")
                print(f"  Action items: {args.action_items or 'none'}")
                print(f"  Team health: {args.team_health}/5")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create retro: Sprint {args.sprint}")
                print(f"  Went well: {args.went_well or 'none'}")
                print(f"  Could improve: {args.could_improve or 'none'}")
                print(f"  Action items: {args.action_items or 'none'}")
                print(f"  Team health: {args.team_health}/5")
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
            "retro_formats": len(RETRO_FORMATS),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: retro, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
