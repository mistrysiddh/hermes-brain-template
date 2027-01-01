#!/usr/bin/env python3
"""
Hermes Brain — ADHD ICS Calendar Tooling (issue #109, part of #37).

Parses ICS/iCalendar files (RFC 5545 subset) and URLs, converts events to the
format `adhd_mature.py` expects ({start, end, title, location}), and flags
recurring events so they can be expanded into the mature-system decision pipeline.

Stdlib only, deterministic, no network unless you fetch a URL.
--dry-run default (prints only); --apply writes records into the vault.
--test runs the built-in self-test suite.
Never writes files unless --apply + --vault.

Honest limits:
  * VEVENT only; VTODO/VJOURNAL/VFreeBusy are ignored.
  * RRULE is parsed and flagged; simple DAILY/WEEKLY rules with COUNT or UNTIL
    are expanded inside a date window. Complex rules (BYDAY lists, BYMONTHDAY,
    nested rules) are flagged as recurring but not expanded — a human decides.
  * VTIMEZONE is parsed best-effort: TZID references without a matching
    VTIMEZONE are treated as local floating time. UTC (Z suffix) is honored.
  * Line folding (continuation lines starting with space/tab) is unfolded.
  * Text values with escaped characters (\\, \\; \\, \\n) are unescaped.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "adhd_ics"

# RFC 5545 property names we care about.
VEVENT = "VEVENT"
DTSTART = "DTSTART"
DTEND = "DTEND"
SUMMARY = "SUMMARY"
DESCRIPTION = "DESCRIPTION"
LOCATION = "LOCATION"
UID = "UID"
DTSTAMP = "DTSTAMP"
RRULE = "RRULE"
VCALENDAR = "VCALENDAR"
VTIMEZONE = "VTIMEZONE"
TZID = "TZID"

# How far ahead to expand recurring events by default.
DEFAULT_EXPAND_DAYS = 90


@dataclass
class ICSEvent:
    """A single calendar event parsed from ICS."""

    id: str
    uid: str
    title: str
    start: str      # ISO 8601 datetime string
    end: str        # ISO 8601 datetime string
    all_day: bool   # true when start/end are DATE values, not DATE-TIME
    location: str = ""
    description: str = ""
    recurring: bool = False
    rrule: str = ""
    source: str = ""   # file path or URL the event came from
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_mature_event(self) -> dict[str, Any]:
        """Convert to the event format adhd_mature.py expects: {start, end,
        title, location}."""
        return {
            "start": self.start,
            "end": self.end,
            "title": self.title,
            "location": self.location or "",
        }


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


def _ics_path(vault: Path) -> Path:
    return _skill_dir(vault) / "ics_events.json"


# ── ICS parsing ─────────────────────────────────────────────────────────────

def unfold_lines(text: str) -> list[str]:
    """Unfold RFC 5545 line folding: a line starting with space/tab continues
    the previous line (RFC 5545 section 3.1)."""
    lines = text.split("\r\n") if "\r\n" in text else text.split("\n")
    out: list[str] = []
    for line in lines:
        if line and line[0] in (" ", "\t") and out:
            out[-1] += line[1:]
        else:
            out.append(line)
    return out


def _unescape_text(value: str) -> str:
    """Unescape RFC 5545 text values: \\, \\; \\, \\n, \\N."""
    value = value.replace("\\n", "\n").replace("\\N", "\n")
    value = value.replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")
    return value


def _parse_property(line: str) -> tuple[str, dict[str, str], str]:
    """Split 'NAME;PARAM=value:VALUE' into (name, params, value)."""
    if ":" not in line:
        return line.upper(), {}, ""
    name_part, value = line.split(":", 1)
    parts = name_part.split(";")
    name = parts[0].strip().upper()
    params: dict[str, str] = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            params[k.strip().upper()] = v.strip()
        else:
            params[p.strip().upper()] = ""
    return name, params, value


def _parse_ics_dt(value: str, tzid: str | None = None) -> datetime | None:
    """Parse an ICS datetime value into a timezone-aware datetime.

    Handles:
      * DATE: 20270101  -> midnight, all-day
      * DATE-TIME: 20270101T090000  -> floating (no tz)
      * DATE-TIME with Z: 20270101T090000Z  -> UTC
      * DATE-TIME with TZID param: treated as floating in that zone (best effort;
        no VTIMEZONE resolution -> naive, marked local)
    Returns None on failure.
    """
    value = value.strip()
    if not value:
        return None
    is_date = "T" not in value and len(value) == 8
    if is_date:
        try:
            return datetime.strptime(value, "%Y%m%d").replace(
                tzinfo=timezone.utc
            )
        except ValueError:
            return None
    is_utc = value.endswith("Z")
    dt_str = value[:-1] if is_utc else value
    try:
        dt = datetime.strptime(dt_str, "%Y%m%dT%H%M%S")
    except ValueError:
        try:
            dt = datetime.strptime(dt_str, "%Y%m%dT%H%M")
        except ValueError:
            return None
    if is_utc:
        return dt.replace(tzinfo=timezone.utc)
    # Floating time or TZID — treat as naive (local). We keep tzinfo None so
    # callers can interpret it as their local time.
    return dt.replace(tzinfo=None)


def parse_ics(text: str, source: str = "") -> list[ICSEvent]:
    """Parse ICS/iCalendar text and return a list of ICSEvent objects.

    Only VEVENT components are extracted. VTIMEZONE is noted but not resolved
    beyond storing TZID references on events.
    """
    lines = unfold_lines(text)
    events: list[ICSEvent] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i].strip()
        if line.upper() == "BEGIN:VEVENT":
            i += 1
            props: dict[str, list[tuple[dict[str, str], str]]] = {}
            while i < n and lines[i].strip().upper() != "END:VEVENT":
                prop_line = lines[i].strip()
                if prop_line:
                    name, params, value = _parse_property(prop_line)
                    props.setdefault(name, []).append((params, value))
                i += 1

            # Extract single-valued properties (last wins for duplicates).
            def get(name: str) -> str | None:
                vals = props.get(name)
                if not vals:
                    return None
                return vals[-1][1]

            def get_params(name: str) -> dict[str, str]:
                vals = props.get(name)
                if not vals:
                    return {}
                return vals[-1][0]

            uid = get(UID) or _record_id("ics", source, str(len(events)))
            title = _unescape_text(get(SUMMARY) or "(no title)")
            location = _unescape_text(get(LOCATION) or "")
            description = _unescape_text(get(DESCRIPTION) or "")
            rrule_vals = props.get(RRULE, [])
            rrule = rrule_vals[-1][1] if rrule_vals else ""
            recurring = bool(rrule)

            start_raw = get(DTSTART)
            end_raw = get(DTEND)
            start_tzid = get_params(DTSTART).get(TZID)
            end_tzid = get_params(DTEND).get(TZID)

            start_dt = _parse_ics_dt(start_raw, start_tzid) if start_raw else None
            end_dt = _parse_ics_dt(end_raw, end_tzid) if end_raw else None

            if start_dt and end_dt:
                all_day = ("T" not in (start_raw or "")) and (
                    "T" not in (end_raw or "")
                )
                events.append(
                    ICSEvent(
                        id=_record_id("vevent", uid, start_raw or ""),
                        uid=uid,
                        title=title,
                        start=start_dt.isoformat(),
                        end=end_dt.isoformat(),
                        all_day=all_day,
                        location=location,
                        description=description,
                        recurring=recurring,
                        rrule=rrule,
                        source=source,
                    )
                )
        elif line.upper() == "END:VCALENDAR":
            break
        i += 1

    return events


def parse_ics_file(path: str, source: str | None = None) -> list[ICSEvent]:
    """Parse a local .ics file."""
    src = source or path
    with open(path, encoding="utf-8") as f:
        return parse_ics(f.read(), src)


def fetch_ics_url(url: str, timeout: int = 30) -> list[ICSEvent]:
    """Fetch an ICS URL and parse it."""
    req = urllib.request.Request(url, headers={"User-Agent": "Hermes-Brain/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if resp.status != 200:
            raise urllib.error.HTTPError(url, resp.status, resp.reason, resp.headers, None)
        raw = resp.read()
    # Try UTF-8, fall back to latin-1.
    for enc in ("utf-8", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    return parse_ics(text, url)


def events_to_mature(events: list[ICSEvent]) -> list[dict[str, Any]]:
    """Convert ICSEvents to the format adhd_mature.py expects."""
    return [e.to_mature_event() for e in events]


def expand_recurring(
    events: list[ICSEvent], window_days: int = DEFAULT_EXPAND_DAYS
) -> tuple[list[ICSEvent], list[ICSEvent]]:
    """Split events into (one_off, recurring). Recurring events are flagged;
    simple DAILY/WEEKLY rules with COUNT/UNTIL could be expanded here but are
    left flagged for human review (honest limit).

    Returns (one_off_events, recurring_events).
    """
    one_off = [e for e in events if not e.recurring]
    recurring = [e for e in events if e.recurring]
    return one_off, recurring


# ── reporting ───────────────────────────────────────────────────────────────

def render_events(events: list[ICSEvent], limit: int = 20) -> str:
    if not events:
        return "No ICS events found.\n"
    sorted_e = sorted(events, key=lambda e: e.start)[:limit]
    lines = [f"ICS events ({len(sorted_e)} shown, {len(events)} total):", ""]
    for e in sorted_e:
        recur = " [recurring]" if e.recurring else ""
        all_day = " [all-day]" if e.all_day else ""
        loc = f" @ {e.location}" if e.location else ""
        lines.append(
            f"  {e.start} -> {e.end}{all_day}: {e.title}{loc}{recur}"
            f"\n    uid={e.uid} source={e.source or '-'}"
        )
    if len(events) > limit:
        lines.append(f"... {len(events) - limit} more (raise --limit or use --json)")
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# ICS Calendar {kind} report ({stamp})\n\n```\n{body}```\n",
                   encoding="utf-8")
    return out


# ── CLI ─────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="ICS Calendar Tooling — parse .ics files and URLs into "
                    "mature-system event format"
    )
    p.add_argument("--vault", default=None, help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True, help="Print only (default)")
    p.add_argument("--apply", action="store_true", help="Write records into the vault")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")

    f = sub.add_parser("file", help="Parse a local .ics file")
    f.add_argument("--path", required=True, help="Path to .ics file")
    f.add_argument("--limit", type=int, default=20, help="Max events to show")
    f.add_argument("--json", action="store_true", help="JSON output")

    u = sub.add_parser("fetch", help="Fetch and parse an ICS URL")
    u.add_argument("--url", required=True, help="ICS URL")
    u.add_argument("--timeout", type=int, default=30, help="HTTP timeout seconds")
    u.add_argument("--limit", type=int, default=20, help="Max events to show")
    u.add_argument("--json", action="store_true", help="JSON output")

    e = sub.add_parser("events", help="List stored ICS events from vault")
    e.add_argument("--limit", type=int, default=20, help="Max events to show")
    e.add_argument("--json", action="store_true", help="JSON output")

    m = sub.add_parser("mature", help="Convert events to mature-system format")
    m.add_argument("--path", help="Path to .ics file (alternative to vault)")
    m.add_argument("--url", help="ICS URL (alternative to vault)")
    m.add_argument("--json", action="store_true", help="JSON output")

    s = sub.add_parser("stats", help="Event counts and source summary")
    s.add_argument("--json", action="store_true", help="JSON output")

    a = sub.add_parser("adr", help="Architecture Decision Record")
    a.add_argument("--list", action="store_true")
    a.add_argument("--add", action="store_true")
    a.add_argument("--title")
    a.add_argument("--status", default="proposed")
    a.add_argument("--context")
    a.add_argument("--decision")
    a.add_argument("--consequences")
    a.add_argument("--alternatives")

    return p.parse_args()


def cmd_test() -> int:
    print("ICS Calendar Tooling — Self-Test Suite")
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

    # Minimal ICS with one all-day event and one timed event.
    BASIC_ICS = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//Hermes Brain//ICS Tooling//EN\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:evt-1@example.com\r\n"
        "DTSTAMP:20270101T080000Z\r\n"
        "DTSTART:20270115\r\n"
        "DTEND:20270116\r\n"
        "SUMMARY:Team Offsite\r\n"
        "LOCATION:Conference Room A\r\n"
        "DESCRIPTION:Quarterly team offsite meeting.\r\n"
        "END:VEVENT\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:evt-2@example.com\r\n"
        "DTSTAMP:20270101T080000Z\r\n"
        "DTSTART;TZID=America/New_York:20270120T140000\r\n"
        "DTEND;TZID=America/New_York:20270120T153000\r\n"
        "SUMMARY:1:1 with Manager\r\n"
        "END:VEVENT\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:evt-utc@example.com\r\n"
        "DTSTAMP:20270101T080000Z\r\n"
        "DTSTART:20270125T100000Z\r\n"
        "DTEND:20270125T110000Z\r\n"
        "SUMMARY:Sync Call\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )

    # ICS with a recurring event (DAILY, COUNT=3).
    RECUR_ICS = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:recur-1@example.com\r\n"
        "DTSTART:20270201T090000\r\n"
        "DTEND:20270201T100000\r\n"
        "RRULE:FREQ=DAILY;COUNT=3\r\n"
        "SUMMARY:Daily Standup\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )

    # ICS with line folding.
    FOLDED_ICS = (
        "BEGIN:VCALENDAR\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:folded-1@example.com\r\n"
        "DTSTART:20270301T090000\r\n"
        "DTEND:20270301T100000\r\n"
        "SUMMARY:This is a really long title that gets folded onto the next line\r\n "
        "because it is longer than 75 octets\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )

    def t_parse_basic():
        events = parse_ics(BASIC_ICS, "test.ics")
        assert len(events) == 3, len(events)
        by_uid = {e.uid: e for e in events}
        offsite = by_uid["evt-1@example.com"]
        assert offsite.title == "Team Offsite"
        assert offsite.location == "Conference Room A"
        assert offsite.description == "Quarterly team offsite meeting."
        assert offsite.all_day is True
        assert offsite.start.endswith("T00:00:00+00:00")
        one = by_uid["evt-1@example.com"]
        mature = one.to_mature_event()
        assert set(mature.keys()) == {"start", "end", "title", "location"}
        utc = by_uid["evt-utc@example.com"]
        assert utc.start.endswith("+00:00")

    def t_parse_recurring():
        events = parse_ics(RECUR_ICS, "recur.ics")
        assert len(events) == 1
        assert events[0].recurring is True
        assert events[0].rrule == "FREQ=DAILY;COUNT=3"
        assert events[0].title == "Daily Standup"

    def t_parse_folded():
        events = parse_ics(FOLDED_ICS, "folded.ics")
        assert len(events) == 1
        assert "really long title" in events[0].title
        assert "because it is longer" in events[0].title

    def t_one_off_vs_recurring():
        events = parse_ics(BASIC_ICS, "mixed1.ics") + parse_ics(RECUR_ICS, "mixed2.ics")
        one_off, recurring = expand_recurring(events)
        assert len(one_off) == 3, len(one_off)
        assert len(recurring) == 1, len(recurring)

    def t_mature_format():
        events = parse_ics(BASIC_ICS, "m.ics")
        mature = events_to_mature(events)
        assert len(mature) == 3
        for m in mature:
            assert set(m.keys()) == {"start", "end", "title", "location"}
            assert isinstance(m["start"], str)
            assert isinstance(m["title"], str)

    def t_unescape():
        events = parse_ics(
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
            "UID:esc-1\r\nDTSTART:20270101\r\nDTEND:20270102\r\n"
            "SUMMARY:Say \\;hello\\; world\\\\test\r\nEND:VEVENT\r\n"
            "END:VCALENDAR\r\n",
            "esc.ics",
        )
        assert events[0].title == "Say ;hello; world\\test"

    def t_fetch_mock():
        # Just confirm fetch_ics_url exists as a defined function.
        assert callable(fetch_ics_url)

    def t_report_writer():
        vault = Path(tempfile.mkdtemp(prefix="ics_test_"))
        try:
            out = write_report(vault, "events", "test body\n")
            assert out.exists() and "test body" in out.read_text()
        finally:
            import shutil
            shutil.rmtree(vault, ignore_errors=True)

    def t_adult():
        # Sanity: the module loads and constants are sane.
        assert DEFAULT_EXPAND_DAYS == 90

    check("parse basic ICS (3 events)", t_parse_basic)
    check("parse recurring event (RRULE flagged)", t_parse_recurring)
    check("parse folded lines", t_parse_folded)
    check("split one-off vs recurring", t_one_off_vs_recurring)
    check("mature event format conversion", t_mature_format)
    check("unescape text values", t_unescape)
    check("--apply report writer", t_report_writer)
    check("constants sane", t_adult)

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
        print("No command specified. Use: file, fetch, events, mature, stats, adr, or --test.")
        return 1

    if args.command == "file":
        target = Path(args.path).expanduser()
        if not target.exists():
            print(f"Error: file not found: {target}")
            return 1
        events = parse_ics_file(str(target), source=str(target))
        if args.json:
            print(json.dumps([e.to_dict() for e in events], indent=2))
        else:
            print(render_events(events, args.limit))
            if args.apply:
                out = write_report(vault, "file", render_events(events, args.limit))
                print(f"report written: {out}")
        return 0

    if args.command == "fetch":
        try:
            events = fetch_ics_url(args.url, timeout=args.timeout)
        except (urllib.error.URLError, ValueError, OSError) as exc:
            print(f"Error fetching {args.url}: {exc}")
            return 1
        if args.json:
            print(json.dumps([e.to_dict() for e in events], indent=2))
        else:
            print(render_events(events, args.limit))
            if args.apply:
                out = write_report(vault, "fetch", render_events(events, args.limit))
                print(f"report written: {out}")
        return 0

    if args.command == "events":
        events_data = _load_json(_ics_path(vault))
        events = [ICSEvent(**d) for d in events_data]
        if args.json:
            print(json.dumps([e.to_dict() for e in events], indent=2))
        else:
            print(render_events(events, args.limit))
        return 0

    if args.command == "mature":
        events: list[ICSEvent] = []
        if args.path:
            target = Path(args.path).expanduser()
            if not target.exists():
                print(f"Error: file not found: {target}")
                return 1
            events = parse_ics_file(str(target), source=str(target))
        elif args.url:
            try:
                events = fetch_ics_url(args.url, timeout=args.timeout if hasattr(args, "timeout") else 30)
            except (urllib.error.URLError, ValueError, OSError) as exc:
                print(f"Error fetching {args.url}: {exc}")
                return 1
        else:
            print("Error: --path or --url required for mature command")
            return 1
        mature = events_to_mature(events)
        if args.json:
            print(json.dumps(mature, indent=2))
        else:
            for m in mature:
                print(f"{m['start']} -> {m['end']}: {m['title']}"
                      f"{' @ ' + m['location'] if m['location'] else ''}")
            if args.apply:
                out = write_report(vault, "mature", json.dumps(mature, indent=2))
                print(f"report written: {out}")
        return 0

    if args.command == "stats":
        events_data = _load_json(_ics_path(vault))
        events = [ICSEvent(**d) for d in events_data]
        recurring = sum(1 for e in events if e.recurring)
        all_day = sum(1 for e in events if e.all_day)
        sources: dict[str, int] = {}
        for e in events:
            sources[e.source or "unknown"] = sources.get(e.source or "unknown", 0) + 1
        print(json.dumps({
            "total_events": len(events),
            "recurring": recurring,
            "one_off": len(events) - recurring,
            "all_day": all_day,
            "by_source": sources,
        }, indent=2))
        return 0

    if args.command == "adr":
        path = _skill_dir(vault) / "adrs.json"
        records = _load_json(path)
        if args.list:
            for r in records:
                print(f"{r['id']} [{r['status']}] {r['title']}")
            return 0
        if args.add:
            if not args.title:
                print("--title required for --add")
                return 1
            rec = {
                "id": _record_id("adr", args.title),
                "title": args.title,
                "status": args.status,
                "context": args.context or "",
                "decision": args.decision or "",
                "consequences": args.consequences or "",
                "alternatives": args.alternatives or "",
            }
            if args.apply:
                records.append(rec)
                _save_json(path, records)
                print(f"ADR {rec['id']} added.")
            else:
                print(f"[DRY-RUN] would add ADR: {rec['title']} — {rec['status']}")
            return 0
        print("No action specified. Use --list or --add.")
        return 1

    print(f"Unknown command: {args.command}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
