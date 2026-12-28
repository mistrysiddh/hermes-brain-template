#!/usr/bin/env python3
"""
Hermes Brain - ADHD Mature-system features (Table 3, issue #105).

The rules a mature executive-function system follows, as testable code: source
conflicts, calendar use, tool failures, things that slip, session detection,
generated session flows, item lifecycle, reminder formatting, priorities, the
context format, check-in reminders, and the generation checklist.
Stdlib only, deterministic, no network, never writes files except with --write.
Multi-harness compatible: no module-level path resolution, --test built in,
reporting tool (exit 0 unless --test fails).

Source (Tom's ADHD design draft, #37, Table 3): the "mature-system" example and
generation template of DoxxedDoxie/ef-skill (Ian Hunter), CC BY 4.0.
Tom's own table marks most of these rows "template section the model follows; no
connector code". They are prose instructions for a model in the source. This
module is my translation of those rules into functions that can be tested. It
does not talk to Apple Reminders, a calendar or any other tool: the caller
passes data in and gets decisions out.

Reuses: adhd_personalize (weights, lists, the generated skill, #103),
adhd_capture.resolve_outcomes (done vs dropped, #100), adhd_progress.find_banned
(shame words, #102).

Row -> function map (the self-test checks every row has a callable):

   1 Conflict resolution between sources     resolve_conflicts
   2 Calendar integration                    may_read_calendar, calendar_entry, should_add_to_calendar, overlaps
   3 Tool-failure handling                   load_sources, restore_note
   4 "Things that slip" tracking             due_slips
   5 Session-type detection                  detect_session
   6 Generated session flows                 build_flows, data_load, generate_full_skill
   7 Item lifecycle and inbox rules          plan_lifecycle, check_op, flag_stale, check_today_only, triage_inbox
   8 Reminders formatting rules              check_reminder, infer_time
   9 Priority system & context format        priority_of, mark_title, validate_context_entry, completions_since
  10 Check-in reminders                      CHECKINS, reminder_to_complete, gap_message
  11 Generation checklist                    check_generated_skill

Honest limits:
  - Keyword and pattern rules (glaring contradiction, session cues, time words)
    are heuristics. They are marked where the source gives no exact rule, and a
    person can always override.
  - Session detection: the source's table has overlapping rows (a first
    check-in after 6 PM is both 'morning' and 'evening'). Explicit phrases win,
    then the clock after 6 PM, then 'no kickstart yet today'. That order is my choice.
  - Generation checklist: 12 of the 16 source checks can be tested by code. Four
    need a human or the person's own tools and are reported as 'not checked',
    never as passed: tool access pattern, life-relevant context prefixes, timing
    against the person's real schedule, data-load pattern against the tool's API.
  - Light-weight systems have no Upcoming or Inbox list, so the steps that use
    them are left out of their flows. Source: light = Focus and Tasks only.
"""

import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from adhd_personalize import (generate_skill, lists_for, system_weight, low_energy_fallback,  # noqa: E402
                              check_generic_names, check_unrequested, apply_names, classify_autopsy,
                              EXAMPLE_PROFILE)
from adhd_capture import resolve_outcomes  # noqa: E402
from adhd_progress import find_banned  # noqa: E402

SESSION_TYPES = ("Morning Kickstart", "Mid-Session Stuck Point", "Task Transition", "Evening Check-in", "End of Work Session")


def _d(v):
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    return datetime.date.fromisoformat(str(v)[:10])


def _dt(v):
    if isinstance(v, datetime.datetime):
        return v
    return datetime.datetime.fromisoformat(str(v))


_STOP = frozenset("the a an and or of to in on at is was are were be been it this that with for from by as".split())


def _content(text):
    return {w for w in re.findall(r"[a-z0-9']{3,}", str(text).lower()) if w not in _STOP}


# ---------------------------------------------------------------------------
# Row 1: conflict resolution between sources
# ---------------------------------------------------------------------------
GLARING_MIN_WORDS = 3   # my choice: the source says only "a glaring contradiction"


def resolve_conflicts(context, conversation):
    """Conversation always wins over stale notes. Context entries are updated to
    the most recent info automatically and silently. Only a glaring
    contradiction is flagged (here: two values of three or more words that share
    no content word), and even then the entry is updated.
    context: {key: value}; conversation: {key: value}. Returns a new dict."""
    new = dict(context)
    updated, flagged = [], []
    for k, v in conversation.items():
        if k in context and context[k] != v:
            old = context[k]
            updated.append(k)
            if (len(str(old).split()) >= GLARING_MIN_WORDS and len(str(v).split()) >= GLARING_MIN_WORDS
                    and not (_content(old) & _content(v))):
                flagged.append({"key": k, "was": old, "now": v})
        elif k not in context:
            updated.append(k)
        new[k] = v
    return {"context": new, "updated": updated, "flagged": flagged}


# ---------------------------------------------------------------------------
# Row 2: calendar integration
# ---------------------------------------------------------------------------
CAL_DAYS_AFTER_TOMORROW = 3   # "tomorrow + next 2-3 days": the upper end is my choice


def may_read_calendar(session):
    """Only the evening check-in reads the calendar. Every other session uses the
    cached CALENDAR entry in Context, so no other session makes a calendar call."""
    return session == "Evening Check-in"


def calendar_entry(events, today):
    """The CALENDAR: summary written to Context after the evening read: tomorrow
    plus the following days, in time order."""
    t = _d(today)
    lo, hi = t + datetime.timedelta(days=1), t + datetime.timedelta(days=1 + CAL_DAYS_AFTER_TOMORROW)
    inside = sorted((e for e in events if lo <= _dt(e["start"]).date() <= hi), key=lambda e: _dt(e["start"]))
    if not inside:
        return "CALENDAR: nothing scheduled for %s to %s" % (lo.isoformat(), hi.isoformat())
    parts = []
    for e in inside:
        s = _dt(e["start"])
        parts.append("%s %s %s%s" % (s.date().isoformat(), s.strftime("%H:%M"), e["title"],
                                     " (%s)" % e["location"] if e.get("location") else ""))
    return "CALENDAR: " + "; ".join(parts)


def should_add_to_calendar(item):
    """Time-anchored external commitments go on the calendar: appointments,
    meetings, hard deadlines. Routine daily tasks and self-directed work stay in
    Focus and Tasks. Location is included when known; an alert is set for
    events that need travel time or prep."""
    kind = item.get("kind")
    ok = kind in ("appointment", "meeting", "deadline") and bool(item.get("date")) and not item.get("routine")
    alert = None
    if ok:
        alert = "travel" if item.get("location") and item.get("needs_travel") else ("prep" if item.get("needs_prep") else None)
    return {"add": ok, "include_location": ok and bool(item.get("location")), "alert": alert,
            "why": "time-anchored external commitment" if ok else "not a time-anchored external commitment"}


def overlaps(slots, events):
    """Tasks scheduled inside an event window ('don't stack tasks during
    appointment windows'). slots and events carry start and end."""
    out = []
    for s in slots:
        for e in events:
            if _dt(s["start"]) < _dt(e["end"]) and _dt(e["start"]) < _dt(s["end"]):
                out.append({"task": s["title"], "event": e["title"]})
    return out


# ---------------------------------------------------------------------------
# Row 3: tool-failure handling
# ---------------------------------------------------------------------------
def load_sources(readers):
    """Every read is tried, retried once if it fails, and if it fails again the
    whole load stops: no plan is built from incomplete data. Returns the data on
    success, or what is missing and a question on failure."""
    data, missing = {}, []
    for name, fn in readers.items():
        for attempt in (1, 2):
            try:
                data[name] = fn()
                break
            except Exception:  # any read error counts as a failure of that source
                if attempt == 2:
                    missing.append(name)
    if missing:
        return {"ok": False, "missing": missing, "data": {},
                "message": ("I couldn't read %s, even after a retry. I'm stopping here rather than building a plan from "
                            "incomplete data. Want to give me a quick verbal catch-up, or fix the access first?"
                            % ", ".join(missing))}
    return {"ok": True, "missing": [], "data": data, "message": None}


def restore_note():
    return "Access is back. Context may need updating."


# ---------------------------------------------------------------------------
# Row 4: "things that slip"
# ---------------------------------------------------------------------------
SLIP_WEEKLY_DAYS = 7
SLIP_MONTHLY_DAYS = 30   # both are my choice: the source says "when it's been a while"


def due_slips(slips, today, session):
    """Things that slip are surfaced in the evening check-in only. Daily routine
    tasks are never tracked. Weekly chores come up once a week has passed;
    monthly ones only on a Sunday evening once a month has passed. A rotating
    monthly job offers only the next one in the rotation."""
    if session != "Evening Check-in":
        return []
    t = _d(today)
    out = []
    for s in slips:
        last = _d(s["last_done"]) if s.get("last_done") else None
        age = (t - last).days if last else None
        if s.get("cadence") == "weekly":
            due = age is None or age >= SLIP_WEEKLY_DAYS
        elif s.get("cadence") == "monthly":
            due = t.weekday() == 6 and (age is None or age >= SLIP_MONTHLY_DAYS)
        else:
            due = False   # daily routine tasks (and anything unknown) are never tracked
        if not due:
            continue
        title = s["title"]
        rot = s.get("rotation")
        if rot:
            i = rot.index(s["last_item"]) + 1 if s.get("last_item") in rot else 0
            title = "%s: %s" % (s["title"], rot[i % len(rot)])
        out.append({"title": title, "days_since": age})
    return out


# ---------------------------------------------------------------------------
# Row 5: session-type detection
# ---------------------------------------------------------------------------
_END = re.compile(r"\b(wrapping up|done for the day|stopping for now)\b", re.I)
_EVENING = re.compile(r"\b(plan tomorrow|plan for tomorrow|evening check-?in|evening planning)\b", re.I)
_STUCK = re.compile(r"\b(stuck|what (should|do) i do next|don'?t know what|can'?t (start|focus)|what now)\b", re.I)
_MOVE = re.compile(r"\b(finished|done with|completed|just did|what'?s next|keep going|next task)\b", re.I)
_KICK = re.compile(r"^SESSION:\s*Morning kickstart completed (\d{4}-\d{2}-\d{2})", re.I)
EVENING_AFTER = datetime.time(18, 0)


def detect_session(now, session_entries=(), utterance="", morning_reminder_due=None):
    """The check-in type, from the clock, the Context SESSION: entries and what
    the person said. Ambiguous means ask. Order (my resolution of the source's
    overlapping table): explicit end-of-work phrase, explicit evening phrase or
    after 6 PM, no kickstart yet today, then stuck or finished-a-task cues."""
    now = _dt(now)
    today = now.date()
    done_today = any((m := _KICK.match(e)) and _d(m.group(1)) == today for e in session_entries)
    if morning_reminder_due is not None and _d(morning_reminder_due) == today + datetime.timedelta(days=1):
        done_today = True    # secondary signal: the reminder already rolled to tomorrow
    if _END.search(utterance):
        t, why = "End of Work Session", "end-of-work phrase"
    elif _EVENING.search(utterance) or now.time() > EVENING_AFTER:
        t, why = "Evening Check-in", "evening phrase" if _EVENING.search(utterance) else "after 6 PM"
    elif not done_today:
        t, why = "Morning Kickstart", "first check-in today"
    elif _STUCK.search(utterance):
        t, why = "Mid-Session Stuck Point", "kickstart done, person is stuck"
    elif _MOVE.search(utterance):
        t, why = "Task Transition", "kickstart done, person finished something"
    else:
        return {"type": None, "ask": "What kind of check-in is this?", "why": "ambiguous"}
    return {"type": t, "ask": None, "why": why}


# ---------------------------------------------------------------------------
# Row 9 (part) and 10: context format, completions, check-in reminders
# ---------------------------------------------------------------------------
CONTEXT_PREFIXES = ("LAST UPDATED:", "PROJECT:", "NOTE:", "CALENDAR:", "SESSION:", "SKILL UPDATE:")


def validate_context_entry(line):
    """Every Context entry starts with a known prefix, and the ones with a
    structure carry it."""
    p = []
    pre = next((x for x in CONTEXT_PREFIXES if line.startswith(x)), None)
    if not pre:
        return ["no known prefix (one of: %s)" % ", ".join(CONTEXT_PREFIXES)]
    rest = line[len(pre):].strip()
    if not rest:
        p.append("%s has nothing after it" % pre)
    if pre == "LAST UPDATED:" and not re.search(r"\d{4}-\d{2}-\d{2}", rest):
        p.append("LAST UPDATED needs a date and time")
    if pre == "PROJECT:" and not (re.search(r"\S+\s+[-\u2014]\s+\S+", rest) and "Next step:" in rest):
        p.append("PROJECT needs 'name - status. Next step: action.'")
    if pre == "SESSION:" and not (_KICK.match(line) or re.match(r"^SESSION:\s*Completions reviewed through \d{4}-\d{2}-\d{2}T", line)
                                  or re.search(r"\b\d{4}-\d{2}-\d{2}\b", rest)):
        p.append("SESSION needs a type and a date, or 'Completions reviewed through <ISO timestamp>'")
    return p


def completions_since(entries, completed, now):
    """Completions not yet presented. The cut-off is the SESSION: Completions
    reviewed through timestamp, else LAST UPDATED, else the start of today, so a
    later same-day check-in never repeats them."""
    now = _dt(now)
    cutoff = None
    for e in entries:
        m = re.match(r"^SESSION:\s*Completions reviewed through (\S+)", e)
        if m:
            cutoff = _dt(m.group(1))
    if cutoff is None:
        for e in entries:
            m = re.match(r"^LAST UPDATED:\s*(\d{4}-\d{2}-\d{2})[ T]?(\d{2}:\d{2})?", e)
            if m:
                cutoff = _dt("%sT%s" % (m.group(1), m.group(2) or "00:00"))
    if cutoff is None:
        cutoff = datetime.datetime.combine(now.date(), datetime.time(0, 0))
    return [c for c in completed if _dt(c["completed_at"]) > cutoff]


CHECKINS = {"Morning Kickstart": {"title": "Morning check-in", "alert": "10:30", "target": "09:00"},
            "Evening Check-in": {"title": "Evening planning", "alert": "20:45", "target": "20:00"}}


def reminder_to_complete(session, reminders):
    """The check-in reminder to mark complete as the very first write, found by
    TITLE every time. A recurring reminder gets a new id each cycle, so a stored
    id would complete the wrong instance. Returns the open one's id, or None."""
    c = CHECKINS.get(session)
    if not c:
        return None
    open_ = [r for r in reminders if r["title"].strip().lower() == c["title"].lower() and not r.get("done")]
    if not open_:
        return None
    return sorted(open_, key=lambda r: str(r.get("due", "")))[-1]["id"]


def gap_message(last_checkin, today):
    """After a full day with no check-in: acknowledge the gap and pick up where
    things left off. No guilt."""
    gap = (_d(today) - _d(last_checkin)).days
    if gap < 2:
        return None
    return "It's been a few days since we last checked in. Let's pick up where things left off."


# ---------------------------------------------------------------------------
# Row 9: priority
# ---------------------------------------------------------------------------
STAR = "\u2605 "


def priority_of(item):
    """Due date plus alarm = a hard deadline. A star prefix = important, flexible
    timing. No marker = normal."""
    if item.get("due") and item.get("alarm"):
        return "hard"
    if str(item.get("title", "")).startswith(STAR):
        return "important"
    return "normal"


def mark_title(title, priority):
    title = title[len(STAR):] if title.startswith(STAR) else title
    return STAR + title if priority == "important" else title


def check_priority(item):
    p = []
    if item.get("alarm") and not item.get("due"):
        p.append("an alarm without a due date is not a hard deadline")
    if str(item.get("title", "")).startswith(STAR) and (item.get("alarm") or item.get("due_time")):
        p.append("starred means flexible timing; it should not also carry a specific time or alarm")
    return p


# ---------------------------------------------------------------------------
# Row 8: reminders formatting
# ---------------------------------------------------------------------------
TITLE_MAX = 60   # my choice for 'concise'
_TIME = re.compile(r"\b(?:at |by )?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(?:at |by )(\d{1,2}):(\d{2})\b|\b(noon|midnight)\b", re.I)


def infer_time(text):
    """A specific time mentioned in the person's own words ('dentist at 2 PM',
    'by noon'), or None."""
    m = _TIME.search(text or "")
    return m.group(0).strip() if m else None


def check_reminder(rem):
    """Concise title, details in notes; no specific times on routine daily
    tasks; a timed alert only when a time was mentioned; an urgent alarm only for
    a genuinely time-critical trigger."""
    p = []
    title = rem.get("title", "")
    if len(title) > TITLE_MAX or "\n" in title:
        p.append("title is not concise (max %d chars, one line); put details in the notes" % TITLE_MAX)
    if rem.get("routine") and (rem.get("due_time") or rem.get("alarm")):
        p.append("routine daily task has a specific time or alarm; just being on the list is enough")
    if rem.get("alarm") == "timed" and not infer_time(rem.get("source_text") or title):
        p.append("timed alert but no time was mentioned")
    if rem.get("alarm") == "urgent" and not rem.get("time_critical"):
        p.append("urgent alarm is only for genuinely time-critical triggers")
    return p + check_priority(rem)


# ---------------------------------------------------------------------------
# Row 7: item lifecycle and inbox
# ---------------------------------------------------------------------------
TODAY_LISTS = ("Focus", "Tasks")


def plan_lifecycle(item, action):
    """The one operation for an item: completed is marked done and never
    deleted; dropped is deleted and never marked complete; deferred moves from
    Focus or Tasks to Upcoming (not just a new date)."""
    if action == "done":
        return {"op": "mark_done", "id": item["id"]}
    if action == "dropped":
        return {"op": "delete", "id": item["id"]}
    if action == "deferred":
        if item.get("list") not in TODAY_LISTS:
            raise ValueError("only Focus or Tasks items are deferred to Upcoming")
        return {"op": "move", "id": item["id"], "to": "Upcoming"}
    raise ValueError("action must be done, dropped or deferred, got %r" % (action,))


def check_op(op, item):
    """Refuses the two operations that pollute the accomplishment signal."""
    if op["op"] == "delete" and item.get("done"):
        return ["a completed item must never be deleted"]
    if op["op"] == "mark_done" and item.get("dropped"):
        return ["a dropped item must never be marked complete"]
    return []


def flag_stale(items, today):
    """Items left over from previous days: ask carry forward, reschedule or drop."""
    t = _d(today)
    return [{"id": i["id"], "ask": "carry forward, reschedule, or drop?"} for i in items
            if i.get("list") in TODAY_LISTS and i.get("due") and _d(i["due"]) < t and not i.get("done")]


def check_today_only(items, today):
    """Focus and Tasks are strictly for today. Tomorrow's items belong in Upcoming."""
    t = _d(today)
    return ["'%s' is due %s: it belongs in Upcoming" % (i.get("title", i["id"]), _d(i["due"]).isoformat())
            for i in items if i.get("list") in TODAY_LISTS and i.get("due") and _d(i["due"]) > t]


def triage_inbox(inbox, routes):
    """The Inbox must be empty after every triage: every item goes somewhere.
    Returns what was routed and anything left behind, which is a failure."""
    ok_routes = ("upcoming", "focus", "tasks", "processed")
    routed = {r: [] for r in ok_routes}
    left = []
    for i in inbox:
        r = routes.get(i["id"])
        if r in routed:
            routed[r].append(i["id"])
        else:
            left.append(i["id"])
    return {"routed": routed, "left": left, "clean": not left}


# ---------------------------------------------------------------------------
# Row 6: session flows
# ---------------------------------------------------------------------------
def data_load(weight, uses_calendar=True, session="Morning Kickstart"):
    """The reads issued together at the start of a session, from the lists the
    weight has. Evening adds Upcoming and the calendar."""
    lists = lists_for(weight)["lists"]
    reads = ["incomplete items due today or earlier (one scan, all lists)", "completed items since the last review (one scan, all lists)"]
    if "Context" in lists:
        reads.insert(1, "Context entries")
    if "Inbox" in lists:
        reads.insert(2 if "Context" in lists else 1, "Inbox")
    if session == "Evening Check-in":
        if "Upcoming" in lists:
            reads.append("Upcoming")
        if uses_calendar:
            reads.append("calendar: tomorrow plus the next few days")
    return reads


def build_flows(weight, uses_calendar=True):
    """Session flows adapted to the system weight. A step that needs a list the
    weight does not have is left out."""
    L = lists_for(weight)["lists"]
    up, ctx, inbox, learn = "Upcoming" in L, "Context" in L, "Inbox" in L, "Learn" in L
    ev = ["Review today's completions: all done means acknowledge the clean sweep; some done means ask about the rest (carry forward, reschedule, or drop); none means ask what got done.",
          "Mark completed items done. Dropped tasks are deleted, never marked complete."]
    if up:
        ev += ["Pull any newly triaged Upcoming items into tomorrow's lists if relevant.",
               "Full Upcoming triage: show every item due tomorrow and ask which go on the list, which get pushed, and which get dropped. Never silently filter Upcoming items to keep the day manageable."]
    if uses_calendar:
        ev.append("Calendar check: review tomorrow and the next few days, plan around appointments, and write a CALENDAR: entry to Context." if ctx
                  else "Calendar check: review tomorrow and the next few days and plan around appointments.")
    ev.append("Pick 1-2 project tasks for tomorrow alongside the daily baseline. Make them specific.")
    if ctx:
        ev.append("Forced scan: read every NOTE: entry in Context. For each that says to surface it during evening planning, offer it as a yes or no.")
    ev += ["Create tomorrow's plan in Focus and Tasks and apply the priority system.",
           "Update Context with anything that changed and write SESSION: Completions reviewed through <ISO timestamp>."
           if ctx else "Note where things stand so the next session starts informed.",
           "Sundays only: weekly review. Summarise the week, then a project-by-project status. Do not repeat the %s." % (
               "Upcoming review" if up else "evening review")]
    mo = ["Reference the plan built last night."]
    if uses_calendar and ctx:
        mo.append("Calendar check from the cached CALENDAR: entry in Context. Do not make a separate calendar call.")
    if inbox or up:
        mo.append("Check whether any newly moved Upcoming items belong in today's lists.")
    if learn:
        mo.append("Learn queue: pull the top item into today's Tasks. One per day.")
    mo += ["Confirm the plan or adjust it for how the day feels.",
           "Name the single first action. This is the most important output of the kickstart.",
           "Write SESSION: Morning kickstart completed <date> and SESSION: Completions reviewed through <ISO timestamp>." if ctx
           else "Note that the kickstart happened today."]
    flows = {"Evening Check-in": ev, "Morning Kickstart": mo}
    if weight != "light":
        flows["Mid-Session Stuck Point"] = ["Hit a wall on the current task."] + low_energy_fallback()["when_stuck"]
        flows["Task Transition"] = ["Acknowledge what was completed and mark it done.",
                                    "Surface the one next action: the next Focus or Tasks item, or the next step in the project.",
                                    "Add it to Focus or Tasks immediately so it is visible.",
                                    "If a milestone (not a subtask) was completed, prompt a quick Context update.",
                                    "Update SESSION: Completions reviewed through <ISO timestamp>."]
        flows["End of Work Session"] = ["Capture what was accomplished.", "Mark completed Focus and Tasks items done.",
                                        "Update Context: where things left off, the specific next step for anything in progress, and any state changes.",
                                        "Update the LAST UPDATED entry."]
    return flows


IMMEDIATE_WRITES = ("Before presenting anything: mark this session's check-in reminder complete, found by title, never by a stored id.",
                    "Apply active SKILL UPDATE patches as temporary amendments to the session flow.")


def _flows_md(weight, uses_calendar):
    out = ["# Session Flows", "", "## Data load (automatic)", "Issue all reads together. Do not ask permission to read the lists."]
    for s in ("Morning Kickstart", "Evening Check-in"):
        out += ["", "%s:" % s] + ["- " + r for r in data_load(weight, uses_calendar, s)]
    out += ["", "If any critical read fails: retry once, then stop and say what is missing. A wrong plan is worse than no plan.",
            "", "## Immediate writes"] + ["- " + w for w in IMMEDIATE_WRITES]
    for name, steps in build_flows(weight, uses_calendar).items():
        out += ["", "## " + name] + ["%d. %s" % (i, s) for i, s in enumerate(steps, 1)]
    return out


def _uses_calendar(profile):
    """Calendar steps appear only if the person asked for the calendar: the
    source says not to add features that were not discussed. An explicit
    uses_calendar overrides."""
    return profile["uses_calendar"] if "uses_calendar" in profile else "calendar sync" in profile.get("features", [])


def generate_full_skill(profile):
    """#103's generated skill plus the mature-system sections: session flows,
    context format, check-in system and Notes for Claude."""
    base = generate_skill(profile)
    w = system_weight(profile["autopsies"], profile["maintained_before"])["weight"]
    cal = _uses_calendar(profile)
    head, _, tail = base.partition("\n## Context\n")
    extra = _flows_md(w, cal)
    extra += ["", "## Context format"] + ["- `%s`" % p for p in ("LAST UPDATED: <date and time>", "PROJECT: <name> - <status>. Next step: <action>.",
                                                              "NOTE: <anything worth carrying forward>", "CALENDAR: <tomorrow's schedule, cached from the evening check-in>",
                                                              "SESSION: <session type and date>", "SESSION: Completions reviewed through <ISO timestamp>",
                                                              "SKILL UPDATE: <pending changes to fold into this file>")]
    ck = CHECKINS
    extra += ["", "## Check-in system",
              "- Morning check-in: alert at %s, target %s." % (ck["Morning Kickstart"]["alert"], ck["Morning Kickstart"]["target"]),
              "- Evening planning: alert at %s, target %s." % (ck["Evening Check-in"]["alert"], ck["Evening Check-in"]["target"]),
              "- Both reminders are marked complete in Immediate writes, found by title.",
              "- If a full day passes with no check-in, acknowledge the gap gently and pick up where things left off. No guilt.",
              "", "## Notes for Claude"]
    extra += ["- Past-system pattern: %s. %s" % (a["pattern"], a["response"]) for a in profile["autopsies"]] or ["- No past-system pattern named yet."]
    extra += ["- SKILL UPDATE rule: fold pending notes into this file in a session, and clear the SKILL UPDATE notes in the same conversation as the rewrite.",
              "- Conversation always wins over stale Context notes: update Context to match, and flag only a glaring contradiction.",
              "- Generated from the EF Skill System by Ian Hunter (DoxxedDoxie), CC BY 4.0."]
    text = head + "\n" + "\n".join(extra) + "\n\n## Context\n" + tail
    return apply_names(text, profile["names"])


EXAMPLE_FULL_PROFILE = dict(EXAMPLE_PROFILE, autopsies=classify_autopsy("I stopped checking it"),
                            features=["study planning", "calendar sync"], uses_calendar=True)
EXAMPLE_FULL_PATH = os.path.join("examples", "worked-example-full", "SKILL.md")


def example_drift(root):
    path = os.path.join(root, EXAMPLE_FULL_PATH)
    if not os.path.isfile(path):
        return "missing"
    return None if open(path, encoding="utf-8").read() == generate_full_skill(EXAMPLE_FULL_PROFILE) else "drift"


# ---------------------------------------------------------------------------
# Row 11: generation checklist
# ---------------------------------------------------------------------------
def _without_format_block(text):
    """The Context format block defines prefixes (the source requires CALENDAR:
    always). That is a format definition, not a calendar feature, so the
    unrequested-feature scan skips it."""
    return re.sub(r"## Context format\n.*?(?=\n## )", "", text, flags=re.S)


def check_generated_skill(text, profile):
    """The 16 source checks. Code can test 12; 4 need a human or the person's own
    tools and are reported as 'not checked', never as passed."""
    w = system_weight(profile["autopsies"], profile["maintained_before"])["weight"]
    have = lists_for(w)["lists"]
    others = {x for ww in ("light", "standard", "heavy") for x in lists_for(ww)["lists"]} - set(have)
    lists_sec = re.search(r"## Lists\n(.*?)\n\n", text, re.S)
    present = set(re.findall(r"^- (.+)$", lists_sec.group(1), re.M)) if lists_sec else set()
    out = []

    def add(name, ok, note=""):
        out.append({"check": name, "status": "not checked" if ok is None else ("pass" if ok else "fail"), "note": note})

    add("no placeholders left", not re.search(r"\[[A-Z][A-Z_]{2,}\]", text), "an unfilled [PLACEHOLDER] remains")
    add("principles reflect what was accepted or rejected, with reasoning",
        all(o["principle"] in text.lower() and o["reason"] in text for o in profile["opt_outs"]), "an opt-out or its reason is missing")
    add("lists match the system weight", present == set(have) and not (present & others), "lists %s vs expected %s" % (sorted(present), have))
    add("session flows are inline", "references/" not in text and not re.search(r"see (the )?(file|references)", text, re.I), "flows point to another file")
    add("flows reference the correct tool access pattern (direct vs manual)", None, "needs the person's tools")
    add("Immediate writes section is present", "## Immediate writes" in text and "SKILL UPDATE patches" in text and "check-in reminder" in text)
    add("context format has prefixes relevant to their life", None, "a human judges relevance")
    add("SESSION: and CALENDAR: prefixes are in the context format", "`SESSION:" in text and "`CALENDAR:" in text)
    add("Notes for Claude holds the interview insights", "## Notes for Claude" in text and all(a["pattern"] in text for a in profile["autopsies"]))
    add("timing in the flows matches their schedule", None, "needs the person's real schedule")
    add("SKILL UPDATE loop has the clear-in-the-same-conversation rule", "same conversation" in text and "SKILL UPDATE" in text)
    add("uses their own language", not check_generic_names(text, profile["names"]), "a generic label remains")
    add("no features that were not discussed", not check_unrequested(_without_format_block(text), profile["features"]), "an unrequested feature appears")
    add("data load matches the tool's API", None, "needs the tool's real capabilities")
    add("evening check-in has the full Upcoming triage",
        ("never silently filter" in text.lower()) if "Upcoming" in have else True, "no 'never silently filter' rule")
    add("attribution line is present", "CC BY 4.0" in text and "Ian Hunter" in text)
    return out


ROW_MAP = {1: "resolve_conflicts", 2: "calendar_entry", 3: "load_sources", 4: "due_slips", 5: "detect_session",
           6: "build_flows", 7: "plan_lifecycle", 8: "check_reminder", 9: "validate_context_entry",
           10: "reminder_to_complete", 11: "check_generated_skill"}


# ---------------------------------------------------------------------------
# Self-test and CLI
# ---------------------------------------------------------------------------
def _raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def run_self_test():
    import tempfile
    import shutil
    results, skipped = [], []

    def check(name, cond):
        results.append((name, bool(cond)))

    D = datetime.datetime
    check("row map covers rows 1-11 with callables", sorted(ROW_MAP) == list(range(1, 12)) and all(callable(globals()[v]) for v in ROW_MAP.values()))

    # 1
    r = resolve_conflicts({"project": "Zendesk migration is in planning", "gym": "Mondays"}, {"project": "Zendesk migration is live", "gym": "Tuesdays", "bins": "Thursday"})
    check("1 conversation wins: stale values are replaced, new facts added, untouched ones kept",
          r["context"] == {"project": "Zendesk migration is live", "gym": "Tuesdays", "bins": "Thursday"} and sorted(r["updated"]) == ["bins", "gym", "project"])
    check("1 an ordinary change is updated silently, not flagged", r["flagged"] == [])
    g = resolve_conflicts({"plan": "ship the beta this week"}, {"plan": "abandon the project entirely"})
    check("1 a glaring contradiction is flagged, and the entry is still updated",
          g["flagged"] == [{"key": "plan", "was": "ship the beta this week", "now": "abandon the project entirely"}] and g["context"]["plan"] == "abandon the project entirely")
    check("1 an unchanged value is not an update; the input is not modified",
          resolve_conflicts({"a": "x"}, {"a": "x"})["updated"] == [] and (lambda c: (resolve_conflicts(c, {"a": "y"}), c)[1])({"a": "x"}) == {"a": "x"})
    check("1 short values are never 'glaring'", resolve_conflicts({"a": "yes"}, {"a": "no"})["flagged"] == [])

    # 2
    check("2 only the evening check-in reads the calendar",
          [may_read_calendar(s) for s in SESSION_TYPES] == [False, False, False, True, False])
    evs = [{"title": "Dentist", "start": "2026-12-27T14:00", "location": "Clinic"}, {"title": "Review", "start": "2026-12-27T09:30"},
           {"title": "Today thing", "start": "2026-12-26T18:00"}, {"title": "Far", "start": "2027-01-10T10:00"},
           {"title": "Day 4", "start": "2026-12-30T10:00"}, {"title": "Day 5", "start": "2026-12-31T10:00"}]
    ce = calendar_entry(evs, "2026-12-26")
    check("2 the CALENDAR entry covers tomorrow and the next days in time order, with location, and leaves out today and far dates",
          ce == "CALENDAR: 2026-12-27 09:30 Review; 2026-12-27 14:00 Dentist (Clinic); 2026-12-30 10:00 Day 4"
          and "Today thing" not in ce and "Far" not in ce and "Day 5" not in ce)
    check("2 an empty window says so", calendar_entry([], "2026-12-26").startswith("CALENDAR: nothing scheduled"))
    check("2 appointments, meetings and hard deadlines go on the calendar; routine and self-directed work does not",
          should_add_to_calendar({"kind": "appointment", "date": "2026-12-27"})["add"]
          and should_add_to_calendar({"kind": "deadline", "date": "2026-12-27"})["add"]
          and not should_add_to_calendar({"kind": "meeting", "date": "2026-12-27", "routine": True})["add"]
          and not should_add_to_calendar({"kind": "task", "date": "2026-12-27"})["add"]
          and not should_add_to_calendar({"kind": "appointment"})["add"])
    sa = should_add_to_calendar({"kind": "appointment", "date": "x", "location": "Clinic", "needs_travel": True})
    check("2 location is kept when known; travel and prep get an alert",
          sa["include_location"] and sa["alert"] == "travel" and should_add_to_calendar({"kind": "meeting", "date": "x", "needs_prep": True})["alert"] == "prep"
          and should_add_to_calendar({"kind": "meeting", "date": "x"})["alert"] is None and not should_add_to_calendar({"kind": "meeting", "date": "x"})["include_location"])
    ov = overlaps([{"title": "Write", "start": "2026-12-27T13:00", "end": "2026-12-27T15:00"}, {"title": "Walk", "start": "2026-12-27T15:00", "end": "2026-12-27T16:00"}],
                  [{"title": "Dentist", "start": "2026-12-27T14:00", "end": "2026-12-27T15:00"}])
    check("2 a task inside an appointment window is caught; one that only touches it is not", ov == [{"task": "Write", "event": "Dentist"}])

    # 3
    calls = {"a": 0, "b": 0}

    def flaky():
        calls["a"] += 1
        if calls["a"] == 1:
            raise RuntimeError("blip")
        return [1]

    def dead():
        calls["b"] += 1
        raise RuntimeError("down")
    ok = load_sources({"lists": flaky})
    check("3 a transient failure is retried once and the load succeeds", ok["ok"] and calls["a"] == 2 and ok["data"] == {"lists": [1]})
    bad = load_sources({"lists": lambda: [1], "calendar": dead})
    check("3 a second failure stops the load: exactly two attempts, nothing partial returned",
          not bad["ok"] and calls["b"] == 2 and bad["data"] == {} and bad["missing"] == ["calendar"])
    check("3 the message says what is missing, refuses to plan from incomplete data and asks how to proceed",
          "calendar" in bad["message"] and "stopping" in bad["message"] and "incomplete data" in bad["message"] and bad["message"].endswith("?"))
    check("3 every missing source is named", load_sources({"a": dead, "b": dead})["missing"] == ["a", "b"])
    check("3 once access is restored, Context is noted as possibly stale", "Context may need updating" in restore_note())

    # 4
    slips = [{"title": "Daily meds", "cadence": "daily", "last_done": "2020-01-01"},
             {"title": "Bins", "cadence": "weekly", "last_done": "2026-12-18"},
             {"title": "Water plants", "cadence": "weekly", "last_done": "2026-12-22"},
             {"title": "Deep clean", "cadence": "monthly", "last_done": "2026-11-20", "rotation": ["couch", "rug", "bathroom"], "last_item": "couch"}]
    sun = "2026-12-27"
    check("4 daily routine tasks are never tracked",
          all("Daily meds" not in s["title"] for s in due_slips(slips, sun, "Evening Check-in")))
    check("4 only the evening check-in surfaces them", due_slips(slips, sun, "Morning Kickstart") == [] and due_slips(slips, sun, "Task Transition") == [])
    ds = due_slips(slips, sun, "Evening Check-in")
    check("4 a weekly chore comes up after 7 days, not before; a monthly rotation on Sunday offers the next item",
          [s["title"] for s in ds] == ["Bins", "Deep clean: rug"] and ds[0]["days_since"] == 9)
    check("4 a monthly job is held back on a weekday and when it has not been long enough",
          [s["title"] for s in due_slips(slips, "2026-12-28", "Evening Check-in")] == ["Bins"]
          and all("Deep clean" not in s["title"] for s in due_slips([dict(slips[3], last_done="2026-12-20")], sun, "Evening Check-in")))
    check("4 something never done is surfaced; the rotation wraps round",
          due_slips([{"title": "X", "cadence": "weekly"}], sun, "Evening Check-in")[0]["days_since"] is None
          and due_slips([dict(slips[3], last_item="bathroom")], sun, "Evening Check-in")[0]["title"] == "Deep clean: couch")

    # 5
    def sess(now, entries=(), say="", rem=None):
        return detect_session(now, entries, say, rem)
    k = ["SESSION: Morning kickstart completed 2026-12-26"]
    check("5 the first check-in of the day is the morning kickstart", sess(D(2026, 12, 26, 9, 0))["type"] == "Morning Kickstart")
    check("5 after a kickstart, stuck and finished-a-task cues pick the other two",
          sess(D(2026, 12, 26, 11), k, "I'm stuck")["type"] == "Mid-Session Stuck Point"
          and sess(D(2026, 12, 26, 11), k, "just finished the report, keep going")["type"] == "Task Transition")
    check("5 after 6 PM or an evening phrase it is the evening check-in; the clock alone is enough",
          sess(D(2026, 12, 26, 19), k)["type"] == "Evening Check-in" and sess(D(2026, 12, 26, 10), k, "let's plan tomorrow")["type"] == "Evening Check-in"
          and sess(D(2026, 12, 26, 18, 0), k)["type"] != "Evening Check-in" and sess(D(2026, 12, 26, 18, 1), k)["type"] == "Evening Check-in")
    check("5 an end-of-work phrase wins, even in the evening",
          sess(D(2026, 12, 26, 19), k, "wrapping up now")["type"] == "End of Work Session" and sess(D(2026, 12, 26, 15), k, "done for the day")["type"] == "End of Work Session")
    check("5 a first check-in after 6 PM is evening, not morning (the source table overlaps; this is my order)", sess(D(2026, 12, 26, 20))["type"] == "Evening Check-in")
    check("5 yesterday's kickstart does not count as today's", sess(D(2026, 12, 26, 9), ["SESSION: Morning kickstart completed 2026-12-25"])["type"] == "Morning Kickstart")
    check("5 the secondary signal: a reminder already due tomorrow means the kickstart happened",
          sess(D(2026, 12, 26, 11), (), "I'm stuck", "2026-12-27")["type"] == "Mid-Session Stuck Point")
    amb = sess(D(2026, 12, 26, 11), k, "hello")
    check("5 ambiguous means ask, and never guess", amb["type"] is None and amb["ask"] == "What kind of check-in is this?")

    # 9 / 10 context, priority
    check("9 every Context prefix validates when well formed",
          all(validate_context_entry(x) == [] for x in ("LAST UPDATED: 2026-12-26 20:10", "PROJECT: Website - redesign in progress. Next step: send mockups.",
                                                        "NOTE: surface bins during evening planning", "CALENDAR: 2026-12-27 14:00 Dentist",
                                                        "SESSION: Morning kickstart completed 2026-12-26", "SESSION: Completions reviewed through 2026-12-26T20:10:00",
                                                        "SKILL UPDATE: surface chores")))
    check("9 an unknown prefix, an empty entry and malformed structured entries are caught",
          "no known prefix" in validate_context_entry("TODO: x")[0] and "nothing after" in validate_context_entry("NOTE:")[0]
          and validate_context_entry("LAST UPDATED: yesterday") and "Next step" in validate_context_entry("PROJECT: Website - going well")[0]
          and validate_context_entry("PROJECT: Website - going well. Next step: send mockups.") == []
          and validate_context_entry("PROJECT: Website going well")
          and validate_context_entry("SESSION: something happened"))
    ent = ["LAST UPDATED: 2026-12-26 09:00", "SESSION: Completions reviewed through 2026-12-26T12:00:00"]
    done = [{"id": 1, "completed_at": "2026-12-26T11:00:00"}, {"id": 2, "completed_at": "2026-12-26T12:00:00"}, {"id": 3, "completed_at": "2026-12-26T13:00:00"}]
    check("9 only completions after the reviewed-through time are presented again",
          [c["id"] for c in completions_since(ent, done, "2026-12-26T14:00")] == [3])
    check("9 without that entry the LAST UPDATED time is used, then the start of today",
          [c["id"] for c in completions_since(ent[:1], done, "2026-12-26T14:00")] == [1, 2, 3]
          and [c["id"] for c in completions_since([], done + [{"id": 0, "completed_at": "2026-12-25T23:00:00"}], "2026-12-26T14:00")] == [1, 2, 3])
    check("9 priority: due date plus alarm is hard, a star is important, nothing is normal",
          priority_of({"due": "2026-12-26", "alarm": "timed", "title": "x"}) == "hard" and priority_of({"title": STAR + "x"}) == "important"
          and priority_of({"title": "x"}) == "normal" and priority_of({"due": "2026-12-26", "title": "x"}) == "normal"
          and priority_of({"alarm": "timed", "title": "x"}) == "normal")
    check("9 starring is reversible and never doubled",
          mark_title("Call Sam", "important") == STAR + "Call Sam" and mark_title(STAR + "Call Sam", "important") == STAR + "Call Sam"
          and mark_title(STAR + "Call Sam", "normal") == "Call Sam")
    check("9 a starred item with an alarm, and an alarm with no due date, are contradictions",
          check_priority({"title": STAR + "x", "alarm": "timed", "due": "d"}) != [] and check_priority({"title": "x", "alarm": "timed"}) != []
          and check_priority({"title": STAR + "x"}) == [])

    # 10
    rems = [{"id": "old", "title": "Evening planning", "done": True, "due": "2026-12-25T20:45"},
            {"id": "new", "title": "evening planning", "done": False, "due": "2026-12-26T20:45"},
            {"id": "m", "title": "Morning check-in", "done": False, "due": "2026-12-26T10:30"}]
    check("10 the reminder is found by title and the open instance is chosen, never a stale id",
          reminder_to_complete("Evening Check-in", rems) == "new" and reminder_to_complete("Morning Kickstart", rems) == "m")
    check("10 sessions without a check-in reminder, and no open reminder, give nothing",
          reminder_to_complete("Task Transition", rems) is None and reminder_to_complete("Evening Check-in", rems[:1]) is None)
    check("10 the two check-ins have the source's alert and target times",
          CHECKINS["Morning Kickstart"]["alert"] == "10:30" and CHECKINS["Morning Kickstart"]["target"] == "09:00"
          and CHECKINS["Evening Check-in"]["alert"] == "20:45" and CHECKINS["Evening Check-in"]["target"] == "20:00")
    gm = gap_message("2026-12-23", "2026-12-26")
    check("10 a full day missed gets a gentle note with no shame words; yesterday's check-in gets none",
          gm and find_banned(gm) == [] and "pick up where things left off" in gm and gap_message("2026-12-25", "2026-12-26") is None
          and gap_message("2026-12-26", "2026-12-26") is None and gap_message("2026-12-24", "2026-12-26") is not None)

    # 8
    check("8 infer_time reads 'at 2 PM', 'by noon', 'at 17:30' and ignores plain words",
          infer_time("dentist at 2 PM") and infer_time("order pizza by noon") and infer_time("start rice at 5:30 pm") and infer_time("at 17:30")
          and infer_time("buy milk") is None and infer_time("room 12 upstairs") is None)
    check("8 a clean reminder passes", check_reminder({"title": "Call the dentist", "notes": "ask about the crown"}) == [])
    check("8 a long or multi-line title is caught", check_reminder({"title": "x" * 61}) != [] and check_reminder({"title": "a\nb"}) != []
          and check_reminder({"title": "x" * 60}) == [])
    check("8 routine daily tasks must carry no time or alarm",
          check_reminder({"title": "Take vitamins", "routine": True, "due_time": "08:00"}) != []
          and check_reminder({"title": "Take vitamins", "routine": True}) == [])
    check("8 a timed alert needs a time in the person's words",
          check_reminder({"title": "Dentist", "alarm": "timed", "source_text": "dentist at 2 PM", "due": "d"}) == []
          and any("no time was mentioned" in p for p in check_reminder({"title": "Dentist", "alarm": "timed", "source_text": "dentist soon", "due": "d"})))
    check("8 an urgent alarm needs a time-critical trigger",
          any("time-critical" in p for p in check_reminder({"title": "Order pizza", "alarm": "urgent", "due": "d"}))
          and check_reminder({"title": "Order pizza", "alarm": "urgent", "time_critical": True, "due": "d"}) == [])

    # 7
    it = {"id": "t1", "list": "Focus", "title": "Write report"}
    check("7 completed is marked done, dropped is deleted, deferred moves to Upcoming",
          plan_lifecycle(it, "done")["op"] == "mark_done" and plan_lifecycle(it, "dropped")["op"] == "delete"
          and plan_lifecycle(it, "deferred") == {"op": "move", "id": "t1", "to": "Upcoming"})
    check("7 only Focus and Tasks items can be deferred; an unknown action is refused",
          _raises(lambda: plan_lifecycle({"id": "x", "list": "Inbox"}, "deferred")) and _raises(lambda: plan_lifecycle(it, "later")))
    check("7 deleting a completed item and completing a dropped one are refused",
          check_op({"op": "delete"}, {"done": True}) != [] and check_op({"op": "mark_done"}, {"dropped": True}) != []
          and check_op({"op": "delete"}, {"dropped": True}) == [] and check_op({"op": "mark_done"}, {"done": False}) == [])
    check("7 it agrees with #100: done is completed, dropped is deleted",
          resolve_outcomes([{"id": "a"}, {"id": "b"}], {"a": "done", "b": "dropped"}, "2026-12-26")["deleted"] == ["b"])
    items = [{"id": "o", "list": "Focus", "due": "2026-12-24", "title": "Old"}, {"id": "t", "list": "Tasks", "due": "2026-12-26", "title": "Today"},
             {"id": "m", "list": "Tasks", "due": "2026-12-27", "title": "Tomorrow"}, {"id": "u", "list": "Upcoming", "due": "2026-12-25", "title": "Up"},
             {"id": "d", "list": "Focus", "due": "2026-12-24", "done": True, "title": "Done"}]
    check("7 yesterday's leftovers are flagged with the three choices; Upcoming and finished items are not",
          flag_stale(items, "2026-12-26") == [{"id": "o", "ask": "carry forward, reschedule, or drop?"}])
    check("7 Focus and Tasks are today only: tomorrow's item is reported",
          check_today_only(items, "2026-12-26") == ["'Tomorrow' is due 2026-12-27: it belongs in Upcoming"])
    tri = triage_inbox([{"id": "1"}, {"id": "2"}, {"id": "3"}], {"1": "upcoming", "2": "processed", "3": "later"})
    check("7 the Inbox is only clean when every item went somewhere real",
          tri["left"] == ["3"] and not tri["clean"] and triage_inbox([{"id": "1"}], {"1": "focus"})["clean"] and triage_inbox([], {})["clean"])

    # 6
    fl = build_flows("standard")
    check("6 standard: evening has the full Upcoming triage with the never-filter rule; five flows exist",
          set(fl) == {"Evening Check-in", "Morning Kickstart", "Mid-Session Stuck Point", "Task Transition", "End of Work Session"}
          and any("Never silently filter" in s for s in fl["Evening Check-in"]) and len(fl["Evening Check-in"]) == 10)
    check("6 light: only evening and morning, and no Upcoming or Context steps",
          set(build_flows("light")) == {"Evening Check-in", "Morning Kickstart"}
          and not any("Upcoming" in s or "Context" in s for s in build_flows("light")["Evening Check-in"]))
    check("6 the Learn queue appears only for the heavy weight", any("Learn queue" in s for s in build_flows("heavy")["Morning Kickstart"])
          and not any("Learn queue" in s for s in build_flows("standard")["Morning Kickstart"]))
    check("6 no calendar: no calendar steps anywhere", not any("alendar" in s for v in build_flows("standard", False).values() for s in v))
    check("6 the morning flow reads the cached CALENDAR entry and never calls the calendar",
          any("cached CALENDAR" in s and "Do not make a separate calendar call" in s for s in fl["Morning Kickstart"]))
    check("6 the stuck flow is the one #103 ships", fl["Mid-Session Stuck Point"][1:] == low_energy_fallback()["when_stuck"])
    check("6 data load: non-evening reads are 4 for standard, evening adds Upcoming and the calendar (6)",
          len(data_load("standard", True, "Morning Kickstart")) == 4 and len(data_load("standard", True, "Evening Check-in")) == 6
          and len(data_load("standard", False, "Evening Check-in")) == 5)
    check("6 light reads two scans only", len(data_load("light", True, "Morning Kickstart")) == 2)
    full = generate_full_skill(EXAMPLE_FULL_PROFILE)
    check("6 the full skill is deterministic and has flows, context format, check-ins and Notes for Claude",
          full == generate_full_skill(EXAMPLE_FULL_PROFILE) and all(h in full for h in ("# Session Flows", "## Immediate writes", "## Context format", "## Check-in system", "## Notes for Claude")))
    check("6 the full skill carries the Immediate writes rules in full",
          "- Before presenting anything: mark this session's check-in reminder complete, found by title" in full
          and "- Apply active SKILL UPDATE patches" in full)
    check("6 the full skill keeps #103's SKILL UPDATE entry at the end and no em-dash", full.rstrip().endswith("- SKILL UPDATE: (empty)") and "\u2014" not in full)

    # 11
    cl = check_generated_skill(full, EXAMPLE_FULL_PROFILE)
    st = {c["check"]: c["status"] for c in cl}
    check("11 there are 16 checks: 12 pass on a good skill and 4 are reported as not checked, none as passed",
          len(cl) == 16 and sum(s == "pass" for s in st.values()) == 12 and sum(s == "not checked" for s in st.values()) == 4 and "fail" not in st.values())
    check("11 the four that need a human are the ones named", {c["check"] for c in cl if c["status"] == "not checked"} ==
          {"flows reference the correct tool access pattern (direct vs manual)", "context format has prefixes relevant to their life",
           "timing in the flows matches their schedule", "data load matches the tool's API"})

    def failing(text, prof=EXAMPLE_FULL_PROFILE):
        return {c["check"] for c in check_generated_skill(text, prof) if c["status"] == "fail"}
    check("11 an unfilled placeholder fails", "no placeholders left" in failing(full + "\n[PERSON_NAME]"))
    check("11 a missing opt-out reason fails", "principles reflect what was accepted or rejected, with reasoning" in failing(full.replace("it feels patronising", "")))
    check("11 a list that does not match the weight fails", "lists match the system weight" in failing(full.replace("- Upcoming\n", "- Upcoming\n- Ideas\n", 1)))
    check("11 flows pointing to another file fail", "session flows are inline" in failing(full + "\nsee references/flows.md"))
    check("11 missing Immediate writes fails", "Immediate writes section is present" in failing(full.replace("## Immediate writes", "## Other")))
    check("11 missing SESSION or CALENDAR prefixes fail", "SESSION: and CALENDAR: prefixes are in the context format" in failing(full.replace("`CALENDAR:", "`CAL:")))
    check("11 Notes for Claude without the autopsy fails", "Notes for Claude holds the interview insights" in failing(full.replace("stopped checking", "xxx")))
    check("11 a dropped same-conversation rule fails", "SKILL UPDATE loop has the clear-in-the-same-conversation rule" in failing(full.replace("same conversation", "later")))
    check("11 a generic label fails when the person has their own word",
          "uses their own language" in failing(full + "\nYour primary project.", EXAMPLE_FULL_PROFILE))
    check("11 an unrequested feature fails", "no features that were not discussed" in failing(full + "\nplant care reminders"))
    check("11 no never-silently-filter rule fails for a weight with Upcoming", "evening check-in has the full Upcoming triage" in failing(full.replace("Never silently filter", "Filter")))
    check("11 a missing attribution fails", "attribution line is present" in failing(full.replace("CC BY 4.0", "")))
    light = dict(EXAMPLE_FULL_PROFILE, autopsies=classify_autopsy("too much maintenance"))
    lt = generate_full_skill(light)
    check("11 a light-weight skill passes too, and its Upcoming rule is not demanded", failing(lt, light) == set() and "Upcoming" not in lt.split("## Notes for Claude")[0].split("## Lists")[1].split("## Sessions")[0])
    nocal = dict(EXAMPLE_FULL_PROFILE, features=["study planning"])
    nocal.pop("uses_calendar")
    nt = generate_full_skill(nocal)
    check("11 a person who never asked for the calendar gets none, and the checklist still passes",
          not _uses_calendar(nocal) and "alendar check" not in nt and "calendar:" not in nt.lower().replace("`calendar:", "") and failing(nt, nocal) == set())

    here = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else "."
    root = os.path.abspath(os.path.join(here, "..", ".."))
    if os.path.isdir(os.path.join(root, "examples")):
        check("11 the shipped full example matches the code (no drift)", example_drift(root) is None)
    else:
        skipped.append("shipped full example (no examples/ folder)")
    tmp = tempfile.mkdtemp()
    try:
        a = example_drift(tmp)
        os.makedirs(os.path.dirname(os.path.join(tmp, EXAMPLE_FULL_PATH)))
        with open(os.path.join(tmp, EXAMPLE_FULL_PATH), "w", encoding="utf-8") as fh:
            fh.write("old")
        b = example_drift(tmp)
        with open(os.path.join(tmp, EXAMPLE_FULL_PATH), "w", encoding="utf-8") as fh:
            fh.write(full)
        c = example_drift(tmp)
        check("11 drift check: missing, then drift, then clean", (a, b, c) == ("missing", "drift", None))
    finally:
        shutil.rmtree(tmp)

    mine = open(__file__, encoding="utf-8").read() if "__file__" in globals() else ""
    check("no literal em-dash character in this module (the context parser accepts one by escape only)", mine.count("\u2014") == 0)

    failed = [n for n, ok_ in results if not ok_]
    for n, ok_ in results:
        print(("PASS " if ok_ else "FAIL ") + n)
    for s in skipped:
        print("SKIP " + s)
    print("\nadhd_mature.py self-tests: %d passed, %d failed, %d skipped" % (len(results) - len(failed), len(failed), len(skipped)))
    return not failed


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="ADHD mature-system features (writes only with --write).")
    p.add_argument("--test", action="store_true", help="run the built-in self-test")
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("session", help="detect the check-in type")
    a.add_argument("--now", required=True, help="ISO datetime")
    a.add_argument("--entry", action="append", default=[])
    a.add_argument("--say", default="")
    b = sub.add_parser("flows", help="print the session flows for a weight")
    b.add_argument("--weight", choices=("light", "standard", "heavy"), default="standard")
    c = sub.add_parser("check", help="run the generation checklist on a skill file")
    c.add_argument("--file", required=True)
    d = sub.add_parser("example", help="check or write the full worked example")
    d.add_argument("--root", default=".")
    d.add_argument("--write", action="store_true")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.test:
        return 0 if run_self_test() else 1
    if args.cmd == "session":
        print(json.dumps(detect_session(args.now, args.entry, args.say), indent=2))
        return 0
    if args.cmd == "flows":
        print("\n".join(_flows_md(args.weight, True)))
        return 0
    if args.cmd == "check":
        res = check_generated_skill(open(args.file, encoding="utf-8").read(), EXAMPLE_FULL_PROFILE)
        for r in res:
            print("%-11s %s%s" % (r["status"].upper(), r["check"], (" (%s)" % r["note"]) if r["status"] != "pass" and r["note"] else ""))
        return 1 if any(r["status"] == "fail" for r in res) else 0
    if args.cmd == "example":
        if args.write:
            path = os.path.join(args.root, EXAMPLE_FULL_PATH)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w", encoding="utf-8").write(generate_full_skill(EXAMPLE_FULL_PROFILE))
            print("wrote " + path)
            return 0
        r = example_drift(args.root)
        print(r or "example matches the code")
        return 0 if r is None else 1
    print("Use --test, session, flows, check or example.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
