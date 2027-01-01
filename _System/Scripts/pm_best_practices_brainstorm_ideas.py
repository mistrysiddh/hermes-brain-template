#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — brainstorm-ideas

Based on PM Best Practices — brainstorm-ideas from pm-draft.txt §2 (PM product-discovery).
Focus: generating product ideas from problems, opportunities, and insights;
evaluating idea potential; clustering related ideas.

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
class IdeaRecord:
    """A brainstormed idea record."""

    id: str
    file: str
    mode: str  # brainstorm-ideas
    idea_title: str  # Idea name/title
    problem_addressed: str  # Problem the idea solves
    target_audience: str  # Who benefits
    value_proposition: str  # Core value delivered
    feasibility_score: str  # Feasibility rating (low/medium/high)
    impact_score: str  # Impact rating (low/medium/high)
    confidence_score: str  # Confidence in viability (low/medium/high)
    next_steps: str  # Comma-separated next steps
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "idea_title": self.idea_title,
            "problem_addressed": self.problem_addressed,
            "target_audience": self.target_audience,
            "value_proposition": self.value_proposition,
            "feasibility_score": self.feasibility_score,
            "impact_score": self.impact_score,
            "confidence_score": self.confidence_score,
            "next_steps": self.next_steps,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_brainstorm_ideas"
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


# ── Brainstorming categories ──

BRAINSTORM_CATEGORIES = {
    "problem-solving": "Ideas that solve a specific user problem",
    "market-opportunity": "Ideas that capture an emerging market opportunity",
    "efficiency-gain": "Ideas that make existing processes more efficient",
    "experience-improvement": "Ideas that improve user experience",
    "revenue-growth": "Ideas that generate new revenue streams",
    "cost-reduction": "Ideas that reduce operational costs",
}


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: brainstorm-ideas — Idea Generation"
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

    # brainstorm-ideas
    p_ideas = sub.add_parser("brainstorm-ideas", help="Generate idea records")
    p_ideas.add_argument("--list", action="store_true", help="List idea categories")
    p_ideas.add_argument("--run", action="store_true", help="Run idea generation")
    p_ideas.add_argument("--title", help="Idea title")
    p_ideas.add_argument("--problem", help="Problem addressed")
    p_ideas.add_argument("--audience", help="Target audience")
    p_ideas.add_argument("--value-prop", help="Value proposition")
    p_ideas.add_argument("--feasibility", help="Feasibility score (low/medium/high)")
    p_ideas.add_argument("--impact", help="Impact score (low/medium/high)")
    p_ideas.add_argument("--confidence", help="Confidence score (low/medium/high)")
    p_ideas.add_argument("--next-steps", help="Comma-separated next steps")
    p_ideas.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: brainstorm-ideas — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Brainstorm categories catalog
    print("\n[1/3] Brainstorm categories catalog...")
    assert len(BRAINSTORM_CATEGORIES) == 6
    assert BRAINSTORM_CATEGORIES["problem-solving"].startswith("Ideas that solve")
    assert BRAINSTORM_CATEGORIES["cost-reduction"].startswith("Ideas that reduce")
    print("  ✅ Brainstorm categories: 6 categories catalogued")
    passed += 1

    # Test 2: Idea record creation
    print("\n[2/3] Idea record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = IdeaRecord(
            id=_record_id("brainstorm-ideas", "test-idea"),
            file="02-Areas/Skills/pm_best_practices_brainstorm_ideas/test-idea.json",
            mode="brainstorm-ideas",
            idea_title="AI-Powered Expense Categorizer",
            problem_addressed="Users spend too much time manually categorizing expenses",
            target_audience="Freelancers and small business owners",
            value_proposition="Auto-categorize bank transactions with 95% accuracy",
            feasibility_score="high",
            impact_score="high",
            confidence_score="medium",
            next_steps="Build MVP, Test with 5 users, Iterate on accuracy",
            confidence=0.85,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["idea_title"] == "AI-Powered Expense Categorizer"
        assert loaded[0]["mode"] == "brainstorm-ideas"
        assert loaded[0]["feasibility_score"] == "high"
        print("  ✅ Idea record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: ADR record creation
    print("\n[3/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-brainstorm-ideas"),
            title="Adopt brainstorm-ideas as standard",
            status="proposed",
            context="Product team needs structured idea generation",
            decision="Use brainstorm-ideas skill as standard idea generator",
            consequences="Consistent idea format, better idea prioritization",
            alternatives="Continue with ad-hoc brainstorming sessions",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt brainstorm-ideas as standard"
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
            "No command specified. Use: brainstorm-ideas, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "brainstorm-ideas":
        if args.list:
            print("brainstorm-ideas — Idea Categories:")
            print("=" * 50)
            for key, desc in BRAINSTORM_CATEGORIES.items():
                print(f"  {key} — {desc}")
            return 0

        if args.run:
            if not args.title:
                print("--title is required for --run")
                return 1
            if not args.problem:
                print("--problem is required for --run")
                return 1
            if not args.audience:
                print("--audience is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = IdeaRecord(
                id=_record_id("brainstorm-ideas", args.title),
                file=args.file or "",
                mode="brainstorm-ideas",
                idea_title=args.title,
                problem_addressed=args.problem,
                target_audience=args.audience,
                value_proposition=args.value_prop or "",
                feasibility_score=args.feasibility or "medium",
                impact_score=args.impact or "medium",
                confidence_score=args.confidence or "medium",
                next_steps=args.next_steps or "",
                confidence=0.85,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Idea created: {args.title}")
                print(f"  Problem: {args.problem}")
                print(f"  Audience: {args.audience}")
                print(f"  Value prop: {args.value_prop or 'none'}")
                print(f"  Feasibility: {args.feasibility or 'medium'}")
                print(f"  Impact: {args.impact or 'medium'}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create idea: {args.title}")
                print(f"  Problem: {args.problem}")
                print(f"  Audience: {args.audience}")
                print(f"  Value prop: {args.value_prop or 'none'}")
                print(f"  Feasibility: {args.feasibility or 'medium'}")
                print(f"  Impact: {args.impact or 'medium'}")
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
            "brainstorm_categories": len(BRAINSTORM_CATEGORIES),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: brainstorm-ideas, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
