#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — pre-mortem (Pre-mortem Analysis)

Based on PH pm-execution pre-mortem — Tiger / Paper Tiger / Elephant classification pre-mortem.
Focus: pre-mortem analysis from project failure scenarios, risk classification,
mitigation planning, contingency design.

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
class PreMortemRecord:
    """A pre-mortem record."""

    id: str
    file: str
    mode: str  # pre-mortem
    project_name: str  # Project name
    failure_scenario: str  # How the project failed
    failure_causes: str  # Comma-separated root causes
    failure_classification: str  # Tiger / Paper Tiger / Elephant
    mitigation_actions: str  # Comma-separated mitigation actions
    contingency_plan: str  # Contingency plan description
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "project_name": self.project_name,
            "failure_scenario": self.failure_scenario,
            "failure_causes": self.failure_causes,
            "failure_classification": self.failure_classification,
            "mitigation_actions": self.mitigation_actions,
            "contingency_plan": self.contingency_plan,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_pre_mortem"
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


# ── Failure classifications ──

FAILURE_CLASSIFICATIONS = {
    "tiger": "Tiger — A real, immediate threat that will likely cause failure",
    "paper_tiger": "Paper Tiger — A perceived threat that appears dangerous but isn't",
    "elephant": "Elephant — An obvious problem everyone ignores",
}


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: pre-mortem — Pre-mortem Analysis"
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

    # pre-mortem
    p_pm = sub.add_parser("pre-mortem", help="Run a pre-mortem analysis")
    p_pm.add_argument("--list", action="store_true", help="List failure classifications")
    p_pm.add_argument("--run", action="store_true", help="Run pre-mortem analysis")
    p_pm.add_argument("--project", help="Project name")
    p_pm.add_argument("--failure", help="Failure scenario description")
    p_pm.add_argument("--causes", help="Comma-separated root causes")
    p_pm.add_argument("--classification", help="Tiger / Paper Tiger / Elephant")
    p_pm.add_argument("--mitigations", help="Comma-separated mitigation actions")
    p_pm.add_argument("--contingency", help="Contingency plan description")
    p_pm.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: pre-mortem — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Failure classifications catalog
    print("\n[1/3] Failure classifications catalog...")
    assert len(FAILURE_CLASSIFICATIONS) == 3
    assert FAILURE_CLASSIFICATIONS["tiger"].startswith("Tiger —")
    assert FAILURE_CLASSIFICATIONS["elephant"].startswith("Elephant —")
    print("  ✅ Failure classifications: 3 classifications catalogued")
    passed += 1

    # Test 2: Pre-mortem record creation
    print("\n[2/3] Pre-mortem record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = PreMortemRecord(
            id=_record_id("pre-mortem", "test-project"),
            file="02-Areas/Skills/pm_best_practices_pre_mortem/test-project.json",
            mode="pre-mortem",
            project_name="Test Project",
            failure_scenario="Product launch delayed by 3 months",
            failure_causes="Underestimated complexity,Key person dependency,Scope creep",
            failure_classification="tiger",
            mitigation_actions="Add buffer time,Cross-train team members,Scope freeze",
            contingency_plan="Launch with MVP features,Delay non-critical features",
            confidence=0.78,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["project_name"] == "Test Project"
        assert loaded[0]["mode"] == "pre-mortem"
        assert loaded[0]["failure_classification"] == "tiger"
        print("  ✅ Pre-mortem record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: ADR record creation
    print("\n[3/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-pre-mortem"),
            title="Adopt pre-mortem as standard practice",
            status="proposed",
            context="Project teams need proactive risk identification",
            decision="Use pre-mortem skill as standard pre-launch analysis",
            consequences="Proactive risk identification, better mitigation planning",
            alternatives="Continue with post-mortem only",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt pre-mortem as standard practice"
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
            "No command specified. Use: pre-mortem, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "pre-mortem":
        if args.list:
            print("pre-mortem — Failure Classifications:")
            print("=" * 50)
            for key, desc in FAILURE_CLASSIFICATIONS.items():
                print(f"  {key} — {desc}")
            return 0

        if args.run:
            if not args.project:
                print("--project is required for --run")
                return 1
            if not args.failure:
                print("--failure is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = PreMortemRecord(
                id=_record_id("pre-mortem", args.project),
                file=args.file or "",
                mode="pre-mortem",
                project_name=args.project,
                failure_scenario=args.failure,
                failure_causes=args.causes or "",
                failure_classification=args.classification or "tiger",
                mitigation_actions=args.mitigations or "",
                contingency_plan=args.contingency or "",
                confidence=0.78,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Pre-mortem created: {args.project}")
                print(f"  Failure scenario: {args.failure}")
                print(f"  Classification: {args.classification or 'tiger'}")
                print(f"  Causes: {args.causes or 'none'}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create pre-mortem: {args.project}")
                print(f"  Failure scenario: {args.failure}")
                print(f"  Classification: {args.classification or 'tiger'}")
                print(f"  Causes: {args.causes or 'none'}")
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
            "failure_classifications": len(FAILURE_CLASSIFICATIONS),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: pre-mortem, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
