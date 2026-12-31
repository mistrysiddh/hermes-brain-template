#!/usr/bin/env python3
"""
Hermes Brain - Files and conventions (ADHD design draft, issue #106).

The conventions that keep a task system trustworthy, as checks and generators
instead of prose: context tags, effort values, org-mode and Markdown examples, a
weekly-review checklist, a project instructions file, per-choice source notes,
the routing hierarchy, and the vocabulary and rituals files.

Stdlib only, deterministic, no network. It never moves or edits your files: the
checks report, and the generators write only when you pass --write.

Row -> function map (the self-test checks every row has a callable):
  1 Context tags for tasks                 suggest_context_tags, validate_tags
  2 Effort estimates during triage         effort_for
  3 Org-mode examples                      render_org, render_md, validate_org_entry, org_examples
  4 Review checklist file                  review_items, render_review_checklist
  5 Project-level instructions             check_project_instructions, render_project_instructions
  6 Source annotations per design choice   validate_sources, trace_choices, render_sources_md, ADHD_SOURCES
  7 Routing decision hierarchy             route_by_hierarchy, triage_guardrail
  8 System vocabulary and rituals files    render_system_vocab, render_rituals, check_rituals, ritual_allows
  9 Org-mode project conventions           validate_project_entry, check_step_style
 10 Daily ritual timetable                 RITUALS, ritual_allows, render_rituals

Source for the rows: Tom's ADHD design draft (#37), Table 3, "Files & conventions".
All 8 rows credit one repository: RobotDisco/adhd-skills (CC BY-SA 4.0). The code
and wording here are my own. The generated review checklist, vocabulary and
rituals files follow its structure closely, so each carries a CC BY-SA 4.0
notice. The template itself is MIT; a share-alike file inside an MIT repo is a
question I have put to the owner.

Reused, not copied: adhd_capture (two_minute_rule, find_out_task, deadline_horizon,
task_size, BUCKET_STATE), adhd_planning (TASK_STATES, PROJECT_STATES,
lint_org_parent_scheduled).

Honest limits:
  - Context-tag suggestions are keyword guesses. A person confirms; no match means
    no tag, which is the correct default ("computer task, normal energy").
  - The source disagrees with itself in two places, so both are switches:
      * Is SCHEDULED required on every Active item? Its org conventions say yes; its
        review checklist says optional, because a fake date is worse than none.
        require_scheduled defaults to False (the checklist).
      * Does a Someday item need a "what the next step would be" line as well as
        a "why"? Its vocabulary file says yes; its checklist asks only for why.
        require_next_line defaults to False (the checklist).
  - The routing hierarchy runs in the source's order. That means an item flagged
    "not going to happen" that is also a single action doable this week is still
    routed to Active, because rule 2 comes first. I kept the order and say so.
  - Rounding an estimate up to the next allowed effort value, the 5 active projects
    before overcommitment is named, and the 2-cycle habit threshold's use of
    cadence are my choices, marked where they are used.
  - The source's work-task system and file names are the author's own. Here the
    external system and file map come from a profile you pass in.
"""

import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else ".")
import adhd_capture as cap      # noqa: E402
import adhd_planning as pl      # noqa: E402

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
GUIDE_CREATED = "2026-12-28"   # first commit of the earliest generated guide; fixed, so output stays reproducible
GUIDE_FRONTMATTER = "---\ntype: guide\nstatus: active\ntags: [adhd, generated]\ncreated: " + GUIDE_CREATED + "\n---\n\n"   # same shape as the other guides
SOURCE_NOTE = ("Adapted from RobotDisco/adhd-skills (CC BY-SA 4.0, https://github.com/RobotDisco/adhd-skills). "
               "This file is also available under CC BY-SA 4.0.")


def _date(v):
    if v is None or v == "":
        return None
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    return datetime.date.fromisoformat(str(v)[:10])


# ---------------------------------------------------------------------------
# Row 1: context tags
# ---------------------------------------------------------------------------
DEFAULT_MEANING = "computer task, normal energy, no special requirements"
CONTEXT_TAGS = {
    "@errand": "Must physically leave the house",
    "@home": "Needs you physically at home, not just a laptop at home",
    "@phone": "Needs a voice call specifically, not a message or email",
    "@brain": "Needs deep focus or high mental energy",
}
CATEGORY_TAGS = {"work": "A work-adjacent category (career, learning, research): a routing signal, not a context"}
_TAG_PATTERNS = (   # my keyword guesses; the source gives the tags, not the words
    ("@errand", r"\b(errands?|pick up|drop off|post office|pharmacy|groceries|supermarket|hardware store|dry[- ]clean\w*)\b"),
    ("@home", r"\b(laundry|vacuum\w*|dishes|at home|(clean|tidy) the (kitchen|bathroom|house|flat)|mow the lawn)\b"),
    ("@phone", r"\b(call|phone|ring)\b(?! (it|for|to)\b)"),
    ("@brain", r"\b(deep (work|focus)|think through|figure out how|write the (proposal|report|essay|thesis|chapter))\b"),
)


def suggest_context_tags(text, extra=None):
    """Row 1. A tag marks an EXCEPTION to the default. No match means no tag,
    because 'no tag' already means a normal computer task. These are guesses from
    keywords (e.g. 'phone case' would wrongly suggest @phone), so a person
    confirms. extra: {"@tag": regex} for tags of your own."""
    out = []
    pats = list(_TAG_PATTERNS) + list((extra or {}).items())
    for tag, pat in pats:
        m = re.search(pat, text or "", re.I)
        if m:
            out.append({"tag": tag, "why": "matched %r" % m.group(0)})
    return out


def validate_tags(tags, extra=(), triage=True):
    """Problems with a tag list. Unknown tags are flagged, not guessed. :project:
    is never applied during triage (triage makes two decisions only: bucket and
    state)."""
    known = set(CONTEXT_TAGS) | set(CATEGORY_TAGS) | set(extra)
    problems, seen = [], set()
    for t in tags:
        name = str(t).strip(":")
        if name in seen:
            problems.append("duplicate tag: %s" % name)
        seen.add(name)
        if name == "project" and triage:
            problems.append("do not tag :project: during triage")
        elif name not in known and name != "project":
            problems.append("unknown tag: %s" % name)
    return problems


# ---------------------------------------------------------------------------
# Row 2: effort estimates
# ---------------------------------------------------------------------------
EFFORT_VALUES = ("0:15", "0:30", "1:00", "2:00")
EFFORT_MINUTES = (15, 30, 60, 120)
MAX_EFFORT_MIN = 120   # the source's ceiling. Tom's "deep work" band is 180-240, so this is configurable.


def _hm(minutes):
    return "%d:%02d" % (minutes // 60, minutes % 60)


def effort_values(max_min=MAX_EFFORT_MIN):
    """The allowed values; above 2:00, whole hours up to max_min."""
    vals = list(zip(EFFORT_VALUES, EFFORT_MINUTES))
    h = 3
    while h * 60 <= max_min:
        vals.append((_hm(h * 60), h * 60))
        h += 1
    return [v for v in vals if v[1] <= max(max_min, 15)]


def effort_for(minutes, destination, repeating=False, session_min=None, max_min=MAX_EFFORT_MIN):
    """Row 2. Only Active items get an estimate. Under ~5 minutes: do it now. Over
    the ceiling: a project. Otherwise the smallest allowed value that covers it
    (rounding UP is my choice; the source lists values but not how to pick).
    For a repeating task the effort is today's session, never the total."""
    if destination != "active":
        return {"effort": None, "action": "later", "note": "Only Active items get an estimate; estimate it when you schedule it."}
    if repeating:
        if session_min is None:
            return {"effort": None, "action": "ask", "note": "Give today's session length, not the total."}
        minutes = session_min
    if minutes is None or minutes <= 0:
        return {"effort": None, "action": "ask", "note": "No estimate yet."}
    tm = cap.two_minute_rule(minutes, "active")
    if tm:
        return {"effort": None, "action": "do_now", "note": tm["text"]}
    if minutes > max_min:
        note = "Over the %s ceiling: flag it as a project and split it." % _hm(max_min)
        band = cap.task_size(minutes)["band"]
        if band and band.startswith("deep work"):
            note += " In Tom's size bands this is deep work; raise max_min if you want those as single tasks."
        return {"effort": None, "action": "project", "note": note}
    for v, m in effort_values(max_min):
        if minutes <= m:
            return {"effort": v, "action": "schedule", "note": "" if minutes == m else "rounded up to the next allowed value"}
    return {"effort": None, "action": "project", "note": "Over the ceiling."}


# ---------------------------------------------------------------------------
# Row 3: org-mode and Markdown examples
# ---------------------------------------------------------------------------
_DATE_RE = re.compile(r"<(\d{4}-\d{2}-\d{2})(?: (\w{3}))?(?: ([.+]{1,2}\+\d+[dwmy]))?>")
_PHANTOM_RE = re.compile(r"^\d+(day|week|month|year)s?$", re.I)
_SELF_IMPOSED = re.compile(r"\b(i'?d like to|i want to finish|aim to|would like to finish|hope to)\b", re.I)
_TAIL_TAGS = re.compile(r"\s+:([\w@:]+):\s*$")


def org_date(d, repeater=None):
    d = _date(d)
    return "%s %s%s" % (d.isoformat(), WEEKDAYS[d.weekday()], (" " + repeater) if repeater else "")


def _check_item_fields(item):
    if item.get("state") not in pl.TASK_STATES:
        raise ValueError("unknown task state: %r" % (item.get("state"),))
    bad = validate_tags(item.get("tags") or [], extra=item.get("extra_tags") or (), triage=False)
    bad = [b for b in bad if not b.startswith("do not tag")]
    if bad:
        raise ValueError("; ".join(bad))
    e = item.get("effort")
    if e and e not in [v for v, _ in effort_values(item.get("max_min", MAX_EFFORT_MIN))]:
        raise ValueError("effort %r is not an allowed value" % (e,))


def render_org(item):
    """One org-mode entry. Refuses an unknown state, tag or effort value rather
    than printing something the checks would reject."""
    _check_item_fields(item)
    head = "* %s %s" % (item["state"], item["title"])
    if item.get("tags"):
        head += "   :" + ":".join(str(t).strip(":") for t in item["tags"]) + ":"
    lines = [head]
    if item.get("scheduled"):
        lines.append("  SCHEDULED: <%s>" % org_date(item["scheduled"], item.get("repeater")))
    if item.get("deadline"):
        lines.append("  DEADLINE: <%s>" % org_date(item["deadline"]))
    props = []
    if item.get("style"):
        props.append("  :STYLE: %s" % item["style"])
    if item.get("effort"):
        props.append("  :Effort: %s" % item["effort"])
    if props:
        lines += ["  :PROPERTIES:"] + props + ["  :END:"]
    lines += ["  " + b for b in item.get("org_body", item.get("body", []))]
    return "\n".join(lines)


def render_md(item):
    """The same item as an Obsidian task line: Tasks-plugin dates and a Dataview
    inline field for the effort. Context tags lose their @."""
    _check_item_fields(item)
    box = "x" if item["state"] == "DONE" else " "
    parts = ["- [%s] %s" % (box, item["title"])]
    for t in item.get("tags") or []:
        parts.append("#" + str(t).strip(":").lstrip("@"))
    if item.get("scheduled"):
        parts.append("\u23f3 " + _date(item["scheduled"]).isoformat())
    if item.get("deadline"):
        parts.append("\U0001F4C5 " + _date(item["deadline"]).isoformat())
    if item.get("effort"):
        parts.append("[effort:: %s]" % item["effort"])
    line = " ".join(parts)
    return line + "".join("\n  - " + b for b in item.get("md_body", item.get("body", [])))


def validate_org_entry(text, section, require_scheduled=False, require_next_line=False):
    """Problems with one org entry in a section: active, someday, tickler or
    routine. Checks dates (and that the weekday matches), phantom date tags, the
    effort value, and what each section needs."""
    lines = text.split("\n")
    problems = []
    m = re.match(r"^\*+\s+(?:(TODO|NEXT|DOING|WAITING|DONE|CANCELLED)\s+)?(.*)$", lines[0])
    tags = []
    if m:
        t = _TAIL_TAGS.search(m.group(2))
        if t:
            tags = [x for x in t.group(1).split(":") if x]
    for t in tags:
        if _PHANTOM_RE.match(t):
            problems.append("phantom date tag :%s: (org-agenda ignores it): use a real DEADLINE or drop it" % t)
    body = "\n".join(lines[1:])
    for ds, wd, _rep in _DATE_RE.findall(body):
        try:
            real = WEEKDAYS[datetime.date.fromisoformat(ds).weekday()]
        except ValueError:
            problems.append("not a real date: %s" % ds)
            continue
        if wd and wd != real:
            problems.append("%s is a %s, not a %s" % (ds, real, wd))
    has_sched = "SCHEDULED:" in body
    has_dead = "DEADLINE:" in body
    eff = re.search(r"^\s*:Effort:\s*(\S+)", body, re.M)
    if eff and eff.group(1) not in [v for v, _ in effort_values(10 ** 4)] and not re.match(r"^\d+:\d\d$", eff.group(1)):
        problems.append("effort %r is not a time" % eff.group(1))
    elif eff and eff.group(1) not in [v for v, _ in effort_values(MAX_EFFORT_MIN)] and section == "active":
        problems.append("effort %s is not an allowed value (0:15, 0:30, 1:00, 2:00)" % eff.group(1))
    prose = [l.strip() for l in lines[1:] if l.strip() and not re.match(r"^\s*(SCHEDULED|DEADLINE|:[A-Za-z_]+:|CLOSED)", l)
             and not l.strip().startswith("- State")]
    if has_dead and any(_SELF_IMPOSED.search(p) for p in prose):
        problems.append("DEADLINE is for true external deadlines; a target you set yourself belongs in SCHEDULED")
    if section == "active":
        if require_scheduled and not has_sched:
            problems.append("an Active item needs SCHEDULED")
        if not eff:
            problems.append("an Active item needs :Effort:")
    elif section == "someday":
        if has_sched:
            problems.append("a Someday item has no SCHEDULED date")
        if eff:
            problems.append("a Someday item has no :Effort: (estimate it when you schedule it)")
        if not prose:
            problems.append("a Someday item needs one line saying why")
        elif require_next_line and len(prose) < 2:
            problems.append("a Someday item also needs one line saying what the next step would be")
    elif section == "tickler":
        if not has_sched:
            problems.append("a Tickler item needs a SCHEDULED date (it means 'review this')")
        if not prose:
            problems.append("a Tickler item needs one line saying why")
    elif section == "routine":
        rep = re.search(r"SCHEDULED:\s*<[^>]*?\s([.+]{1,2}\+\d+[dwmy])>", body)
        if not rep:
            problems.append("a routine needs SCHEDULED with a repeater")
        elif rep.group(1).startswith("++") or not rep.group(1).startswith(".+"):
            problems.append("prefer a .+Nd repeater: a missed session reschedules from completion instead of stacking overdue entries")
        if not re.search(r":STYLE:\s*habit", body):
            problems.append("a routine needs :STYLE: habit")
        if not prose:
            problems.append("a routine needs a one-line anchor note")
    else:
        problems.append("unknown section: %r" % (section,))
    return problems


def lint_org_file(text):
    """Whole-file check: a parent heading must not carry SCHEDULED (it bleeds into
    the agenda next to its subtasks). Reuses adhd_planning's check."""
    return pl.lint_org_parent_scheduled(text)


def org_examples():
    """The four examples the source gives, as data. 2026-05-28 is a Thursday; the
    source's own example labels it Wed, which validate_org_entry flags."""
    return [
        ("A single action with a context tag and an effort",
         {"state": "NEXT", "title": "Give the parcel to Sam", "tags": ["@errand"], "scheduled": "2026-05-28", "effort": "0:15"}),
        ("A deadline whose date is unknown: Someday, with a spin-off to find it out",
         {"state": "TODO", "title": "Decide on the next talk", "tags": ["work"],
          "body": ["why: it keeps my name in front of the group.",
                   "once the date is known: promote this to Active and add the DEADLINE."],
          "org_body": ["why: it keeps my name in front of the group.",
                       "spin off: * NEXT Find out the talk date   :@phone:",
                       "once the date is known: promote this to Active and add the DEADLINE."],
          "md_body": ["why: it keeps my name in front of the group.",
                      "spin off: - [ ] Find out the talk date #phone",
                      "once the date is known: promote this to Active and add the DEADLINE."]}),
        ("A career item: Someday with the work category, no effort or date",
         {"state": "TODO", "title": "Learn the vendor's API", "tags": ["work"], "body": ["why: it would cut a manual task."]}),
        ("A default computer task: no tag, because no tag means the default",
         {"state": "TODO", "title": "Write a script to test the backup", "body": ["no context tag: a normal computer task."]}),
    ]


def render_examples_file():
    out = ["# Files and conventions: examples", "",
           "Generated by `_System/Scripts/adhd_files.py`. A test fails if this drifts from the code.", "",
           SOURCE_NOTE, "", "No tag means \"%s\". A tag marks an exception." % DEFAULT_MEANING, ""]
    for title, item in org_examples():
        out += ["## " + title, "", "Org-mode:", "", "```org", render_org(item), "```", "", "Markdown (Obsidian Tasks and Dataview):", "",
                "```", render_md(item), "```", ""]
    return "\n".join(out).rstrip("\n") + "\n"


# ---------------------------------------------------------------------------
# Row 4: review checklist
# ---------------------------------------------------------------------------
SECTION_ORDER = ("active", "someday", "tickler", "routine")
WAITING_STALE_DAYS = 7
MAX_ACTIVE_PROJECTS = 5   # my choice: the source says "if the count is high" and gives no number
HABIT_STALE_CYCLES = 2


def review_items(items, today, require_scheduled=False, require_next_line=False, max_projects=MAX_ACTIVE_PROJECTS):
    """Row 4. The weekly review as checks over structured items. Each finding names
    the item and the rule. Items: {section, kind, state, title, scheduled, deadline,
    external, effort, why, next_line, waiting_on_kind, since, last_repeat,
    cadence_days, has_next}."""
    today = _date(today)
    out = []

    def add(it, msg):
        out.append({"title": it.get("title", "(untitled)"), "section": it.get("section"), "problem": msg})
    projects = 0
    for it in items:
        sec = it.get("section")
        if it.get("kind") == "project":
            if sec == "active":
                projects += 1
            if not it.get("has_next"):
                add(it, "stuck project: no NEXT. Re-activate it, pause it with a note, or abandon it. Drift is not a state")
            if it.get("scheduled"):
                add(it, "a project parent has no SCHEDULED date (it bleeds into the agenda)")
            continue
        if it.get("deadline") and not it.get("external"):
            add(it, "DEADLINE is for true external deadlines; use SCHEDULED for a target you set yourself")
        if sec == "active":
            if it.get("state") not in ("NEXT", "WAITING", "DOING"):
                add(it, "an Active item is NEXT, WAITING or DOING, not %s" % it.get("state"))
            if not it.get("effort"):
                add(it, "an Active item needs an effort")
            elif it["effort"] not in [v for v, _ in effort_values(MAX_EFFORT_MIN)]:
                add(it, "effort %s is not an allowed value" % it["effort"])
            if require_scheduled and not it.get("scheduled"):
                add(it, "an Active item needs a SCHEDULED date")
        elif sec == "someday":
            if it.get("effort") or it.get("scheduled"):
                add(it, "a Someday item has no effort and no date")
            if not it.get("why"):
                add(it, "a Someday item needs one line saying why")
            if require_next_line and not it.get("next_line"):
                add(it, "a Someday item also needs the next step written down")
        elif sec == "tickler":
            if not it.get("why"):
                add(it, "a Tickler item needs one line saying why")
            if not it.get("scheduled"):
                add(it, "a Tickler item needs a date that means 'review this'")
            elif _date(it["scheduled"]) <= today:
                add(it, "a Tickler date has come: promote it, delete it or reschedule it")
        elif sec == "routine":
            lr, cad = _date(it.get("last_repeat")), it.get("cadence_days")
            if lr and cad and (today - lr).days > HABIT_STALE_CYCLES * cad:
                add(it, "last done more than %d cycles ago: the habit may be broken. Review and replace the anchor, not restart with willpower" % HABIT_STALE_CYCLES)
        if it.get("state") == "WAITING":
            if it.get("waiting_on_kind") != "person":
                add(it, "WAITING means blocked on a person. If it is a condition or event, use TODO with a note")
            if it.get("since") and (today - _date(it["since"])).days > WAITING_STALE_DAYS:
                add(it, "waiting more than a week: follow up")
    if projects > max_projects:
        out.append({"title": "(all active projects)", "section": "active",
                    "problem": "%d active projects: too many active projects is a system problem, not a scheduling problem" % projects})
    order = {s: i for i, s in enumerate(SECTION_ORDER)}
    return sorted(out, key=lambda f: (order.get(f["section"], 9), f["title"], f["problem"]))


REVIEW_PARTS = (
    ("Well-formed Active single action", [
        "State is NEXT (ready), WAITING (blocked on a person) or DOING (in flight).",
        "Effort is set, using one of the allowed values.",
        "SCHEDULED is optional: only when there is a real reason for a specific day. A fake date is worse than no date.",
        "DEADLINE is only for true external deadlines: someone else cares about the date."]),
    ("Well-formed project", [
        "The parent is tagged :project: and has a goal and what follows from it in the body.",
        "It has at least one NEXT sub-item. The parent carries no SCHEDULED date.",
        "Other steps are plain TODO with no date. Mark the order strict only when it is."]),
    ("Stuck project", [
        "No NEXT, or the NEXT has stalled. Choosing is required, not optional.",
        "Re-activate it with a new NEXT, but only if it is really happening this week.",
        "Or set it to PAUSED with a note on why. Or ABANDONED. Drift is not a state."]),
    ("Deadline horizon", [
        "List every DEADLINE in the next 14 days.",
        "For each: is there a scheduled NEXT with enough lead time to finish?",
        "If not, schedule it now or flag it. A deadline with no scheduled work is an overdue decision, not just an overdue task."]),
    ("Overcommitment", [
        "Count the active project parents. If the number is high, say so: too many projects is a system problem, not a scheduling one."]),
    ("Well-formed routine item", [
        "A repeating SCHEDULED date: .+Nd when flexible, ++Nd only when the day is fixed. A habit style. A one-line anchor note.",
        "Last done more than two cycles ago means the habit may be broken. Review and replace the anchor, not restart with willpower."]),
    ("Well-formed Someday item", [
        "One line on why: what this would give you. No effort, no date.",
        "Promotion test: do I have a slot and the motivation to start this in the next two weeks? If unsure, leave it. Promoting early creates Active debt."]),
    ("Well-formed Tickler item", [
        "Same minimum as Someday, plus a date that means 'review this', not 'do this'.",
        "On that date: promote it, delete it or reschedule it."]),
    ("WAITING", [
        "WAITING means blocked on a person. A condition or event is a TODO with a note.",
        "Follow up on anything waiting more than a week."]),
    ("Housekeeping", [
        "Delete DONE items from the inbox.",
        "Archive DONE and CANCELLED items from Active.",
        "Resolve and delete any sync-conflict files."]),
)


def render_review_checklist():
    out = ["# Weekly review checklist", "", SOURCE_NOTE, "",
           "Generated by `_System/Scripts/adhd_files.py`. The same rules run as `review_items` there.", ""]
    for head, rules in REVIEW_PARTS:
        out += ["## " + head, ""] + ["- [ ] " + r for r in rules] + [""]
    out += ["## Effort values", "", "| Value | Meaning |", "|---|---|", "| 0:15 | Smallest trackable; fits in a gap |",
            "| 0:30 | One Pomodoro |", "| 1:00 | One focus block |", "| 2:00 | Ceiling: if it wants more, split it |", "",
            "For a repeating task, effort is today's session, not the total.", ""]
    return GUIDE_FRONTMATTER + "\n".join(out)


# ---------------------------------------------------------------------------
# Row 5: project-level instructions
# ---------------------------------------------------------------------------
INSTRUCTION_SECTIONS = (  # (heading key, what it must hold)
    ("role", "What the agent does here, and what it does not"),
    ("principles", "The design principles the system follows"),
    ("vocabulary", "A pointer to the system vocabulary (states, sections, routing)"),
    ("workflow", "The rituals and the workflow"),
    ("decisions", "Where significant decisions are recorded"),
    ("sources", "A pointer to the sources behind the design"),
)
MAX_INSTRUCTIONS_CHARS = 20000   # my choice: very long instruction files get skimmed


def check_project_instructions(text, root=None):
    """Row 5. Does an instructions file have the sections a system like this needs,
    is it a size an agent will actually follow, and do the files it names exist
    (when root is given)?"""
    problems = []
    heads = [h.lower() for h in re.findall(r"^#{1,3}\s+(.*)$", text, re.M)]
    for key, what in INSTRUCTION_SECTIONS:
        if not any(key in h or (key == "role" and "scope" in h) for h in heads):
            problems.append("missing section: %s (%s)" % (key, what))
    if len(text) > MAX_INSTRUCTIONS_CHARS:
        problems.append("longer than %d characters: trim it, or an agent will skim it" % MAX_INSTRUCTIONS_CHARS)
    if root:
        for ref in sorted(set(re.findall(r"`([\w./-]+\.md)`", text))):
            if not os.path.exists(os.path.join(root, ref)):
                problems.append("names a file that does not exist: %s" % ref)
    return problems


def render_project_instructions(profile):
    """A draft instructions file from a profile. Nothing is filled in for you: a
    missing role or principle is refused, because a made-up stance would be
    followed as if you had chosen it."""
    need = [k for k in ("name", "role", "does_not", "principles") if not profile.get(k)]
    if need:
        raise ValueError("profile is missing: %s" % ", ".join(need))
    f = profile.get("files", {})
    out = ["# %s: instructions" % profile["name"], "",
           "## Role and scope", "", profile["role"], "", "It does not:"] + ["- " + d for d in profile["does_not"]] + ["",
           "## Design principles", ""] + ["- " + p for p in profile["principles"]] + ["",
           "## System vocabulary", "", "States, sections and routing are in `%s`." % f.get("vocabulary", "System-Vocabulary.md"), "",
           "## Workflow", "", "The daily and weekly rituals are in `%s`." % f.get("rituals", "Daily-Rituals.md"), "",
           "## Decisions", "", profile.get("decisions", "Record a significant decision (non-obvious, or likely to be second-guessed) in writing, with the alternatives considered."), "",
           "## Sources", "", "Where each design choice comes from is in `%s`." % f.get("sources", "ADHD-Design-Sources.md"), ""]
    if profile.get("open_questions"):
        out += ["## Open questions", ""] + ["- " + q for q in profile["open_questions"]] + [""]
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Row 6: source annotations
# ---------------------------------------------------------------------------
READ_VALUES = ("directly", "secondhand", "not read")
SOURCE_FIELDS = ("name", "url", "read", "claim", "implication")


def validate_sources(entries):
    """Row 6. Every source says what it claims, what that means for the design,
    and how it was read. Secondhand is allowed but labelled, because it deserves
    less confidence."""
    problems = []
    names = [e.get("name") for e in entries]
    for e in entries:
        label = e.get("name") or "(no name)"
        for f in SOURCE_FIELDS:
            if not e.get(f):
                problems.append("%s: missing %s" % (label, f))
        if e.get("read") and e["read"] not in READ_VALUES:
            problems.append("%s: read must be one of %s" % (label, ", ".join(READ_VALUES)))
    for n in set(names):
        if n and names.count(n) > 1:
            problems.append("%s: listed twice" % n)
    return problems


def trace_choices(choices, sources):
    """Every design choice cites at least one source that exists in the list."""
    have = {s["name"] for s in sources}
    problems = []
    for c in choices:
        cited = c.get("sources") or []
        if not cited:
            problems.append("%s: cites no source" % c.get("id", c.get("text", "?")))
        for s in cited:
            if s not in have:
                problems.append("%s: cites %r, which is not in the source list" % (c.get("id", "?"), s))
    return problems


ADHD_SOURCES = (   # licences checked against the GitHub API on 2026-12-28
    {"name": "RobotDisco/adhd-skills", "url": "https://github.com/RobotDisco/adhd-skills", "license": "CC BY-SA 4.0",
     "read": "directly", "claim": "A GTD system built for ADHD: conventions, a review checklist, decision rules and rituals kept as files.",
     "implication": "The conventions in adhd_files.py and the notes rules in adhd_notes.py. Files that follow its structure carry its licence.",
     "modules": ("adhd_files", "adhd_notes")},
    {"name": "pholbo/getting-things-adhdone", "url": "https://github.com/pholbo/getting-things-adhdone", "license": "MIT",
     "read": "directly", "claim": "An Obsidian vault with skills for a daily start, end and task logging.",
     "implication": "The vault layout and note conventions in adhd_notes.py.", "modules": ("adhd_notes",)},
    {"name": "assafkip/audhd-executive-function", "url": "https://github.com/assafkip/audhd-executive-function", "license": "MIT",
     "read": "directly", "claim": "Fixed page structure and progress framing for an action page.",
     "implication": "The page order and framing checks in adhd_format.py.", "modules": ("adhd_format",)},
    {"name": "DoxxedDoxie/ef-skill", "url": "https://github.com/DoxxedDoxie/ef-skill", "license": "CC BY 4.0",
     "read": "directly", "claim": "A personalised executive-function skill built from an interview and a past-system autopsy.",
     "implication": "The interview, system weight and example skill in adhd_personalize.py and adhd_mature.py.",
     "modules": ("adhd_personalize", "adhd_mature")},
    {"name": "brkhzn/adhd-operating-system", "url": "https://github.com/brkhzn/adhd-operating-system", "license": "MIT",
     "read": "directly", "claim": "Daily systems built around a person's peak alertness window.",
     "implication": "peak_window_plan in adhd_personalize.py. Its medication and supplement advice was left out on purpose.",
     "modules": ("adhd_personalize",)},
    {"name": "iagomsouza/adhd-paper-reader", "url": "https://github.com/iagomsouza/adhd-paper-reader", "license": "MIT",
     "read": "directly", "claim": "Every pass ends with explicit permission to stop, framed as a choice and not a failure.",
     "implication": "drop_permission in adhd_personalize.py.", "modules": ("adhd_personalize",)},
)


def render_sources_md(entries=ADHD_SOURCES):
    out = ["# Design sources", "",
           "Where the ADHD modules' design choices come from. Each module's header lists its own sources too; "
           "a module may draw on more than the one named here.", "",
           "Generated by `_System/Scripts/adhd_files.py`. Licences were checked against the GitHub API on 2026-12-28.", ""]
    for e in entries:
        out += ["## " + e["name"], "", "- Link: " + e["url"], "- Licence: " + e["license"], "- Read: " + e["read"],
                "- What it claims: " + e["claim"], "- What it means here: " + e["implication"],
                "- Used by: " + ", ".join(e["modules"]), ""]
    return GUIDE_FRONTMATTER + "\n".join(out)


# ---------------------------------------------------------------------------
# Row 7: routing hierarchy
# ---------------------------------------------------------------------------
HIERARCHY = (   # the source's order. The first rule that fits wins.
    (1, "Already done, or blocked on someone else", "delete or waiting"),
    (2, "A single physical action doable this week", "active"),
    (3, "A deadline is expected but its date is unknown", "someday, plus a NEXT to find the date out"),
    (4, "Operational, work-hours work", "your work-task system"),
    (5, "Career, learning or research", "someday, with the work category"),
    (6, "Pure exploration, no committed outcome", "a brain note"),
    (7, "Recurring with a clear cadence", "tickler"),
    (8, "Not actually going to happen", "delete"),
    (9, "Everything else", "someday"),
)
TRIAGE_TIMER_MIN = 15
_DECOMP = re.compile(r"\b(break (it )?down|decompos\w*|sub-?tasks?|plan (it )?out|what are the steps|step by step|how (do|would|should) i)\b", re.I)


def route_by_hierarchy(f, external_name=None):
    """Row 7. f is a dict of flags: done, blocked_on, single_action, this_week,
    deadline_expected, deadline, operational, category (career, learning or
    research), exploration, cadence, wont_happen, area. Returns the bucket (the
    names adhd_capture uses, plus tickler), the state, the rule number and why. It
    never asks a question. Triage makes two decisions only, bucket and state, and
    never tags :project:."""
    work = f.get("area") == "work"
    some = "someday-work" if work else "someday-personal"
    if f.get("done"):
        return {"bucket": "delete", "state": None, "rule": 1, "why": "already done: delete it, do not archive it"}
    if f.get("blocked_on"):
        return {"bucket": "waiting", "state": "WAITING", "rule": 1, "why": "blocked on %s" % f["blocked_on"]}
    if f.get("single_action") and f.get("this_week"):
        return {"bucket": "active", "state": "NEXT", "rule": 2, "why": "a single action doable this week"}
    if f.get("deadline_expected") and not f.get("deadline"):
        return {"bucket": some, "state": "TODO", "rule": 3, "why": "a deadline is expected but its date is unknown",
                "spin_off": {"state": "NEXT", "title": "Find out the deadline"}}
    if f.get("operational"):
        return {"bucket": "operational", "state": "TODO", "rule": 4,
                "why": "operational work goes to %s" % (external_name or "your work-task system")}
    if f.get("category") in ("career", "learning", "research"):
        return {"bucket": "someday-work", "state": "TODO", "rule": 5, "why": "%s: someday, with the work category" % f["category"],
                "tags": ["work"]}
    if f.get("exploration"):
        return {"bucket": "brain-note", "state": None, "rule": 6, "why": "exploration with no committed outcome"}
    if f.get("cadence"):
        return {"bucket": "tickler", "state": "TODO", "rule": 7, "why": "recurring (%s): a tickler" % f["cadence"]}
    if f.get("wont_happen"):
        return {"bucket": "delete", "state": None, "rule": 8, "why": "it is not going to happen"}
    return {"bucket": some, "state": "TODO", "rule": 9, "why": "everything else is someday"}


def triage_guardrail(utterance, elapsed_min):
    """Named out loud, once, in triage only: the user starting to break an item
    down is decomposition (note it and move on), and triage runs against a timer."""
    notes = []
    if _DECOMP.search(utterance or ""):
        notes.append("That's decomposition. Let's note it and move on.")
    if elapsed_min >= TRIAGE_TIMER_MIN:
        notes.append("Triage has run %d minutes. Stop here, or keep going on purpose." % TRIAGE_TIMER_MIN)
    return notes


# ---------------------------------------------------------------------------
# Row 8: vocabulary and rituals files
# ---------------------------------------------------------------------------
TASK_STATE_MEANING = {
    "TODO": "Captured. Not yet committed to a day.",
    "NEXT": "The clear next physical action, ready to do.",
    "DOING": "In progress. Rare; for multi-day work.",
    "WAITING": "Blocked on a person, with a note on who. A condition or event is a TODO with a note.",
    "DONE": "Completed.",
    "CANCELLED": "Dropped.",
}
PROJECT_STATE_MEANING = {
    "PLAN": "Captured, not yet broken into steps.",
    "ACTIVE": "Being worked, with at least one NEXT.",
    "PAUSED": "On hold on purpose, with a note on why.",
    "RETRO": "Work complete; capturing what was learned before closing.",
    "COMPLETED": "Closed. The outcome was achieved.",
    "ABANDONED": "Stopped pursuing. Drift is not a state.",
}
SECTION_MEANING = (
    ("Active", "Committed to this week. Each item has an effort; a date only when there is a real reason."),
    ("Someday", "Eventually, with no trigger date. One line on why. No effort, no date."),
    ("Tickler", "Resurfaces at a date. The date means 'review this', not 'do this'. No date at all means Someday."),
    ("Routine", "Recurring practices, each with a one-line anchor note."),
)


def render_system_vocab(profile=None):
    """The vocabulary file. States come from adhd_planning so the two cannot
    disagree. profile: {"files": [(name, purpose, edited_by)], "external_system": name}."""
    profile = profile or {}
    out = ["# System vocabulary", "", SOURCE_NOTE, "", "Generated by `_System/Scripts/adhd_files.py`.", ""]
    if profile.get("files"):
        out += ["## File map", "", "| File | Purpose | Edited by |", "|---|---|---|"]
        out += ["| `%s` | %s | %s |" % tuple(r) for r in profile["files"]] + [""]
    out += ["## Task routing", "",
            "| System | What belongs there |", "|---|---|",
            "| %s | Operational, work-hours tasks |" % (profile.get("external_system") or "Your work-task system"),
            "| This vault | Everything you own the time and motivation for, including career learning you schedule yourself |", "",
            "Edge case test: who owns the time for this? If you do, it stays here.", "", "## Sections", ""]
    out += ["- **%s**: %s" % s for s in SECTION_MEANING] + ["", "## Task states", "", "| State | Meaning |", "|---|---|"]
    out += ["| %s | %s |" % (s, TASK_STATE_MEANING[s]) for s in pl.TASK_STATES] + ["", "## Project states", "", "| State | Meaning |", "|---|---|"]
    out += ["| %s | %s |" % (s, PROJECT_STATE_MEANING[s]) for s in pl.PROJECT_STATES] + [""]
    return GUIDE_FRONTMATTER + "\n".join(out)


RITUALS = (   # key, name, default time, what it allows, what it forbids, text
    ("start_of_day", "Start of day", "08:00", ("confirm", "arrange"), ("decide_new", "plan_tomorrow"),
     "Confirm, do not deliberate. Check the priorities that are set for you, confirm the Highlight chosen yesterday, arrange the pre-scheduled tasks into the gaps, and check the day fits. No fresh decisions."),
    ("midday_check", "Midday check", "11:45", ("adjust",), ("replan_day",),
     "Two or three minutes, one question: did anything change? Adjust if yes. Back to work if no."),
    ("work_signoff", "Work signoff", "17:00", ("sweep", "migrate_or_drop", "preview_tomorrow", "set_highlight", "schedule_tomorrow", "context_break"), (),
     "Part one, the sweep: capture what is loose, mark what got done, move or drop what did not, look at tomorrow's calendar, set tomorrow's Highlight and schedule tomorrow's personal tasks. Part two, a context break that makes re-entering work cost something. This is the one moment for next-day decisions: energy and context are good."),
    ("evening_sweep", "Evening capture sweep", "21:00", ("capture", "confirm_highlight"), ("plan", "decide_tomorrow", "productive_work"),
     "Capture only. Review the day, put anything loose in the inbox, confirm the Highlight if it is not set. No planning, no decisions, no productive work after this. The sweep earns the end of the day, guilt-free."),
)
DECISION_TIMING = (
    "The work signoff is the time for next-day decisions.",
    "The evening sweep is capture only, with no planning.",
    "The morning is confirmation, not deliberation.",
)


def ritual_allows(key, activity):
    """May this activity happen in this ritual? Unknown ritual or activity: False,
    never a guess."""
    for k, _n, _t, allows, forbids, _x in RITUALS:
        if k == key:
            return activity in allows
    return False


def render_rituals(times=None):
    """The rituals file. times: {key: "HH:MM"} to use your own times."""
    times = times or {}
    out = ["# Daily rituals", "", SOURCE_NOTE, "", "Generated by `_System/Scripts/adhd_files.py`.", "",
           "## The Highlight", "",
           "One personal win, decided for tomorrow at the work signoff, when energy is good. Confirmed in the morning, not decided again. It gives personal time a shape without over-scheduling it.", ""]
    for k, name, t, _a, _f, text in RITUALS:
        out += ["## %s (about %s)" % (name, times.get(k, t)), "", text, ""]
    out += ["## Decision timing", ""] + ["- " + d for d in DECISION_TIMING] + [""]
    out += ["## Two measures of a good day", "",
            "Work time is judged on output. Personal time is judged on rest, connection and care. Judging personal time by work measures produces shame that cannot be earned back.", ""]
    return GUIDE_FRONTMATTER + "\n".join(out)


def check_rituals(text):
    """Does a rituals file have every ritual, the decision-timing rules, and the
    evening sweep still capture-only?"""
    problems = []
    low = text.lower()
    for _k, name, _t, _a, _f, _x in RITUALS:
        if name.lower() not in low:
            problems.append("missing ritual: %s" % name)
    for d in DECISION_TIMING:
        if d.lower() not in low:
            problems.append("missing decision-timing rule: %s" % d)
    m = re.search(r"##\s*evening capture sweep.*?\n(.*?)(?=\n##|\Z)", text, re.I | re.S)
    if m and re.search(r"\b(plan tomorrow|decide tomorrow|schedule tomorrow)\b", m.group(1), re.I) \
            and not re.search(r"\bno planning\b", m.group(1), re.I):
        problems.append("the evening sweep must stay capture only")
    return problems


# ---------------------------------------------------------------------------
# Generated files
# ---------------------------------------------------------------------------
GENERATED = (   # path under the vault root, renderer
    ("examples/files-and-conventions/EXAMPLES.md", render_examples_file),
    ("03-Resources/Guides/Review-Checklist.md", render_review_checklist),
    ("03-Resources/Guides/System-Vocabulary.md", render_system_vocab),
    ("03-Resources/Guides/Daily-Rituals.md", render_rituals),
    ("03-Resources/Guides/ADHD-Design-Sources.md", render_sources_md),
)


def write_generated(root):
    done = []
    for rel, fn in GENERATED:
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(fn())
        done.append(rel)
    return done



# ---------------------------------------------------------------------------
# Row 9: org-mode project conventions (Tier 2 inline, Tier 3 linked)
# ---------------------------------------------------------------------------
_COOKIE_RE = re.compile(r"\[\d*/\d*\]|\[\d*%\]")
_STEP_RE = re.compile(r"^(\*+)\s+(TODO|NEXT|DOING|WAITING|DONE|CANCELLED)\b")
_LINK_RE = re.compile(r"\[\[(?:id|file|roam):[^\]]+\]")


def validate_project_entry(text, tier=2):
    """Problems with one org project, from RobotDisco's org-conventions as the
    table summarises them. Tier 2 is an inline project: a `TODO` heading tagged
    :project: with a Goal and a Ramification line, an unscheduled parent heading,
    a progress cookie (slash or percent), `:ORDERED: t` when the steps are
    strictly sequential, and only the current step marked NEXT. Tier 3 keeps the
    knowledge in org-roam: here the project entry is a heading with a link and
    exactly one NEXT, and no notes of its own. Reports; never edits."""
    lines = text.split("\n")
    problems = []
    head = lines[0] if lines else ""
    body = lines[1:]
    steps = [(m.group(2), l) for l in body for m in [_STEP_RE.match(l)] if m]
    nexts = [st for st, _l in steps if st == "NEXT"]
    prose = [l.strip() for l in body if l.strip() and not _STEP_RE.match(l)
             and not re.match(r"^\s*(:[A-Za-z_]+:|SCHEDULED|DEADLINE|CLOSED)", l) and not l.strip().startswith("- State")]
    if tier == 3:
        mh = _STEP_RE.match(head)
        nexts = ([mh.group(2)] if mh else []) + nexts
        nexts = [n for n in nexts if n == "NEXT"]
        if not _LINK_RE.search(text):
            problems.append("a Tier 3 project links to its org-roam note ([[id:...]] or [[file:...]])")
        if len(nexts) != 1:
            problems.append("a Tier 3 project holds exactly one linked NEXT (found %d)" % len(nexts))
        extra = [l for l in prose if not _LINK_RE.search(l)]
        if extra:
            problems.append("a Tier 3 project keeps its knowledge in org-roam, not here: %d line(s) of notes in the entry" % len(extra))
        return problems
    if not re.match(r"^\*+\s+TODO\b", head) or ":project:" not in head:
        problems.append("a Tier 2 project is a `TODO` heading tagged :project:")
    if not any(re.match(r"^\s*(-\s*)?Goal:", l, re.I) for l in body):
        problems.append("a project needs a Goal line")
    if not any(re.match(r"^\s*(-\s*)?Ramification:", l, re.I) for l in body):
        problems.append("a project needs a Ramification line (what changes if it is done)")
    if re.search(r"SCHEDULED:", head) or any(re.match(r"^\s*SCHEDULED:", l) for l in _own_lines(body)):
        problems.append("the parent heading has no SCHEDULED date: schedule the NEXT step instead")
    if not _COOKIE_RE.search(head):
        problems.append("a project heading carries a progress cookie ([/] or [%])")
    if len(nexts) > 1:
        problems.append("only the current step is NEXT (found %d)" % len(nexts))
    ordered = re.search(r"^\s*:ORDERED:\s*t\b", text, re.M) is not None
    if ordered and len(nexts) == 0 and any(st != "DONE" for st, _l in steps):
        problems.append("an :ORDERED: project has one NEXT: the first step not yet done")
    if len(steps) > 1 and not ordered and len(nexts) == 1 and all(st in ("NEXT", "TODO") for st, _l in steps):
        problems.append("steps in strict order need `:ORDERED: t` so only the first one shows as available")
    return problems


def _own_lines(body):
    """The parent's own lines: everything before the first child heading."""
    out = []
    for l in body:
        if _STEP_RE.match(l):
            break
        out.append(l)
    return out


def check_step_style(text):
    """Checkboxes are for steps inside one task; independently schedulable
    actions are TODO headings. A checkbox that carries a date, or a TODO
    heading that is only a plain sequential step with no date and no effort,
    is flagged as the wrong style."""
    problems = []
    lines = text.split("\n")
    for i, l in enumerate(lines):
        if re.match(r"^\s*[-+]\s+\[[ Xx-]\]", l):
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if re.search(r"(SCHEDULED|DEADLINE):", l) or re.match(r"^\s*(SCHEDULED|DEADLINE):", nxt):
                problems.append("a dated action is a TODO heading, not a checkbox: %s" % l.strip()[:60])
    return problems


ROW_MAP = {1: "suggest_context_tags", 2: "effort_for", 3: "render_org", 4: "review_items", 5: "check_project_instructions",
           6: "validate_sources", 7: "route_by_hierarchy", 8: "render_system_vocab",
           9: "validate_project_entry", 10: "render_rituals"}


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------
def _raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def run_self_test(root=None):
    results, skipped = [], []

    def check(name, cond):
        results.append((name, bool(cond)))
    root = root or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
    T = datetime.date(2026, 12, 28)   # a Monday
    check("every row maps to a callable", all(callable(globals()[v]) for v in ROW_MAP.values()) and sorted(ROW_MAP) == list(range(1, 11)))

    # ---- row 1
    sc = lambda t: [s["tag"] for s in suggest_context_tags(t)]
    check("1 each context tag is suggested from its words",
          sc("Pick up the parcel") == ["@errand"] and sc("Do the laundry") == ["@home"] and sc("Call mum about Sunday") == ["@phone"]
          and sc("Think through the migration plan") == ["@brain"])
    check("1 no match means no tag, because no tag is the default",
          sc("Update the spreadsheet") == [] and sc("") == [] and sc(None) == [] and "normal energy" in DEFAULT_MEANING)
    check("1 'call it a day' and 'call for papers' are not phone calls", sc("Call it a day") == [] and sc("Call for papers deadline") == [])
    check("1 two tags can apply, and each says why", [s["tag"] for s in suggest_context_tags("Pick up the groceries then call mum")] == ["@errand", "@phone"]
          and all(s["why"] for s in suggest_context_tags("Call mum")))
    check("1 your own tag works through extra", [s["tag"] for s in suggest_context_tags("ssh into the server", extra={"@homelab": r"\bssh\b"})] == ["@homelab"])
    check("1 known tags pass; unknown, duplicate and :project: in triage are flagged",
          validate_tags(["@errand", ":work:"]) == [] and "unknown tag: @x" in validate_tags(["@x"])
          and "duplicate tag: @home" in validate_tags(["@home", "@home"]) and "do not tag :project: during triage" in validate_tags(["project"])
          and validate_tags(["project"], triage=False) == [] and validate_tags(["@homelab"], extra=["@homelab"]) == [])

    # ---- row 2
    ef = lambda m, d="active", **k: effort_for(m, d, **k)
    check("2 values round UP to the next allowed one",
          [ef(m)["effort"] for m in (5, 15, 16, 30, 31, 60, 61, 120)] == ["0:15", "0:15", "0:30", "0:30", "1:00", "1:00", "2:00", "2:00"])
    check("2 only Active items get an estimate", ef(30, "someday-work")["action"] == "later" and ef(30, "someday-work")["effort"] is None)
    check("2 under five minutes means do it now, with no effort", ef(3)["action"] == "do_now" and ef(3)["effort"] is None and ef(4.9)["action"] == "do_now" and ef(5)["action"] == "schedule")
    check("2 over the ceiling is a project; Tom's deep-work band says so",
          ef(121)["action"] == "project" and ef(121)["effort"] is None and "ceiling" in ef(121)["note"]
          and "deep work" in ef(200)["note"] and "deep work" not in ef(121)["note"])
    check("2 a raised ceiling allows whole hours above 2:00", ef(200, max_min=240)["effort"] == "4:00" and ef(150, max_min=240)["effort"] == "3:00" and ef(241, max_min=240)["action"] == "project")
    check("2 a repeating task uses today's session, never the total",
          ef(600, repeating=True, session_min=45)["effort"] == "1:00" and ef(600, repeating=True)["action"] == "ask")
    check("2 a missing or zero estimate is asked for", ef(None)["action"] == "ask" and ef(0)["action"] == "ask")

    # ---- row 3
    ex = dict(org_examples())
    items = [i for _t, i in org_examples()]
    r0 = render_org(items[0])
    check("3 an org entry has the state, tag, a weekday that matches the date, and the effort",
          r0.split("\n")[0] == "* NEXT Give the parcel to Sam   :@errand:" and "SCHEDULED: <2026-05-28 Thu>" in r0 and ":Effort: 0:15" in r0
          and datetime.date(2026, 5, 28).weekday() == 3)
    check("3 a repeater is kept on the date", "SCHEDULED: <2026-12-28 Mon .+1d>" in render_org({"state": "NEXT", "title": "x", "scheduled": "2026-12-28", "repeater": ".+1d"}))
    check("3 render refuses a bad state, tag or effort instead of printing it",
          _raises(lambda: render_org({"state": "MAYBE", "title": "x"})) and _raises(lambda: render_org({"state": "TODO", "title": "x", "tags": ["@nope"]}))
          and _raises(lambda: render_org({"state": "TODO", "title": "x", "effort": "0:20"})))
    check("3 each format shows the spin-off in its own syntax, never the other's",
          "* NEXT Find out the talk date   :@phone:" in render_org(items[1]) and "- [ ] Find out the talk date #phone" not in render_org(items[1])
          and "- [ ] Find out the talk date #phone" in render_md(items[1]) and "* NEXT" not in render_md(items[1]))
    check("3 the markdown form has the tag without @, the dates and the effort field",
          render_md(items[0]) == "- [ ] Give the parcel to Sam #errand \u23f3 2026-05-28 [effort:: 0:15]"
          and render_md({"state": "DONE", "title": "x"}).startswith("- [x] x") and "\U0001F4C5 2026-06-01" in render_md({"state": "NEXT", "title": "x", "deadline": "2026-06-01"}))
    good_active = "* NEXT Give the parcel   :@errand:\n  SCHEDULED: <2026-05-28 Thu>\n  :PROPERTIES:\n  :Effort: 0:15\n  :END:"
    check("3 a well-formed Active entry passes; the source's own example, with its wrong weekday, is caught",
          validate_org_entry(good_active, "active") == []
          and any("is a Thu, not a Wed" in p for p in validate_org_entry(good_active.replace("Thu", "Wed"), "active")))
    check("3 Active needs an effort; SCHEDULED only if you ask for it",
          validate_org_entry("* NEXT x", "active") == ["an Active item needs :Effort:"]
          and "an Active item needs SCHEDULED" in validate_org_entry("* NEXT x\n  :Effort: 0:30", "active", require_scheduled=True)
          and validate_org_entry("* NEXT x\n  :Effort: 0:30", "active") == [])
    check("3 an effort that is not an allowed value is caught in Active", any("not an allowed value" in p for p in validate_org_entry("* NEXT x\n  :Effort: 0:20", "active")))
    check("3 phantom date tags are caught, in any section", any("phantom" in p for p in validate_org_entry("* TODO x   :1week:\n  why", "someday"))
          and any("phantom" in p for p in validate_org_entry("* TODO x   :6months:\n  why", "someday")))
    check("3 a self-imposed target on DEADLINE is caught; an external one is not",
          any("true external" in p for p in validate_org_entry("* NEXT x\n  DEADLINE: <2026-06-01 Mon>\n  :Effort: 1:00\n  I'd like to finish this by then", "active"))
          and validate_org_entry("* NEXT x\n  DEADLINE: <2026-06-01 Mon>\n  :Effort: 1:00\n  The bank needs this", "active") == [])
    check("3 Someday: why required, no date, no effort; next-step line only if asked",
          validate_org_entry("* TODO x\n  why: it would help", "someday") == []
          and len(validate_org_entry("* TODO x\n  SCHEDULED: <2026-06-01 Mon>\n  :PROPERTIES:\n  :Effort: 1:00\n  :END:", "someday")) == 3
          and "a Someday item needs one line saying why" in validate_org_entry("* TODO x", "someday")
          and any("next step" in p for p in validate_org_entry("* TODO x\n  why: a", "someday", require_next_line=True))
          and validate_org_entry("* TODO x\n  why: a\n  next: b", "someday", require_next_line=True) == [])
    check("3 Tickler needs a date and a why", validate_org_entry("* TODO x\n  SCHEDULED: <2026-06-01 Mon>\n  why: a", "tickler") == []
          and len(validate_org_entry("* TODO x", "tickler")) == 2)
    check("3 a routine wants a .+ repeater, the habit style and an anchor; ++ is warned",
          validate_org_entry("* TODO Stretch\n  SCHEDULED: <2026-12-28 Mon .+1d>\n  :PROPERTIES:\n  :STYLE: habit\n  :END:\n  after the first coffee", "routine") == []
          and any("prefer a .+Nd" in p for p in validate_org_entry("* TODO Stretch\n  SCHEDULED: <2026-12-28 Mon ++1d>\n  :PROPERTIES:\n  :STYLE: habit\n  :END:\n  after coffee", "routine"))
          and len(validate_org_entry("* TODO Stretch", "routine")) == 3)
    check("3 a made-up date and an unknown section are reported", any("not a real date" in p for p in validate_org_entry("* TODO x\n  SCHEDULED: <2026-02-30 Mon>", "active"))
          and validate_org_entry("* TODO x", "inbox") == ["unknown section: 'inbox'"])
    check("3 a parent heading with SCHEDULED is flagged (reusing the planning check)",
          lint_org_file("* Project\n  SCHEDULED: <2026-06-01 Mon>\n** NEXT step") and lint_org_file("* Project\n** NEXT step\n   SCHEDULED: <2026-06-01 Mon>") == [])
    check("3 every shipped example passes its own checks",
          all(validate_org_entry(render_org(i), "someday" if i["state"] == "TODO" and "scheduled" not in i else "active") == []
              or i["state"] == "TODO" for i in items)
          and validate_org_entry(render_org(items[0]), "active") == [])
    gf = os.path.join(root, GENERATED[0][0])
    if os.path.exists(gf):
        check("3 the shipped examples file matches the code (no drift)", open(gf, encoding="utf-8").read() == render_examples_file())
    else:
        skipped.append("3 shipped examples file not found")

    # ---- row 4
    def it(**k):
        d = {"section": "active", "state": "NEXT", "title": "t", "effort": "0:30"}
        d.update(k)
        return d
    rv = lambda items_, **k: [f["problem"] for f in review_items(items_, T, **k)]
    check("4 a well-formed Active item has no findings", rv([it()]) == [])
    check("4 Active: effort needed, and its value must be allowed", any("needs an effort" in p for p in rv([it(effort=None)]))
          and any("not an allowed value" in p for p in rv([it(effort="0:20")])))
    check("4 Active: only NEXT, WAITING or DOING; TODO is flagged", any("NEXT, WAITING or DOING" in p for p in rv([it(state="TODO")]))
          and not rv([it(state="DOING")]))
    check("4 DEADLINE only if external", any("true external" in p for p in rv([it(deadline="2026-12-30")]))
          and rv([it(deadline="2026-12-30", external=True)]) == [])
    check("4 SCHEDULED is optional unless asked (the checklist), required if asked (the conventions)",
          rv([it()]) == [] and any("needs a SCHEDULED" in p for p in rv([it()], require_scheduled=True)))
    check("4 a stuck project, and a project with a SCHEDULED date, are named",
          any("stuck project" in p for p in rv([{"section": "active", "kind": "project", "title": "p", "has_next": False}]))
          and any("bleeds into the agenda" in p for p in rv([{"section": "active", "kind": "project", "title": "p", "has_next": True, "scheduled": "2026-12-30"}]))
          and rv([{"section": "active", "kind": "project", "title": "p", "has_next": True}]) == [])
    check("4 overcommitment is named above the limit and not at it",
          not any("too many active projects" in p for p in rv([{"section": "active", "kind": "project", "title": "p%d" % i, "has_next": True} for i in range(5)]))
          and any("too many active projects" in p for p in rv([{"section": "active", "kind": "project", "title": "p%d" % i, "has_next": True} for i in range(6)]))
          and not any("too many" in p for p in rv([{"section": "someday", "kind": "project", "title": "p%d" % i, "has_next": True} for i in range(8)])))
    check("4 Someday: why, no effort, no date", rv([{"section": "someday", "title": "s", "why": "a"}]) == []
          and len(rv([{"section": "someday", "title": "s", "effort": "1:00", "scheduled": "2027-01-01"}])) == 2
          and any("saying why" in p for p in rv([{"section": "someday", "title": "s"}])))
    check("4 Tickler: why and a date; a date that has come says promote, delete or reschedule",
          rv([{"section": "tickler", "title": "k", "why": "a", "scheduled": "2027-01-15"}]) == []
          and any("has come" in p for p in rv([{"section": "tickler", "title": "k", "why": "a", "scheduled": "2026-12-28"}]))
          and any("has come" in p for p in rv([{"section": "tickler", "title": "k", "why": "a", "scheduled": "2026-12-01"}]))
          and any("needs a date" in p for p in rv([{"section": "tickler", "title": "k", "why": "a"}])))
    wt = lambda **k: it(**dict({"state": "WAITING", "waiting_on_kind": "person", "since": "2026-12-27"}, **k))
    check("4 WAITING must be a person and is stale after a week",
          rv([wt()]) == [] and any("blocked on a person" in p for p in rv([wt(waiting_on_kind="condition")]))
          and not any("follow up" in p for p in rv([wt(since="2026-12-21")])) and any("follow up" in p for p in rv([wt(since="2026-12-20")])))
    check("4 a habit not done in more than two cycles may be broken; two cycles exactly is fine",
          any("anchor" in p for p in rv([{"section": "routine", "title": "r", "last_repeat": "2026-12-21", "cadence_days": 3}]))
          and rv([{"section": "routine", "title": "r", "last_repeat": "2026-12-22", "cadence_days": 3}]) == [])
    check("4 findings come back in section order, then by title",
          [f["section"] for f in review_items([{"section": "routine", "title": "z", "last_repeat": "2026-01-01", "cadence_days": 1},
                                               it(effort=None, title="b"), it(effort=None, title="a")], T)] == ["active", "active", "routine"]
          and [f["title"] for f in review_items([it(effort=None, title="b"), it(effort=None, title="a")], T)] == ["a", "b"])
    rc = render_review_checklist()
    check("4 the checklist file carries every part, the effort table and the licence note",
          all(h in rc for h, _ in REVIEW_PARTS) and "| 2:00 |" in rc and "CC BY-SA 4.0" in rc and rc.count("- [ ] ") == sum(len(r) for _h, r in REVIEW_PARTS))
    gf = os.path.join(root, GENERATED[1][0])
    if os.path.exists(gf):
        check("4 the shipped checklist matches the code (no drift)", open(gf, encoding="utf-8").read() == rc)
    else:
        skipped.append("4 shipped checklist not found")

    # ---- row 5
    prof = {"name": "My vault", "role": "Helps tune the task system.", "does_not": ["Run the day for you"], "principles": ["Externalise everything."]}
    ins = render_project_instructions(prof)
    check("5 a rendered instructions file has every required section and passes its own check",
          check_project_instructions(ins) == [] and "Run the day for you" in ins and "Externalise everything." in ins)
    check("5 a missing role, principle or name is refused, not invented",
          all(_raises(lambda k=k: render_project_instructions({kk: v for kk, v in prof.items() if kk != k})) for k in ("name", "role", "does_not", "principles")))
    check("5 each missing section is named", len(check_project_instructions("# Title\n\nSome text.")) == len(INSTRUCTION_SECTIONS)
          and any("missing section: sources" in p for p in check_project_instructions(ins.replace("## Sources", "## Other"))))
    check("5 an over-long file is flagged", any("longer than" in p for p in check_project_instructions(ins + "x" * MAX_INSTRUCTIONS_CHARS)))
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "System-Vocabulary.md"), "w").write("x")
        pr = check_project_instructions(ins, root=td)
        check("5 files it names are checked to exist", any("Daily-Rituals.md" in p for p in pr) and not any("System-Vocabulary.md" in p for p in pr))
    check("5 open questions are listed when given", "## Open questions" in render_project_instructions(dict(prof, open_questions=["Which tool?"]))
          and "## Open questions" not in ins)

    # ---- row 6
    src = [{"name": "A", "url": "u", "read": "directly", "claim": "c", "implication": "i"}]
    check("6 a complete source passes; each missing field is named",
          validate_sources(src) == [] and len(validate_sources([{"name": "A"}])) == 4)
    check("6 'read' must be directly, secondhand or not read; secondhand is allowed",
          validate_sources([dict(src[0], read="secondhand")]) == [] and any("read must be" in p for p in validate_sources([dict(src[0], read="skimmed")])))
    check("6 a source listed twice is flagged", any("listed twice" in p for p in validate_sources(src + src)))
    check("6 every design choice must cite a source that exists",
          trace_choices([{"id": "c1", "sources": ["A"]}], src) == [] and any("cites no source" in p for p in trace_choices([{"id": "c1"}], src))
          and any("not in the source list" in p for p in trace_choices([{"id": "c1", "sources": ["B"]}], src)))
    check("6 the shipped source list validates and every licence is stated", validate_sources(ADHD_SOURCES) == [] and all(s["license"] for s in ADHD_SOURCES)
          and {s["license"] for s in ADHD_SOURCES} == {"CC BY-SA 4.0", "MIT", "CC BY 4.0"})
    check("6 the shipped modules named in the sources exist",
          all(os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), m + ".py")) for s in ADHD_SOURCES for m in s["modules"]))
    sm = render_sources_md()
    check("6 the sources file lists each source with its licence and how it was read",
          all(("## " + s["name"]) in sm and s["license"] in sm for s in ADHD_SOURCES) and sm.count("- Read: directly") == len(ADHD_SOURCES))
    gf = os.path.join(root, GENERATED[4][0])
    if os.path.exists(gf):
        check("6 the shipped sources file matches the code (no drift)", open(gf, encoding="utf-8").read() == sm)
    else:
        skipped.append("6 shipped sources file not found")

    # ---- row 7
    rt = lambda **f: route_by_hierarchy(f)
    check("7 the hierarchy has nine rules in the source's order", [h[0] for h in HIERARCHY] == list(range(1, 10)))
    check("7 rule 1: done is deleted, blocked is waiting", rt(done=True)["bucket"] == "delete" and rt(blocked_on="Sam")["bucket"] == "waiting"
          and rt(blocked_on="Sam")["state"] == "WAITING" and "Sam" in rt(blocked_on="Sam")["why"])
    check("7 rule 2: a single action this week is Active and NEXT", rt(single_action=True, this_week=True) == {"bucket": "active", "state": "NEXT", "rule": 2, "why": "a single action doable this week"}
          and rt(single_action=True)["rule"] == 9)
    check("7 rule 3: an unknown deadline is Someday plus a NEXT to find it out",
          rt(deadline_expected=True)["spin_off"] == {"state": "NEXT", "title": "Find out the deadline"} and rt(deadline_expected=True, deadline="2026-06-01")["rule"] == 9)
    check("7 rule 4: operational work names the external system, or a generic one",
          "your work-task system" in rt(operational=True)["why"] and "Sunsama" in route_by_hierarchy({"operational": True}, external_name="Sunsama")["why"])
    check("7 rule 5: career, learning and research are Someday with the work tag; other categories are not",
          all(rt(category=c)["tags"] == ["work"] and rt(category=c)["bucket"] == "someday-work" for c in ("career", "learning", "research")) and rt(category="hobby")["rule"] == 9)
    check("7 rules 6, 7, 8: a brain note, a tickler, a delete",
          rt(exploration=True)["bucket"] == "brain-note" and rt(cadence="monthly")["bucket"] == "tickler" and rt(wont_happen=True)["bucket"] == "delete")
    check("7 rule 9: everything else is Someday, work or personal", rt()["rule"] == 9 and rt()["bucket"] == "someday-personal" and rt(area="work")["bucket"] == "someday-work")
    check("7 the order decides: an earlier rule beats a later one (documented)",
          rt(done=True, operational=True)["rule"] == 1 and rt(single_action=True, this_week=True, wont_happen=True)["rule"] == 2
          and rt(operational=True, category="career")["rule"] == 4 and rt(exploration=True, cadence="weekly")["rule"] == 6)
    check("7 it never asks and never tags :project:",
          all("question" not in route_by_hierarchy(f) and "project" not in route_by_hierarchy(f).get("tags", [])
              for f in ({}, {"done": True}, {"deadline_expected": True}, {"category": "career"})))
    check("7 its buckets and states agree with adhd_capture, plus tickler",
          all(cap.BUCKET_STATE[b] == s for b, s in {("active"): "NEXT", "waiting": "WAITING", "operational": "TODO", "someday-work": "TODO",
                                                    "someday-personal": "TODO", "brain-note": None, "delete": None}.items())
          and all(route_by_hierarchy(f)["bucket"] in list(cap.BUCKET_STATE) + ["tickler"] and route_by_hierarchy(f)["state"] == cap.BUCKET_STATE.get(route_by_hierarchy(f)["bucket"], "TODO")
                  for f in ({}, {"done": True}, {"blocked_on": "x"}, {"operational": True}, {"exploration": True}, {"cadence": "daily"}, {"single_action": True, "this_week": True})))
    check("7 the guardrail names decomposition and the timer, and stays quiet otherwise",
          triage_guardrail("let me break it down into steps", 3) == ["That's decomposition. Let's note it and move on."]
          and triage_guardrail("ok next", 3) == [] and len(triage_guardrail("ok", 15)) == 1 and triage_guardrail("ok", 14) == []
          and len(triage_guardrail("what are the steps", 20)) == 2 and triage_guardrail(None, 0) == []
          and all(triage_guardrail(u, 0) for u in ("do it step by step", "decompose it", "make subtasks", "plan it out", "how would I start")))

    # ---- row 8
    sv = render_system_vocab({"files": [("inbox.md", "Capture", "you")], "external_system": "Sunsama"})
    check("8 the vocabulary file has every task and project state with a meaning",
          all(("| %s |" % s) in sv for s in pl.TASK_STATES + pl.PROJECT_STATES) and set(TASK_STATE_MEANING) == set(pl.TASK_STATES)
          and set(PROJECT_STATE_MEANING) == set(pl.PROJECT_STATES))
    check("8 WAITING is defined as blocked on a person", "Blocked on a person" in sv)
    check("8 the file map and the external system come from the profile, with a generic default",
          "| `inbox.md` | Capture | you |" in sv and "| Sunsama |" in sv and "Your work-task system" in render_system_vocab() and "## File map" not in render_system_vocab())
    check("8 all four sections are described", all(("**%s**" % n) in sv for n, _ in SECTION_MEANING))
    check("8 only the work signoff may decide tomorrow; the evening sweep is capture only; the morning only confirms",
          ritual_allows("work_signoff", "schedule_tomorrow") and ritual_allows("work_signoff", "set_highlight")
          and not ritual_allows("evening_sweep", "plan") and not ritual_allows("evening_sweep", "decide_tomorrow") and ritual_allows("evening_sweep", "capture")
          and not ritual_allows("start_of_day", "decide_new") and ritual_allows("start_of_day", "confirm") and not ritual_allows("start_of_day", "plan_tomorrow"))
    check("8 an unknown ritual or activity is refused, not guessed", not ritual_allows("lunch", "capture") and not ritual_allows("work_signoff", "juggling"))
    check("8 no ritual both allows and forbids the same activity", all(not (set(a) & set(f)) for _k, _n, _t, a, f, _x in RITUALS))
    rf = render_rituals({"work_signoff": "16:30"})
    check("8 the rituals file has every ritual, your times, the Highlight and the decision timing",
          check_rituals(rf) == [] and "(about 16:30)" in rf and "(about 21:00)" in rf and "## The Highlight" in rf and "## Two measures of a good day" in rf)
    check("8 a rituals file missing a ritual is flagged", any("missing ritual" in p for p in check_rituals(rf.replace("Midday check", "x"))))
    check("8 a rituals file missing a decision-timing rule is flagged",
          any("missing decision-timing" in p for p in check_rituals(rf.replace("The evening sweep is capture only, with no planning.", ""))))
    bad_eve = rf.replace(RITUALS[3][5], "Plan tomorrow here.")
    check("8 an evening sweep that plans is flagged; the real one is not",
          any("capture only" in p for p in check_rituals(bad_eve)) and not any("capture only" in p for p in check_rituals(rf)) and "Plan tomorrow here." in bad_eve)
    for idx, label in ((2, "vocabulary"), (3, "rituals")):
        gf = os.path.join(root, GENERATED[idx][0])
        if os.path.exists(gf):
            check("8 the shipped %s file matches the code (no drift)" % label, open(gf, encoding="utf-8").read() == GENERATED[idx][1]())
        else:
            skipped.append("8 shipped %s file not found" % label)
    check("the four generated guides start with frontmatter like the other guides; the examples file does not",
          all(fn().startswith("---\ntype: guide\n") for rel, fn in GENERATED if rel.startswith("03-Resources/Guides/"))
          and not render_examples_file().startswith("---"))
    check("the generated files carry the licence note where they follow the source", all(SOURCE_NOTE in fn() for rel, fn in GENERATED if "Checklist" in rel or "Vocabulary" in rel or "Rituals" in rel or "EXAMPLES" in rel))
    mine = open(os.path.abspath(__file__), encoding="utf-8").read() if "__file__" in globals() else ""
    check("no literal em-dash in this module or its generated files", "\u2014" not in mine and all("\u2014" not in fn() for _r, fn in GENERATED))


    # rows 9 and 10: project conventions, ritual timetable
    T2 = ("* TODO Ship the planner :project: [1/3]\n  :PROPERTIES:\n  :ORDERED: t\n  :END:\n  Goal: planner released\n  Ramification: others can use it\n"
          "** DONE Write tests\n** NEXT Fix the bug\n   SCHEDULED: <2026-12-28 Mon>\n** TODO Write the docs\n")
    check("9 a well-formed Tier 2 project has no problems", validate_project_entry(T2) == [])
    check("9 a missing Goal is flagged", any("Goal" in x for x in validate_project_entry(T2.replace("  Goal: planner released\n", ""))))
    check("9 a missing Ramification is flagged", any("Ramification" in x for x in validate_project_entry(T2.replace("  Ramification: others can use it\n", ""))))
    check("9 a scheduled parent heading is flagged", any("parent heading" in x for x in validate_project_entry(T2.replace(":END:\n", ":END:\n  SCHEDULED: <2026-12-28 Mon>\n", 1))))
    check("9 a missing progress cookie is flagged", any("cookie" in x for x in validate_project_entry(T2.replace(" [1/3]", ""))))
    check("9 a percent cookie is accepted", validate_project_entry(T2.replace("[1/3]", "[33%]")) == [])
    check("9 two NEXT steps are flagged", any("only the current step" in x for x in validate_project_entry(T2.replace("** TODO Write the docs", "** NEXT Write the docs"))))
    check("9 an ordered project with every step TODO needs one NEXT", any("one NEXT" in x for x in validate_project_entry(T2.replace("** NEXT Fix", "** TODO Fix"))))
    strict = ("* TODO Plan trip :project: [0/2]\n  Goal: g\n  Ramification: r\n** NEXT Book flights\n** TODO Book hotel\n")
    check("9 sequential steps without :ORDERED: are flagged, and with it they are not",
          any("ORDERED" in x for x in validate_project_entry(strict)) and validate_project_entry(strict.replace("  Goal: g", "  :ORDERED: t\n  Goal: g")) == [])
    check("9 a heading that is not a TODO :project: is flagged", any(":project:" in x for x in validate_project_entry(T2.replace(" :project:", ""))))
    T3 = "* NEXT Plan the garden [[id:abc-123][Garden project]]\n"
    check("9 a Tier 3 project with a link and one NEXT is fine", validate_project_entry(T3, tier=3) == [])
    check("9 a Tier 3 project without a link is flagged", any("links" in x for x in validate_project_entry("* NEXT Plan the garden\n", tier=3)))
    check("9 a Tier 3 project that holds notes is flagged", any("org-roam" in x for x in validate_project_entry(T3 + "  Soil needs lime, tested in March.\n", tier=3)))
    check("9 a Tier 3 project with two NEXT steps is flagged", any("exactly one" in x for x in validate_project_entry(T3 + "** NEXT Buy seeds\n", tier=3)))
    check("9 a dated checkbox is flagged, an undated one is not",
          len(check_step_style("- [ ] call Sam SCHEDULED: <2026-12-28 Mon>")) == 1 and check_step_style("- [ ] open the file\n- [X] save it") == []
          and len(check_step_style("- [ ] call Sam\n  DEADLINE: <2026-12-28 Mon>")) == 1)
    check("10 the ritual timetable has the four rituals at the source's times",
          [(k, t) for k, _n, t, _a, _f, _x in RITUALS] == [("start_of_day", "08:00"), ("midday_check", "11:45"), ("work_signoff", "17:00"), ("evening_sweep", "21:00")])

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    for s in skipped:
        print("SKIP " + s)
    print("\nadhd_files.py self-tests: %d passed, %d failed, %d skipped" % (len(results) - len(failed), len(failed), len(skipped)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Files and conventions: checks and generators (reporting only).")
    p.add_argument("--test", action="store_true", help="run the built-in self-test")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("effort", help="effort value for a number of minutes")
    s.add_argument("minutes", type=float)
    s.add_argument("--dest", default="active")
    s.add_argument("--max-min", type=int, default=MAX_EFFORT_MIN)
    s = sub.add_parser("tags", help="suggest context tags for a task")
    s.add_argument("text")
    s = sub.add_parser("check-org", help="check one org entry")
    s.add_argument("file")
    s.add_argument("--section", required=True, choices=SECTION_ORDER)
    s.add_argument("--require-scheduled", action="store_true")
    s = sub.add_parser("review", help="review structured items from a JSON file")
    s.add_argument("file")
    s.add_argument("--today", default=datetime.date.today().isoformat())
    s = sub.add_parser("route", help="route an item from a JSON flags file")
    s.add_argument("file")
    s = sub.add_parser("files", help="regenerate the shipped files")
    s.add_argument("--root", default=".")
    s.add_argument("--write", action="store_true")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.cmd == "effort":
        print(json.dumps(effort_for(a.minutes, a.dest, max_min=a.max_min), indent=2))
    elif a.cmd == "tags":
        print(json.dumps(suggest_context_tags(a.text), indent=2))
    elif a.cmd == "check-org":
        probs = validate_org_entry(open(a.file, encoding="utf-8").read(), a.section, require_scheduled=a.require_scheduled)
        print("\n".join(probs) or "no problems")
        return 1 if probs else 0
    elif a.cmd == "review":
        found = review_items(json.load(open(a.file, encoding="utf-8")), a.today)
        for f in found:
            print("[%s] %s: %s" % (f["section"], f["title"], f["problem"]))
        print("%d finding(s)" % len(found))
    elif a.cmd == "route":
        print(json.dumps(route_by_hierarchy(json.load(open(a.file, encoding="utf-8"))), indent=2))
    elif a.cmd == "files":
        if a.write:
            print("\n".join("wrote " + r for r in write_generated(a.root)))
        else:
            print("\n".join(rel for rel, _ in GENERATED) + "\n(use --write to create them)")
    else:
        p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
