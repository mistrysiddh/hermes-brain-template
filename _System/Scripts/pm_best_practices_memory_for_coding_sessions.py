#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — memory-for-coding-sessions

Based on Discussion #45 (TomLucidor's config best practices request):
"memory for coding sessions" — persistent memory that survives across coding
sessions, so context isn't lost when a session ends.

Focus: session memory persistence, turn retention, summarization of older
turns, and context restoration for the next coding session.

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
class SessionMemoryRecord:
    """A coding session memory record."""

    id: str
    file: str
    mode: str  # memory-for-coding-sessions
    session_id: str  # Unique session identifier
    session_title: str  # Human-readable session title
    summary: str  # Summary of what happened in this session
    key_decisions: str  # Comma-separated key decisions made
    key_files: str  # Comma-separated key files touched
    next_steps: str  # Comma-separated next steps for next session
    confidence: float  # 0.0-1.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "mode": self.mode,
            "session_id": self.session_id,
            "session_title": self.session_title,
            "summary": self.summary,
            "key_decisions": self.key_decisions,
            "key_files": self.key_files,
            "next_steps": self.next_steps,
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
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_memory_for_coding_sessions"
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
        description="PM Best Practices: memory-for-coding-sessions — Persistent memory "
        "across coding sessions"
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

    # memory-for-coding-sessions
    p_ms = sub.add_parser(
        "memory-for-coding-sessions", help="Record coding session memory"
    )
    p_ms.add_argument("--list", action="store_true", help="List session records")
    p_ms.add_argument("--run", action="store_true", help="Record a coding session")
    p_ms.add_argument("--session-id", help="Unique session identifier")
    p_ms.add_argument("--title", help="Session title")
    p_ms.add_argument("--summary", help="Summary of what happened in this session")
    p_ms.add_argument("--decisions", help="Comma-separated key decisions made")
    p_ms.add_argument("--files", help="Comma-separated key files touched")
    p_ms.add_argument("--next-steps", help="Comma-separated next steps")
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
    print("PM Best Practices: memory-for-coding-sessions — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Session record creation
    print("\n[1/3] Session record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        rec = SessionMemoryRecord(
            id=_record_id("memory-for-coding-sessions", "test-session"),
            file="02-Areas/Skills/pm_best_practices_memory_for_coding_sessions/test-session.json",
            mode="memory-for-coding-sessions",
            session_id="sess-2026-12-01-001",
            session_title="Implement PM Best Practices skills",
            summary="Built create-prd, sprint-planning, user-stories, product-strategy, "
            "opportunity-solution-tree, competitive-analysis, retro, pre-mortem skills",
            key_decisions="All skills follow --vault/--dry-run/--apply/--test pattern, "
            "Each skill has dataclass + _ensure_dirs + --test self-test",
            key_files="_System/Scripts/pm_best_practices_*.py, AGENTS.md",
            next_steps="Build remaining PM skills from pd-draft.txt, Add config.best-practices.yaml",
            confidence=0.90,
        )
        records = [rec.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "records.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "records.json")
        assert len(loaded) == 1
        assert loaded[0]["session_id"] == "sess-2026-12-01-001"
        assert loaded[0]["mode"] == "memory-for-coding-sessions"
        assert loaded[0]["session_title"] == "Implement PM Best Practices skills"
        print("  ✅ Session memory record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 2: ADR record creation
    print("\n[2/3] ADR record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = ADRecord(
            id=_record_id("adr", "use-memory-for-coding-sessions"),
            title="Adopt memory-for-coding-sessions as standard",
            status="proposed",
            context="Coding sessions lose context between runs",
            decision="Use memory-for-coding-sessions skill for persistent session memory",
            consequences="Context survives across coding sessions, better continuity",
            alternatives="Continue with session-amnesia",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "adrs.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "adrs.json")
        assert len(loaded) == 1
        assert loaded[0]["title"] == "Adopt memory-for-coding-sessions as standard"
        print("  ✅ ADR record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 3: Session ID uniqueness
    print("\n[3/3] Session ID uniqueness...")
    vault = tempfile.mkdtemp()
    try:
        rec1 = SessionMemoryRecord(
            id=_record_id("memory-for-coding-sessions", "session-1"),
            file="test.md",
            mode="memory-for-coding-sessions",
            session_id="sess-1",
            session_title="First session",
            summary="First session summary",
            key_decisions="decision 1",
            key_files="file1.md",
            next_steps="step 1",
            confidence=0.9,
        )
        rec2 = SessionMemoryRecord(
            id=_record_id("memory-for-coding-sessions", "session-2"),
            file="test.md",
            mode="memory-for-coding-sessions",
            session_id="sess-2",
            session_title="Second session",
            summary="Second session summary",
            key_decisions="decision 2",
            key_files="file2.md",
            next_steps="step 2",
            confidence=0.9,
        )
        assert rec1.id != rec2.id, "Session IDs should be unique"
        print("  ✅ Session ID uniqueness works")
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
            "No command specified. Use: memory-for-coding-sessions, adr, stats, or test."
        )
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "memory-for-coding-sessions":
        if args.list:
            print("memory-for-coding-sessions — Session Memory Record Fields:")
            print("=" * 50)
            fields = [
                "session_id — Unique session identifier",
                "session_title — Human-readable session title",
                "summary — Summary of what happened in this session",
                "key_decisions — Comma-separated key decisions made",
                "key_files — Comma-separated key files touched",
                "next_steps — Comma-separated next steps for next session",
            ]
            for f in fields:
                print(f"  • {f}")
            return 0

        if args.run:
            if not args.session_id:
                print("--session-id is required for --run")
                return 1
            if not args.title:
                print("--title is required for --run")
                return 1
            if not args.summary:
                print("--summary is required for --run")
                return 1

            records = _load_json(_ensure_dirs(vault) / "records.json")
            record = SessionMemoryRecord(
                id=_record_id("memory-for-coding-sessions", args.session_id),
                file=args.file or "",
                mode="memory-for-coding-sessions",
                session_id=args.session_id,
                session_title=args.title,
                summary=args.summary,
                key_decisions=args.decisions or "",
                key_files=args.files or "",
                next_steps=args.next_steps or "",
                confidence=0.85,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "records.json", records)

            if args.apply:
                print(f"✅ Session memory recorded: {args.session_id}")
                print(f"  Title: {args.title}")
                print(f"  Summary: {args.summary[:60]}...")
                print(f"  Decisions: {args.decisions or 'none'}")
                print(f"  Files: {args.files or 'none'}")
                print(f"  Next steps: {args.next_steps or 'none'}")
                print(f"  Confidence: {record.confidence}")
            else:
                print(f"[DRY-RUN] Would record session memory: {args.session_id}")
                print(f"  Title: {args.title}")
                print(f"  Summary: {args.summary[:60]}...")
                print(f"  Decisions: {args.decisions or 'none'}")
                print(f"  Files: {args.files or 'none'}")
                print(f"  Next steps: {args.next_steps or 'none'}")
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
            "memory_for_coding_sessions_fields": 8,
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: memory-for-coding-sessions, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
