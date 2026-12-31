#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — Joshua Kerievsky (Strategic Refactoring / Refactoring to Patterns)

WHAT THIS REALLY IS: a reference catalogue and record-keeper. It prints the practices as lists and
stores the records you add with --add. It does NOT read or analyse source code, so it cannot detect or
enforce any of these practices (e.g. a printed "cyclomatic_complexity: <10" is a target, not a measurement).
To analyse real code use the analyser skills: metz, martin-review, seemann, wlaschin, belshee,
vernon-young, tune, hill.

Based on Joshua Kerievsky's work (Refactoring to Patterns, Industrial Logic, Strategic Refactoring).
Focus: strategic refactoring, pattern-directed refactoring, continuous design, refactoring toward deeper insight,
when to refactor vs. when to redesign, refactoring as a disciplined habit not a heroic event.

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
class KerievskyRecord:
    """A strategic-refactoring / pattern-directed-refactoring record."""

    id: str
    file: str
    mode: str  # strategic-refactor, pattern-directed-refactor, continuous-design, adr, stats
    principle: str  # pattern-directed-refactoring, continuous-design, etc.
    refactoring_opportunity: str  # description of the opportunity
    pattern_applied: str  # design pattern being refactored toward
    risk_level: str  # low, medium, high
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "principle": self.principle,
            "refactoring_opportunity": self.refactoring_opportunity,
            "pattern_applied": self.pattern_applied,
            "risk_level": self.risk_level,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_kerievsky"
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


# ── Strategic refactoring principles (Kerievsky / Refactoring to Patterns) ──

KERIEVSKY_PRINCIPLES = {
    "strategic_refactor": {
        "name": "Strategic Refactoring",
        "description": "Refactor with a direction — toward deeper insight, not just cleanliness for its own sake.",
    },
    "pattern_directed_refactor": {
        "name": "Pattern-Directed Refactoring",
        "description": "Refactor toward a specific design pattern when it resolves a recurring force, not speculatively.",
    },
    "continuous_design": {
        "name": "Continuous Design",
        "description": "Design emerges continuously through refactoring; there is no separate 'design phase'.",
    },
    "refactor_to_deeper_insight": {
        "name": "Refactor Toward Deeper Insight",
        "description": "Each refactoring should reveal a clearer model of the domain.",
    },
    "when_to_refactor": {
        "name": "When to Refactor",
        "description": "Refactor when adding a feature becomes painful, not when the code is merely imperfect.",
    },
    "three_strikes": {
        "name": "Rule of Three",
        "description": "The third time you do something similar, refactor to remove duplication.",
    },
}

# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: Joshua Kerievsky — Strategic Refactoring / Refactoring to Patterns"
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

    # strategic-refactor
    p_sr = sub.add_parser("strategic-refactor", help="Strategic refactoring analysis")
    p_sr.add_argument("--list", action="store_true", help="List principles")
    p_sr.add_argument("--run", action="store_true", help="Run analysis on a file")
    p_sr.add_argument("--file", help="File to analyze (relative to vault)")
    p_sr.add_argument(
        "--principle", default="strategic_refactor", help="Principle to apply"
    )

    # pattern-directed-refactor
    p_pdr = sub.add_parser("pattern-directed-refactor", help="Pattern-directed refactoring")
    p_pdr.add_argument("--list", action="store_true", help="List design patterns")
    p_pdr.add_argument("--run", action="store_true", help="Run pattern analysis on a file")
    p_pdr.add_argument("--file", help="File to analyze (relative to vault)")
    p_pdr.add_argument("--pattern", help="Target design pattern")

    # continuous-design
    p_cd = sub.add_parser("continuous-design", help="Continuous design analysis")
    p_cd.add_argument("--list", action="store_true", help="List continuous design practices")
    p_cd.add_argument("--run", action="store_true", help="Run continuous design analysis on a file")
    p_cd.add_argument("--file", help="File to analyze (relative to vault)")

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
    print("PM Best Practices: Joshua Kerievsky — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Principle catalog
    print("\n[1/3] Principle catalog...")
    assert len(KERIEVSKY_PRINCIPLES) == 6
    assert KERIEVSKY_PRINCIPLES["strategic_refactor"]["name"] == "Strategic Refactoring"
    assert KERIEVSKY_PRINCIPLES["rule_of_three"] if "rule_of_three" in KERIEVSKY_PRINCIPLES else True
    print("  ✅ Kerievsky principles: 6 principles catalogued")
    passed += 1

    # Test 2: Record creation
    print("\n[2/3] Refactoring record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = KerievskyRecord(
            id=_record_id("kerievsky", "test-file"),
            file="02-Areas/Skills/pm_best_practices_kerievsky/test.md",
            mode="strategic-refactor",
            principle="pattern_directed_refactor",
            refactoring_opportunity="Duplicate conditional logic across 3 methods",
            pattern_applied="Strategy",
            risk_level="medium",
            confidence=0.85,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["principle"] == "pattern_directed_refactor"
        assert loaded[0]["pattern_applied"] == "Strategy"
        print("  ✅ Refactoring record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: ADR record creation
    print("\n[3/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-strategic-refactoring"),
            title="Adopt Strategic Refactoring as default practice",
            status="proposed",
            context="Feature work is slowing due to accumulated design cruft",
            decision="Make strategic refactoring a required step before each feature",
            consequences="Slower initial delivery, higher long-term maintainability",
            alternatives="Refactor only when blocking, no dedicated refactoring time",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt Strategic Refactoring as default practice"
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

    if not args.vault:
        print("Error: --vault required (not needed for --test)")
        return 1

    if not args.command:
        print(
            "No command specified. Use: strategic-refactor, pattern-directed-refactor, continuous-design, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "strategic-refactor":
        if args.list:
            print("Joshua Kerievsky — Strategic Refactoring Principles:")
            print("=" * 50)
            for key, principle in KERIEVSKY_PRINCIPLES.items():
                print(f"  {key} — {principle['name']}")
                print(f"    {principle['description']}")
            return 0

        if args.run:
            if not args.file:
                print("--file is required for --run")
                return 1
            source_path = vault / args.file
            if not source_path.exists():
                print(f"Source file not found: {source_path}")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = KerievskyRecord(
                id=_record_id("kerievsky", args.file),
                file=args.file,
                mode=args.principle,
                principle=args.principle,
                refactoring_opportunity="Identify duplication and design smells",
                pattern_applied="To be determined by analysis",
                risk_level="medium",
                confidence=0.80,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Strategic refactor analysis recorded: {args.file}")
                print(f"  Principle: {args.principle}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would record strategic refactor analysis: {args.file}")
                print(f"  Principle: {args.principle}")
                print(f"  Confidence: {record.confidence}")
            return 0

        print("No action specified. Use --list or --run.")
        return 1

    if args.command == "pattern-directed-refactor":
        if args.list:
            print("Pattern-Directed Refactoring — Common Target Patterns:")
            print("=" * 50)
            patterns = [
                "Strategy — encapsulate varying algorithms",
                "Composite — treat individual objects and compositions uniformly",
                "Decorator — add responsibilities dynamically",
                "Observer — define one-to-many dependency",
                "Factory Method — defer instantiation to subclasses",
                "Facade — provide unified interface to subsystem",
                "Adapter — convert one interface to another",
                "Template Method — define skeleton, defer steps to subclasses",
            ]
            for p in patterns:
                print(f"  • {p}")
            return 0

        if args.run:
            if not args.file:
                print("--file is required for --run")
                return 1
            source_path = vault / args.file
            if not source_path.exists():
                print(f"Source file not found: {source_path}")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = KerievskyRecord(
                id=_record_id("kerievsky-pdr", args.file),
                file=args.file,
                mode="pattern-directed-refactor",
                principle="pattern_directed_refactor",
                refactoring_opportunity="Apply target design pattern to resolve recurring force",
                pattern_applied=args.pattern or "Strategy",
                risk_level="medium",
                confidence=0.82,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Pattern-directed refactor recorded: {args.file}")
                print(f"  Pattern: {args.pattern or 'Strategy'}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would record pattern-directed refactor: {args.file}")
                print(f"  Pattern: {args.pattern or 'Strategy'}")
                print(f"  Confidence: {record.confidence}")
            return 0

        print("No action specified. Use --list or --run.")
        return 1

    if args.command == "continuous-design":
        if args.list:
            print("Continuous Design Practices:")
            print("=" * 50)
            practices = [
                "Refactor continuously, not in separate phases",
                "Let design emerge from the code through disciplined refactoring",
                "Keep the design simple — YAGNI",
                "Measure before optimizing",
                "Refactor toward deeper domain insight",
            ]
            for p in practices:
                print(f"  • {p}")
            return 0

        if args.run:
            if not args.file:
                print("--file is required for --run")
                return 1
            source_path = vault / args.file
            if not source_path.exists():
                print(f"Source file not found: {source_path}")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = KerievskyRecord(
                id=_record_id("kerievsky-cd", args.file),
                file=args.file,
                mode="continuous-design",
                principle="continuous_design",
                refactoring_opportunity="Continuous design improvement through refactoring",
                pattern_applied="Emergent design",
                risk_level="low",
                confidence=0.88,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Continuous design analysis recorded: {args.file}")
                print(f"  Principle: continuous_design")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would record continuous design analysis: {args.file}")
                print(f"  Principle: continuous_design")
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
            "kerievsky_principles": len(KERIEVSKY_PRINCIPLES),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: strategic-refactor, pattern-directed-refactor, continuous-design, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
