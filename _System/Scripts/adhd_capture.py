#!/usr/bin/env python3
"""
Hermes Brain - ADHD Capture, triage & upkeep (Table 3, section "Capture, triage
& upkeep", issue #100).

Rule-based checks and builders for the inbox, stale work, honest commitments and
vault upkeep. Stdlib only, deterministic, no network, never writes files and
never edits a task manager. Multi-harness compatible: no module-level path
resolution, --test built in, reporting tool (exit 0 unless --test fails).

Sources for the rows (all in Tom's ADHD design draft, #37, Table 3): assafkip/
audhd-executive-function (crack detection), RobotDisco/adhd-skills (gtd-triage,
gtd-review, ADR 0016, ADR 0019), pholbo/getting-things-adhdone (stale, completed
log, end-the-day, Obsidian setup) and DoxxedDoxie/ef-skill (principles 2, 3, 4, 5, 6).
Thresholds that the sources state (7 and 21 days stale, 14-day deadline window,
2 completions / 2 edited notes for a sparse day, two cycles for a habit) are used
as written. Where a source gives no number, the value is a parameter and is marked
"my choice" below.

Row -> function map (the self-test checks every built row has a callable):

   1 Inbox triage                                     triage_inbox, next_inbox_item
   2 Catches stale or dropped items                   find_stale, find_cracks
   3 Loose-end scan                                   loose_ends
   4 Catches work that never touched the task manager sparse_day, untracked_work
   5 Completion log kept separate from brag items     completion_log, log_is_factual
   6 Habit audit                                      habit_audit
   7 Honest-commitment check                          honest_commitments
   8 Completed vs. dropped distinction                resolve_outcomes
   9 Leaves breadcrumbs for re-entry                  breadcrumb
  10 Specificity over vagueness                       check_specific
  11 Lowers the bar on big tasks                      lower_the_bar
  12 Task snapshot note                               snapshot_note
  13 Email search                                     NOT BUILT (macOS Apple Mail only)
  14 Keeps the AI's memory accurate                   NOT BUILT (needs a model)
  15 Verification pass after edits                    verify_edits
  16 DONE items deleted, not archived                 purge_done
  17 Self-check before output                         crack_test
  18 Nothing stale -> says so briefly                 stale_report
  19 Two-minute rule during triage                    two_minute_rule
  20 Unknown deadline gets a find-out task            find_out_task
  21 Triage makes the call, doesn't ask               triage_item
  22 Triage is two decisions only                     triage_item (bucket + state)
  23 14-day deadline horizon scan                     deadline_horizon
  24 Extraction test maps to note criteria 6 & 7      extraction_test
  25 :work: is a category tag, not a context tag      check_item_tags
  26 Plugin-by-plugin Obsidian setup documented       check_plugin_setup + the guide
  27 Dashboards locked to Reading view, never templates check_dashboard_notes
  28 Three date emoji are separate fields             parse_task_line, filter_matches

Honest limits:
  - find_stale, loose_ends and the sparse-day scan work on lists and text you
    pass in. They do not read your task manager.
  - Loose-end, specificity and extraction checks are keyword heuristics. They
    flag candidates for a person to confirm; they do not understand the text.
  - The "overcommitment" count is only named when you pass max_projects: the
    source says "if the count is high" and gives no number.
"""

import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from adhd_planning import triage as _plan_triage  # noqa: E402  (the 7 routes from #98)

STALE_TODAY_DAYS = 7      # pholbo/surface-stale-tasks: 7+ days in Today
STALE_OTHER_DAYS = 21     # 21+ days anywhere else
WAITING_DAYS = 7          # RobotDisco: WAITING older than one week
AWAITING_REPLY_DAYS = 7   # assafkip: awaiting reply > 7 days
NO_CONTACT_DAYS = 14      # assafkip: no interaction > 14 days
DEADLINE_WINDOW_DAYS = 14  # RobotDisco ADR 0016
SPARSE_MAX_COMPLETED = 3   # end-the-day: fewer than 3 completions
SPARSE_MIN_EDITED = 2      # ... and 2 or more non-Daily notes edited
TWO_MINUTE_LIMIT_MIN = 5   # decision-rules: under ~5 minutes, do it now
LOWER_BAR_MIN = 20         # ef-skill principle 3: 20 minutes counts
# Task size and lead time are Tom's reference numbers (issue #100, 2026-12-26),
# replacing the guesses I used before. Where his table leaves a gap or an
# overlap, the choice is marked "my choice".
TASK_SIZES = (  # (name, low minutes, high minutes), Tom's back-of-the-napkin bands
    ("automation script or micro-fix", 20, 40),
    ("single ticket: command, workflow and validation", 45, 60),
    ("full PR: self-contained diagnosis or refactor", 60, 90),
    ("deep work: feature, migration, integration", 180, 240),
)
BIG_TASK_MIN = 60          # start of the "full PR" band. Tom's bands overlap at 60; the later band wins (my choice)
MIN_LEAD_DAYS = 1          # "finish hands-on work 1-2 days early for reviews" (Tom's L2 row): the low end
LEAD_LEVELS = (  # (id, name, upper bound in hours, best move), Tom's L0-L5 table
    ("L0", "Emergency", 4, "Stop current work; pull reviewers in live."),
    ("L1", "Rush", 24, "Trim scope upfront; pre-alert reviewers."),
    ("L2", "Near-Term", 14 * 24, "Finish hands-on work 1-2 days early for reviews."),
    ("L3", "Planned", 16 * 7 * 24, "Keep the safety cushion at the end, not per step."),
    ("L4", "Heavy Build", 365 * 24, "Tackle unknowns and outside blockers first."),
    ("L5", "Open Horizon", None, "Prototype cheaply; keep options reversible."),
)
EFFORT_VALUES = ("0:15", "0:30", "1:00", "2:00")
CONTEXT_TAGS = ("@errand", "@home", "@homelab", "@phone", "@brain")
OPEN_STATES = ("NEXT", "TODO", "DOING", "WAITING", "ACTIVE")


def _date(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _age(created, today):
    c, t = _date(created), _date(today)
    return None if c is None or t is None else (t - c).days


# ---------------------------------------------------------------------------
# Rows 1, 19, 20, 21, 22: triage
# ---------------------------------------------------------------------------
BUCKET_STATE = {"active": "NEXT", "operational": "TODO", "someday-work": "TODO",
                "someday-personal": "TODO", "waiting": "WAITING",
                "brain-note": None, "delete": None}
UNKNOWN_DEADLINE_RE = re.compile(
    r"\b(deadline|due date|due)\b[^.\n]{0,25}\b(tbd|unknown|not (yet )?(set|known|announced|decided)|to be (set|decided|confirmed))\b",
    re.I)


def two_minute_rule(estimate_min, bucket):
    """Row 19. Only for items going to Active; under ~5 min means do it now."""
    if bucket == "active" and estimate_min is not None and estimate_min < TWO_MINUTE_LIMIT_MIN:
        return {"kind": "do_now", "text": "Under %d minutes: do it now, don't schedule it." % TWO_MINUTE_LIMIT_MIN}
    return None


def find_out_task(item):
    """Row 20. A Someday entry plus an Active 'NEXT Find out ...' item when a
    deadline is expected but its date is unknown. Returns None otherwise."""
    text = item.get("text") or item.get("title") or ""
    unknown = (item.get("deadline_expected") and not _date(item.get("deadline"))) \
        or bool(UNKNOWN_DEADLINE_RE.search(text))
    if not unknown or _date(item.get("deadline")):
        return None
    what = (item.get("deadline_name") or "the deadline").strip()
    return {"kind": "find_out", "someday": text.strip(),
            "spin_off": {"state": "NEXT", "title": "Find out %s" % what},
            "when_known": "promote the parent to Active and add the DEADLINE"}


def triage_item(item, today):
    """Rows 21 and 22. Always makes the call and never asks. The decision is
    exactly two things, a bucket and a state; the only extras are the two
    reminders above. No project recognition, no decomposition."""
    base = _plan_triage(item, today)
    bucket = base.get("route")
    extras = []
    work = item.get("area") == "work"
    if bucket is None:  # "Everything else -> Someday": make the call instead of asking
        bucket = "someday-work" if work else "someday-personal"
    fo = find_out_task(item)
    if fo and bucket not in ("delete", "waiting"):
        bucket = "someday-work" if work else "someday-personal"
        extras.append(fo)
    tm = two_minute_rule(item.get("estimate_min"), bucket)
    if tm:
        extras.append(tm)
    return {"bucket": bucket, "state": BUCKET_STATE[bucket], "extras": extras}


def next_inbox_item(items, decided_ids=()):
    """Row 1: one item at a time."""
    for it in items:
        if it.get("id") not in decided_ids:
            return it
    return None


def triage_inbox(items, today):
    """Row 1. Returns a decision list and never moves anything. Every item gets
    a decision, so the inbox ends at zero."""
    decisions = []
    for it in items:
        d = triage_item(it, today)
        d["id"] = it.get("id")
        decisions.append(d)
    return {"decisions": decisions, "remaining": len(items) - len(decisions),
            "inbox_zero": len(decisions) == len(items)}


# ---------------------------------------------------------------------------
# Rows 2, 17, 18: stale items, crack detection, self-check, quiet report
# ---------------------------------------------------------------------------
def find_stale(tasks, today):
    """Row 2. 7+ days in Today, 21+ days elsewhere, WAITING older than a week.
    Each task is flagged at most once. Needs each task's created date."""
    out = []
    for t in tasks:
        if t.get("state") in ("DONE", "CANCELLED", "DROPPED"):
            continue
        age = _age(t.get("created"), today)
        waited = _age(t.get("waiting_since"), today) if t.get("state") == "WAITING" else None
        reason = None
        if age is not None and t.get("list") == "today" and age >= STALE_TODAY_DAYS:
            reason = "in Today for %d days" % age
        elif waited is not None and waited > WAITING_DAYS:
            reason = "waiting on someone for %d days" % waited
        elif age is not None and age >= STALE_OTHER_DAYS:
            reason = "open for %d days" % age
        if reason:
            out.append({"id": t.get("id"), "title": t.get("title"), "reason": reason,
                        "area": t.get("area") or t.get("list") or "other"})
    return out


def find_cracks(contacts, meetings, bookings, sent, today):
    """Row 2. People-side cracks: awaiting a reply over 7 days (unless a sent
    message shows the user already replied), no contact over 14 days, a meeting
    with no follow-up, a booking nobody confirmed."""
    today = _date(today)
    out = []
    for c in contacts or []:
        since = _date(c.get("awaiting_reply_since"))
        if since and (today - since).days > AWAITING_REPLY_DAYS:
            replied = any(s.get("to") == c.get("name") and _date(s.get("date")) and _date(s.get("date")) >= since
                          for s in sent or [])
            if not replied:
                out.append({"kind": "awaiting_reply", "who": c.get("name"),
                            "days": (today - since).days})
        last = _date(c.get("last_interaction"))
        if last and (today - last).days > NO_CONTACT_DAYS:
            out.append({"kind": "no_contact", "who": c.get("name"), "days": (today - last).days})
    for m in meetings or []:
        end = _date(m.get("end"))
        if end and end < today and not m.get("followed_up"):
            out.append({"kind": "unfollowed_meeting", "who": m.get("title"), "days": (today - end).days})
    for b in bookings or []:
        if not b.get("confirmed"):
            out.append({"kind": "unconfirmed_booking", "who": b.get("title"), "days": None})
    return out


ALERT_RE = re.compile(r"(\u26a0|\bALERT\b|\bWARNING\b)")


def crack_test(page_text, cracks):
    """Row 17. Before a daily page is shown: every crack found must appear on
    the page, as a normal item and not as an alert."""
    missing = [c for c in cracks if (c.get("who") or c.get("title") or "") not in page_text]
    alerts = [ln.strip() for ln in page_text.split("\n") if ALERT_RE.search(ln)]
    return {"passed": not missing and not alerts, "missing": missing, "alerts": alerts}


def stale_report(findings, name_limit=5):
    """Row 18. One line when nothing passes the thresholds. Otherwise a short
    summary by area, naming only a handful, never the whole list."""
    if not findings:
        return "Nothing stale."
    by_area = {}
    for f in findings:
        by_area.setdefault(f.get("area") or "other", []).append(f)
    lines = ["%d item(s) might have gone stale. No need to act on all of them:" % len(findings)]
    named = 0
    for area in sorted(by_area):
        items = by_area[area]
        shown = items[:max(0, name_limit - named)]
        named += len(shown)
        line = "- %s: %d" % (area, len(items))
        if shown:
            line += " (" + "; ".join("%s, %s" % (s["title"], s["reason"]) for s in shown) + ")"
        lines.append(line)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Row 3: loose ends
# ---------------------------------------------------------------------------
ACTION_VERBS = ("call", "email", "send", "write", "book", "buy", "ask", "schedule", "follow up",
                "check", "fix", "review", "finish", "submit", "pay", "order", "reply", "update",
                "prepare", "draft", "post", "renew", "cancel", "file", "print", "sign", "pick up")
_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?P<box>\[[ xX]\]\s*)?(?P<text>.+?)\s*$")


def _norm(text):
    text = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]|\d{4}-\d{2}-\d{2}|#\w+", " ", text.lower())
    return " ".join(re.findall(r"[a-z0-9']+", text))


def loose_ends(notes, tracked_titles, tracked_marker="#task"):
    """Row 3. Untracked actions, open questions and duplicates across notes
    (dict of path -> text). Read-only: a found item is only a candidate and
    always needs a per-item yes before anything is added anywhere."""
    tracked = {_norm(t) for t in tracked_titles if _norm(t)}
    untracked, questions, dupes, seen = [], [], [], {}
    for path in sorted(notes):
        for n, line in enumerate(notes[path].split("\n"), 1):
            m = _BULLET.match(line)
            if not m:
                continue
            text = m.group("text")
            key = _norm(text)
            if not key:
                continue
            if key in seen:
                dupes.append({"path": path, "line": n, "text": text, "first": seen[key]})
                continue
            seen[key] = "%s:%d" % (path, n)
            if text.rstrip().endswith("?"):
                questions.append({"path": path, "line": n, "text": text})
                continue
            if tracked_marker and tracked_marker in text and m.group("box"):
                continue  # a checkbox carrying the marker is tracked
            if key in tracked or any(key in t or t in key for t in tracked if len(t) > 8):
                continue
            if re.match(r"^(?:%s)\b" % "|".join(re.escape(v) for v in ACTION_VERBS), text.strip(), re.I):
                untracked.append({"path": path, "line": n, "text": text, "needs_yes": True})
    return {"untracked": untracked, "questions": questions, "duplicates": dupes}


# ---------------------------------------------------------------------------
# Rows 4, 5: work that never touched the task manager, completion log
# ---------------------------------------------------------------------------
FINISHED_RE = re.compile(r"\b(decided|decision|shipped|built|completed|finished|resolved|merged|released|fixed|agreed|signed off)\b", re.I)


def sparse_day(completed_count, edited_paths):
    """Row 4. Fewer than 3 completions AND 2 or more non-Daily notes edited."""
    non_daily = [p for p in edited_paths if "daily" not in p.lower()]
    return completed_count < SPARSE_MAX_COMPLETED and len(non_daily) >= SPARSE_MIN_EDITED


def untracked_work(edited_notes, completed_count):
    """Row 4. On a sparse day only: bullets that read as finished work with no
    task behind them. Candidates only; the user ticks which really happened.
    On any other day it returns nothing and says nothing."""
    if not sparse_day(completed_count, list(edited_notes)):
        return {"sparse": False, "candidates": []}
    out = []
    for path in sorted(edited_notes):
        if "daily" in path.lower():
            continue
        weight = 2 if re.search(r"decision|project", path, re.I) else 1
        for n, line in enumerate(edited_notes[path].split("\n"), 1):
            m = _BULLET.match(line)
            if m and FINISHED_RE.search(m.group("text")) and not m.group("text").rstrip().endswith("?"):
                out.append({"path": path, "line": n, "text": m.group("text"), "weight": weight,
                            "needs_yes": True})
    out.sort(key=lambda c: (-c["weight"], c["path"], c["line"]))
    return {"sparse": True, "candidates": out}


BRAG_WORDS = re.compile(r"\b(impressive|great|amazing|proud|win|wins|achievement|brag|crushed|nailed)\b", re.I)
LOG_NOTE = "Factual list from the task manager. Not a full account of the day."
NOTES_SUBLINE = "From today's notes and calls (not in the task manager):"


def completion_log(done, date, today, exclude_area=None, ticked_from_notes=None):
    """Row 5. A plain factual list. It says what it is and never judges what is
    worth keeping; that is a separate pass. Items inferred from notes go under
    their own sub-line, never blended into the task-manager list."""
    d, t = _date(date), _date(today)
    heading = "Completed today" if d == t else "Completed %s" % d.isoformat()
    lines = ["## " + heading, "", "_" + LOG_NOTE + "_", ""]
    rows = [x for x in done if not (exclude_area and x.get("area") == exclude_area)]
    lines += ["- %s" % x.get("title") for x in rows] or ["- (nothing marked done in the task manager)"]
    if ticked_from_notes:
        lines += ["", NOTES_SUBLINE] + ["- %s" % s for s in ticked_from_notes]
    return "\n".join(lines)


def log_is_factual(text):
    return not BRAG_WORDS.search(text.replace(LOG_NOTE, ""))


# ---------------------------------------------------------------------------
# Rows 6, 7: habit audit, honest commitments
# ---------------------------------------------------------------------------
_REPEATER = re.compile(r"(?:\.\+|\+\+|\+)?(\d+)([dwmy])")
_UNIT = {"d": 1, "w": 7, "m": 30, "y": 365}
GUILT_RE = re.compile(r"\b(failed|lazy|should have|overdue|missed|ashamed|behind)\b", re.I)


def cycle_days(repeater):
    m = _REPEATER.search(repeater or "")
    return int(m.group(1)) * _UNIT[m.group(2)] if m else None


def habit_audit(habits, today):
    """Row 6. LAST_REPEAT more than two cycles past means the habit may be
    broken: flag it for anchor review, not guilt. No habit sits silently in
    Routine; a habit with no anchor note gets a suggestion."""
    out = []
    for h in habits:
        if h.get("state") == "PAUSED":
            continue
        cyc = cycle_days(h.get("repeater"))
        gap = _age(h.get("last_repeat"), today)
        if cyc and gap is not None and gap > 2 * cyc:
            out.append({"id": h.get("id"), "title": h.get("title"), "kind": "may_be_broken",
                        "text": "Last done %d days ago (cycle is %d). It may be broken. Review the anchor, "
                                "or set it to PAUSED, or remove it." % (gap, cyc)})
        if not (h.get("anchor") or "").strip():
            out.append({"id": h.get("id"), "title": h.get("title"), "kind": "no_anchor",
                        "text": "No anchor note. Suggest adding one."})
    return out


def honest_commitments(active, projects, promoted, today, max_projects=None):
    """Row 7. Every Active commitment honest and every project live, plus the
    completion gate: promoted Someday items need a SCHEDULED date and every
    live project needs a NEXT scheduled this week."""
    today = _date(today)
    week_end = today + datetime.timedelta(days=6)
    f = []
    for t in active:
        if t.get("state") in ("NEXT", "DOING", "WAITING") and not t.get("effort"):
            f.append({"id": t.get("id"), "finding": "no :Effort: set"})
        if t.get("state") == "WAITING":
            w = _age(t.get("waiting_since"), today)
            if w is not None and w > WAITING_DAYS:
                f.append({"id": t.get("id"), "finding": "waiting %d days: follow up" % w})
        if t.get("state") == "DOING" and t.get("stalled"):
            f.append({"id": t.get("id"), "finding": "stalled: back to NEXT, or demote it"})
    for p in projects:
        if p.get("state") in ("PAUSED", "ABANDONED", "COMPLETED"):
            continue
        nexts = [n for n in p.get("nexts", []) if n.get("state") == "NEXT"]
        if not nexts:
            f.append({"id": p.get("id"), "finding": "stuck: no NEXT. Re-activate, PAUSE or ABANDON it"})
        elif not any(_date(n.get("scheduled")) and today <= _date(n.get("scheduled")) <= week_end for n in nexts):
            f.append({"id": p.get("id"), "finding": "has a NEXT but none scheduled this week"})
        if not p.get("goal") or not p.get("ramification"):
            f.append({"id": p.get("id"), "finding": "missing Goal or Ramification"})
        if p.get("scheduled"):
            f.append({"id": p.get("id"), "finding": "parent has SCHEDULED; it bleeds into the agenda"})
    for s in promoted:
        if not _date(s.get("scheduled")):
            f.append({"id": s.get("id"), "finding": "promoted without a SCHEDULED date: doesn't count"})
    live = [p for p in projects if p.get("state") not in ("PAUSED", "ABANDONED", "COMPLETED")]
    if max_projects is not None and len(live) > max_projects:
        f.append({"id": None, "finding": "%d live projects, over your limit of %d. That is a system problem, "
                                         "not a scheduling problem" % (len(live), max_projects)})
    return {"findings": f, "project_count": len(live), "gate_passed": not f}


# ---------------------------------------------------------------------------
# Rows 8, 9, 10, 11: completed vs dropped, breadcrumbs, specificity, lower bar
# ---------------------------------------------------------------------------
def resolve_outcomes(tasks, decisions, today):
    """Row 8. Done tasks are checked off. Dropped tasks are deleted and never
    marked complete, so the completed list only holds real accomplishments."""
    keep, completed, deleted = [], [], []
    for t in tasks:
        d = decisions.get(t.get("id"))
        if d is None:
            keep.append(t)
        elif d == "done":
            completed.append(dict(t, state="DONE", completed=_date(today).isoformat()))
        elif d == "dropped":
            deleted.append(t.get("id"))
        else:
            raise ValueError("outcome must be 'done' or 'dropped', got %r" % (d,))
    return {"open": keep, "completed": completed, "deleted": deleted}


VAGUE_OPENERS = re.compile(r"^\s*(work on|look into|deal with|handle|think about|follow up|check in|"
                           r"touch base|sort out|figure out|do|continue|finish up)\b", re.I)


def check_specific(title):
    """Row 10. Heuristic: a title that gestures at a category ('Work on the app')
    hides the decision of what to do. Flags it; a person decides."""
    words = re.findall(r"[\w'-]+", title or "")
    if len(words) < 2:
        return {"specific": False, "reason": "one word or empty: say what to do and to what"}
    if VAGUE_OPENERS.match(title) and len(words) <= 5:
        return {"specific": False, "reason": "gestures at a category; name the exact action "
                                             "(e.g. 'Post the beta build to TestFlight with release notes')"}
    return {"specific": True, "reason": ""}


def breadcrumb(task_id, left_off, next_step, now):
    """Row 9. End of a work session: where it stopped and the specific next
    step, so the next session starts informed."""
    if not (left_off or "").strip():
        raise ValueError("breadcrumb needs where it left off")
    if not (next_step or "").strip():
        raise ValueError("breadcrumb needs a next step")
    if not check_specific(next_step)["specific"]:
        raise ValueError("the next step is too vague: %s" % check_specific(next_step)["reason"])
    return {"task_id": task_id, "left_off": left_off.strip(), "next_step": next_step.strip(),
            "at": str(now), "text": "Left off: %s Next: %s" % (left_off.strip().rstrip(".") + ".", next_step.strip())}


def task_size(minutes):
    """Tom's size bands. A number inside a band gets that band; one in a gap
    (41-44 or 91-179) or outside the table says so and names its neighbours
    rather than being forced into a band. 60 is the overlap of two bands; the
    loop runs from the largest band down, so it is called full PR (my choice)."""
    if minutes is None or minutes <= 0:
        return {"band": None, "note": "no estimate"}
    for name, lo, hi in reversed(TASK_SIZES):
        if lo <= minutes <= hi:
            return {"band": name, "note": None}
    below = [b for b in TASK_SIZES if b[2] < minutes]
    above = [b for b in TASK_SIZES if b[1] > minutes]
    where = "between %s and %s" % (below[-1][0].split(":")[0], above[0][0].split(":")[0]) if below and above else (
        "smaller than every band" if not below else "larger than every band")
    return {"band": None, "note": where}


def lead_level(hours_before_due):
    """Tom's L0-L5 level for the time left before a due date, with his best
    move. The table has gaps (24-48 hours, 16 weeks-4 months); each gap goes
    to the next level up (my choice) so no deadline is left without a level."""
    h = max(0, hours_before_due)
    for lid, name, upper, move in LEAD_LEVELS:
        # "<4 hrs" is exclusive; every other upper bound ("4-24 hrs", "up to 2 wks"...) is inclusive
        if upper is None or (h < upper if lid == "L0" else h <= upper):
            return {"level": lid, "name": name, "best_move": move}
    return {"level": "L5", "name": "Open Horizon", "best_move": LEAD_LEVELS[-1][3]}


def lower_the_bar(task):
    """Row 11. For a big task, offer a 20-minute start. 20 minutes counts, and
    carrying on is optional; it never asks for more."""
    est = task.get("estimate_min")
    if est is None or est < BIG_TASK_MIN:
        return None
    return {"task_id": task.get("id"), "minutes": LOWER_BAR_MIN,
            "text": "Start with %d minutes on: %s. %d minutes counts. Keep going only if it flows."
                    % (LOWER_BAR_MIN, task.get("title"), LOWER_BAR_MIN)}


# ---------------------------------------------------------------------------
# Rows 12, 15, 16: snapshot, verification, DONE purge
# ---------------------------------------------------------------------------
def snapshot_note(tasks, now):
    """Row 12. A readable snapshot, rebuilt wholesale each time (hand edits get
    overwritten). It drops created dates to stay scannable, so staleness checks
    must read the full task data, never this note."""
    groups = {}
    for t in tasks:
        groups.setdefault(t.get("list") or "other", []).append(t)
    lines = ["# Task snapshot", "", "_Rebuilt from the task manager as of %s. Do not edit by hand. "
             "It leaves out created dates, so stale checks read the full export, not this note._" % now, ""]
    for g in sorted(groups):
        lines.append("## %s (%d)" % (g, len(groups[g])))
        lines += ["- %s%s" % (t.get("title"), " (due %s)" % t["due"] if t.get("due") else "") for t in groups[g]]
        lines.append("")
    lines.append("%d to-dos across %d groups." % (len(tasks), len(groups)))
    return "\n".join(lines)


def verify_edits(claims, read):
    """Row 15. Re-read every file claimed as changed and quote the line that
    proves it. `read(path)` returns the text or None. Anything claimed but not
    in the file is reported, never assumed."""
    verified, failed = [], []
    for c in claims:
        text = read(c["path"])
        if text is None:
            failed.append({"path": c["path"], "problem": "file not found"})
            continue
        for want in c.get("expect", []):
            line = next((ln for ln in text.split("\n") if want in ln), None)
            if line is None:
                failed.append({"path": c["path"], "problem": "missing: %s" % want})
            else:
                verified.append({"path": c["path"], "quote": line.strip()})
        for gone in c.get("absent", []):
            if gone in text:
                failed.append({"path": c["path"], "problem": "still present: %s" % gone})
    return {"passed": not failed, "verified": verified, "failed": failed}


def purge_done(inbox):
    """Row 16. DONE items are deleted from the inbox, never archived."""
    return {"kept": [i for i in inbox if i.get("state") != "DONE"],
            "deleted": [i.get("id") for i in inbox if i.get("state") == "DONE"]}


# ---------------------------------------------------------------------------
# Rows 23, 24, 25: deadline horizon, extraction test, tags
# ---------------------------------------------------------------------------
def deadline_horizon(items, today, days=DEADLINE_WINDOW_DAYS, min_lead_days=MIN_LEAD_DAYS):
    """Row 23. Every DEADLINE in the next 14 days needs a scheduled NEXT with
    real lead time, or it is flagged. A deadline with no scheduled work is an
    overdue decision, not just an overdue task."""
    today = _date(today)
    out = []
    for it in items:
        dl = _date(it.get("deadline"))
        if not dl or not (0 <= (dl - today).days <= days):
            continue
        ok = any(n.get("state") == "NEXT" and _date(n.get("scheduled"))
                 and _date(n.get("scheduled")) <= dl - datetime.timedelta(days=min_lead_days)
                 for n in it.get("nexts", []))
        if not ok:
            lv = lead_level((dl - today).days * 24)
            out.append({"id": it.get("id"), "title": it.get("title"), "deadline": dl.isoformat(),
                        "days_left": (dl - today).days, "level": lv["level"], "level_name": lv["name"],
                        "best_move": lv["best_move"],
                        "text": "Deadline in %d days with no scheduled NEXT that leaves time to finish. "
                                "Schedule it now, or flag it." % (dl - today).days})
    return out


RAMIFICATION_RE = re.compile(r"\b(so that|so |therefore|which means|this means|that means|implies|as a result|"
                             r"consequently|because of this|it follows|so what)\b|\u2192|=>", re.I)
TOPIC_LABEL_RE = re.compile(r"^\s*(notes? (on|about)|thoughts (on|about)|ideas? (for|about|on)|about|re:|todo|misc)\b", re.I)


def extraction_test(fragment, links=None):
    """Row 24. A journal fragment clears the bar when it has a claim AND a
    ramification (criteria 6 and 7 of the permanent-note bar). The ramification
    may be in the body or carried by a link that says why. Keyword heuristic:
    a claim is a declarative sentence of five or more words that is not a
    question and not a 'notes on ...' topic label."""
    text = (fragment or "").strip()
    words = re.findall(r"[\w'-]+", text)
    claim = len(words) >= 5 and not text.endswith("?") and not TOPIC_LABEL_RE.match(text)
    ram = bool(RAMIFICATION_RE.search(text)) or any((lk.get("why") or "").strip() for lk in (links or []))
    return {"claim": claim, "ramification": ram, "clears_bar": claim and ram}


def check_item_tags(item):
    """Row 25. :work: is a category tag that routes an item; it is not a context
    tag. Most items get no context tag. :Effort: belongs on Active items only,
    never during Someday capture."""
    issues = []
    tags = [t.strip(":") if t.startswith(":") else t for t in item.get("tags", [])]
    for t in tags:
        if t.lower() == "@work":
            issues.append("work is a category tag (:work:), not a context tag (@work)")
        elif t.startswith("@") and t.lower() not in CONTEXT_TAGS:
            issues.append("%s is not one of the context tags %s" % (t, ", ".join(CONTEXT_TAGS)))
    if item.get("effort"):
        if item.get("section") == "someday":
            issues.append(":Effort: is set at scheduling time on Active items, not during Someday capture")
        elif item["effort"] not in EFFORT_VALUES:
            issues.append("effort %s is not one of %s" % (item["effort"], ", ".join(EFFORT_VALUES)))
        elif item["effort"] == "2:00" and item.get("estimate_min", 0) > 120:
            issues.append("over 2:00: flag it as a project instead")
    return {"category": [t for t in tags if not t.startswith("@")],
            "context": [t for t in tags if t.startswith("@")], "issues": issues}


# ---------------------------------------------------------------------------
# Rows 26, 27, 28: Obsidian setup, dashboards, date emoji
# ---------------------------------------------------------------------------
REQUIRED_PLUGINS = {"templater-obsidian": "Templater", "dataview": "Dataview"}
RECOMMENDED_PLUGINS = {"nldates-redux": "Natural Language Dates",
                       "obsidian-view-mode-by-frontmatter": "Force note view mode",
                       "homepage": "Homepage", "obsidian-minimal-settings": "Minimal Settings"}


def check_plugin_setup(installed, tasks_global_filter=None):
    """Row 26. Templater and Dataview are required. Tasks only matters if you
    track in the vault, and then its global filter must be #task or the day
    skills silently find nothing tracked."""
    problems = ["required plugin missing: %s (%s)" % (n, i) for i, n in REQUIRED_PLUGINS.items()
                if i not in installed]
    if "obsidian-tasks-plugin" in installed and tasks_global_filter != "#task":
        problems.append("Tasks is installed but its global filter is %r, not '#task'" % (tasks_global_filter,))
    return {"ok": not problems, "problems": problems,
            "recommended_missing": [n for i, n in RECOMMENDED_PLUGINS.items() if i not in installed]}


_FM = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.S)
_QUERY_FENCE = re.compile(r"```(?:dataview|dataviewjs|tasks)\b.*?```", re.S)


def _split_note(text):
    m = _FM.match(text)
    return (m.group(1), text[m.end():]) if m else ("", text)


def check_dashboard_notes(notes):
    """Row 27. Query-only notes (dashboards) must carry obsidianUIMode: preview.
    A template, which starts with a Templater block, must never carry it:
    Reading view would render the Templater syntax instead of running it."""
    out = []
    for path in sorted(notes):
        fm, body = _split_note(notes[path])
        preview = bool(re.search(r"^obsidianUIMode:\s*preview\s*$", fm, re.M))
        is_template = body.lstrip().startswith("<%") or "template" in path.lower()
        rest = _QUERY_FENCE.sub("", body)
        prose = [ln for ln in rest.split("\n") if ln.strip() and not ln.lstrip().startswith("#")]
        query_only = bool(_QUERY_FENCE.search(body)) and not prose
        if is_template and preview:
            out.append({"path": path, "problem": "template has obsidianUIMode: preview; remove it"})
        elif query_only and not preview and not is_template:
            out.append({"path": path, "problem": "query-only note is not locked to Reading view; "
                                                 "add obsidianUIMode: preview"})
    return out


_EMOJI_FIELDS = (("\U0001F4C5", "due"), ("\u23F3", "scheduled"), ("\U0001F6EB", "start"))


def parse_task_line(line):
    """Row 28. The three date emoji are separate, independent fields."""
    out = {"due": None, "scheduled": None, "start": None}
    for emoji, name in _EMOJI_FIELDS:
        m = re.search(re.escape(emoji) + r"\s*(\d{4}-\d{2}-\d{2})", line)
        if m:
            out[name] = m.group(1)
    return out


def filter_matches(line, field, date):
    """True only when that exact field holds that date. A due-only line does
    not match a scheduled filter."""
    return parse_task_line(line).get(field) == _date(date).isoformat()


def explain_filter_miss(line, field):
    have = [k for k, v in parse_task_line(line).items() if v]
    if parse_task_line(line).get(field):
        return None
    return "This line has %s, not %s. A %s filter will not match it." % (
        ", ".join(have) or "no date", field, field)


# ---------------------------------------------------------------------------
# Self-test and CLI
# ---------------------------------------------------------------------------
ROW_MAP = {
    1: "triage_inbox", 2: "find_stale", 3: "loose_ends", 4: "untracked_work",
    5: "completion_log", 6: "habit_audit", 7: "honest_commitments", 8: "resolve_outcomes",
    9: "breadcrumb", 10: "check_specific", 11: "lower_the_bar", 12: "snapshot_note",
    13: None, 14: None, 15: "verify_edits", 16: "purge_done", 17: "crack_test",
    18: "stale_report", 19: "two_minute_rule", 20: "find_out_task", 21: "triage_item",
    22: "triage_item", 23: "deadline_horizon", 24: "extraction_test", 25: "check_item_tags",
    26: "check_plugin_setup", 27: "check_dashboard_notes", 28: "parse_task_line",
}


def run_self_test():
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))

    T = "2026-12-26"
    from adhd_planning import TRIAGE_ROUTES

    built = [r for r, fn in ROW_MAP.items() if fn]
    check("row map covers rows 1-28", sorted(ROW_MAP) == list(range(1, 29)))
    check("rows 13 and 14 are honestly not built", [r for r, fn in ROW_MAP.items() if not fn] == [13, 14])
    check("every built row has a callable", all(callable(globals().get(ROW_MAP[r])) for r in built))

    # 1, 19-22 triage
    inbox = [{"id": 1, "text": "waiting on Sam for the invoice"}, {"id": 2, "text": "unsubscribe from promo"},
             {"id": 3, "text": "that thing"}]
    tri = triage_inbox(inbox, T)
    check("1 every item gets a decision, so the inbox ends at zero",
          len(tri["decisions"]) == 3 and tri["inbox_zero"] and tri["remaining"] == 0)
    check("1 one item at a time, then none left",
          next_inbox_item(inbox, decided_ids=(1,))["id"] == 2 and next_inbox_item(inbox, (1, 2, 3)) is None)
    check("1 buckets come from the 7 routes", all(d["bucket"] in TRIAGE_ROUTES for d in tri["decisions"]))
    check("19 under 5 minutes to Active -> do it now", two_minute_rule(3, "active")["kind"] == "do_now")
    check("19 exactly 5 minutes is not under 5", two_minute_rule(5, "active") is None)
    check("19 only for Active; unknown estimate does nothing",
          two_minute_rule(3, "someday-personal") is None and two_minute_rule(None, "active") is None)
    check("19 milk due in 4 days: Active plus do-now",
          [e["kind"] for e in triage_item({"text": "buy milk", "estimate_min": 3, "due": "2026-12-30"}, T)["extras"]] == ["do_now"])
    fo = find_out_task({"text": "Plan the techtalk", "deadline_expected": True, "deadline_name": "techtalk due date"})
    check("20 unknown deadline -> Someday entry plus a NEXT find-out item",
          fo["spin_off"] == {"state": "NEXT", "title": "Find out techtalk due date"} and fo["someday"] == "Plan the techtalk")
    check("20 'due date TBD' in the text is enough", find_out_task({"text": "Launch review, due date TBD"}) is not None)
    check("20 a known deadline or a plain item gets none",
          find_out_task({"text": "x", "deadline_expected": True, "deadline": "2027-01-10"}) is None
          and find_out_task({"text": "buy milk"}) is None)
    cases = [{"text": "that thing"}, {"text": "plan the offsite, deadline unknown", "area": "work"},
             {"text": "spam"}, {"text": "idea: weekly digest"}, {"text": "waiting on Sam, due date TBD"},
             {"text": "pay rent", "due": "2026-12-27", "estimate_min": 2}]
    ds = [triage_item(c, T) for c in cases]
    check("22 a decision is a bucket and a state, plus only the two reminders",
          all(set(d) == {"bucket", "state", "extras"} for d in ds)
          and all(e["kind"] in ("do_now", "find_out") for d in ds for e in d["extras"]))
    check("21 it makes the call and never asks (no question in any decision)",
          all("?" not in json.dumps(d) and "question" not in d for d in ds))
    check("21 'that thing' is decided as Someday, not left open", ds[0]["bucket"] == "someday-personal")
    check("21 work area makes it Someday-work with a find-out task",
          ds[1]["bucket"] == "someday-work" and ds[1]["extras"][0]["kind"] == "find_out")
    check("21 junk -> delete with no state; waiting is not overridden by find-out",
          ds[2]["bucket"] == "delete" and ds[2]["state"] is None and ds[4]["bucket"] == "waiting")
    check("22 no project or decomposition field ever appears",
          all("project" not in d and "subtasks" not in d for d in ds))

    # 2, 18 stale
    def tk(i, created, lst="other", state="NEXT", **kw):
        d = {"id": i, "title": "Task %s" % i, "created": created, "list": lst, "state": state}
        d.update(kw)
        return d
    tasks = [tk("a", "2026-12-18", "today"), tk("b", "2026-12-22", "today"), tk("c", "2026-12-01"),
             tk("d", "2026-12-10"), tk("e", "2026-12-01", "today"),
             tk("f", "2026-12-17", state="WAITING", waiting_since="2026-12-17"),
             tk("g", "2026-01-01", state="DONE")]
    st = find_stale(tasks, T)
    check("2 stale = Today 7+ days, elsewhere 21+, waiting over a week; done never",
          sorted(s["id"] for s in st) == ["a", "c", "e", "f"])
    check("2 a task in Today and also 25 days old is flagged once", [s["id"] for s in st].count("e") == 1)
    check("2 boundaries: Today 7 days yes, 6 no; elsewhere 21 yes, 20 no",
          [s["id"] for s in find_stale([tk("x", "2026-12-19", "today"), tk("y", "2026-12-20", "today"),
                                        tk("z", "2026-12-05"), tk("w", "2026-12-06")], T)] == ["x", "z"])
    contacts = [{"name": "Sam", "awaiting_reply_since": "2026-12-10"},
                {"name": "Lee", "awaiting_reply_since": "2026-12-10"},
                {"name": "Kim", "awaiting_reply_since": "2026-12-19"},
                {"name": "Ann", "awaiting_reply_since": "2026-12-18"},
                {"name": "Old", "last_interaction": "2026-12-01"},
                {"name": "Edge", "last_interaction": "2026-12-12"}]
    cr = find_cracks(contacts, [{"title": "Kickoff", "end": "2026-12-20"}, {"title": "Done", "end": "2026-12-20", "followed_up": True}],
                     [{"title": "Dinner"}, {"title": "Sure", "confirmed": True}], [{"to": "Lee", "date": "2026-12-12"}], T)
    kinds = {(c["kind"], c["who"]) for c in cr}
    check("2 awaiting reply over 7 days is flagged, exactly 7 is not",
          ("awaiting_reply", "Sam") in kinds and ("awaiting_reply", "Kim") not in kinds
          and ("awaiting_reply", "Ann") in kinds)
    check("2 no nudge for someone the user already replied to", ("awaiting_reply", "Lee") not in kinds)
    check("2 no contact over 14 days flagged, exactly 14 is not",
          ("no_contact", "Old") in kinds and ("no_contact", "Edge") not in kinds)
    check("2 unfollowed meeting and unconfirmed booking flagged",
          ("unfollowed_meeting", "Kickoff") in kinds and ("unconfirmed_booking", "Dinner") in kinds
          and ("unfollowed_meeting", "Done") not in kinds and ("unconfirmed_booking", "Sure") not in kinds)
    check("18 nothing stale -> one short line, nothing invented", stale_report([]) == "Nothing stale.")
    many = [{"id": i, "title": "T%d" % i, "reason": "open for 30 days", "area": "work" if i % 2 else "home"} for i in range(12)]
    rep = stale_report(many)
    check("18 a long list is summarised by area with counts and names only a handful",
          "12 item(s)" in rep and "- home: 6" in rep and "- work: 6" in rep and rep.count("open for 30 days") <= 5)
    page_ok = "Do today\n- Reply to Sam\n- Follow up on Kickoff\n"
    check("17 every crack is on the page as a normal item",
          crack_test(page_ok, [{"who": "Sam"}, {"who": "Kickoff"}])["passed"])
    check("17 a missing crack fails the self-check", crack_test(page_ok, [{"who": "Ghost"}])["missing"] == [{"who": "Ghost"}])
    check("17 an alert or warning on the page fails it",
          not crack_test("\u26a0 Sam overdue\n- Reply to Sam", [{"who": "Sam"}])["passed"]
          and not crack_test("WARNING: x\nSam", [{"who": "Sam"}])["passed"])

    # 3 loose ends
    notes = {"Daily/2026-12-26.md": "- call the dentist\n- [ ] email Sam #task\n- Should we move the launch?\n"
                                    "- call the dentist\n- Renew passport\n- thought about lunch\n- [ ] pay rent #task"}
    le = loose_ends(notes, ["pay rent"])
    check("3 an action-like bullet with nothing tracked is flagged, once",
          [x["text"] for x in le["untracked"]] == ["call the dentist", "Renew passport"])
    check("3 a #task checkbox counts as tracked; plain thoughts are not actions",
          not any("Sam" in x["text"] or "lunch" in x["text"] for x in le["untracked"]))
    check("3 open questions and duplicates are listed",
          [q["text"] for q in le["questions"]] == ["Should we move the launch?"]
          and le["duplicates"][0]["text"] == "call the dentist")
    check("3 every candidate needs a per-item yes", all(x["needs_yes"] for x in le["untracked"]))
    check("3 something in the tracker is not flagged", not loose_ends(notes, ["Renew passport"])["untracked"][1:])

    # 4, 5 sparse day, completion log
    check("4 sparse = fewer than 3 done AND 2+ non-Daily notes edited",
          sparse_day(2, ["Daily/x.md", "Projects/a.md", "Decisions/b.md"])
          and not sparse_day(3, ["Daily/x.md", "Projects/a.md", "Decisions/b.md"])
          and not sparse_day(2, ["Daily/x.md", "Projects/a.md"]))
    edited = {"Daily/x.md": "- shipped the thing", "Projects/a.md": "- fixed the login bug\n- shipped?",
              "Decision-log.md": "- decided to drop the old API"}
    uw = untracked_work(edited, 1)
    check("4 on a sparse day: finished-work bullets, decision log first, Daily skipped, questions skipped",
          uw["sparse"] and [c["path"] for c in uw["candidates"]] == ["Decision-log.md", "Projects/a.md"]
          and all(c["needs_yes"] for c in uw["candidates"]))
    check("4 on a normal day it says nothing", untracked_work(edited, 5) == {"sparse": False, "candidates": []})
    done = [{"title": "Send invoice", "area": "work"}, {"title": "Walk", "area": "personal"}]
    lg = completion_log(done, T, T, exclude_area="personal", ticked_from_notes=["Decided to drop the old API"])
    check("5 the log is factual, says what it is, and honours the area filter",
          lg.startswith("## Completed today") and LOG_NOTE in lg and "Send invoice" in lg and "Walk" not in lg)
    check("5 inferred items sit under their own sub-line, after the task list",
          lg.index(NOTES_SUBLINE) > lg.index("Send invoice") and lg.index("Decided to drop") > lg.index(NOTES_SUBLINE))
    check("5 another date is named, and an empty day is stated",
          "## Completed 2026-12-25" in completion_log([], "2026-12-25", T) and "nothing marked done" in completion_log([], T, T))
    check("5 judging language is detected and the plain log passes",
          log_is_factual(lg) and not log_is_factual("- Crushed the launch, so proud") and not BRAG_WORDS.search(lg))

    # 6, 7 habits, commitments
    hb = [{"id": 1, "title": "Stretch", "repeater": "++1w", "last_repeat": "2026-12-05", "anchor": "after coffee"},
          {"id": 2, "title": "Read", "repeater": "++1w", "last_repeat": "2026-12-12", "anchor": "x"},
          {"id": 3, "title": "Walk", "repeater": ".+1d", "last_repeat": "2026-12-22", "anchor": ""},
          {"id": 4, "title": "Old", "repeater": "++1w", "last_repeat": "2026-01-01", "anchor": "x", "state": "PAUSED"}]
    ha = habit_audit(hb, T)
    check("6 over two cycles past is flagged; exactly two cycles is not; paused is skipped",
          [(h["id"], h["kind"]) for h in ha] == [(1, "may_be_broken"), (3, "may_be_broken"), (3, "no_anchor")])
    check("6 flags are about the anchor, never guilt",
          all("anchor" in h["text"].lower() and not GUILT_RE.search(h["text"]) for h in ha))
    check("6 repeater parsing", [cycle_days(x) for x in (".+3d", "++1w", "2m", "bad", None)] == [3, 7, 60, None, None])
    act = [{"id": "n1", "state": "NEXT"}, {"id": "n2", "state": "NEXT", "effort": "0:30"},
           {"id": "w1", "state": "WAITING", "effort": "0:15", "waiting_since": "2026-12-17"},
           {"id": "d1", "state": "DOING", "effort": "1:00", "stalled": True}]
    proj = [{"id": "p1", "state": "ACTIVE", "goal": "g", "ramification": "r", "nexts": []},
            {"id": "p2", "state": "ACTIVE", "goal": "g", "ramification": "r", "nexts": [{"state": "NEXT", "scheduled": "2026-12-28"}]},
            {"id": "p3", "state": "ACTIVE", "goal": "g", "ramification": "r", "nexts": [{"state": "NEXT", "scheduled": "2027-02-01"}]},
            {"id": "p4", "state": "ACTIVE", "goal": "", "ramification": "r", "scheduled": "2026-12-27",
             "nexts": [{"state": "NEXT", "scheduled": "2026-12-27"}]},
            {"id": "p5", "state": "PAUSED", "nexts": []}]
    hc = honest_commitments(act, proj, [{"id": "s1"}, {"id": "s2", "scheduled": "2026-12-29"}], T)
    fs = {(f["id"], f["finding"].split(":")[0].split(" ")[0]) for f in hc["findings"]}
    check("7 missing effort, old waiting and stalled doing are named",
          ("n1", "no") in fs and ("w1", "waiting") in fs and ("d1", "stalled") in fs and not any(f["id"] == "n2" for f in hc["findings"]))
    check("7 stuck project, no NEXT this week, missing goal, scheduled parent; paused is left alone",
          any(f["id"] == "p1" and "stuck" in f["finding"] for f in hc["findings"])
          and any(f["id"] == "p3" and "this week" in f["finding"] for f in hc["findings"])
          and any(f["id"] == "p4" and "Goal" in f["finding"] for f in hc["findings"])
          and any(f["id"] == "p4" and "SCHEDULED" in f["finding"] for f in hc["findings"])
          and not any(f["id"] == "p5" for f in hc["findings"]) and not any(f["id"] == "p2" for f in hc["findings"]))
    check("7 a promoted Someday item with no date fails the completion gate",
          any(f["id"] == "s1" for f in hc["findings"]) and not any(f["id"] == "s2" for f in hc["findings"]) and not hc["gate_passed"])
    check("7 project count is reported; the limit is only named when you give one",
          hc["project_count"] == 4 and not any("limit" in f["finding"] for f in hc["findings"])
          and any("limit of 3" in f["finding"] for f in honest_commitments([], proj, [], T, max_projects=3)["findings"]))
    clean = honest_commitments([{"id": "n2", "state": "NEXT", "effort": "0:30"}], [proj[1]], [{"id": "s2", "scheduled": "2026-12-29"}], T)
    check("7 a clean system passes the gate", clean["gate_passed"] and not clean["findings"])

    # 8, 9, 10, 11
    ot = [{"id": 1, "title": "A"}, {"id": 2, "title": "B"}, {"id": 3, "title": "C"}]
    rs = resolve_outcomes(ot, {1: "done", 2: "dropped"}, T)
    check("8 done is checked off with a date; dropped is deleted and never completed; others stay",
          [c["id"] for c in rs["completed"]] == [1] and rs["completed"][0]["state"] == "DONE"
          and rs["completed"][0]["completed"] == T and rs["deleted"] == [2] and [t["id"] for t in rs["open"]] == [3]
          and not any(c["id"] == 2 for c in rs["completed"]))
    check("8 an unknown outcome raises instead of guessing", _raises(lambda: resolve_outcomes(ot, {1: "cancelled"}, T)))
    bc = breadcrumb("t1", "Wrote the parser", "Add tests for the empty-file case in parser_test.py", T + "T17:00")
    check("9 a breadcrumb holds where it stopped and the specific next step",
          "Left off: Wrote the parser." in bc["text"] and "Next: Add tests for the empty-file case" in bc["text"])
    check("9 missing parts or a vague next step are refused",
          _raises(lambda: breadcrumb("t", "", "Add tests for parser", T)) and _raises(lambda: breadcrumb("t", "x", "", T))
          and _raises(lambda: breadcrumb("t", "Did some", "Work on the app", T)))
    spec = {x: check_specific(x)["specific"] for x in (
        "Work on the app", "Post the beta build to TestFlight with release notes", "", "app", "Look into it",
        "Call Sam about invoice 42", "Work on the app: rewrite login form validation")}
    check("10 vague titles are flagged, concrete ones pass",
          [v for v in spec.values()] == [False, True, False, False, False, True, True])
    check("10 the reason shows the sharper example", "TestFlight" in check_specific("Work on the app")["reason"])
    lb = lower_the_bar({"id": 1, "title": "Write the report", "estimate_min": 120})
    check("11 a big task gets a 20-minute start that says carrying on is optional",
          "20 minutes" in lb["text"] and "only if it flows" in lb["text"] and "must" not in lb["text"].lower())
    check("11 Tom's task sizes: each band, the 60-minute overlap, the gaps and the edges",
          task_size(30)["band"].startswith("automation") and task_size(50)["band"].startswith("single ticket")
          and task_size(60)["band"].startswith("full PR") and task_size(75)["band"].startswith("full PR")
          and task_size(200)["band"].startswith("deep work") and task_size(42)["band"] is None and "between" in task_size(42)["note"]
          and "between" in task_size(120)["note"] and task_size(10)["note"] == "smaller than every band"
          and task_size(300)["note"] == "larger than every band" and task_size(None)["note"] == "no estimate"
          and task_size(20)["band"] is not None and task_size(240)["band"] is not None and task_size(45)["band"].startswith("single ticket"))
    check("11 the big-task bar is the start of Tom's full-PR band",
          BIG_TASK_MIN == TASK_SIZES[2][1] and lower_the_bar({"title": "x", "estimate_min": 90}) is not None)
    check("23 Tom's L0-L5 levels by time left, with his best move",
          [lead_level(h)["level"] for h in (1, 3, 4, 10, 24, 30, 48, 14 * 24, 15 * 24, 16 * 7 * 24, 20 * 7 * 24, 365 * 24, 365 * 24 + 1, 800 * 24)]
          == ["L0", "L0", "L1", "L1", "L1", "L2", "L2", "L2", "L3", "L3", "L4", "L4", "L5", "L5"]
          and lead_level(10)["best_move"].startswith("Trim scope") and lead_level(-5)["level"] == "L0")
    check("11 small, missing and boundary estimates",
          lower_the_bar({"title": "x", "estimate_min": 30}) is None and lower_the_bar({"title": "x"}) is None
          and lower_the_bar({"title": "x", "estimate_min": 59}) is None and lower_the_bar({"title": "x", "estimate_min": 60}) is not None)

    # 12, 15, 16
    sn = snapshot_note([{"title": "A", "list": "today", "due": "2026-12-27", "created": "2026-01-01"},
                        {"title": "B", "list": "later"}, {"title": "C", "list": "later"}], "2026-12-26 10:00")
    check("12 snapshot is readable, counted, dated, and warns against hand edits",
          "3 to-dos across 2 groups." in sn and "## later (2)" in sn and "Do not edit by hand" in sn and "10:00" in sn)
    check("12 it leaves created dates out and says why", "2026-01-01" not in sn and "created dates" in sn)
    files = {"a.md": "one\n- fixed the bug\nthree", "b.md": "x"}
    vr = verify_edits([{"path": "a.md", "expect": ["fixed the bug"], "absent": ["TODO"]}], files.get)
    check("12b/15 a claimed edit is re-read and the proving line quoted",
          vr["passed"] and vr["verified"] == [{"path": "a.md", "quote": "- fixed the bug"}])
    bad = verify_edits([{"path": "a.md", "expect": ["not there"]}, {"path": "gone.md", "expect": ["x"]},
                        {"path": "b.md", "absent": ["x"]}], files.get)
    check("15 a claim not in the file, a missing file and a leftover are all reported",
          not bad["passed"] and [f["problem"] for f in bad["failed"]] == ["missing: not there", "file not found", "still present: x"])
    pd = purge_done([{"id": 1, "state": "DONE"}, {"id": 2, "state": "TODO"}])
    check("16 DONE is deleted, never archived", pd["deleted"] == [1] and [i["id"] for i in pd["kept"]] == [2] and "archived" not in pd)

    # 23, 24, 25
    def dl(i, days, nexts=()):
        d = datetime.date.fromisoformat(T) + datetime.timedelta(days=days)
        return {"id": i, "title": i, "deadline": d.isoformat(), "nexts": list(nexts)}
    good = {"state": "NEXT", "scheduled": "2026-12-29"}
    hz = deadline_horizon([dl("ok", 5, [good]), dl("none", 5), dl("sameday", 5, [{"state": "NEXT", "scheduled": "2026-12-31"}]),
                           dl("far", 20), dl("past", -2), dl("edge14", 14), dl("edge15", 15),
                           dl("todo", 5, [{"state": "TODO", "scheduled": "2026-12-28"}])], T)
    check("23 deadlines inside 14 days need a scheduled NEXT with lead time",
          sorted(h["id"] for h in hz) == ["edge14", "none", "sameday", "todo"])
    check("23 a flagged deadline carries its L-level and Tom's best move",
          [(h["level"], h["best_move"]) for h in hz if h["id"] == "none"] == [("L2", "Finish hands-on work 1-2 days early for reviews.")])
    check("23 outside the window is ignored: 15 days, 20 days and the past",
          not any(h["id"] in ("edge15", "far", "past") for h in hz))
    check("23 the flag names an overdue decision, not a guilt trip",
          "no scheduled NEXT" in hz[0]["text"] and not GUILT_RE.search(hz[0]["text"]))
    check("24 claim + ramification clears the bar",
          extraction_test("Notes decay fast, so write the claim before the source goes away")["clears_bar"])
    check("24 a topic label, a question, or a claim with no so-what does not",
          not extraction_test("Zettelkasten")["clears_bar"] and not extraction_test("What is a permanent note really?")["clears_bar"]
          and extraction_test("Permanent notes are written in your own words")["claim"]
          and not extraction_test("Notes on spaced repetition and sleep patterns")["claim"]
          and not extraction_test("Permanent notes are written in your own words")["clears_bar"])
    check("24 a link that says why carries the ramification; a bare link does not",
          extraction_test("Permanent notes are written in your own words", [{"why": "shows why summaries fail"}])["clears_bar"]
          and not extraction_test("Permanent notes are written in your own words", [{"why": ""}])["clears_bar"])
    ti = check_item_tags({"tags": [":work:", "@phone"], "section": "active", "effort": "0:30"})
    check("25 :work: is a category, @phone a context, and this is clean",
          ti["category"] == ["work"] and ti["context"] == ["@phone"] and not ti["issues"])
    check("25 @work is refused as a context tag",
          any("category tag" in i for i in check_item_tags({"tags": ["@work"]})["issues"]))
    check("25 an unknown context tag is named", any("@gym" in i for i in check_item_tags({"tags": ["@gym"]})["issues"]))
    check("25 Effort on a Someday item is refused; a bad value is refused",
          any("Someday" in i for i in check_item_tags({"tags": [], "section": "someday", "effort": "1:00"})["issues"])
          and any("0:45" in i for i in check_item_tags({"tags": [], "section": "active", "effort": "0:45"})["issues"]))

    # 26, 27, 28
    ps = check_plugin_setup(["templater-obsidian", "dataview"])
    check("26 Templater and Dataview present is fine; recommended ones are listed as optional",
          ps["ok"] and "Homepage" in ps["recommended_missing"])
    check("26 a missing required plugin is named",
          "Dataview" in check_plugin_setup(["templater-obsidian"])["problems"][0])
    check("26 Tasks installed needs the #task global filter",
          not check_plugin_setup(["templater-obsidian", "dataview", "obsidian-tasks-plugin"], None)["ok"]
          and check_plugin_setup(["templater-obsidian", "dataview", "obsidian-tasks-plugin"], "#task")["ok"])
    fence = "```dataview\nLIST FROM #x\n```\n"
    dash = {"Home.md": "---\ntitle: Home\n---\n# Home\n" + fence,
            "Locked.md": "---\nobsidianUIMode: preview\n---\n" + fence,
            "Templates/Daily.md": "---\nobsidianUIMode: preview\n---\n<%* tR += 'x' %>\n",
            "Templates/Ok.md": "<%* tR += 'x' %>\n" + fence,
            "Notes/Mixed.md": "Some prose I wrote.\n" + fence,
            "Crlf.md": "---\r\ntitle: x\r\n---\r\n" + fence}
    cd = {(p["path"], p["problem"].split(";")[0]) for p in check_dashboard_notes(dash)}
    check("27 a query-only note without Reading view is flagged, with it is not",
          ("Home.md", "query-only note is not locked to Reading view") in cd and not any(p == "Locked.md" for p, _ in cd))
    check("27 a template with Reading view is flagged; one without is fine",
          ("Templates/Daily.md", "template has obsidianUIMode: preview") in cd and not any(p == "Templates/Ok.md" for p, _ in cd))
    check("27 a note with real prose is not a dashboard; CRLF notes are still read",
          not any(p == "Notes/Mixed.md" for p, _ in cd) and any(p == "Crlf.md" for p, _ in cd))
    line = "- [ ] test #task \U0001F4C5 2026-01-01"
    allthree = "- [ ] x \U0001F6EB 2026-01-01 \u23F3 2026-01-02 \U0001F4C5 2026-01-03"
    check("28 the three date emoji are independent fields",
          parse_task_line(line) == {"due": "2026-01-01", "scheduled": None, "start": None}
          and parse_task_line(allthree) == {"due": "2026-01-03", "scheduled": "2026-01-02", "start": "2026-01-01"})
    check("28 a due-only line does not match a scheduled filter",
          filter_matches(line, "due", "2026-01-01") and not filter_matches(line, "scheduled", "2026-01-01"))
    check("28 the miss is explained; a hit and a dateless line are handled",
          "has due, not scheduled" in explain_filter_miss(line, "scheduled") and explain_filter_miss(line, "due") is None
          and "no date" in explain_filter_miss("- [ ] plain", "due"))

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nadhd_capture.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def _raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def _read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="ADHD capture, triage & upkeep checks (reporting only).")
    p.add_argument("--test", action="store_true", help="run the built-in self-test")
    p.add_argument("--today", default=datetime.date.today().isoformat())
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("triage", help="decide bucket + state for every item in a JSON file")
    a.add_argument("--items", required=True)
    b = sub.add_parser("stale", help="stale-task report from a tasks JSON file")
    b.add_argument("--tasks", required=True)
    c = sub.add_parser("specific", help="is this task title specific enough?")
    c.add_argument("title")
    d = sub.add_parser("dates", help="show the due/scheduled/start fields of a task line")
    d.add_argument("line")
    e = sub.add_parser("dashboards", help="check dashboard and template notes in a vault")
    e.add_argument("--vault", required=True)
    f = sub.add_parser("plugins", help="check the Obsidian plugin setup of a vault")
    f.add_argument("--vault", required=True)
    return p.parse_args(argv)


def _vault_notes(vault, limit=3000):
    notes = {}
    for root, dirs, files in os.walk(vault):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != "04-Archives")
        for fn in sorted(files):
            if fn.endswith(".md") and len(notes) < limit:
                full = os.path.join(root, fn)
                try:
                    if os.path.getsize(full) < 400_000:
                        notes[os.path.relpath(full, vault)] = open(full, encoding="utf-8", errors="replace").read()
                except OSError:
                    pass
    return notes


def main(argv=None):
    args = parse_args(argv)
    if args.test:
        return 0 if run_self_test() else 1
    if args.cmd == "triage":
        print(json.dumps(triage_inbox(_read_json(args.items), args.today), indent=2))
        return 0
    if args.cmd == "stale":
        print(stale_report(find_stale(_read_json(args.tasks), args.today)))
        return 0
    if args.cmd == "specific":
        print(json.dumps(check_specific(args.title)))
        return 0
    if args.cmd == "dates":
        print(json.dumps(parse_task_line(args.line)))
        return 0
    if args.cmd == "dashboards":
        found = check_dashboard_notes(_vault_notes(args.vault))
        for x in found:
            print("%s: %s" % (x["path"], x["problem"]))
        print("%d problem(s)." % len(found))
        return 0
    if args.cmd == "plugins":
        base = os.path.join(args.vault, ".obsidian")
        try:
            installed = _read_json(os.path.join(base, "community-plugins.json"))
        except (OSError, ValueError):
            print("Could not read .obsidian/community-plugins.json in that vault.")
            return 0
        flt = None
        try:
            flt = _read_json(os.path.join(base, "plugins", "obsidian-tasks-plugin", "data.json")).get("globalFilter")
        except (OSError, ValueError):
            pass
        r = check_plugin_setup(installed, flt)
        print(json.dumps(r, indent=2))
        print("Check by hand: Force note view mode folder rules must stay empty (this script cannot read them).")
        return 0
    print("Use --test, triage, stale, specific, dates, dashboards or plugins.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
