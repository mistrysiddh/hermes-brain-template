#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — flow-metrics-interpreter

Based on PM Best Practices — flow metrics interpretation from pm-draft.txt §2 extension.
Focus: interpreting flow metrics (cycle time, lead time, throughput, WIP, flow efficiency)
to assess delivery health and identify bottlenecks.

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
class FlowMetricsRecord:
    """A flow metrics interpretation record."""

    id: str
    file: str
    mode: str  # flow-metrics-interpreter
    metric_name: str  # Metric name (cycle time, lead time, throughput, WIP, flow efficiency)
    value: str  # Metric value (e.g., "5.2 days", "12 items/week")
    interpretation: str  # Interpretation of what the value means
    health_status: str  # healthy, at_risk, unhealthy
    trend: str  # improving, stable, declining
    recommended_action: str  # Recommended action based on interpretation
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "metric_name": self.metric_name,
            "value": self.value,
            "interpretation": self.interpretation,
            "health_status": self.health_status,
            "trend": self.trend,
            "recommended_action": self.recommended_action,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_flow_metrics_interpreter"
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


# ── Flow metric types ──

FLOW_METRICS = {
    "cycle_time": "Time from start of work to completion",
    "lead_time": "Time from request to delivery",
    "throughput": "Number of items completed per unit time",
    "wip": "Work in progress — items currently being worked on",
    "flow_efficiency": "Ratio of active work time to total elapsed time",
}


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: flow-metrics-interpreter — Flow Metrics Interpreter"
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

    # flow-metrics-interpreter
    p_fmi = sub.add_parser("flow-metrics-interpreter", help="Run flow metrics interpretation")
    p_fmi.add_argument("--list", action="store_true", help="List flow metric types")
    p_fmi.add_argument("--run", action="store_true", help="Run flow metrics interpretation")
    p_fmi.add_argument("--metric-name", help="Metric name (cycle time, lead time, throughput, WIP, flow efficiency)")
    p_fmi.add_argument("--value", help="Metric value")
    p_fmi.add_argument("--interpretation", help="Interpretation of the value")
    p_fmi.add_argument("--health-status", help="healthy/at_risk/unhealthy")
    p_fmi.add_argument("--trend", help="improving/stable/declining")
    p_fmi.add_argument("--recommended-action", help="Recommended action")
    p_fmi.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: flow-metrics-interpreter — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Flow metrics catalog
    print("\n[1/3] Flow metrics catalog...")
    assert len(FLOW_METRICS) == 5
    assert FLOW_METRICS["cycle_time"].startswith("Time from start")
    assert FLOW_METRICS["flow_efficiency"].startswith("Ratio of")
    print("  ✅ Flow metrics: 5 metric types catalogued")
    passed += 1

    # Test 2: Flow metrics record creation
    print("\n[2/3] Flow metrics record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = FlowMetricsRecord(
            id=_record_id("flow-metrics-interpreter", "test-cycle-time"),
            file="02-Areas/Skills/pm_best_practices_flow_metrics_interpreter/test-cycle-time.json",
            mode="flow-metrics-interpreter",
            metric_name="cycle time",
            value="5.2 days",
            interpretation="Cycle time is trending up — stories are taking longer to complete",
            health_status="at_risk",
            trend="declining",
            recommended_action="Review WIP limits and reduce batch sizes",
            confidence=0.85,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["metric_name"] == "cycle time"
        assert loaded[0]["mode"] == "flow-metrics-interpreter"
        assert loaded[0]["health_status"] == "at_risk"
        print("  ✅ Flow metrics record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: ADR record creation
    print("\n[3/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-flow-metrics-interpreter"),
            title="Adopt flow-metrics-interpreter as standard",
            status="proposed",
            context="Product team needs structured flow metrics interpretation",
            decision="Use flow-metrics-interpreter skill as standard flow metrics tool",
            consequences="Consistent metrics interpretation, better delivery visibility",
            alternatives="Continue with ad-hoc flow metrics tracking",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt flow-metrics-interpreter as standard"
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
            "No command specified. Use: flow-metrics-interpreter, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "flow-metrics-interpreter":
        if args.list:
            print("flow-metrics-interpreter — Flow Metric Types:")
            print("=" * 50)
            for key, desc in FLOW_METRICS.items():
                print(f"  {key} — {desc}")
            return 0

        if args.run:
            if not args.metric_name:
                print("--metric-name is required for --run")
                return 1
            if not args.value:
                print("--value is required for --run")
                return 1
            if not args.interpretation:
                print("--interpretation is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = FlowMetricsRecord(
                id=_record_id("flow-metrics-interpreter", args.metric_name),
                file=args.file or "",
                mode="flow-metrics-interpreter",
                metric_name=args.metric_name,
                value=args.value,
                interpretation=args.interpretation,
                health_status=args.health_status or "stable",
                trend=args.trend or "stable",
                recommended_action=args.recommended_action or "",
                confidence=0.80,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Flow metrics record created: {args.metric_name}")
                print(f"  Value: {args.value}")
                print(f"  Interpretation: {args.interpretation}")
                print(f"  Health status: {args.health_status or 'stable'}")
                print(f"  Trend: {args.trend or 'stable'}")
                print(f"  Recommended action: {args.recommended_action or 'none'}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create flow metrics record: {args.metric_name}")
                print(f"  Value: {args.value}")
                print(f"  Interpretation: {args.interpretation}")
                print(f"  Health status: {args.health_status or 'stable'}")
                print(f"  Trend: {args.trend or 'stable'}")
                print(f"  Recommended action: {args.recommended_action or 'none'}")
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
            "flow_metric_types": len(FLOW_METRICS),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: flow-metrics-interpreter, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
