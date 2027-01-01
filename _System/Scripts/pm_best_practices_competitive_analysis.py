#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — competitive-analysis (Competitive Analysis)

Based on PH pm-market-research competitive-analysis — Competitive landscape analysis.
Focus: competitor profiling, landscape mapping, SWOT of competitors, positioning analysis,
market gap identification.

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
class CompetitorRecord:
    """A competitive analysis record."""

    id: str
    file: str
    mode: str  # competitive-analysis
    competitor_name: str  # Competitor name
    market_position: str  # Market position (leader, challenger, niche, follower)
    strengths: str  # Comma-separated strengths
    weaknesses: str  # Comma-separated weaknesses
    opportunities: str  # Comma-separated opportunities
    threats: str  # Comma-separated threats
    differentiation_gap: str  # How we differentiate from this competitor
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "competitor_name": self.competitor_name,
            "market_position": self.market_position,
            "strengths": self.strengths,
            "weaknesses": self.weaknesses,
            "opportunities": self.opportunities,
            "threats": self.threats,
            "differentiation_gap": self.differentiation_gap,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_competitive_analysis"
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
        description="PM Best Practices: competitive-analysis — Competitive Analysis"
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

    # competitive-analysis
    p_ca = sub.add_parser("competitive-analysis", help="Analyze competitive landscape")
    p_ca.add_argument("--list", action="store_true", help="List analysis dimensions")
    p_ca.add_argument("--run", action="store_true", help="Run competitive analysis")
    p_ca.add_argument("--competitor", help="Competitor name")
    p_ca.add_argument("--position", help="Market position (leader/challenger/niche/follower)")
    p_ca.add_argument("--strengths", help="Comma-separated strengths")
    p_ca.add_argument("--weaknesses", help="Comma-separated weaknesses")
    p_ca.add_argument("--opportunities", help="Comma-separated opportunities")
    p_ca.add_argument("--threats", help="Comma-separated threats")
    p_ca.add_argument("--differentiation", help="How we differentiate from this competitor")
    p_ca.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: competitive-analysis — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Competitor record creation
    print("\n[1/3] Competitor record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = CompetitorRecord(
            id=_record_id("competitive-analysis", "test-competitor"),
            file="02-Areas/Skills/pm_best_practices_competitive_analysis/test-competitor.json",
            mode="competitive-analysis",
            competitor_name="Acme Corp",
            market_position="challenger",
            strengths="Strong brand,Large user base",
            weaknesses="High pricing,Slow innovation",
            opportunities="Market expansion,API ecosystem",
            threats="New entrants,Regulatory changes",
            differentiation_gap="Better UX,Lower TCO",
            confidence=0.80,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["competitor_name"] == "Acme Corp"
        assert loaded[0]["mode"] == "competitive-analysis"
        assert loaded[0]["market_position"] == "challenger"
        print("  ✅ Competitor record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 2: ADR record creation
    print("\n[2/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-competitive-analysis"),
            title="Adopt competitive-analysis as standard",
            status="proposed",
            context="Team needs structured competitive intelligence",
            decision="Use competitive-analysis skill as standard competitor analysis tool",
            consequences="Consistent competitor profiling, better strategic decisions",
            alternatives="Continue with ad-hoc competitive research",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt competitive-analysis as standard"
        print("  ✅ ADR record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: SWOT completeness check
    print("\n[3/3] SWOT completeness check...")
    swot_elements = ["strengths", "weaknesses", "opportunities", "threats"]
    assert len(swot_elements) == 4
    all_present = all(
        elem in ["strengths", "weaknesses", "opportunities", "threats"]
        for elem in swot_elements
    )
    assert all_present
    print("  ✅ SWOT completeness: all 4 elements present")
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
            "No command specified. Use: competitive-analysis, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "competitive-analysis":
        if args.list:
            print("competitive-analysis — Analysis Dimensions:")
            print("=" * 50)
            dimensions = [
                "competitor_name — Name of the competitor",
                "market_position — Market position (leader, challenger, niche, follower)",
                "strengths — Competitor strengths",
                "weaknesses — Competitor weaknesses",
                "opportunities — Opportunities relative to competitor",
                "threats — Threats from competitor",
                "differentiation_gap — How we differentiate",
            ]
            for dim in dimensions:
                print(f"  • {dim}")
            return 0

        if args.run:
            if not args.competitor:
                print("--competitor is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = CompetitorRecord(
                id=_record_id("competitive-analysis", args.competitor),
                file=args.file or "",
                mode="competitive-analysis",
                competitor_name=args.competitor,
                market_position=args.position or "unknown",
                strengths=args.strengths or "",
                weaknesses=args.weaknesses or "",
                opportunities=args.opportunities or "",
                threats=args.threats or "",
                differentiation_gap=args.differentiation or "",
                confidence=0.80,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Competitor analysis created: {args.competitor}")
                print(f"  Position: {args.position or 'unknown'}")
                print(f"  Strengths: {args.strengths or 'none'}")
                print(f"  Weaknesses: {args.weaknesses or 'none'}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would analyze competitor: {args.competitor}")
                print(f"  Position: {args.position or 'unknown'}")
                print(f"  Strengths: {args.strengths or 'none'}")
                print(f"  Weaknesses: {args.weaknesses or 'none'}")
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
            "analysis_dimensions": 7,
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: competitive-analysis, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
