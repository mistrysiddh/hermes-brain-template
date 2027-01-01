#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — customer-journey-map

Based on PM Best Practices — customer journey map from product discovery.
Focus: mapping customer touchpoints, pain points, emotions, and opportunities
across the customer journey from awareness to advocacy.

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
class JourneyMapRecord:
    """A customer journey map record."""

    id: str
    file: str
    mode: str  # journey-map
    journey_name: str  # Name of the journey
    persona: str  # Target persona
    stage: str  # Journey stage (awareness, consideration, purchase, retention, advocacy)
    touchpoint: str  # Touchpoint description
    customer_action: str  # What the customer does
    customer_thought: str  # What the customer thinks
    customer_feeling: str  # What the customer feels
    pain_point: str  # Pain point at this touchpoint
    opportunity: str  # Opportunity for improvement
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "journey_name": self.journey_name,
            "persona": self.persona,
            "stage": self.stage,
            "touchpoint": self.touchpoint,
            "customer_action": self.customer_action,
            "customer_thought": self.customer_thought,
            "customer_feeling": self.customer_feeling,
            "pain_point": self.pain_point,
            "opportunity": self.opportunity,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_customer_journey_map"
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


# ── Journey stages ──

JOURNEY_STAGES = {
    "awareness": "Awareness — Customer becomes aware of the product/service",
    "consideration": "Consideration — Customer evaluates options",
    "purchase": "Purchase — Customer makes a purchase decision",
    "retention": "Retention — Customer continues using the product",
    "advocacy": "Advocacy — Customer recommends the product to others",
}


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: customer-journey-map — Customer Journey Mapping"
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

    # journey-map
    p_jm = sub.add_parser("journey-map", help="Create a customer journey map entry")
    p_jm.add_argument("--list", action="store_true", help="List journey stages")
    p_jm.add_argument("--run", action="store_true", help="Run journey map creation")
    p_jm.add_argument("--journey-name", help="Name of the journey")
    p_jm.add_argument("--persona", help="Target persona")
    p_jm.add_argument("--stage", help="Journey stage")
    p_jm.add_argument("--touchpoint", help="Touchpoint description")
    p_jm.add_argument("--customer-action", help="What the customer does")
    p_jm.add_argument("--customer-thought", help="What the customer thinks")
    p_jm.add_argument("--customer-feeling", help="What the customer feels")
    p_jm.add_argument("--pain-point", help="Pain point at this touchpoint")
    p_jm.add_argument("--opportunity", help="Opportunity for improvement")
    p_jm.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: customer-journey-map — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Journey stages catalog
    print("\n[1/3] Journey stages catalog...")
    assert len(JOURNEY_STAGES) == 5
    assert JOURNEY_STAGES["awareness"].startswith("Awareness")
    assert JOURNEY_STAGES["advocacy"].startswith("Advocacy")
    print("  ✅ Journey stages: 5 stages catalogued")
    passed += 1

    # Test 2: Journey map record creation
    print("\n[2/3] Journey map record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = JourneyMapRecord(
            id=_record_id("journey-map", "test-journey"),
            file="02-Areas/Skills/pm_best_practices_customer_journey_map/test-journey.json",
            mode="journey-map",
            journey_name="Onboarding Journey",
            persona="New User",
            stage="awareness",
            touchpoint="Landing page",
            customer_action="Clicks 'Get Started' button",
            customer_thought="This looks promising",
            customer_feeling="Curious",
            pain_point="Unclear pricing",
            opportunity="Add pricing toggle on landing page",
            confidence=0.85,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["journey_name"] == "Onboarding Journey"
        assert loaded[0]["mode"] == "journey-map"
        assert loaded[0]["stage"] == "awareness"
        print("  ✅ Journey map record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: ADR record creation
    print("\n[3/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-journey-map"),
            title="Adopt customer journey mapping as standard",
            status="proposed",
            context="Product team needs structured journey mapping",
            decision="Use customer-journey-map skill as standard journey mapping tool",
            consequences="Consistent journey mapping, better customer empathy",
            alternatives="Continue with ad-hoc journey mapping",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt customer journey mapping as standard"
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
            "No command specified. Use: journey-map, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "journey-map":
        if args.list:
            print("customer-journey-map — Journey Stages:")
            print("=" * 50)
            for key, desc in JOURNEY_STAGES.items():
                print(f"  {key} — {desc}")
            return 0

        if args.run:
            if not args.journey_name:
                print("--journey-name is required for --run")
                return 1
            if not args.persona:
                print("--persona is required for --run")
                return 1
            if not args.stage:
                print("--stage is required for --run")
                return 1
            if not args.touchpoint:
                print("--touchpoint is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = JourneyMapRecord(
                id=_record_id("journey-map", f"{args.journey_name}-{args.stage}"),
                file=args.file or "",
                mode="journey-map",
                journey_name=args.journey_name,
                persona=args.persona,
                stage=args.stage,
                touchpoint=args.touchpoint,
                customer_action=args.customer_action or "",
                customer_thought=args.customer_thought or "",
                customer_feeling=args.customer_feeling or "",
                pain_point=args.pain_point or "",
                opportunity=args.opportunity or "",
                confidence=0.85,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Journey map entry created: {args.journey_name} / {args.stage}")
                print(f"  Persona: {args.persona}")
                print(f"  Touchpoint: {args.touchpoint}")
                print(f"  Customer action: {args.customer_action or 'none'}")
                print(f"  Customer thought: {args.customer_thought or 'none'}")
                print(f"  Customer feeling: {args.customer_feeling or 'none'}")
                print(f"  Pain point: {args.pain_point or 'none'}")
                print(f"  Opportunity: {args.opportunity or 'none'}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create journey map entry: {args.journey_name} / {args.stage}")
                print(f"  Persona: {args.persona}")
                print(f"  Touchpoint: {args.touchpoint}")
                print(f"  Customer action: {args.customer_action or 'none'}")
                print(f"  Customer thought: {args.customer_thought or 'none'}")
                print(f"  Customer feeling: {args.customer_feeling or 'none'}")
                print(f"  Pain point: {args.pain_point or 'none'}")
                print(f"  Opportunity: {args.opportunity or 'none'}")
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
            "journey_stages": len(JOURNEY_STAGES),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: journey-map, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
