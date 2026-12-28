#!/usr/bin/env python3
"""
Hermes Brain - ADHD Personalization & evolution (Table 3, issue #103).

Builds a personal executive-function skill from an interview, and keeps it
improving. Stdlib only, deterministic, no network. Writes a file only when you
pass --out. Multi-harness compatible: no module-level path resolution, --test
built in, reporting tool (exit 0 unless --test fails).

Sources (Tom's ADHD design draft, #37, Table 3):
  DoxxedDoxie/ef-skill (Ian Hunter), licensed CC BY 4.0, https://github.com/DoxxedDoxie/ef-skill
    - interview, autopsy patterns, system weight, SKILL UPDATE loop, naming rules.
    This module is a rewrite in code of those ideas. Attribution: the six autopsy
    patterns, the three weights and the batching rule come from that project.
  pholbo/getting-things-adhdone: one skill, one job (standalone or thin orchestrator).

Row -> function map (the self-test checks every row has a callable):

   1 Personal profile                        INTERVIEW, interview_status, build_profile
   2 Past-system autopsy                     classify_autopsy
   3 System weight                           system_weight, lists_for
   4 Self-modification loop                  add_update_note, should_suggest_update, apply_update, revisit_opted_out
   5 Only features you asked for             detect_requested, check_unrequested
   6 Uses your own names                     apply_names, check_generic_names
   7 Opted-out principles recorded           record_opt_out, opt_out_note
   8 Worked example included                 generate_skill, EXAMPLE_PROFILE, example_drift
   9 Composable, one-job skills              check_composable
  10 Extensibility guidance                  ADD_SKILL_RULES, validate_new_skill
  11 Delivered as an installable .skill      package_skill, verify_package
  12 Community space                         community_space_ok
  13 Six named autopsy failure mappings      AUTOPSY_MAP
  14 Low-capacity 'bad brain day' fallback   low_energy_fallback

Honest limits:
  - The interview is a question list and a completeness gate. A person or model
    runs the conversation. Autopsy detection is keyword matching on what the
    person wrote: it can miss a pattern, so it reports what it found and why.
  - Row 14: Tom's draft credits the ef-skill mature example with "medication-
    window alignment" and "explicit permission to drop non-essentials". That file
    has neither (checked). Tom asked me to look again, and a search of 16 related
    repos found where they come from: the peak-window idea is in
    brkhzn/adhd-operating-system (MIT) and the permission-to-stop framing is in
    iagomsouza/adhd-paper-reader (MIT). low_energy_fallback stays exactly what
    ef-skill ships. peak_window_plan and drop_permission are built from those two
    sources and are separate functions.
  - peak_window_plan uses only the hours the person states as their own peak
    window. It never asks about, mentions or adjusts anything medical (doses,
    timing of treatment, supplements or foods). The brkhzn source does include
    medication and supplement advice; I left all of it out on purpose, as it is
    not this tool's job. check_no_medical_advice scans generated text for it.
  - Row 3: the source ties weight to the autopsies only loosely. The mapping used
    here (any too-heavy pattern means light; a maintained system means heavy;
    otherwise standard) is marked in the code as my reading of it.
  - Row 11: the source's packaging commands assume a Claude.ai sandbox path. This
    uses the standard library zipfile and any path you give it.
  - Row 12 is a check of repository settings you pass in. It does not enable
    anything.
"""

import argparse
import datetime
import json
import os
import re
import sys
import zipfile

# ---------------------------------------------------------------------------
# Rows 1, 13, 2: interview, six autopsy patterns
# ---------------------------------------------------------------------------
INTERVIEW = {
    "what_breaks": {"goal": "Their specific failure modes.",
                    "ask": ("Think about the last few times something slipped through the cracks, or you couldn't get started "
                            "on something you knew you needed to do. What happened?",
                            "Is it more that you can't start, lose track of what's next, or everything feels equally urgent?")},
    "tools_habits": {"goal": "What they use and what stuck.",
                     "ask": ("What do you use today for tasks, notes and calendar?",
                             "Is any of it used consistently, even imperfectly?",
                             "Phone or desktop, and do you capture by voice?")},
    "daily_rhythm": {"goal": "Where the check-in points go.",
                     "ask": ("When does your day start and wind down, and is it consistent?",
                             "Is the day focused blocks or fragmented?",
                             "When are you most and least productive?")},
    "autopsies": {"goal": "Why past systems died, so this one doesn't repeat it.",
                  "ask": ("Have you tried other productivity systems or apps before? What happened with them?",)},
    "goals": {"goal": "What the system is anchored to.",
              "ask": ("What are you working on right now?",
                      "Where does stuff falling through the cracks hurt most?",
                      "What would a good day look like?")},
}
SECTIONS = tuple(INTERVIEW)
CORE_PRINCIPLES = ("one next action", "specificity over vagueness", "lower the bar", "leave breadcrumbs",
                   "inbox zero after every triage", "completed vs dropped", "mood and energy calibration")

# name -> (pattern, design response, pulls toward a light system)
AUTOPSY_MAP = {
    "too much maintenance": (r"too much (maintenance|work|upkeep)|\bmaintenance\b|\bupkeep\b|tedious to keep",
                             "Keep the system ultra-light: fewer lists, less ceremony.", True),
    "stopped checking": (r"stopped (checking|looking|opening|using)|forgot to (check|open)|never (checked|opened)",
                         "Needs stronger hooks: alerts, voice capture, a morning routine tie-in.", False),
    "overwhelming": (r"overwhelm|too (many|much) (things|items|tasks|lists)|got (huge|out of hand)",
                     "Strict list limits: 2-3 Focus items at most.", True),
    "worked then didn't": (r"worked (for a while|at first|great)|then (didn'?t|stopped|fell)|for a (few|couple of) (weeks|months)",
                           "Add the self-modification loop and periodic resets.", False),
    "never stuck": (r"never (found|had) (one|a system|anything)|none of them (stuck|worked)|never stuck|nothing (ever )?stuck",
                    "Start with Focus and Tasks only; add complexity once those are habitual.", True),
    "one more thing to manage": (r"one more thing|another thing to (manage|maintain|keep)|extra thing to",
                                 "The system does the heavy lifting: the AI plans, the person executes.", True),
}
FOCUS_CAP = 3   # "2-3 Focus items max" in the source


def interview_status(answers):
    """Row 1. All five sections must have at least one real answer before a
    skill is generated. (The source says all five, 2-3 questions each; asking
    fewer than 2-3 is allowed, none is not. The one-answer floor is my choice.)"""
    have = {s for s in SECTIONS if any((a or "").strip() for a in answers.get(s, []))}
    missing = [s for s in SECTIONS if s not in have]
    return {"ready": not missing, "missing": missing, "done": [s for s in SECTIONS if s in have]}


def classify_autopsy(text):
    """Row 2 and 13. Which of the six named failure patterns the person's own
    words describe, with the phrase that matched. Never guesses a pattern the
    words do not show."""
    out = []
    for name, (pat, response, _) in AUTOPSY_MAP.items():
        m = re.search(pat, text or "", re.I)
        if m:
            out.append({"pattern": name, "matched": m.group(0), "response": response})
    return out


def build_profile(name, answers, names=None, features=None, opt_outs=None, maintained_before=False):
    st = interview_status(answers)
    if not st["ready"]:
        raise ValueError("interview incomplete, still missing: " + ", ".join(st["missing"]))
    aut = classify_autopsy(" ".join(answers.get("autopsies", [])))
    return {"name": name, "answers": answers, "names": dict(names or {}), "autopsies": aut,
            "maintained_before": bool(maintained_before), "opt_outs": list(opt_outs or []),
            "features": list(features if features is not None else detect_requested(" ".join(
                a for v in answers.values() for a in v)))}


# ---------------------------------------------------------------------------
# Row 3: system weight
# ---------------------------------------------------------------------------
WEIGHT_LISTS = {"light": ("Focus", "Tasks"),
                "standard": ("Focus", "Tasks", "Inbox", "Upcoming", "Context"),
                "heavy": ("Focus", "Tasks", "Inbox", "Upcoming", "Context", "Ideas", "Learn")}
WEIGHT_SESSIONS = {"light": ("Evening planning", "Morning kickstart"),
                   "standard": ("Evening planning", "Morning kickstart", "Mid-session stuck point", "Task transition", "End of work"),
                   "heavy": ("Evening planning", "Morning kickstart", "Mid-session stuck point", "Task transition", "End of work")}


def system_weight(autopsies, maintained_before=False):
    """Row 3. Light, standard or heavy; standard unless the history says otherwise.
    My reading of the source: any pattern that means 'too heavy' gives light
    (the source says light is for people whose past systems died of weight); a
    system the person did maintain, with no too-heavy pattern, gives heavy."""
    patterns = {a["pattern"] if isinstance(a, dict) else a for a in autopsies}
    heavy = sorted(p for p in patterns if p in AUTOPSY_MAP and AUTOPSY_MAP[p][2])
    if heavy:
        return {"weight": "light", "reason": "past systems died of weight: " + ", ".join(heavy)}
    if maintained_before:
        return {"weight": "heavy", "reason": "has maintained a structured system before"}
    return {"weight": "standard", "reason": "no clear signal, so the default"}


def lists_for(weight):
    return {"lists": list(WEIGHT_LISTS[weight]), "sessions": list(WEIGHT_SESSIONS[weight])}


# ---------------------------------------------------------------------------
# Row 4: self-modification loop
# ---------------------------------------------------------------------------
BATCH_NOTES = 3      # "exceed 3 items"
BATCH_DAYS = 14      # "more than 2 weeks"


def new_update_state(last_update):
    return {"notes": [], "last_update": _d(last_update).isoformat()}


def _d(v):
    return v if isinstance(v, datetime.date) else datetime.date.fromisoformat(str(v)[:10])


def add_update_note(state, note):
    """A behaviour change goes into the persistent SKILL UPDATE entry. Empty
    notes are refused. Returns a new state."""
    note = (note or "").strip()
    if not note:
        raise ValueError("empty update note")
    return {"notes": state["notes"] + [note], "last_update": state["last_update"]}


def should_suggest_update(state, today):
    """Suggest a skill-update session at the next evening check-in when more
    than 3 notes are waiting, or more than 2 weeks have passed. The time trigger
    needs at least one note waiting: with nothing to fold in, a session is
    pointless (my choice; the source states both triggers without that guard)."""
    n = len(state["notes"])
    if n > BATCH_NOTES:
        return True
    return n >= 1 and (_d(today) - _d(state["last_update"])).days > BATCH_DAYS


def apply_update(state, today):
    """After the skill file is rewritten: the entry stays (it is persistent),
    the notes are cleared in the same step, and the date is reset. Returns
    (new state, the notes that were folded in)."""
    return {"notes": [], "last_update": _d(today).isoformat()}, list(state["notes"])


def revisit_opted_out(opt_outs):
    """An update session may bring opted-out principles back up, with the
    person's own reason. Nothing is re-enabled without a yes."""
    return [{"principle": o["principle"], "reason": o["reason"],
             "ask": "You opted out of '%s' because %s. Still true?" % (o["principle"], o["reason"])} for o in opt_outs]


def revive(opt_outs, principle, confirmed):
    """Only an explicit True brings a principle back."""
    if confirmed is not True:
        return list(opt_outs)
    return [o for o in opt_outs if o["principle"] != principle]


# ---------------------------------------------------------------------------
# Row 7: opted-out principles recorded
# ---------------------------------------------------------------------------
def record_opt_out(opt_outs, principle, reason):
    """Row 7. Principle must be one of the seven; the person's reason is required,
    so the loop has something to revisit later."""
    principle = (principle or "").strip().lower()
    if principle not in CORE_PRINCIPLES:
        raise ValueError("unknown principle: %r" % principle)
    if not (reason or "").strip():
        raise ValueError("a reason is required")
    return [o for o in opt_outs if o["principle"] != principle] + [{"principle": principle, "reason": reason.strip()}]


def opt_out_note(person, principle, reason):
    return ("Note: %s opted out of %s during setup because %s. If this causes problems down the road, consider revisiting."
            % (person, principle, reason.rstrip(".")))


# ---------------------------------------------------------------------------
# Row 5: only features asked for
# ---------------------------------------------------------------------------
FEATURE_PATTERNS = {"meal planning": r"\bmeal(s| plan\w*)?\b|\bdinner\b|\bgrocer",
                    "plant care": r"\bplants?\b|\bwatering\b|\bgrow (room|op)",
                    "habit tracking": r"\bhabits?\b|\bstreaks?\b",
                    "email triage": r"\be-?mails?\b",
                    "study planning": r"\bstudy\b|\bexams?\b|\bdissertation\b|\bthesis\b",
                    "calendar sync": r"\bcalendar\b|\bmeetings?\b"}


def detect_requested(text):
    """Only features the person mentioned. Nothing is added by anticipation."""
    return sorted(f for f, pat in FEATURE_PATTERNS.items() if re.search(pat, text or "", re.I))


def check_unrequested(generated_text, requested):
    """Optional features that appear in the generated skill but were not asked for."""
    return sorted(f for f, pat in FEATURE_PATTERNS.items()
                  if f not in requested and re.search(pat, generated_text or "", re.I))


# ---------------------------------------------------------------------------
# Row 6: own names
# ---------------------------------------------------------------------------
GENERIC_TERMS = ("primary project", "main project", "main goal", "the project", "your project")


def apply_names(text, names):
    """Row 6. Replace generic labels with the person's own words, keeping a
    leading capital. A determiner in front of the label ('the', 'your', 'my',
    'a', 'an') is absorbed, so 'the primary project' never becomes 'the the
    dissertation'; write the article into the person's own word if they want one."""
    for generic, own in sorted(names.items(), key=lambda kv: -len(kv[0])):
        def rep(m, own=own):
            return own[0].upper() + own[1:] if m.group(0)[0].isupper() else own
        text = re.sub(r"(?:\b(?:the|your|my|a|an)\s+)?\b%s\b" % re.escape(generic), rep, text, flags=re.I)
    return text


def check_generic_names(text, names):
    """If the person has their own word for something, the generic label must be gone."""
    return [g for g in GENERIC_TERMS if g in names and re.search(r"\b%s\b" % re.escape(g), text, re.I)]


# ---------------------------------------------------------------------------
# Row 14: bad brain day fallback
# ---------------------------------------------------------------------------
def low_energy_fallback():
    """Row 14. Exactly what the source's mature example does on a low-energy day.
    This is the ef-skill example only; the peak window and the permission to
    drop come from other sources and are separate functions below."""
    return {"focus_max": 1, "lean": "tasks (quick wins build momentum)", "push_project_work": False,
            "track_routine_tasks": False,
            "when_stuck": ["Work out what is blocking: unclear next step, overwhelm, or low energy for this task.",
                           "Unclear: shrink the task to one next action.",
                           "Overwhelmed: what is the minimum viable version?",
                           "Real wall: switch to another Focus or Tasks item. Momentum on something beats stalling on the right thing."]}


# ---------------------------------------------------------------------------
# Row 14 (continued): peak window and permission to drop
# ---------------------------------------------------------------------------
PERMISSION_LINE = "You have explicit permission to let go of everything that is not essential today. Dropping is a choice, not a failure."
_HHMM = re.compile(r"^(\d{1,2}):(\d{2})$")
UNKNOWN_EST_MIN = 60   # my choice: a task with no estimate is not assumed small


def _mins(hhmm):
    m = _HHMM.match(str(hhmm))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError("time must be HH:MM, got %r" % (hhmm,))
    return int(m.group(1)) * 60 + int(m.group(2))


def _clock(minutes):
    return "%02d:%02d" % (minutes // 60 % 24, minutes % 60)


def peak_window_plan(tasks, window):
    """The highest-priority work goes at the start of the person's own peak
    window, in priority order, and is not split: a task that no longer fits
    moves outside. Everything else is easiest first. The plan always also gives
    the same tasks in a plain easiest-first order that needs no window, because
    the source says to design the system to work on days the window is weaker or
    absent. tasks: {title, priority (1 = highest, default 3), est_min}."""
    start, end = _mins(window["start"]), _mins(window["end"])
    if end <= start:
        raise ValueError("the window must end after it starts")
    est = lambda t: t.get("est_min") or UNKNOWN_EST_MIN
    ranked = sorted(tasks, key=lambda t: (t.get("priority", 3), est(t), t["title"]))
    t_at, inside, outside = start, [], []
    for t in ranked:
        if t.get("priority", 3) <= 2 and t_at + est(t) <= end:
            inside.append({"title": t["title"], "start": _clock(t_at)})
            t_at += est(t)
        else:
            outside.append(t)
    outside.sort(key=lambda t: (est(t), t["title"]))
    return {"window": "%s-%s" % (_clock(start), _clock(end)), "in_window": inside,
            "outside": [t["title"] for t in outside],
            "without_window": [t["title"] for t in sorted(tasks, key=lambda t: (est(t), t["title"]))],
            "note": "Highest-priority work starts the window. This plan also works on a day the window is weaker or absent: use without_window."}


def drop_permission(items):
    """On a bad day: essentials (a hard deadline, or marked essential) stay. All
    the rest are given explicit permission to be dropped, framed as a choice and
    never a failure. Dropped items are deleted, not marked complete."""
    keep = [i["title"] for i in items if i.get("hard") or i.get("essential")]
    drop = [i["title"] for i in items if not (i.get("hard") or i.get("essential"))]
    return {"keep": keep, "may_drop": drop, "text": PERMISSION_LINE if drop else None,
            "dropped_are": "deleted, not marked complete"}


_MEDICAL = re.compile(r"\b(dose|dosage|\d+\s?mg|prescri\w+|booster|vitamin|supplement|stimulant|ritalin|adderall|"
                      r"take (your|the) (meds?|medication|pill)|medication|medicine|pills?)\b", re.I)


def check_no_medical_advice(text):
    """Flags any medical wording in generated text, so none slips in."""
    return [m.group(0) for m in _MEDICAL.finditer(text)]


# ---------------------------------------------------------------------------
# Row 8: worked example (generated, not copied)
# ---------------------------------------------------------------------------
def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "me"


def generate_skill(profile, today="2026-01-01"):
    w = system_weight(profile["autopsies"], profile["maintained_before"])
    ls = lists_for(w["weight"])
    focus = ("1 to %d" % FOCUS_CAP) if w["weight"] != "light" else "2 to %d" % FOCUS_CAP
    if any(a["pattern"] == "overwhelming" for a in profile["autopsies"]):
        focus = "at most %d" % FOCUS_CAP
    name = profile["name"]
    lo = low_energy_fallback()
    out = ["---", "name: %s-executive-function" % _slug(name),
           "description: Personal executive function system for %s. Use for evening planning, the morning kickstart, and when stuck." % name,
           "---", "# Executive Function System for %s" % name, "",
           "Adapted from the ef-skill approach by Ian Hunter (CC BY 4.0).", "",
           "## Weight: %s" % w["weight"], "Why: %s." % w["reason"], ""]
    out += ["## Lists"] + ["- %s" % x for x in ls["lists"]] + ["", "Focus holds %s items." % focus, ""]
    out += ["## Sessions"] + ["- %s" % s for s in ls["sessions"]] + [""]
    out += ["## Principles"]
    opted = {o["principle"]: o for o in profile["opt_outs"]}
    for p in CORE_PRINCIPLES:
        out.append("- %s%s" % (p.capitalize(), " (opted out)" if p in opted else ""))
    for o in profile["opt_outs"]:
        out.append(opt_out_note(name, o["principle"], o["reason"]))
    out += ["", "## What breaks down, and the design response"]
    out += (["- %s: %s" % (a["pattern"], a["response"]) for a in profile["autopsies"]] or ["- Nothing named yet; the update loop will learn it."])
    out += ["", "## Bad brain day", "Signs: short or flat replies, changing plans, dropping several tasks.",
            "- Focus is cut to %d item." % lo["focus_max"], "- Lean toward %s." % lo["lean"],
            "- Do not push project work unless asked.", "- Routine tasks are not tracked on a bad day."]
    out += ["- " + s for s in lo["when_stuck"]]
    out += ["- " + PERMISSION_LINE]
    pw = profile.get("peak_window")
    if pw:
        _mins(pw["start"]); _mins(pw["end"])
        out += ["", "## Peak window", "Your own peak hours: %s to %s." % (pw["start"], pw["end"]),
                "- Put the highest-priority work at the start of it. Easier tasks go outside it.",
                "- The plan must also work on a day the window is weaker or absent. Never depend on it."]
    out += ["", "## Things that slip"] + (["- " + s for s in profile.get("slips", [])] or ["- (none yet)"])
    if profile["features"]:
        out += ["", "## Extras you asked for"] + ["- %s" % f for f in profile["features"]]
    out += ["", "## Context", "- SKILL UPDATE: (empty)", ""]
    text = "\n".join(out)
    return apply_names(text, profile["names"])


EXAMPLE_PROFILE = {
    "name": "Sam", "names": {"primary project": "the dissertation", "main project": "the dissertation"},
    "answers": {"what_breaks": ["I know what to do but can't start."], "tools_habits": ["Phone reminders, sometimes."],
                "daily_rhythm": ["Up at 7, evenings are free."],
                "autopsies": ["Every app was too much maintenance and then I stopped checking it."],
                "goals": ["Finish the dissertation and keep the flat tidy."]},
    "autopsies": classify_autopsy("Every app was too much maintenance and then I stopped checking it."),
    "maintained_before": False, "opt_outs": [{"principle": "lower the bar", "reason": "it feels patronising"}],
    "features": ["study planning"], "slips": ["Weekly bin day", "Monthly bathroom clean"],
}
EXAMPLE_PATH = os.path.join("examples", "worked-example", "SKILL.md")


def example_drift(root):
    """Row 8. Returns None if the shipped example equals what the code generates,
    'missing' if absent, or 'drift' if it differs."""
    path = os.path.join(root, EXAMPLE_PATH)
    if not os.path.isfile(path):
        return "missing"
    return None if open(path, encoding="utf-8").read() == generate_skill(EXAMPLE_PROFILE) else "drift"


# ---------------------------------------------------------------------------
# Row 9, 10: composable skills, extensibility
# ---------------------------------------------------------------------------
OWN_LOGIC_MAX = 2   # my choice: a thin orchestrator has at most 2 steps of its own


def _call_re(name):
    """A skill is called as /name or `name`. A bare word never counts, so a skill
    named 'a' or 'triage' is not 'called' by ordinary prose."""
    return r"(?:(?<![\w/-])/%s(?![\w-])|`%s`)" % (re.escape(name), re.escape(name))


def _skill_refs(text, names, me):
    return {n for n in names if n != me and re.search(_call_re(n), text)}


def check_composable(skills):
    """Row 9. A skill is standalone, or a thin orchestrator that calls others in
    sequence (as /name or `name`), never a mix. An orchestrator (calls 2+ other
    skills) with more than 2 steps of its own logic is flagged."""
    out = []
    names = set(skills)
    for name in sorted(skills):
        refs = _skill_refs(skills[name], names, name)
        steps = [ln for ln in skills[name].split("\n") if re.match(r"^\s*\d+[.)]\s", ln)]
        own = [s for s in steps if not any(re.search(_call_re(r), s) for r in refs)]
        if len(refs) >= 2 and len(own) > OWN_LOGIC_MAX:
            out.append({"skill": name, "problem": "orchestrator with %d steps of its own logic (max %d); split it" % (len(own), OWN_LOGIC_MAX)})
    return out


ADD_SKILL_RULES = (
    "One skill, one job: standalone, or a thin orchestrator that calls other skills in order. Never both.",
    "Name it in lowercase words joined by hyphens, and keep it unique.",
    "The description says what it does and when to use it.",
    "No absolute paths to someone's machine.",
    "Only add what was asked for. The system grows through use, not by anticipation.",
    "Note the change in SKILL UPDATE and fold it in at the next update session.",
)


def validate_new_skill(text, existing_names=()):
    """Row 10. Checks a proposed skill against ADD_SKILL_RULES."""
    problems = []
    fm = re.match(r"^---\n(.*?)\n---", text, re.S)
    meta = dict(re.findall(r"^(\w+):[ \t]*(.+)$", fm.group(1), re.M)) if fm else {}
    if not fm or not meta.get("name") or not meta.get("description"):
        problems.append("needs frontmatter with name and description")
    nm = meta.get("name", "").strip()
    if nm and not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", nm):
        problems.append("name must be lowercase words joined by hyphens")
    if nm and nm in existing_names:
        problems.append("name already exists: " + nm)
    if meta.get("description") and not re.search(r"\b(use|when|for)\b", meta["description"], re.I):
        problems.append("description should say when to use it")
    if re.search(r"(/Users/|/home/\w+|[A-Za-z]:\\|/mnt/[a-z]/)", text):
        problems.append("absolute path to a machine found")
    return {"ok": not problems, "problems": problems}


# ---------------------------------------------------------------------------
# Row 11: installable .skill file
# ---------------------------------------------------------------------------
_EPOCH = (1980, 1, 1, 0, 0, 0)


def package_skill(src_dir, out_path):
    """Zip SKILL.md and references/ into a .skill file. Deterministic: the same
    input always gives the same bytes. Refuses a folder without SKILL.md."""
    if not os.path.isfile(os.path.join(src_dir, "SKILL.md")):
        raise ValueError("no SKILL.md in " + src_dir)
    files = ["SKILL.md"]
    ref = os.path.join(src_dir, "references")
    if os.path.isdir(ref):
        for root, _, fs in os.walk(ref):
            files += [os.path.relpath(os.path.join(root, f), src_dir).replace(os.sep, "/") for f in fs]
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in sorted(set(files), key=lambda r: (r != "SKILL.md", r)):
            zi = zipfile.ZipInfo(rel, _EPOCH)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, open(os.path.join(src_dir, rel), "rb").read())
    return sorted(set(files))


def verify_package(path):
    """SKILL.md must be at the root, and no entry may escape the folder."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            bad = [n for n in names if n.startswith("/") or ".." in n.split("/") or re.match(r"^[A-Za-z]:", n)]
            ok = "SKILL.md" in names and not bad and z.testzip() is None
            return {"ok": ok, "files": names, "bad": bad}
    except (zipfile.BadZipFile, OSError) as e:
        return {"ok": False, "files": [], "bad": [str(e)]}


# ---------------------------------------------------------------------------
# Row 12: community space
# ---------------------------------------------------------------------------
def community_space_ok(repo):
    """Row 12. A repo's JSON (as GitHub's API returns it) must have Discussions on."""
    return bool(repo.get("has_discussions"))


ROW_MAP = {1: "interview_status", 2: "classify_autopsy", 3: "system_weight", 4: "should_suggest_update",
           5: "detect_requested", 6: "apply_names", 7: "record_opt_out", 8: "generate_skill",
           9: "check_composable", 10: "validate_new_skill", 11: "package_skill", 12: "community_space_ok",
           13: "AUTOPSY_MAP", 14: "low_energy_fallback"}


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
    results = []
    skipped = []

    def check(name, cond):
        results.append((name, bool(cond)))

    check("row map covers rows 1-14", sorted(ROW_MAP) == list(range(1, 15))
          and all(callable(globals()[v]) or isinstance(globals()[v], dict) for v in ROW_MAP.values()))

    # 1
    check("1 the interview has five sections, 1-3 questions each, opening questions from the source",
          len(INTERVIEW) == 5 and all(1 <= len(v["ask"]) <= 3 for v in INTERVIEW.values())
          and "slipped through the cracks" in INTERVIEW["what_breaks"]["ask"][0]
          and "Have you tried other productivity systems" in INTERVIEW["autopsies"]["ask"][0])
    full = {s: ["x"] for s in SECTIONS}
    check("1 incomplete interview: not ready, and says which sections are missing",
          interview_status({"goals": ["x"]})["missing"] == ["what_breaks", "tools_habits", "daily_rhythm", "autopsies"]
          and not interview_status({"goals": ["x"]})["ready"] and interview_status(full)["ready"])
    check("1 blank answers do not count", not interview_status(dict(full, goals=["  ", ""]))["ready"])
    check("1 a profile cannot be built from an incomplete interview", _raises(lambda: build_profile("Sam", {"goals": ["x"]})))
    prof = build_profile("Sam", dict(full, autopsies=["too much maintenance"]))
    check("1 a complete interview builds a profile with autopsies read from the person's words",
          prof["autopsies"][0]["pattern"] == "too much maintenance")

    # 13, 2
    check("13 exactly the six named patterns, each with a design response",
          set(AUTOPSY_MAP) == {"too much maintenance", "stopped checking", "overwhelming", "worked then didn't",
                               "never stuck", "one more thing to manage"} and all(v[1] for v in AUTOPSY_MAP.values()))
    cases = {"too much maintenance": "It was too much maintenance.", "stopped checking": "I just stopped checking it.",
             "overwhelming": "It got overwhelming.", "worked then didn't": "It worked for a while then didn't.",
             "never stuck": "I never found one that stuck.", "one more thing to manage": "It felt like one more thing to manage."}
    got = {k: [a["pattern"] for a in classify_autopsy(v)] for k, v in cases.items()}
    check("2 each of the six is recognised from ordinary wording, and only that one", all(got[k] == [k] for k in cases))
    check("2 the matched phrase and the design response come back",
          classify_autopsy("It got overwhelming.")[0]["matched"].lower().startswith("overwhelm")
          and "2-3 Focus" in classify_autopsy("It got overwhelming.")[0]["response"])
    check("2 no match means no pattern, never a guess", classify_autopsy("I liked it a lot.") == [] and classify_autopsy("") == [])
    check("2 two patterns in one answer are both found", len(classify_autopsy("too much maintenance and I stopped checking")) == 2)

    # 3
    check("3 any too-heavy pattern gives light, and says which",
          system_weight(classify_autopsy("too much maintenance"))["weight"] == "light"
          and "too much maintenance" in system_weight(classify_autopsy("too much maintenance"))["reason"])
    check("3 all four 'too heavy' patterns give light",
          all(system_weight([p])["weight"] == "light" for p in ("too much maintenance", "overwhelming", "never stuck", "one more thing to manage")))
    check("3 no signal gives standard; the two non-weight patterns give standard",
          system_weight([])["weight"] == "standard" and system_weight(["stopped checking", "worked then didn't"])["weight"] == "standard")
    check("3 a maintained system gives heavy, unless a too-heavy pattern is present",
          system_weight([], True)["weight"] == "heavy" and system_weight(["overwhelming"], True)["weight"] == "light")
    check("3 light = Focus and Tasks with two sessions; standard adds three lists; heavy adds Ideas and Learn",
          lists_for("light") == {"lists": ["Focus", "Tasks"], "sessions": ["Evening planning", "Morning kickstart"]}
          and lists_for("standard")["lists"][2:] == ["Inbox", "Upcoming", "Context"]
          and lists_for("heavy")["lists"][-2:] == ["Ideas", "Learn"])

    # 4
    st = new_update_state("2026-12-01")
    check("4 an empty note is refused", _raises(lambda: add_update_note(st, "  ")))
    s1 = add_update_note(st, "surface bins on Sunday")
    check("4 adding a note does not change the old state", st["notes"] == [] and s1["notes"] == ["surface bins on Sunday"])
    check("4 no notes: no suggestion, however long ago", not should_suggest_update(st, "2027-06-01"))
    three = s1
    for t in ("b", "c"):
        three = add_update_note(three, t)
    four = add_update_note(three, "d")
    check("4 exactly 3 notes does not trigger; more than 3 does", not should_suggest_update(three, "2026-12-02") and should_suggest_update(four, "2026-12-02"))
    check("4 one note: exactly 14 days does not trigger; 15 does",
          not should_suggest_update(s1, "2026-12-15") and should_suggest_update(s1, "2026-12-16"))
    new, folded = apply_update(four, "2026-12-20")
    check("4 applying folds the notes, clears them in the same step, keeps the entry, resets the date",
          folded == ["surface bins on Sunday", "b", "c", "d"] and new == {"notes": [], "last_update": "2026-12-20"}
          and "notes" in new and not should_suggest_update(new, "2026-12-21"))
    oo = [{"principle": "lower the bar", "reason": "it feels patronising"}]
    check("4 an update session brings opted-out principles back up, with the person's own reason",
          revisit_opted_out(oo)[0]["ask"] == "You opted out of 'lower the bar' because it feels patronising. Still true?")
    check("4 only an explicit yes revives one", revive(oo, "lower the bar", "yes") == oo and revive(oo, "lower the bar", 1) == oo
          and revive(oo, "lower the bar", True) == [])

    # 7
    check("7 an opt-out needs a known principle and a reason",
          _raises(lambda: record_opt_out([], "be nice", "x")) and _raises(lambda: record_opt_out([], "lower the bar", " ")))
    r1 = record_opt_out([], "Lower the Bar", "too patronising")
    check("7 it is recorded with the reason; recording again replaces, not duplicates",
          r1 == [{"principle": "lower the bar", "reason": "too patronising"}]
          and record_opt_out(r1, "lower the bar", "changed my mind") == [{"principle": "lower the bar", "reason": "changed my mind"}])
    check("7 the note names the person, the principle and the reason",
          opt_out_note("Sam", "lower the bar", "too patronising.") ==
          "Note: Sam opted out of lower the bar during setup because too patronising. If this causes problems down the road, consider revisiting.")
    check("7 there are seven core principles", len(CORE_PRINCIPLES) == 7)

    # 5
    check("5 only mentioned features are detected",
          detect_requested("I need help with meals and my dissertation") == ["meal planning", "study planning"]
          and detect_requested("just tasks please") == [])
    check("5 a feature that appears in the output but was not asked for is flagged",
          check_unrequested("includes meal planning and plant care", ["meal planning"]) == ["plant care"]
          and check_unrequested("includes meal planning", ["meal planning"]) == [])

    # 6
    nm = {"primary project": "the dissertation"}
    check("6 generic labels become the person's words, capital kept, and the article is absorbed",
          apply_names("Primary project first. Then the primary project again. Your primary project is due.", nm)
          == "The dissertation first. Then the dissertation again. The dissertation is due.")
    check("6 apply_names handles whole words only", apply_names("a primary projects list", nm) == "a primary projects list")
    check("6 leftover generic labels are reported only when the person has their own word",
          check_generic_names("the primary project", nm) == ["primary project"] and check_generic_names("the primary project", {}) == []
          and check_generic_names("the dissertation", nm) == [])

    # 14
    fb = low_energy_fallback()
    check("14 the fallback is what the source ships: focus 1, tasks-heavy, no project push, routine untracked, 4 stuck steps",
          fb["focus_max"] == 1 and "tasks" in fb["lean"] and fb["push_project_work"] is False
          and fb["track_routine_tasks"] is False and len(fb["when_stuck"]) == 4)
    check("14 the ef-skill fallback itself is unchanged and has no medical or permission wording (those are separate functions)",
          not re.search(r"medicat|medicine|pill|permission", json.dumps(fb), re.I))
    tk = [{"title": "Write report", "priority": 1, "est_min": 90}, {"title": "Email Sam", "priority": 3, "est_min": 5},
          {"title": "Review PR", "priority": 2, "est_min": 60}, {"title": "Big refactor", "priority": 1, "est_min": 240},
          {"title": "File receipts", "priority": 3, "est_min": 20}]
    pl = peak_window_plan(tk, {"start": "09:00", "end": "12:00"})
    check("14 the person's own window: top priorities first from its start, in order, none split, rest outside easiest first",
          pl["window"] == "09:00-12:00" and pl["in_window"] == [{"title": "Write report", "start": "09:00"}, {"title": "Review PR", "start": "10:30"}]
          and pl["outside"] == ["Email Sam", "File receipts", "Big refactor"])
    check("14 it always also gives a plan that needs no window, easiest first",
          pl["without_window"] == ["Email Sam", "File receipts", "Review PR", "Write report", "Big refactor"] and "weaker or absent" in pl["note"])
    check("14 a task with no estimate is not assumed small; bad or backwards windows are refused",
          peak_window_plan([{"title": "X", "priority": 1}], {"start": "09:00", "end": "09:30"})["in_window"] == []
          and _raises(lambda: peak_window_plan(tk, {"start": "12:00", "end": "09:00"})) and _raises(lambda: peak_window_plan(tk, {"start": "9am", "end": "12:00"}))
          and _raises(lambda: peak_window_plan(tk, {"start": "25:00", "end": "26:00"})))
    check("14 the plan text has no medical wording", check_no_medical_advice(json.dumps(pl)) == [])
    check("14 the scan catches each kind of medical wording on its own",
          all(check_no_medical_advice(t) for t in ("Take 10 mg", "the dose", "a supplement", "vitamin D", "your medication", "a pill", "adderall", "a booster", "take your meds"))
          and check_no_medical_advice("Meet at 10 am, then 5 minutes of mg-free work") == [])
    check("14 the scan catches doses, supplements and treatment wording",
          len(check_no_medical_advice("Take your meds at 8, 10 mg, a booster, vitamin C and a supplement")) >= 4 and check_no_medical_advice("Start at 09:00") == [])
    dp = drop_permission([{"title": "Tax filing", "hard": True}, {"title": "Tidy desk"}, {"title": "Reply to old thread"}, {"title": "Gym", "essential": True}])
    check("14 on a bad day essentials stay and the rest get explicit permission to go, as a choice, deleted not completed",
          dp["keep"] == ["Tax filing", "Gym"] and dp["may_drop"] == ["Tidy desk", "Reply to old thread"] and "choice, not a failure" in dp["text"]
          and dp["dropped_are"] == "deleted, not marked complete" and drop_permission([{"title": "a", "hard": True}])["text"] is None
          and __import__("adhd_progress").find_banned(dp["text"]) == [])

    # 8
    sk = generate_skill(EXAMPLE_PROFILE)
    check("8 generation is deterministic", sk == generate_skill(EXAMPLE_PROFILE))
    check("8 the generated skill is valid under the module's own rules", validate_new_skill(sk)["ok"], )
    check("8 it carries the weight with its reason, the autopsy response and the bad-day section",
          "## Weight: light" in sk and "too much maintenance" in sk and "stronger hooks" in sk and "## Bad brain day" in sk
          and "Focus is cut to 1 item." in sk)
    check("8 it uses the person's names, the opt-out note, and credits the source",
          not check_generic_names(sk, EXAMPLE_PROFILE["names"])
          and "Sam opted out of lower the bar during setup because it feels patronising" in sk and "CC BY 4.0" in sk)
    check("8 only the requested feature appears", "- study planning" in sk and check_unrequested(sk, EXAMPLE_PROFILE["features"]) == [])
    check("8 the SKILL UPDATE entry is there, empty", "- SKILL UPDATE: (empty)" in sk)
    check("8 a standard-weight profile gets the full lists and four sessions",
          "- Upcoming" in generate_skill(dict(EXAMPLE_PROFILE, autopsies=[])) and "- Mid-session stuck point" in generate_skill(dict(EXAMPLE_PROFILE, autopsies=[])))
    here = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else "."
    root = os.path.abspath(os.path.join(here, "..", ".."))
    if os.path.isdir(os.path.join(root, "examples")):
        check("8 the shipped worked example matches the code (no drift)", example_drift(root) is None)
    else:
        skipped.append("8 shipped example (no examples/ folder next to this script)")
    tmp = tempfile.mkdtemp()
    try:
        r_missing = example_drift(tmp)
        os.makedirs(os.path.join(tmp, "examples", "worked-example"))
        with open(os.path.join(tmp, EXAMPLE_PATH), "w", encoding="utf-8") as fh:
            fh.write("old")
        r_drift = example_drift(tmp)
        with open(os.path.join(tmp, EXAMPLE_PATH), "w", encoding="utf-8") as fh:
            fh.write(sk)
        r_clean = example_drift(tmp)
        check("8 drift check: missing, then drift, then clean", (r_missing, r_drift, r_clean) == ("missing", "drift", None))
    finally:
        shutil.rmtree(tmp)

    # 9
    ok_set = {"orchestrate": "1. run /a\n2. run /b\n3. run /c\n", "a": "do a\n", "b": "do b\n", "c": "do c\n"}
    mixed = {"orch": "1. run /a\n2. run /b\n3. check the weather\n4. write a poem\n5. count to ten\n", "a": "x", "b": "y"}
    check("9 a thin orchestrator is fine; one with its own logic is flagged",
          check_composable(ok_set) == [] and [p["skill"] for p in check_composable(mixed)] == ["orch"])
    check("9 backticked names count as calls too",
          [p["skill"] for p in check_composable({"o": "1. run `a`\n2. run `b`\n3. x\n4. y\n5. z\n", "a": "", "b": ""})] == ["o"])
    check("9 a standalone skill with many steps is fine (it names no other skill)",
          check_composable({"big": "\n".join("%d. step" % i for i in range(1, 12)), "a": "x"}) == [])
    check("9 ordinary words that match a skill name are not calls",
          check_composable({"orch": "1. do a thing\n2. then b\n3. more\n4. xx\n", "a": "x", "b": "y"}) == [])

    # 10
    good = "---\nname: weekly-chores\ndescription: Surfaces weekly chores. Use during Sunday planning.\n---\nbody"
    check("10 the rules are written down", len(ADD_SKILL_RULES) == 6 and "never both" in ADD_SKILL_RULES[0].lower())
    check("10 a good new skill passes", validate_new_skill(good)["ok"])
    bad = validate_new_skill("---\nname: Weekly Chores\ndescription: chores\n---\nsee /Users/sam/x", ["weekly-chores"])
    check("10 bad name, vague description and a machine path are all flagged",
          not bad["ok"] and len(bad["problems"]) == 3)
    check("10 a duplicate name and missing frontmatter are flagged",
          "already exists" in " ".join(validate_new_skill(good, ["weekly-chores"])["problems"])
          and "frontmatter" in validate_new_skill("no frontmatter")["problems"][0])

    # 11
    d = tempfile.mkdtemp()
    try:
        src = os.path.join(d, "s")
        os.makedirs(os.path.join(src, "references"))
        open(os.path.join(src, "SKILL.md"), "w").write(sk)
        open(os.path.join(src, "references", "t.md"), "w").write("tpl")
        out1, out2 = os.path.join(d, "a.skill"), os.path.join(d, "b.skill")
        files = package_skill(src, out1)
        package_skill(src, out2)
        check("11 the package holds SKILL.md first, then references, and verifies",
              files == ["SKILL.md", "references/t.md"] and verify_package(out1)["ok"] and verify_package(out1)["files"][0] == "SKILL.md")
        check("11 the same input gives identical bytes, and every entry carries the fixed 1980 timestamp",
              open(out1, "rb").read() == open(out2, "rb").read()
              and all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in zipfile.ZipFile(out1).infolist()))
        check("11 a folder without SKILL.md is refused", _raises(lambda: package_skill(os.path.join(d, "s", "references"), out1)))
        evil = os.path.join(d, "e.skill")
        with zipfile.ZipFile(evil, "w") as z:
            z.writestr("SKILL.md", "x")
            z.writestr("../escape.txt", "x")
        check("11 an entry that escapes the folder fails verification; a non-zip does too",
              not verify_package(evil)["ok"] and "../escape.txt" in verify_package(evil)["bad"]
              and not verify_package(os.path.join(d, "s", "SKILL.md"))["ok"])
        nosk = os.path.join(d, "n.skill")
        with zipfile.ZipFile(nosk, "w") as z:
            z.writestr("other.md", "x")
        check("11 a package without SKILL.md at the root fails", not verify_package(nosk)["ok"])
    finally:
        shutil.rmtree(d)

    # 12
    check("12 discussions on passes, off or missing fails",
          community_space_ok({"has_discussions": True}) and not community_space_ok({"has_discussions": False}) and not community_space_ok({}))

    # house rules
    mine = open(__file__, encoding="utf-8").read() if "__file__" in globals() else ""
    check("no em-dash in this module", "\u2014" not in mine)

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    for s in skipped:
        print("SKIP " + s)
    print("\nadhd_personalize.py self-tests: %d passed, %d failed, %d skipped" % (len(results) - len(failed), len(failed), len(skipped)))
    return not failed


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="ADHD personalization and evolution (writes only with --out).")
    p.add_argument("--test", action="store_true", help="run the built-in self-test")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("interview", help="print the interview questions")
    a = sub.add_parser("autopsy", help="which failure patterns does this text show?")
    a.add_argument("text")
    g = sub.add_parser("generate", help="generate a skill from a profile JSON file")
    g.add_argument("--profile", required=True)
    g.add_argument("--out")
    e = sub.add_parser("example", help="check or write the shipped worked example")
    e.add_argument("--root", default=".")
    e.add_argument("--write", action="store_true")
    k = sub.add_parser("package", help="zip a skill folder into a .skill file")
    k.add_argument("--src", required=True)
    k.add_argument("--out", required=True)
    v = sub.add_parser("verify", help="verify a .skill file")
    v.add_argument("path")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.test:
        return 0 if run_self_test() else 1
    if args.cmd == "interview":
        for s, v in INTERVIEW.items():
            print("%s: %s" % (s, v["goal"]))
            for q in v["ask"]:
                print("  - " + q)
        return 0
    if args.cmd == "autopsy":
        print(json.dumps(classify_autopsy(args.text), indent=2))
        return 0
    if args.cmd == "generate":
        prof = json.load(open(args.profile, encoding="utf-8"))
        prof.setdefault("autopsies", classify_autopsy(" ".join(prof.get("answers", {}).get("autopsies", []))))
        prof.setdefault("maintained_before", False)
        prof.setdefault("opt_outs", [])
        prof.setdefault("names", {})
        prof.setdefault("features", detect_requested(json.dumps(prof.get("answers", {}))))
        text = generate_skill(prof)
        if args.out:
            open(args.out, "w", encoding="utf-8").write(text)
            print("wrote " + args.out)
        else:
            print(text)
        return 0
    if args.cmd == "example":
        if args.write:
            path = os.path.join(args.root, EXAMPLE_PATH)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w", encoding="utf-8").write(generate_skill(EXAMPLE_PROFILE))
            print("wrote " + path)
            return 0
        r = example_drift(args.root)
        print(r or "example matches the code")
        return 0 if r is None else 1
    if args.cmd == "package":
        print("\n".join(package_skill(args.src, args.out)))
        return 0
    if args.cmd == "verify":
        r = verify_package(args.path)
        print(json.dumps(r))
        return 0 if r["ok"] else 1
    print("Use --test, interview, autopsy, generate, example, package or verify.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
