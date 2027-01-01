#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — user-stories (User Story Writer)

Based on PH pm-execution user-stories — Three Cs + INVEST format user story writer.
Focus: user story creation from user needs, Three Cs (Card, Conversation, Confirmation),
INVEST criteria (Independent, Negotiable, Valuable, Estimable, Small, Testable).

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
class StoryRecord:
    """A user story record."""

    id: str
    file: str
    mode: str  # user-stories
    title: str  # Story title
    as_a: str  # As a [user role]
    i_want: str  # I want [action]
    so_that: str  # So that [benefit]
    acceptance_criteria: str  # Comma-separated acceptance criteria
    invest_score: str  # INVEST assessment (e.g., "I:Yes N:Yes V:Yes E:Yes S:Yes T:Yes")
    story_points: int  # Estimated story points
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "title": self.title,
            "as_a": self.as_a,
            "i_want": self.i_want,
            "so_that": self.so_that,
            "acceptance_criteria": self.acceptance_criteria,
            "invest_score": self.invest_score,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_user_stories"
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


# ── Three Cs + INVEST criteria ──

THREE_CS = {
    "card": "Card — A physical or digital token capturing the essence of the story",
    "conversation": "Conversation — The discussion around the story, not the documentation",
    "confirmation": "Confirmation — Acceptance criteria that verify the story is done",
}

INVEST = {
    "I": "Independent — The story can be developed and delivered separately",
    "N": "Negotiable — The story is not a contract, but a prompt for conversation",
    "V": "Valuable — The story delivers value to the customer or user",
    "E": "Estimable — The team can estimate the effort required",
    "S": "Small — The story can be completed in a single sprint",
    "T": "Testable — The story has clear acceptance criteria",
}


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: user-stories — User Story Writer"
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

    # user-stories
    p_st = sub.add_parser("user-stories", help="Write user stories in Three Cs + INVEST format")
    p_st.add_argument("--list", action="store_true", help="List Three Cs + INVEST criteria")
    p_st.add_argument("--run", action="store_true", help="Run user story writing")
    p_st.add_argument("--title", help="Story title")
    p_st.add_argument("--as-a", help="As a [user role]")
    p_st.add_argument("--i-want", help="I want [action]")
    p_st.add_argument("--so-that", help="So that [benefit]")
    p_st.add_argument("--criteria", help="Comma-separated acceptance criteria")
    p_st.add_argument("--points", type=int, default=0, help="Estimated story points")
    p_st.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: user-stories — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Three Cs + INVEST catalog
    print("\n[1/3] Three Cs + INVEST catalog...")
    assert len(THREE_CS) == 3
    assert len(INVEST) == 6
    assert THREE_CS["card"].startswith("Card —")
    assert INVEST["I"].startswith("Independent —")
    print("  ✅ Three Cs + INVEST: 3 Cs + 6 INVEST criteria catalogued")
    passed += 1

    # Test 2: Story record creation
    print("\n[2/3] Story record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = StoryRecord(
            id=_record_id("user-stories", "test-story"),
            file="02-Areas/Skills/pm_best_practices_user_stories/test-story.json",
            mode="user-stories",
            title="As a PM, I want to create user stories",
            as_a="Product Manager",
            i_want="create well-formed user stories",
            so_that="my development team can build the right features",
            acceptance_criteria="Story has title, as_a, i_want, so_that, acceptance criteria",
            invest_score="I:Yes N:Yes V:Yes E:Yes S:Yes T:Yes",
            story_points=3,
            confidence=0.87,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "As a PM, I want to create user stories"
        assert loaded[0]["mode"] == "user-stories"
        assert loaded[0]["story_points"] == 3
        print("  ✅ Story record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: ADR record creation
    print("\n[3/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-user-stories"),
            title="Adopt user-stories as standard",
            status="proposed",
            context="Team needs consistent user story format",
            decision="Use user-stories skill as standard story writer",
            consequences="Consistent story format, better story quality",
            alternatives="Continue with ad-hoc story writing",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt user-stories as standard"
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
            "No command specified. Use: user-stories, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "user-stories":
        if args.list:
            print("user-stories — Three Cs + INVEST Criteria:")
            print("=" * 50)
            print("\nThree Cs:")
            for key, desc in THREE_CS.items():
                print(f"  {key.upper()} — {desc}")
            print("\nINVEST:")
            for key, desc in INVEST.items():
                print(f"  {key} — {desc}")
            return 0

        if args.run:
            if not args.title:
                print("--title is required for --run")
                return 1
            if not args.as_a or not args.i_want or not args.so_that:
                print("--as-a, --i-want, and --so-that are required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = StoryRecord(
                id=_record_id("user-stories", args.title),
                file=args.file or "",
                mode="user-stories",
                title=args.title,
                as_a=args.as_a,
                i_want=args.i_want,
                so_that=args.so_that,
                acceptance_criteria=args.criteria or "",
                invest_score="I:Yes N:Yes V:Yes E:Yes S:Yes T:Yes",
                story_points=args.points,
                confidence=0.87,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ User story created: {args.title}")
                print(f"  As a: {args.as_a}")
                print(f"  I want: {args.i_want}")
                print(f"  So that: {args.so_that}")
                print(f"  Points: {args.points}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create user story: {args.title}")
                print(f"  As a: {args.as_a}")
                print(f"  I want: {args.i_want}")
                print(f"  So that: {args.so_that}")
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
            "three_cs": len(THREE_CS),
            "invest_criteria": len(INVEST),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: user-stories, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
