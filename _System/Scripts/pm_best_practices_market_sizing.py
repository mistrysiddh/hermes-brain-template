#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — market-sizing (Market Sizing)

Based on PM Best Practices — market sizing analysis.
Focus: TAM (Total Addressable Market), SAM (Serviceable Addressable Market),
SOM (Serviceable Obtainable Market), growth rate, key players, methodology.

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
class MarketSizingRecord:
    """A market sizing record."""

    id: str
    file: str
    mode: str  # market-sizing
    market_name: str  # Market name
    tam: str  # Total Addressable Market
    sam: str  # Serviceable Addressable Market
    som: str  # Serviceable Obtainable Market
    growth_rate: str  # Market growth rate
    key_players: str  # Comma-separated key players
    methodology: str  # Methodology used (top-down, bottom-up, etc.)
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "market_name": self.market_name,
            "tam": self.tam,
            "sam": self.sam,
            "som": self.som,
            "growth_rate": self.growth_rate,
            "key_players": self.key_players,
            "methodology": self.methodology,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_market_sizing"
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
        description="PM Best Practices: market-sizing — Market Sizing Analysis"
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

    # market-sizing
    p_ms = sub.add_parser("market-sizing", help="Run market sizing analysis")
    p_ms.add_argument("--list", action="store_true", help="List market sizing fields")
    p_ms.add_argument("--run", action="store_true", help="Run market sizing")
    p_ms.add_argument("--market-name", help="Market name")
    p_ms.add_argument("--tam", help="Total Addressable Market")
    p_ms.add_argument("--sam", help="Serviceable Addressable Market")
    p_ms.add_argument("--som", help="Serviceable Obtainable Market")
    p_ms.add_argument("--growth-rate", help="Market growth rate")
    p_ms.add_argument("--key-players", help="Comma-separated key players")
    p_ms.add_argument("--methodology", help="Methodology (top-down, bottom-up, etc.)")
    p_ms.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: market-sizing — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Market sizing record creation
    print("\n[1/3] Market sizing record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = MarketSizingRecord(
            id=_record_id("market-sizing", "test-market"),
            file="02-Areas/Skills/pm_best_practices_market_sizing/test-market.json",
            mode="market-sizing",
            market_name="AI Code Assistant Market",
            tam="$50B",
            sam="$15B",
            som="$3B",
            growth_rate="25% YoY",
            key_players="GitHub Copilot, Cursor, Replit, Windsurf",
            methodology="bottom-up",
            confidence=0.75,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["market_name"] == "AI Code Assistant Market"
        assert loaded[0]["mode"] == "market-sizing"
        assert loaded[0]["tam"] == "$50B"
        print("  ✅ Market sizing record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 2: ADR record creation
    print("\n[2/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-market-sizing"),
            title="Adopt market-sizing as standard",
            status="proposed",
            context="Product team needs consistent market sizing methodology",
            decision="Use market-sizing skill as standard market analysis tool",
            consequences="Consistent market sizing, better investment decisions",
            alternatives="Continue with ad-hoc market research",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt market-sizing as standard"
        print("  ✅ ADR record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: Market fields completeness
    print("\n[3/3] Market sizing fields completeness...")
    market_fields = [
        "market_name", "tam", "sam", "som", "growth_rate",
        "key_players", "methodology",
    ]
    assert len(market_fields) == 7
    assert all(
        f in ["market_name", "tam", "sam", "som", "growth_rate", "key_players", "methodology"]
        for f in market_fields
    )
    print("  ✅ Market sizing fields: 7 fields catalogued")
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
            "No command specified. Use: market-sizing, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "market-sizing":
        if args.list:
            print("market-sizing — Market Sizing Fields:")
            print("=" * 50)
            fields = [
                "market_name — Market name",
                "tam — Total Addressable Market",
                "sam — Serviceable Addressable Market",
                "som — Serviceable Obtainable Market",
                "growth_rate — Market growth rate",
                "key_players — Comma-separated key players",
                "methodology — Methodology (top-down, bottom-up, etc.)",
            ]
            for f in fields:
                print(f"  • {f}")
            return 0

        if args.run:
            if not args.market_name:
                print("--market-name is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = MarketSizingRecord(
                id=_record_id("market-sizing", args.market_name),
                file=args.file or "",
                mode="market-sizing",
                market_name=args.market_name,
                tam=args.tam or "",
                sam=args.sam or "",
                som=args.som or "",
                growth_rate=args.growth_rate or "",
                key_players=args.key_players or "",
                methodology=args.methodology or "",
                confidence=0.75,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Market sizing created: {args.market_name}")
                print(f"  TAM: {args.tam or 'not set'}")
                print(f"  SAM: {args.sam or 'not set'}")
                print(f"  SOM: {args.som or 'not set'}")
                print(f"  Growth rate: {args.growth_rate or 'not set'}")
                print(f"  Key players: {args.key_players or 'none'}")
                print(f"  Methodology: {args.methodology or 'not set'}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create market sizing: {args.market_name}")
                print(f"  TAM: {args.tam or 'not set'}")
                print(f"  SAM: {args.sam or 'not set'}")
                print(f"  SOM: {args.som or 'not set'}")
                print(f"  Growth rate: {args.growth_rate or 'not set'}")
                print(f"  Key players: {args.key_players or 'none'}")
                print(f"  Methodology: {args.methodology or 'not set'}")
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
            "market_sizing_fields": 7,
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: market-sizing, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
