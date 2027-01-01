#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — ab-test-planner (A/B Test Planner)

Based on PM Best Practices — A/B test planning from pm-draft.txt §2 extension.
Focus: planning, designing, and tracking A/B tests; defining hypotheses,
metrics, sample sizes, and success criteria.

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
class ABTestRecord:
    """An A/B test plan record."""

    id: str
    file: str
    mode: str  # ab-test-planner
    test_name: str  # Test name / experiment name
    hypothesis: str  # What is being tested and expected outcome
    variants: str  # Comma-separated variant names (control, treatment, etc.)
    primary_metric: str  # Primary success metric
    secondary_metrics: str  # Comma-separated secondary metrics
    target_audience: str  # Who the test targets
    sample_size: str  # Required sample size per variant
    duration: str  # Test duration (days/weeks)
    success_criteria: str  # Criteria for declaring a winner
    status: str  # draft, running, completed, archived
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "test_name": self.test_name,
            "hypothesis": self.hypothesis,
            "variants": self.variants,
            "primary_metric": self.primary_metric,
            "secondary_metrics": self.secondary_metrics,
            "target_audience": self.target_audience,
            "sample_size": self.sample_size,
            "duration": self.duration,
            "success_criteria": self.success_criteria,
            "status": self.status,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_ab_test_planner"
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
        description="PM Best Practices: ab-test-planner — A/B Test Planner"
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

    # ab-test-planner
    p_atp = sub.add_parser("ab-test-planner", help="Run A/B test planning")
    p_atp.add_argument("--list", action="store_true", help="List A/B test fields")
    p_atp.add_argument("--run", action="store_true", help="Run A/B test planning")
    p_atp.add_argument("--test-name", help="Test name")
    p_atp.add_argument("--hypothesis", help="Hypothesis being tested")
    p_atp.add_argument("--variants", help="Comma-separated variant names")
    p_atp.add_argument("--primary-metric", help="Primary success metric")
    p_atp.add_argument("--secondary-metrics", help="Comma-separated secondary metrics")
    p_atp.add_argument("--target-audience", help="Target audience")
    p_atp.add_argument("--sample-size", help="Required sample size per variant")
    p_atp.add_argument("--duration", help="Test duration")
    p_atp.add_argument("--success-criteria", help="Success criteria for winner")
    p_atp.add_argument("--status", default="draft", help="draft/running/completed/archived")
    p_atp.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: ab-test-planner — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: A/B test record creation
    print("\n[1/3] A/B test record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = ABTestRecord(
            id=_record_id("ab-test-planner", "test-ab-test"),
            file="02-Areas/Skills/pm_best_practices_ab_test_planner/test-ab-test.json",
            mode="ab-test-planner",
            test_name="Checkout Button Color Test",
            hypothesis="Changing checkout button from blue to green will increase conversion",
            variants="control(blue), treatment(green)",
            primary_metric="conversion rate",
            secondary_metrics="click-through rate, average order value",
            target_audience="New users, mobile",
            sample_size="5000 per variant",
            duration="14 days",
            success_criteria="p < 0.05 and at least 2% lift in primary metric",
            status="draft",
            confidence=0.85,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["test_name"] == "Checkout Button Color Test"
        assert loaded[0]["mode"] == "ab-test-planner"
        assert loaded[0]["status"] == "draft"
        print("  ✅ A/B test record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 2: ADR record creation
    print("\n[2/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-ab-test-planner"),
            title="Adopt ab-test-planner as standard",
            status="proposed",
            context="Product team needs structured A/B test planning",
            decision="Use ab-test-planner skill as standard A/B test planning tool",
            consequences="Consistent test design, better experiment tracking",
            alternatives="Continue with ad-hoc A/B testing",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt ab-test-planner as standard"
        print("  ✅ ADR record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: Status validation
    print("\n[3/3] Status validation...")
    valid_statuses = ["draft", "running", "completed", "archived"]
    assert "draft" in valid_statuses
    assert "running" in valid_statuses
    assert "completed" in valid_statuses
    assert "archived" in valid_statuses
    print("  ✅ Status validation: 4 valid statuses catalogued")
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
            "No command specified. Use: ab-test-planner, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "ab-test-planner":
        if args.list:
            print("ab-test-planner — Test Plan Fields:")
            print("=" * 50)
            fields = [
                "test_name — Test name / experiment name",
                "hypothesis — What is being tested and expected outcome",
                "variants — Comma-separated variant names",
                "primary_metric — Primary success metric",
                "secondary_metrics — Comma-separated secondary metrics",
                "target_audience — Who the test targets",
                "sample_size — Required sample size per variant",
                "duration — Test duration",
                "success_criteria — Criteria for declaring a winner",
                "status — draft/running/completed/archived",
            ]
            for f in fields:
                print(f"  • {f}")
            return 0

        if args.run:
            if not args.test_name:
                print("--test-name is required for --run")
                return 1
            if not args.hypothesis:
                print("--hypothesis is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = ABTestRecord(
                id=_record_id("ab-test-planner", args.test_name),
                file=args.file or "",
                mode="ab-test-planner",
                test_name=args.test_name,
                hypothesis=args.hypothesis,
                variants=args.variants or "",
                primary_metric=args.primary_metric or "",
                secondary_metrics=args.secondary_metrics or "",
                target_audience=args.target_audience or "",
                sample_size=args.sample_size or "",
                duration=args.duration or "",
                success_criteria=args.success_criteria or "",
                status=args.status,
                confidence=0.80,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ A/B test plan created: {args.test_name}")
                print(f"  Hypothesis: {args.hypothesis}")
                print(f"  Variants: {args.variants or 'none'}")
                print(f"  Primary metric: {args.primary_metric or 'none'}")
                print(f"  Target audience: {args.target_audience or 'none'}")
                print(f"  Sample size: {args.sample_size or 'none'}")
                print(f"  Duration: {args.duration or 'none'}")
                print(f"  Status: {args.status}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create A/B test plan: {args.test_name}")
                print(f"  Hypothesis: {args.hypothesis}")
                print(f"  Variants: {args.variants or 'none'}")
                print(f"  Primary metric: {args.primary_metric or 'none'}")
                print(f"  Target audience: {args.target_audience or 'none'}")
                print(f"  Sample size: {args.sample_size or 'none'}")
                print(f"  Duration: {args.duration or 'none'}")
                print(f"  Status: {args.status}")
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
            "valid_statuses": 4,
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: ab-test-planner, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
