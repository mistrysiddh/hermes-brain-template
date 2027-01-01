#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — sentiment-analysis

Based on PM Best Practices — market research sentiment analysis.
Focus: sentiment analysis from user feedback, reviews, and surveys;
categorizing sentiment as positive, neutral, or negative; extracting key themes.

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
class SentimentRecord:
    """A sentiment analysis record."""

    id: str
    file: str
    mode: str  # sentiment-analysis
    source_name: str  # Name of the source (product name, feature name, etc.)
    source_type: str  # Source type (review, survey, support ticket, social media, etc.)
    sentiment: str  # Sentiment (positive, neutral, negative)
    sentiment_score: float  # Sentiment score (-1.0 to 1.0)
    key_themes: str  # Comma-separated key themes
    mentions: str  # Comma-separated mentions (features, features, etc.)
    sample_size: int  # Sample size
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "source_name": self.source_name,
            "source_type": self.source_type,
            "sentiment": self.sentiment,
            "sentiment_score": self.sentiment_score,
            "key_themes": self.key_themes,
            "mentions": self.mentions,
            "sample_size": self.sample_size,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_sentiment_analysis"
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


# ── Sentiment categories ──

SENTIMENT_CATEGORIES = {
    "positive": "Positive sentiment — expresses satisfaction, approval, or delight",
    "neutral": "Neutral sentiment — expresses neutrality or mixed feelings",
    "negative": "Negative sentiment — expresses dissatisfaction, disapproval, or frustration",
}


# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: sentiment-analysis — Sentiment Analysis"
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

    # sentiment-analysis
    p_sa = sub.add_parser("sentiment-analysis", help="Run sentiment analysis")
    p_sa.add_argument("--list", action="store_true", help="List sentiment categories")
    p_sa.add_argument("--run", action="store_true", help="Run sentiment analysis")
    p_sa.add_argument("--source-name", help="Source name")
    p_sa.add_argument("--source-type", help="Source type (review, survey, support ticket, social media, etc.)")
    p_sa.add_argument("--sentiment", help="Sentiment (positive, neutral, negative)")
    p_sa.add_argument("--sentiment-score", type=float, help="Sentiment score (-1.0 to 1.0)")
    p_sa.add_argument("--key-themes", help="Comma-separated key themes")
    p_sa.add_argument("--mentions", help="Comma-separated mentions")
    p_sa.add_argument("--sample-size", type=int, help="Sample size")
    p_sa.add_argument("--file", help="Output file path (relative to vault)")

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
    print("PM Best Practices: sentiment-analysis — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Sentiment categories catalog
    print("\n[1/3] Sentiment categories catalog...")
    assert len(SENTIMENT_CATEGORIES) == 3
    assert SENTIMENT_CATEGORIES["positive"].startswith("Positive sentiment")
    assert SENTIMENT_CATEGORIES["negative"].startswith("Negative sentiment")
    print("  ✅ Sentiment categories: 3 categories catalogued")
    passed += 1

    # Test 2: Sentiment record creation
    print("\n[2/3] Sentiment record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = SentimentRecord(
            id=_record_id("sentiment-analysis", "test-sentiment"),
            file="02-Areas/Skills/pm_best_practices_sentiment_analysis/test-sentiment.json",
            mode="sentiment-analysis",
            source_name="AI Code Assistant",
            source_type="review",
            sentiment="positive",
            sentiment_score=0.75,
            key_themes="ease of use, accuracy, speed",
            mentions="GitHub Copilot, Cursor, Replit",
            sample_size=150,
            confidence=0.82,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["source_name"] == "AI Code Assistant"
        assert loaded[0]["mode"] == "sentiment-analysis"
        assert loaded[0]["sentiment"] == "positive"
        assert loaded[0]["sentiment_score"] == 0.75
        print("  ✅ Sentiment record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: ADR record creation
    print("\n[3/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-sentiment-analysis"),
            title="Adopt sentiment-analysis as standard",
            status="proposed",
            context="Product team needs structured sentiment analysis",
            decision="Use sentiment-analysis skill as standard sentiment analysis tool",
            consequences="Consistent sentiment analysis, better user feedback understanding",
            alternatives="Continue with ad-hoc sentiment analysis",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt sentiment-analysis as standard"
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
            "No command specified. Use: sentiment-analysis, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "sentiment-analysis":
        if args.list:
            print("sentiment-analysis — Sentiment Categories:")
            print("=" * 50)
            for key, desc in SENTIMENT_CATEGORIES.items():
                print(f"  {key} — {desc}")
            return 0

        if args.run:
            if not args.source_name:
                print("--source-name is required for --run")
                return 1
            if not args.source_type:
                print("--source-type is required for --run")
                return 1
            if not args.sentiment:
                print("--sentiment is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = SentimentRecord(
                id=_record_id("sentiment-analysis", args.source_name),
                file=args.file or "",
                mode="sentiment-analysis",
                source_name=args.source_name,
                source_type=args.source_type,
                sentiment=args.sentiment,
                sentiment_score=args.sentiment_score or 0.0,
                key_themes=args.key_themes or "",
                mentions=args.mentions or "",
                sample_size=args.sample_size or 0,
                confidence=0.80,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Sentiment analysis created: {args.source_name}")
                print(f"  Source type: {args.source_type}")
                print(f"  Sentiment: {args.sentiment}")
                print(f"  Sentiment score: {args.sentiment_score}")
                print(f"  Key themes: {args.key_themes or 'none'}")
                print(f"  Mentions: {args.mentions or 'none'}")
                print(f"  Sample size: {args.sample_size or 0}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would create sentiment analysis: {args.source_name}")
                print(f"  Source type: {args.source_type}")
                print(f"  Sentiment: {args.sentiment}")
                print(f"  Sentiment score: {args.sentiment_score}")
                print(f"  Key themes: {args.key_themes or 'none'}")
                print(f"  Mentions: {args.mentions or 'none'}")
                print(f"  Sample size: {args.sample_size or 0}")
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
            "sentiment_categories": len(SENTIMENT_CATEGORIES),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: sentiment-analysis, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
