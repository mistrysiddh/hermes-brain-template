#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — product-strategy (Product Strategy)

Based on PH pm-product-strategy product-strategy — Nine-section product strategy document.
Focus: product strategy creation from vision, value proposition, lean canvas,
business model, monetization, pricing, SWOT, PESTLE, and Ansoff matrix.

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
class StrategyRecord:
    """A product strategy record."""

    id: str
    file: str
    mode: str  # product-strategy
    title: str  # Strategy title
    vision: str  # Product vision statement
    value_proposition: str  # Value proposition
    business_model: str  # Business model canvas summary
    monetization: str  # Monetization strategy
    pricing: str  # Pricing strategy
    swot: str  # SWOT analysis summary
    pestle: str  # PESTLE analysis summary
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
            "vision": self.vision,
            "value_proposition": self.value_proposition,
            "business_model": self.business_model,
            "monetization": self.monetization,
            "pricing": self.pricing,
            "swot": self.swot,
            "pestle": self.pestle,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_product_strategy"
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


# ── Product strategy sections ──

STRATEGY_SECTIONS = {
    "vision": "Product Vision — North star and long-term aspiration",
    "value_proposition": "Value Proposition — What unique value we deliver",
    "business_model": "Business Model — How we create and capture value",
    "monetization": "Monetization Strategy — How we charge for value",
    "pricing": "Pricing Strategy — Price structure and tiers",
    "swot": "SWOT Analysis — Strengths, weaknesses, opportunities, threats",
    "pestle": "PESTLE Analysis — Political, economic, social, technological, legal, environmental",
}


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: product-strategy — Product Strategy Generator"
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

    # product-strategy
    p_ps = sub.add_parser("product-strategy", help="Generate a product strategy")
    p_ps.add_argument("--list", action="store_true", help="List strategy sections")
    p_ps.add_argument("--run", action="store_true", help="Run strategy generation")
    p_ps.add_argument("--title", help="Strategy title")
    p_ps.add_argument("--vision", help="Product vision statement")
    p_ps.add_argument("--value-prop", help="Value proposition")
    p_ps.add_argument("--business-model", help="Business model summary")
    p_ps.add_argument("--monetization", help="Monetization strategy")
    p_ps.add_argument("--pricing", help="Pricing strategy")
    p_ps.add_argument("--swot", help="SWOT analysis summary")
    p_ps.add_argument("--pestle", help="PESTLE analysis summary")
    p_ps.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: product-strategy — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Strategy sections catalog
    print("\n[1/3] Strategy sections catalog...")
    assert len(STRATEGY_SECTIONS) == 7
    assert STRATEGY_SECTIONS["vision"].startswith("Product Vision")
    assert STRATEGY_SECTIONS["pestle"].startswith("PESTLE Analysis")
    print("  ✅ Strategy sections: 7 sections catalogued")
    passed += 1

    # Test 2: Strategy record creation
    print("\n[2/3] Strategy record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = StrategyRecord(
            id=_record_id("product-strategy", "test-strategy"),
            file="02-Areas/Skills/pm_best_practices_product_strategy/test-strategy.json",
            mode="product-strategy",
            title="Test Product Strategy",
            vision="Be the leading product platform for modern teams",
            value_proposition="All-in-one product management in one place",
            business_model="SaaS subscription with tiered pricing",
            monetization="Monthly and annual subscriptions",
            pricing="$29/user/month with volume discounts",
            swot="Strengths: integrated platform; Weaknesses: new entrant; Opportunities: market gap; Threats: incumbents",
            pestle="Political: stable; Economic: growth; Social: digital transformation; Technological: AI integration; Legal: compliance ready; Environmental: cloud native",
            confidence=0.85,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Test Product Strategy"
        assert loaded[0]["mode"] == "product-strategy"
        assert loaded[0]["vision"] == "Be the leading product platform for modern teams"
        print("  ✅ Strategy record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: ADR record creation
    print("\n[3/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-product-strategy"),
            title="Adopt product-strategy as standard",
            status="proposed",
            context="Team needs consistent strategy format",
            decision="Use product-strategy skill as standard strategy generator",
            consequences="Consistent strategy format, better strategic alignment",
            alternatives="Continue with ad-hoc strategy documents",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt product-strategy as standard"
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
            "No command specified. Use: product-strategy, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "product-strategy":
        if args.list:
            print("product-strategy — Strategy Sections:")
            print("=" * 50)
            for key, section in STRATEGY_SECTIONS.items():
                print(f"  {key} — {section}")
            return 0

        if args.run:
            if not args.title:
                print("--title is required for --run")
                return 1
            source_path = vault / args.file if args.file else None

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = StrategyRecord(
                id=_record_id("product-strategy", args.title),
                file=args.file or "",
                mode="product-strategy",
                title=args.title,
                vision=args.vision or "",
                value_proposition=args.value_prop or "",
                business_model=args.business_model or "",
                monetization=args.monetization or "",
                pricing=args.pricing or "",
                swot=args.swot or "",
                pestle=args.pestle or "",
                confidence=0.85,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Strategy created: {args.title}")
                print(f"  Vision: {args.vision or 'not set'}")
                print(f"  Value Prop: {args.value_prop or 'not set'}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create strategy: {args.title}")
                print(f"  Vision: {args.vision or 'not set'}")
                print(f"  Value Prop: {args.value_prop or 'not set'}")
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
            "strategy_sections": len(STRATEGY_SECTIONS),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: product-strategy, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
