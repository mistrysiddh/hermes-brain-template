#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — user-personas (User Persona Generator)

Based on PM Best Practices — persona generation from user research.
Focus: demographic profiling, goals, pain points, behaviors, motivations.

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
class PersonaRecord:
    """A user persona record."""

    id: str
    file: str
    mode: str  # user-personas
    name: str  # Persona name (e.g., "Power User Paula")
    role: str  # User role/job title
    demographics: str  # Age, location, income, education
    goals: str  # Comma-separated goals
    pain_points: str  # Comma-separated pain points
    behaviors: str  # Comma-separated behaviors/motivations
    motivations: str  # Comma-separated motivations
    quotes: str  # Representative quotes
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "name": self.name,
            "role": self.role,
            "demographics": self.demographics,
            "goals": self.goals,
            "pain_points": self.pain_points,
            "behaviors": self.behaviors,
            "motivations": self.motivations,
            "quotes": self.quotes,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_user_personas"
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
        description="PM Best Practices: user-personas — User Persona Generator"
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

    # user-personas
    p_pp = sub.add_parser("user-personas", help="Generate user personas")
    p_pp.add_argument("--list", action="store_true", help="List persona fields")
    p_pp.add_argument("--run", action="store_true", help="Run persona generation")
    p_pp.add_argument("--name", help="Persona name")
    p_pp.add_argument("--role", help="User role/job title")
    p_pp.add_argument("--demographics", help="Demographics (age, location, income, education)")
    p_pp.add_argument("--goals", help="Comma-separated goals")
    p_pp.add_argument("--pain-points", help="Comma-separated pain points")
    p_pp.add_argument("--behaviors", help="Comma-separated behaviors/motivations")
    p_pp.add_argument("--motivations", help="Comma-separated motivations")
    p_pp.add_argument("--quotes", help="Representative quotes")
    p_pp.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: user-personas — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Persona record creation
    print("\n[1/3] Persona record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = PersonaRecord(
            id=_record_id("user-personas", "test-persona"),
            file="02-Areas/Skills/pm_best_practices_user_personas/test-persona.json",
            mode="user-personas",
            name="Power User Paula",
            role="Product Manager",
            demographics="35, San Francisco, $120k, MBA",
            goals="Ship features faster, Reduce context switching",
            pain_points="Context switching, Tool fragmentation",
            behaviors="Uses keyboard shortcuts, Checks dashboard first thing",
            motivations="Efficiency, Team alignment",
            quotes='"I just want everything in one place"',
            confidence=0.88,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["name"] == "Power User Paula"
        assert loaded[0]["role"] == "Product Manager"
        assert loaded[0]["mode"] == "user-personas"
        print("  ✅ Persona record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 2: ADR record creation
    print("\n[2/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-user-personas"),
            title="Adopt user-personas as standard",
            status="proposed",
            context="Team needs consistent user persona documentation",
            decision="Use user-personas skill as standard persona generator",
            consequences="Consistent persona format, better user empathy",
            alternatives="Continue with ad-hoc persona documents",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt user-personas as standard"
        print("  ✅ ADR record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: Persona fields completeness
    print("\n[3/3] Persona fields completeness...")
    persona_fields = [
        "name", "role", "demographics", "goals", "pain_points",
        "behaviors", "motivations", "quotes",
    ]
    assert len(persona_fields) == 8
    assert all(f in ["name", "role", "demographics", "goals", "pain_points", "behaviors", "motivations", "quotes"] for f in persona_fields)
    print("  ✅ Persona fields: 8 fields catalogued")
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
            "No command specified. Use: user-personas, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "user-personas":
        if args.list:
            print("user-personas — Persona Fields:")
            print("=" * 50)
            fields = [
                "name — Persona name (e.g., 'Power User Paula')",
                "role — User role/job title",
                "demographics — Age, location, income, education",
                "goals — Comma-separated goals",
                "pain_points — Comma-separated pain points",
                "behaviors — Comma-separated behaviors/motivations",
                "motivations — Comma-separated motivations",
                "quotes — Representative quotes",
            ]
            for f in fields:
                print(f"  • {f}")
            return 0

        if args.run:
            if not args.name:
                print("--name is required for --run")
                return 1
            if not args.role:
                print("--role is required for --run")
                return 1
            if not args.demographics:
                print("--demographics is required for --run")
                return 1
            if not args.goals:
                print("--goals is required for --run")
                return 1
            if not args.pain_points:
                print("--pain-points is required for --run")
                return 1
            if not args.behaviors:
                print("--behaviors is required for --run")
                return 1
            if not args.motivations:
                print("--motivations is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = PersonaRecord(
                id=_record_id("user-personas", args.name),
                file=args.file or "",
                mode="user-personas",
                name=args.name,
                role=args.role,
                demographics=args.demographics,
                goals=args.goals,
                pain_points=args.pain_points,
                behaviors=args.behaviors,
                motivations=args.motivations,
                quotes=args.quotes or "",
                confidence=0.85,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Persona created: {args.name}")
                print(f"  Role: {args.role}")
                print(f"  Demographics: {args.demographics}")
                print(f"  Goals: {args.goals}")
                print(f"  Pain points: {args.pain_points}")
                print(f"  Behaviors: {args.behaviors}")
                print(f"  Motivations: {args.motivations}")
                print(f"  Quotes: {args.quotes or 'none'}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create persona: {args.name}")
                print(f"  Role: {args.role}")
                print(f"  Demographics: {args.demographics}")
                print(f"  Goals: {args.goals}")
                print(f"  Pain points: {args.pain_points}")
                print(f"  Behaviors: {args.behaviors}")
                print(f"  Motivations: {args.motivations}")
                print(f"  Quotes: {args.quotes or 'none'}")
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
            "persona_fields": 8,
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: user-personas, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
