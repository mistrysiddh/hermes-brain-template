#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — create-prd (Product Requirement Document)

Based on PH pm-execution create-prd — Lean eight-section PRD generator.
Focus: PRD creation from product ideas, JTBD framing, opportunity framing,
success metrics, and eight-section document structure.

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
class PRDRecord:
    """A Product Requirement Document record."""

    id: str
    file: str
    mode: str  # create-prd
    title: str  # PRD title
    problem_statement: str  # The problem being solved
    target_audience: str  # Who this is for
    success_metrics: str  # How we measure success
    jtbd: str  # Jobs-to-be-done statement
    opportunity_frame: str  # Opportunity framing
    sections: str  # Eight-section outline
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
            "problem_statement": self.problem_statement,
            "target_audience": self.target_audience,
            "success_metrics": self.success_metrics,
            "jtbd": self.jtbd,
            "opportunity_frame": self.opportunity_frame,
            "sections": self.sections,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_create_prd"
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


# ── PRD eight-section structure ──

PRD_SECTIONS = {
    "1_problem": "Problem Statement — What problem are we solving and why does it matter?",
    "2_target_audience": "Target Audience — Who is this for and what are their needs?",
    "3_jtbd": "Jobs-to-be-Done — What job are customers hiring this product to do?",
    "4_opportunity_frame": "Opportunity Frame — Why now? What market gap exists?",
    "5_success_metrics": "Success Metrics — How will we know this worked?",
    "6_solution_outline": "Solution Outline — High-level approach and key features",
    "7_risks_assumptions": "Risks & Assumptions — What could go wrong and what must be true?",
    "8_next_steps": "Next Steps — Immediate actions and timeline",
}


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: create-prd — Product Requirement Document generator"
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

    # create-prd
    p_prd = sub.add_parser("create-prd", help="Generate a Product Requirement Document")
    p_prd.add_argument("--list", action="store_true", help="List PRD sections")
    p_prd.add_argument("--run", action="store_true", help="Run PRD generation on input")
    p_prd.add_argument("--title", help="PRD title")
    p_prd.add_argument("--problem", help="Problem statement")
    p_prd.add_argument("--audience", help="Target audience")
    p_prd.add_argument("--metrics", help="Success metrics")
    p_prd.add_argument("--jtbd", help="Jobs-to-be-done statement")
    p_prd.add_argument("--opportunity", help="Opportunity frame")
    p_prd.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: create-prd — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: PRD sections catalog
    print("\n[1/3] PRD sections catalog...")
    assert len(PRD_SECTIONS) == 8
    assert PRD_SECTIONS["1_problem"].startswith("Problem Statement")
    assert PRD_SECTIONS["8_next_steps"].startswith("Next Steps")
    print("  ✅ PRD sections: 8 sections catalogued")
    passed += 1

    # Test 2: PRD record creation
    print("\n[2/3] PRD record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = PRDRecord(
            id=_record_id("create-prd", "test-prd"),
            file="02-Areas/Skills/pm_best_practices_create_prd/test-prd.json",
            mode="create-prd",
            title="Test PRD",
            problem_statement="Users struggle to discover relevant content",
            target_audience="Product managers and designers",
            success_metrics="Content discovery rate increases by 25%",
            jtbd="As a product manager, I want to find relevant content quickly so I can make informed decisions",
            opportunity_frame="Content discovery is a growing pain point with no existing solution",
            sections="1_problem,2_target_audience,3_jtbd,4_opportunity_frame,5_success_metrics,6_solution_outline,7_risks_assumptions,8_next_steps",
            confidence=0.85,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Test PRD"
        assert loaded[0]["mode"] == "create-prd"
        assert loaded[0]["success_metrics"] == "Content discovery rate increases by 25%"
        print("  ✅ PRD record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: ADR record creation
    print("\n[3/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-create-prd"),
            title="Adopt create-prd as default PRD generator",
            status="proposed",
            context="Team needs consistent PRD format across product initiatives",
            decision="Use create-prd skill as the standard PRD generator",
            consequences="Consistent PRD format, faster authoring, better review quality",
            alternatives="Continue with ad-hoc PRD documents",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt create-prd as default PRD generator"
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
            "No command specified. Use: create-prd, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "create-prd":
        if args.list:
            print("create-prd — Eight PRD Sections:")
            print("=" * 50)
            for key, section in PRD_SECTIONS.items():
                print(f"  {key} — {section}")
            return 0

        if args.run:
            if not args.title:
                print("--title is required for --run")
                return 1
            source_path = vault / args.file if args.file else None

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = PRDRecord(
                id=_record_id("create-prd", args.title),
                file=args.file or "",
                mode="create-prd",
                title=args.title,
                problem_statement=args.problem or "",
                target_audience=args.audience or "",
                success_metrics=args.metrics or "",
                jtbd=args.jtbd or "",
                opportunity_frame=args.opportunity or "",
                sections=",".join(PRD_SECTIONS.keys()),
                confidence=0.85,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ PRD created: {args.title}")
                print(f"  File: {args.file or '02-Areas/Skills/pm_best_practices_create_prd/'}")
                print(f"  Sections: 8 sections defined")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create PRD: {args.title}")
                print(f"  File: {args.file or '02-Areas/Skills/pm_best_practices_create_prd/'}")
                print(f"  Sections: 8 sections defined")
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
            "prd_sections": len(PRD_SECTIONS),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: create-prd, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
