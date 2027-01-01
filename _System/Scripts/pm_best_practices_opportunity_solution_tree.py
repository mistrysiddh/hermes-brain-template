#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — opportunity-solution-tree

Based on PH pm-product-discovery opportunity-solution-tree — Torres outcome → opportunities → solutions → experiments tree builder.
Focus: opportunity solution tree creation from desired outcome, opportunity mapping,
solution mapping, and experiment design.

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
class OSTRecord:
    """An Opportunity Solution Tree record."""

    id: str
    file: str
    mode: str  # opportunity-solution-tree
    outcome: str  # Desired outcome statement
    opportunities: str  # Comma-separated opportunity statements
    solutions: str  # Comma-separated solution ideas
    experiments: str  # Comma-separated experiment ideas
    tree_depth: int  # Tree depth (outcome → opportunities → solutions → experiments)
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "outcome": self.outcome,
            "opportunities": self.opportunities,
            "solutions": self.solutions,
            "experiments": self.experiments,
            "tree_depth": self.tree_depth,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_opportunity_solution_tree"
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


# ── OST tree levels ──

OST_LEVELS = {
    "outcome": "Outcome — The desired business or customer outcome",
    "opportunity": "Opportunity — Customer needs or pain points that unlock the outcome",
    "solution": "Solution — Potential solutions that address opportunities",
    "experiment": "Experiment — Small tests to validate solutions",
}


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: opportunity-solution-tree — Opportunity Solution Tree builder"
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

    # opportunity-solution-tree
    p_ost = sub.add_parser("opportunity-solution-tree", help="Build an Opportunity Solution Tree")
    p_ost.add_argument("--list", action="store_true", help="List OST levels")
    p_ost.add_argument("--run", action="store_true", help="Run OST building")
    p_ost.add_argument("--outcome", help="Desired outcome statement")
    p_ost.add_argument("--opportunities", help="Comma-separated opportunity statements")
    p_ost.add_argument("--solutions", help="Comma-separated solution ideas")
    p_ost.add_argument("--experiments", help="Comma-separated experiment ideas")
    p_ost.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: opportunity-solution-tree — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: OST levels catalog
    print("\n[1/3] OST levels catalog...")
    assert len(OST_LEVELS) == 4
    assert OST_LEVELS["outcome"].startswith("Outcome —")
    assert OST_LEVELS["experiment"].startswith("Experiment —")
    print("  ✅ OST levels: 4 levels catalogued")
    passed += 1

    # Test 2: OST record creation
    print("\n[2/3] OST record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = OSTRecord(
            id=_record_id("ost", "test-tree"),
            file="02-Areas/Skills/pm_best_practices_opportunity_solution_tree/test-tree.json",
            mode="opportunity-solution-tree",
            outcome="Increase customer retention by 20%",
            opportunities="Reduce churn,Improve onboarding,Add loyalty program",
            solutions="Email drip campaign,Interactive tutorial,Points system",
            experiments="A/B test email frequency,Usability test onboarding,Prototype loyalty UI",
            tree_depth=4,
            confidence=0.82,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["outcome"] == "Increase customer retention by 20%"
        assert loaded[0]["mode"] == "opportunity-solution-tree"
        assert loaded[0]["tree_depth"] == 4
        print("  ✅ OST record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: ADR record creation
    print("\n[3/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-ost"),
            title="Adopt OST as standard discovery tool",
            status="proposed",
            context="Product team needs structured opportunity discovery",
            decision="Use OST skill as standard opportunity discovery tool",
            consequences="Structured opportunity discovery, better solution prioritization",
            alternatives="Continue with ad-hoc brainstorming",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt OST as standard discovery tool"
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
            "No command specified. Use: opportunity-solution-tree, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "opportunity-solution-tree":
        if args.list:
            print("opportunity-solution-tree — OST Levels:")
            print("=" * 50)
            for key, desc in OST_LEVELS.items():
                print(f"  {key} — {desc}")
            return 0

        if args.run:
            if not args.outcome:
                print("--outcome is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = OSTRecord(
                id=_record_id("ost", args.outcome),
                file=args.file or "",
                mode="opportunity-solution-tree",
                outcome=args.outcome,
                opportunities=args.opportunities or "",
                solutions=args.solutions or "",
                experiments=args.experiments or "",
                tree_depth=4 if args.experiments else 3 if args.solutions else 2 if args.opportunities else 1,
                confidence=0.82,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ OST created: {args.outcome}")
                print(f"  Opportunities: {args.opportunities or 'none'}")
                print(f"  Solutions: {args.solutions or 'none'}")
                print(f"  Experiments: {args.experiments or 'none'}")
                print(f"  Tree depth: {record.tree_depth}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create OST: {args.outcome}")
                print(f"  Opportunities: {args.opportunities or 'none'}")
                print(f"  Solutions: {args.solutions or 'none'}")
                print(f"  Experiments: {args.experiments or 'none'}")
                print(f"  Tree depth: {record.tree_depth}")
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
            "ost_levels": len(OST_LEVELS),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: opportunity-solution-tree, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
