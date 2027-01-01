#!/usr/bin/env python3
"""
Hermes Brain — ADHD Vibe Tracker (issue #110, part of #37).

Track daily mood/energy/focus/sleep vibe entries, compute streaks and trends,
and surface burnout risk. Designed to feed into the burnout check in
adhd_planning.py so the two stay coherent.

Stdlib only, deterministic, no network. --dry-run default (prints only);
--apply writes records into the vault. --test runs the built-in self-test
suite. Never writes files unless --apply + --vault.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "adhd_vibe"

MOOD_MIN, MOOD_MAX = 1, 5   # same 5-point Likert as #98 / burnout check
ENERGY_MIN, ENERGY_MAX = 1, 5
FOCUS_MIN, FOCUS_MAX = 1, 5
LOW_VIBE = 2                # mood or energy at or below this counts as low
BURNOUT_STREAK = 3          # this many low days in a row: burnout risk
DEFAULT_WINDOW = 14         # days looked back for trends


@dataclass
class VibeEntry:
    id: str
    date: str          # ISO date
    mood: int          # 1-5
    energy: int        # 1-5
    sleep: float | None = None   # hours, optional
    focus: int | None = None     # 1-5, optional
    notes: str = ""
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ── helpers ──────────────────────────────────────────────────────────────────

def _record_id(*parts: str) -> str:
    return hashlib.sha256(":".join(parts).encode()).hexdigest()[:12]


def _skill_dir(vault: Path) -> Path:
    return vault / SKILL_DIR


def _load_json(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _save_json(path: Path, data: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _entries_path(vault: Path) -> Path:
    return _skill_dir(vault) / "vibe_entries.json"


def _validate_mood(value: int, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} must be a whole number, got {value!r}")
    if not MOOD_MIN <= value <= MOOD_MAX:
        raise ValueError(
            f"{label} must be {MOOD_MIN}-{MOOD_MAX}, got {value}"
        )
    return value


def _validate_energy(value: int, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} must be a whole number, got {value!r}")
    if not ENERGY_MIN <= value <= ENERGY_MAX:
        raise ValueError(
            f"{label} must be {ENERGY_MIN}-{ENERGY_MAX}, got {value}"
        )
    return value


def _validate_focus(value: int | None, label: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} must be a whole number, got {value!r}")
    if not FOCUS_MIN <= value <= FOCUS_MAX:
        raise ValueError(f"{label} must be {FOCUS_MIN}-{FOCUS_MAX}, got {value}")
    return value


def _validate_date(value: str) -> str:
    try:
        date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise ValueError(f"date must be YYYY-MM-DD, got {value!r}") from exc
    return str(value)[:10]


# ── vibe tracker core ────────────────────────────────────────────────────────

def add_vibe_entry(
    entries: list[dict[str, Any]],
    date_str: str,
    mood: int,
    energy: int,
    sleep: float | None = None,
    focus: int | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Add or replace a vibe entry for one date. Returns the entry dict."""
    _validate_date(date_str)
    _validate_mood(mood, "mood")
    _validate_energy(energy, "energy")
    focus = _validate_focus(focus, "focus")

    existing = next((e for e in entries if e["date"] == date_str), None)
    if existing is not None:
        existing.update(
            mood=mood,
            energy=energy,
            sleep=sleep,
            focus=focus,
            notes=notes,
        )
        return existing

    entry = VibeEntry(
        id=_record_id("vibe", date_str),
        date=date_str,
        mood=mood,
        energy=energy,
        sleep=sleep,
        focus=focus,
        notes=notes,
    )
    entries.append(entry.to_dict())
    return entry.to_dict()


def get_vibe_entry(entries: list[dict[str, Any]], date_str: str) -> dict[str, Any] | None:
    """Return the vibe entry for a date, or None."""
    _validate_date(date_str)
    for e in entries:
        if e["date"] == date_str:
            return e
    return None


def _in_window(entries, today: date, window: int) -> dict[date, dict[str, Any]]:
    """{date: entry} for entries inside the window ending today."""
    lo = today - timedelta(days=window - 1)
    out: dict[date, dict[str, Any]] = {}
    for e in entries or []:
        d = date.fromisoformat(e["date"])
        if lo <= d <= today:
            out[d] = e
    return out


def vibe_streak(entries, today: date | str, window: int = DEFAULT_WINDOW,
                low_threshold: int = LOW_VIBE) -> dict[str, Any]:
    """Count consecutive low-vibe days ending today.

    A day is "low" when mood or energy is at or below low_threshold.
    Missing days break the streak (we can't assume vibe on unrecorded days).
    """
    today = date.fromisoformat(str(today)[:10]) if isinstance(today, str) else today
    recent = _in_window(entries, today, window)
    streak = 0
    d = today
    while d in recent:
        e = recent[d]
        if e["mood"] <= low_threshold or e["energy"] <= low_threshold:
            streak += 1
            d -= timedelta(days=1)
        else:
            break
    return {
        "streak": streak,
        "low_threshold": low_threshold,
        "burnout_risk": streak >= BURNOUT_STREAK,
        "window_days": window,
    }


def vibe_average(entries, today: date | str, window: int = DEFAULT_WINDOW,
                 field: str = "mood") -> dict[str, Any]:
    """Average of a field (mood/energy/focus) over the window."""
    today = date.fromisoformat(str(today)[:10]) if isinstance(today, str) else today
    recent = _in_window(entries, today, window)
    values = [e[field] for e in recent.values() if e.get(field) is not None]
    count = len(values)
    avg = sum(values) / count if count else None
    return {
        "field": field,
        "average": round(avg, 2) if avg is not None else None,
        "days_recorded": count,
        "window_days": window,
    }


def vibe_trend(entries, today: date | str, window: int = DEFAULT_WINDOW) -> dict[str, Any]:
    """Compare first half vs second half of the window: improving / declining / stable."""
    today = date.fromisoformat(str(today)[:10]) if isinstance(today, str) else today
    recent = _in_window(entries, today, window)
    if len(recent) < 4:
        return {
            "trend": "insufficient_data",
            "days_recorded": len(recent),
            "window_days": window,
        }
    sorted_dates = sorted(recent)
    mid = len(sorted_dates) // 2
    first_half = [recent[d]["mood"] for d in sorted_dates[:mid]]
    second_half = [recent[d]["mood"] for d in sorted_dates[mid:]]
    first_avg = sum(first_half) / len(first_half)
    second_avg = sum(second_half) / len(second_half)
    diff = second_avg - first_avg
    if diff >= 0.5:
        trend = "improving"
    elif diff <= -0.5:
        trend = "declining"
    else:
        trend = "stable"
    return {
        "trend": trend,
        "first_half_avg": round(first_avg, 2),
        "second_half_avg": round(second_avg, 2),
        "diff": round(diff, 2),
        "days_recorded": len(recent),
        "window_days": window,
    }


def burnout_risk(entries, today: date | str, window: int = DEFAULT_WINDOW) -> dict[str, Any]:
    """Burnout risk from vibe streak: streak of low days >= BURNOUT_STREAK.

    Returns {risk_level, streak, low_days, total_days, recommendation}.
    """
    today = date.fromisoformat(str(today)[:10]) if isinstance(today, str) else today
    streak_info = vibe_streak(entries, today, window)
    streak = streak_info["streak"]
    recent = _in_window(entries, today, window)
    low_days = sum(
        1 for e in recent.values()
        if e["mood"] <= LOW_VIBE or e["energy"] <= LOW_VIBE
    )
    total_days = len(recent)

    if streak >= BURNOUT_STREAK:
        risk_level = "high"
        recommendation = "Take a recovery day. Light load only, no Deep Focus."
    elif streak >= 2:
        risk_level = "medium"
        recommendation = "Watch it. Cap today's plan at 3-5 items, avoid back-to-back Deep Focus."
    elif low_days >= total_days / 2:
        risk_level = "medium"
        recommendation = "More than half the window is low-vibe. Consider a lighter week."
    else:
        risk_level = "low"
        recommendation = "No burnout signal from vibe. Keep the plan as-is."

    return {
        "risk_level": risk_level,
        "streak": streak,
        "low_days": low_days,
        "total_days": total_days,
        "recommendation": recommendation,
        "window_days": window,
    }


def vibe_summary(entries, today: date | str, window: int = DEFAULT_WINDOW) -> str:
    """Human-readable one-line summary of vibe state."""
    today = date.fromisoformat(str(today)[:10]) if isinstance(today, str) else today
    risk = burnout_risk(entries, today, window)
    mood_avg = vibe_average(entries, today, window, "mood")
    energy_avg = vibe_average(entries, today, window, "energy")
    parts = [
        f"vibe over {window} days: {risk['risk_level']} burnout risk",
        f"(streak {risk['streak']}, {risk['low_days']}/{risk['total_days']} low days)",
    ]
    if mood_avg["average"] is not None:
        parts.append(f"avg mood {mood_avg['average']}")
    if energy_avg["average"] is not None:
        parts.append(f"avg energy {energy_avg['average']}")
    return " ".join(parts)


# ── reporting ────────────────────────────────────────────────────────────────

def render_entries(entries, limit: int = 15) -> str:
    if not entries:
        return "No vibe entries recorded yet.\n"
    sorted_e = sorted(entries, key=lambda e: e["date"], reverse=True)[:limit]
    lines = [f"Vibe entries ({len(sorted_e)} shown, {len(entries)} total):", ""]
    for e in sorted_e:
        sleep = f", sleep {e['sleep']}h" if e.get("sleep") is not None else ""
        focus = f", focus {e['focus']}" if e.get("focus") is not None else ""
        notes = f" — {e['notes']}" if e.get("notes") else ""
        lines.append(
            f"  {e['date']} — mood {e['mood']}/5, energy {e['energy']}/5"
            f"{sleep}{focus}{notes}"
        )
    if len(entries) > limit:
        lines.append(f"... {len(entries) - limit} more (raise --limit or use --json)")
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Vibe Tracker {kind} report ({stamp})\n\n```\n{body}```\n",
                   encoding="utf-8")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="ADHD Vibe Tracker — log daily mood/energy/focus/sleep, compute streaks & burnout risk"
    )
    p.add_argument("--vault", default=None, help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True, help="Print only (default)")
    p.add_argument("--apply", action="store_true", help="Write records into the vault")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")

    l = sub.add_parser("list", help="List vibe entries")
    l.add_argument("--limit", type=int, default=15, help="Max entries to show (default 15)")
    l.add_argument("--json", action="store_true", help="JSON output")

    a = sub.add_parser("add", help="Add a vibe entry")
    a.add_argument("--date", required=True, help="Date YYYY-MM-DD (defaults to today)")
    a.add_argument("--mood", type=int, required=True, help="Mood 1-5")
    a.add_argument("--energy", type=int, required=True, help="Energy 1-5")
    a.add_argument("--sleep", type=float, help="Sleep hours")
    a.add_argument("--focus", type=int, help="Focus 1-5")
    a.add_argument("--notes", default="", help="Notes")

    s = sub.add_parser("streak", help="Low-vibe streak ending today")
    s.add_argument("--date", default=None, help="Reference date YYYY-MM-DD (defaults to today)")
    s.add_argument("--window", type=int, default=DEFAULT_WINDOW)
    s.add_argument("--json", action="store_true", help="JSON output")

    t = sub.add_parser("trend", help="Vibe trend over a window")
    t.add_argument("--date", default=None, help="Reference date YYYY-MM-DD")
    t.add_argument("--window", type=int, default=DEFAULT_WINDOW)
    t.add_argument("--json", action="store_true", help="JSON output")

    b = sub.add_parser("burnout", help="Burnout risk from vibe streak")
    b.add_argument("--date", default=None, help="Reference date YYYY-MM-DD")
    b.add_argument("--window", type=int, default=DEFAULT_WINDOW)
    b.add_argument("--json", action="store_true", help="JSON output")

    m = sub.add_parser("summary", help="One-line vibe summary")
    m.add_argument("--date", default=None, help="Reference date YYYY-MM-DD")
    m.add_argument("--window", type=int, default=DEFAULT_WINDOW)

    sub.add_parser("stats", help="Entry counts and limits")
    return p.parse_args()


def cmd_test() -> int:
    print("ADHD Vibe Tracker — Self-Test Suite")
    print("=" * 50)
    passed = failed = 0

    def check(name: str, fn) -> None:
        nonlocal passed, failed
        try:
            fn()
            print(f"  ✅ {name}")
            passed += 1
        except Exception as exc:  # noqa: BLE001
            print(f"  ❌ {name}: {type(exc).__name__}: {exc}")
            failed += 1

    today = date.today().isoformat()
    base = date.today() - timedelta(days=6)

    def entries_list() -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for i in range(7):
            d = (base + timedelta(days=i)).isoformat()
            add_vibe_entry(entries, d, mood=3 + (i % 3), energy=3 + ((i + 1) % 3),
                           sleep=7.0 + i * 0.5, focus=3, notes=f"day {i}")
        return entries

    def t_add_entry():
        entries: list[dict[str, Any]] = []
        e = add_vibe_entry(entries, today, 4, 4, sleep=8.0, focus=5, notes="great day")
        assert e["date"] == today
        assert e["mood"] == 4
        assert e["energy"] == 4
        assert e["sleep"] == 8.0
        assert e["focus"] == 5
        assert e["notes"] == "great day"
        assert len(entries) == 1

    def t_replace_entry():
        entries: list[dict[str, Any]] = []
        add_vibe_entry(entries, today, 4, 4)
        e = add_vibe_entry(entries, today, 2, 3, notes="worse")
        assert e["mood"] == 2
        assert e["notes"] == "worse"
        assert len(entries) == 1  # replaced, not duplicated

    def t_get_entry():
        entries: list[dict[str, Any]] = []
        add_vibe_entry(entries, today, 3, 3)
        assert get_vibe_entry(entries, today) is not None
        assert get_vibe_entry(entries, "2020-01-01") is None

    def t_validate_mood():
        entries: list[dict[str, Any]] = []
        try:
            add_vibe_entry(entries, today, 0, 3)
            assert False, "should have raised"
        except ValueError:
            pass
        try:
            add_vibe_entry(entries, today, 6, 3)
            assert False, "should have raised"
        except ValueError:
            pass
        try:
            add_vibe_entry(entries, today, True, 3)  # type: ignore[arg-type]
            assert False, "should have raised"
        except ValueError:
            pass

    def t_validate_energy():
        entries: list[dict[str, Any]] = []
        try:
            add_vibe_entry(entries, today, 3, 0)
            assert False, "should have raised"
        except ValueError:
            pass

    def t_validate_date():
        entries: list[dict[str, Any]] = []
        try:
            add_vibe_entry(entries, "not-a-date", 3, 3)
            assert False, "should have raised"
        except ValueError:
            pass

    def t_streak_no_entries():
        entries: list[dict[str, Any]] = []
        info = vibe_streak(entries, today)
        assert info["streak"] == 0
        assert info["burnout_risk"] is False

    def t_streak_low_days():
        entries: list[dict[str, Any]] = []
        for i in range(5):
            d = (date.today() - timedelta(days=i)).isoformat()
            add_vibe_entry(entries, d, mood=2, energy=2)
        info = vibe_streak(entries, today)
        assert info["streak"] == 5
        assert info["burnout_risk"] is True

    def t_streak_broken_by_missing_day():
        entries: list[dict[str, Any]] = []
        add_vibe_entry(entries, today, mood=2, energy=2)
        yesterday = date.today() - timedelta(days=1)
        # skip yesterday, add day before yesterday
        add_vibe_entry(entries, yesterday.isoformat() if False else (date.today() - timedelta(days=2)).isoformat(), mood=2, energy=2)
        info = vibe_streak(entries, today)
        assert info["streak"] == 1, info  # missing yesterday breaks streak

    def t_average():
        entries: list[dict[str, Any]] = []
        for i in range(4):
            d = (date.today() - timedelta(days=i)).isoformat()
            add_vibe_entry(entries, d, mood=4, energy=3)
        avg = vibe_average(entries, today, field="mood")
        assert avg["average"] == 4.0
        assert avg["days_recorded"] == 4

    def t_trend_improving():
        entries: list[dict[str, Any]] = []
        dates = [date.today() - timedelta(days=i) for i in range(7)]
        # older half low (i>=3), newer half high (i<3) => improving
        for i, d in enumerate(dates):
            mood = 2 if i >= 3 else 4
            add_vibe_entry(entries, d.isoformat(), mood=mood, energy=3)
        trend = vibe_trend(entries, today)
        assert trend["trend"] == "improving", trend

    def t_trend_declining():
        entries: list[dict[str, Any]] = []
        dates = [date.today() - timedelta(days=i) for i in range(7)]
        # older half high (i>=3), newer half low (i<3) => declining
        for i, d in enumerate(dates):
            mood = 4 if i >= 3 else 2
            add_vibe_entry(entries, d.isoformat(), mood=mood, energy=3)
        trend = vibe_trend(entries, today)
        assert trend["trend"] == "declining", trend

    def t_trend_insufficient():
        entries: list[dict[str, Any]] = []
        add_vibe_entry(entries, today, mood=3, energy=3)
        trend = vibe_trend(entries, today)
        assert trend["trend"] == "insufficient_data"

    def t_burnout_low():
        entries: list[dict[str, Any]] = []
        for i in range(3):
            d = (date.today() - timedelta(days=i)).isoformat()
            add_vibe_entry(entries, d, mood=2, energy=2)
        risk = burnout_risk(entries, today)
        assert risk["risk_level"] == "high", risk
        assert risk["recommendation"].startswith("Take a recovery day")

    def t_burnout_none():
        entries: list[dict[str, Any]] = []
        for i in range(10):
            d = (date.today() - timedelta(days=i)).isoformat()
            add_vibe_entry(entries, d, mood=4, energy=4)
        risk = burnout_risk(entries, today)
        assert risk["risk_level"] == "low", risk

    def t_summary():
        entries: list[dict[str, Any]] = []
        add_vibe_entry(entries, today, mood=3, energy=4)
        summary = vibe_summary(entries, today)
        assert "vibe" in summary.lower()
        assert "0/1" in summary

    def t_render_entries():
        entries: list[dict[str, Any]] = []
        add_vibe_entry(entries, today, mood=3, energy=4, notes="ok")
        out = render_entries(entries)
        assert today in out
        assert "ok" in out

    def t_report_writer():
        vault = Path(tempfile.mkdtemp(prefix="vibe_test_"))
        try:
            out = write_report(vault, "summary", "test body\n")
            assert out.exists() and "test body" in out.read_text()
        finally:
            import shutil
            shutil.rmtree(vault, ignore_errors=True)

    def t_self_analysis_runs():
        assert isinstance(entries_list(), list)

    check("add vibe entry", t_add_entry)
    check("replace entry same date", t_replace_entry)
    check("get vibe entry", t_get_entry)
    check("validate mood (0, 6, bool)", t_validate_mood)
    check("validate energy (0)", t_validate_energy)
    check("validate date format", t_validate_date)
    check("streak with no entries", t_streak_no_entries)
    check("streak of 5 low days -> burnout risk", t_streak_low_days)
    check("streak broken by missing day", t_streak_broken_by_missing_day)
    check("average over window", t_average)
    check("trend: improving", t_trend_improving)
    check("trend: declining", t_trend_declining)
    check("trend: insufficient data", t_trend_insufficient)
    check("burnout risk: high (3-day streak)", t_burnout_low)
    check("burnout risk: none (all good)", t_burnout_none)
    check("one-line summary", t_summary)
    check("render entries", t_render_entries)
    check("--apply report writer", t_report_writer)
    check("self-analysis runs without crash", t_self_analysis_runs)

    print(f"\n{'=' * 50}\nResults: {passed}/{passed + failed} passed, {failed} failed")
    print("✅ ALL TESTS PASSED" if failed == 0 else "❌ SOME TESTS FAILED")
    return 0 if failed == 0 else 1


def main() -> int:
    args = parse_args()

    if args.test:
        return cmd_test()

    if not args.vault:
        print("Error: --vault required (not needed for --test)")
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if not args.command:
        print("No command specified. Use: list, add, streak, trend, burnout, summary, stats, or --test.")
        return 1

    entries: list[dict[str, Any]] = _load_json(_entries_path(vault))

    if args.command == "list":
        if args.json:
            print(json.dumps(entries, indent=2))
        else:
            print(render_entries(entries, args.limit))
        return 0

    if args.command == "add":
        ref_date = args.date or date.today().isoformat()
        entry = add_vibe_entry(
            entries, ref_date, args.mood, args.energy,
            sleep=args.sleep, focus=args.focus, notes=args.notes,
        )
        if args.apply:
            _save_json(_entries_path(vault), entries)
            print(f"Vibe entry saved: {ref_date} mood {args.mood}/5 energy {args.energy}/5")
        else:
            print(f"[DRY-RUN] would add: {ref_date} mood {args.mood}/5 energy {args.energy}/5")
        return 0

    today = date.today()
    ref = args.date or today.isoformat()

    if args.command == "streak":
        info = vibe_streak(entries, ref, args.window)
        if args.json:
            print(json.dumps(info, indent=2))
        else:
            risk = "BURNOUT RISK" if info["burnout_risk"] else "no risk"
            print(f"Low-vibe streak ending {ref}: {info['streak']} day(s) — {risk}")
        return 0

    if args.command == "trend":
        trend = vibe_trend(entries, ref, args.window)
        if args.json:
            print(json.dumps(trend, indent=2))
        else:
            print(f"Vibe trend ({args.window} days ending {ref}): {trend['trend']}")
            if trend["trend"] != "insufficient_data":
                print(f"  first half: {trend['first_half_avg']}  second half: {trend['second_half_avg']}  diff: {trend['diff']}")
        return 0

    if args.command == "burnout":
        risk = burnout_risk(entries, ref, args.window)
        if args.json:
            print(json.dumps(risk, indent=2))
        else:
            print(f"Burnout risk ({args.window} days ending {ref}): {risk['risk_level']}")
            print(f"  streak: {risk['streak']} low day(s)")
            print(f"  low days: {risk['low_days']}/{risk['total_days']}")
            print(f"  {risk['recommendation']}")
        return 0

    if args.command == "summary":
        print(vibe_summary(entries, ref, args.window))
        return 0

    if args.command == "stats":
        moods = [e["mood"] for e in entries]
        energies = [e["energy"] for e in entries]
        print(json.dumps({
            "total_entries": len(entries),
            "date_range": {
                "first": entries[0]["date"] if entries else None,
                "last": entries[-1]["date"] if entries else None,
            },
            "avg_mood": round(sum(moods) / len(moods), 2) if moods else None,
            "avg_energy": round(sum(energies) / len(energies), 2) if energies else None,
            "limits": {
                "mood_min": MOOD_MIN, "mood_max": MOOD_MAX,
                "energy_min": ENERGY_MIN, "energy_max": ENERGY_MAX,
                "low_vibe": LOW_VIBE,
                "burnout_streak": BURNOUT_STREAK,
                "default_window": DEFAULT_WINDOW,
            },
        }, indent=2))
        return 0

    print(f"Unknown command: {args.command}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
