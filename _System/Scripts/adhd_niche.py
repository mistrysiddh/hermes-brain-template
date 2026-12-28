#!/usr/bin/env python3
"""
Hermes Brain - Niche features found in the repos (ADHD design draft, issue #107).

Six of the tracker's eight rows live here; the other two (the Things3 exporter and
its scripts) are in adhd_things.py. Everything here reports or plans. Nothing
writes to your vault unless you run a command with --apply, and the one command
that can (stage) writes only inside <vault>/.claude/.

Stdlib only, deterministic, no network.

Row -> function map (the self-test checks every row has a callable):
  1 Fleeting-note processing skill              extraction_test, assess_fragment, mine_journal, weak_note_candidates
  2 Design decisions written down (ADRs)        render_adr, validate_adr, adr_index, next_adr_number
  3 macOS Things3 exporter                      adhd_things.py
  4 Interactive installer                       next_question, scaffold_plan, stage_plan, apply_stage, unstage
  5 Generation template for your own skill      skill_size_report (the generator is adhd_personalize / adhd_mature)
  6 Three Things3 AppleScripts + area filter    adhd_things.py and _System/Scripts/things3/
  7 Tasks #task global filter is load-bearing   check_obsidian_setup, find_smart_quotes
  8 Registry grouping metadata                  render_marketplace, validate_marketplace

Sources, all read in full for this module: RobotDisco/adhd-skills (CC BY-SA 4.0:
brain-process-notes, the extraction test, the ADR format, marketplace.json) and
pholbo/getting-things-adhdone (MIT: setup.sh, the /setup skill, the plugin setup
doc, the Things3 export). The code and wording are my own. Nothing is copied.

Honest limits:
  - Row 1: whether a fragment is a "claim" with a "ramification" is a judgement.
    This is a keyword test over the source's own examples. It can miss a claim
    phrased unusually and can pass a thin one, so it only ever proposes, and the
    person decides. Like the source, it never writes your note for you: it points
    at the fragment and asks. Thresholds marked "my choice" are mine.
  - Row 4: the source's installer is a bash script plus a Claude skill that asks
    questions. A question list and a plan are built here, and the staging step is
    tested in temporary folders. The conversation itself is run by a person or model.
  - Row 5: ef-skill's 4,728 words are the size of its instruction template. This
    template generates a skill from code, so there is no equivalent file to
    count. skill_size_report counts what the code produces instead. The generator
    itself was built in #103 and #105.
  - Row 7: the settings-file keys (globalFilter, templates_folder, folder_templates)
    are the ones I know from the Tasks and Templater plugins. They are checked
    against sample files here, not against a live install.
  - Row 8: this template has no Claude plugin registry, and I did not invent one.
    The generator and checker are ready for when it has one.
"""

import argparse
import datetime
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else ".")
import adhd_notes as notes      # noqa: E402


def _date(v):
    if v is None or v == "":
        return None
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    return datetime.date.fromisoformat(str(v)[:10])


# ---------------------------------------------------------------------------
# Row 1: fleeting-note processing
# ---------------------------------------------------------------------------
CAPTURE_RULE = ("Capture it as a fleeting note in an existing note outside the journal, or in a new note. "
                "Never add a heading inside the journal entry: the journal is a one-way feed.")
_CLAIM = re.compile(r"\b(means?|meant|implies|imply|realis(?:e|ed)|realiz(?:e|ed)|turns? out|because|which is why|that'?s why|"
                    r"the reason|i'?ve noticed|i noticed|i think|i believe|pattern|reveals?|shows? that|therefore)\b", re.I)
_RAMIFY = re.compile(r"\b(from now on|next time|going forward|instead|rather than|do (?:this|it) differently|watch (?:for|out)|"
                     r"changes? how|which means i|so i(?:'ll| will| should| need)|needs? to (?:be )?\w+|ought to|"
                     r"should (?:start|stop|always|never))\b", re.I)
_ASPIRE = re.compile(r"^\s*i\s+(?:really\s+)?(?:should|need to|want to|ought to|must)\s+\w+(?:\s+\w+)?\s*[.!]?\s*$", re.I)
_SITUATIONAL = re.compile(r"\b(?:should|need to|have to|must|going to)\b[^.]{0,40}\b(?:quit|resign|break up|end things|leave (?:my|the) job|move out|divorce|end it)\b", re.I)
_PAST_LOG = re.compile(r"^\s*(?:went|had|met|saw|bought|got|did|called|visited|watched|ate|walked|cooked|cleaned)\b", re.I)
PERMANENT_MIN_WORDS = 12     # my choice: "already in own words with a clear consequence" needs some length
RECURRENCE_DAYS = 28         # my choice: the source says "a few weeks back"
RECURRENCE_MIN_SHARED = 3    # my choice
RECURRENCE_MIN_RATIO = 0.4   # my choice
_STOP = set("this that with have been from they them were what when then than just very much more also into your about would could should there their which while these those some over only like make made want need still".split())


def _words(text):
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def _stem(w):
    """A crude suffix strip so 'overwhelmed' and 'overwhelming' meet. It is not a real
    stemmer: it only makes matching a little more forgiving."""
    for suf in ("ing", "ed", "es", "ly", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[:-len(suf)]
    return w


def _content(text):
    return {_stem(w) for w in _words(text) if len(w) >= 4 and w not in _STOP}


def extraction_test(fragment):
    """Row 1. The source's two-part test: is there a CLAIM, and a RAMIFICATION (the
    so-what)? Both bars are low on purpose: elaboration in progress, not a finished
    note. Returns the verdict (fleeting, permanent or skip), the kind, and a reason.
    A claim about an unresolved personal situation is skipped even when it has both,
    because it only holds while that situation does."""
    t = (fragment or "").strip()
    n = len(_words(t))
    claim, ram = bool(_CLAIM.search(t)), bool(_RAMIFY.search(t))
    base = {"claim": claim, "ramification": ram}
    if not t:
        return dict(base, verdict="skip", kind="empty", reason="nothing there")
    if _SITUATIONAL.search(t):
        return dict(base, verdict="skip", kind="situational",
                    reason="a decision taking shape in a personal situation: it only holds while that situation does. Keep it in your task system, or in the journal until it resolves into something general")
    if claim and ram:
        return dict(base, verdict="permanent" if n >= PERMANENT_MIN_WORDS else "fleeting", kind="note-seed",
                    reason="a claim with a consequence" + ("; already in your own words, so it may be worth drafting now" if n >= PERMANENT_MIN_WORDS else ""))
    if claim:
        return dict(base, verdict="skip", kind="claim-no-consequence", reason="a claim, but nothing changes because of it")
    if _ASPIRE.match(t):
        return dict(base, verdict="skip", kind="aspiration", reason="a wish with no claim behind it: decoration, not a note")
    if _PAST_LOG.match(t) or n < 8:
        return dict(base, verdict="skip", kind="log", reason="a log entry: it belongs in the journal")
    return dict(base, verdict="skip", kind="observation", reason="no claim yet")


def find_recurrence(fragment, entries, today, days=RECURRENCE_DAYS):
    """Dates of earlier entries (within the window) that circle the same theme: they
    share enough content words with this fragment. Returns sorted ISO dates."""
    today = _date(today)
    mine = _content(fragment)
    if len(mine) < RECURRENCE_MIN_SHARED:
        return []
    hits = set()
    for e in entries:
        d = _date(e.get("date"))
        if not d or d > today or (today - d).days > days:
            continue
        for sent in _sentences(e.get("text", "")):
            if sent.strip() == (fragment or "").strip():
                continue
            shared = mine & _content(sent)
            if len(shared) >= RECURRENCE_MIN_SHARED and len(shared) / len(mine) >= RECURRENCE_MIN_RATIO:
                hits.add(d.isoformat())
    return sorted(hits)


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if len(_words(s)) >= 3]


def assess_fragment(fragment, entries=(), today=None):
    """The test plus a recurrence check. A thin observation that keeps coming back
    is upgraded to a fleeting note, and it says so, because the repetition is the
    so-what. Logs, aspirations and situational decisions are never upgraded."""
    r = extraction_test(fragment)
    r["recurrence"] = []
    past_event = bool(_PAST_LOG.match(fragment or ""))
    if (r["kind"] in ("observation", "claim-no-consequence") or (r["kind"] == "log" and not past_event)) and today is not None:
        r["recurrence"] = find_recurrence(fragment, entries, today)
        if len(r["recurrence"]) >= 2:
            dates = r["recurrence"]
            r["verdict"] = "fleeting"
            r["kind"] = "recurrence"
            r["reason"] = ("this is the %d%s time you've circled it: first on %s, again on %s. Each one reads thin alone; together it is a pattern"
                           % (len(dates) + 1, _ord(len(dates) + 1), dates[0], dates[-1]))
    return r


def _ord(n):
    return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def _similar(a, b):
    ca, cb = _content(a), _content(b)
    if not ca or not cb:
        return False
    shared = len(ca & cb)
    return shared >= min(3, len(ca), len(cb)) and shared / min(len(ca), len(cb)) >= 0.5


def mine_journal(entries, user_list, today):
    """Phase A of the source's skill. The person's own list comes first: each item is
    given a verdict and a reason, never silently dropped. Then the journal is read
    for what a first pass tends to miss, and only the gap is returned, framed as a
    supplement. If nothing new turns up it says so. It never writes anything."""
    yours = []
    for item in user_list:
        a = assess_fragment(item, entries, today)
        yours.append({"text": item, "verdict": a["verdict"], "reason": a["reason"]})
    gap, seen = [], set()
    for e in sorted(entries, key=lambda x: str(x.get("date"))):
        for sent in _sentences(e.get("text", "")):
            if sent in seen or any(_similar(sent, u) for u in user_list):
                continue
            seen.add(sent)
            a = assess_fragment(sent, entries, today)
            if a["verdict"] != "skip":
                gap.append({"date": str(e.get("date"))[:10], "fragment": sent, "verdict": a["verdict"], "reason": a["reason"],
                            "framing": "You might also have this one: %s It reads as %s. Worth a note, or does it not land for you?" % (sent, a["reason"])})
    return {"yours": yours, "gap": gap, "capture_rule": CAPTURE_RULE,
            "message": None if gap else "Nothing new beyond your list."}


DECLINED_TAGS = ("career", "adhd", "housekeeping", "productivity")   # the source's examples of declined topic tags
STALE_FLEETING_DAYS = 60                                              # my choice: the source says "long-stale"
_WEAK_ORDER = ("untagged", "legacy resource tag", "declined topic tag", "stale fleeting", "literature without a source")


def weak_note_candidates(notes_in, today, stale_days=STALE_FLEETING_DAYS):
    """Phase B's 'find me some candidates': notes likely to be weak by structure, not
    picked at random. notes: {path, tags, modified, has_refs}. Stale fleeting notes
    come oldest first."""
    today = _date(today)
    out = []
    for n in notes_in:
        tags = [t.lower() for t in n.get("tags", [])]
        why = []
        if not tags:
            why.append("untagged")
        if "resource" in tags:
            why.append("legacy resource tag")
        if any(t in DECLINED_TAGS for t in tags):
            why.append("declined topic tag")
        mod = _date(n.get("modified"))
        if "fleeting" in tags and mod and (today - mod).days > stale_days:
            why.append("stale fleeting")
        if "literature" in tags and not n.get("has_refs"):
            why.append("literature without a source")
        for w in why:
            out.append({"path": n["path"], "why": w, "modified": mod.isoformat() if mod else None})
    return sorted(out, key=lambda c: (_WEAK_ORDER.index(c["why"]), c["modified"] or "", c["path"]))


# ---------------------------------------------------------------------------
# Row 2: design decisions (ADRs)
# ---------------------------------------------------------------------------
ADR_SECTIONS = ("Context", "Decision", "Alternatives considered", "Consequences")
_ADR_STATUS = re.compile(r"^(Proposed|Accepted|Deprecated|Superseded by \d{4})$")


def slugify(title):
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    if not s:
        raise ValueError("a title needs some letters or digits")
    return s


def adr_filename(n, title):
    return "%04d-%s.md" % (n, slugify(title))


def next_adr_number(filenames):
    """One more than the highest number in use. Numbers are sequential; a gap is
    reported by adr_index, never filled quietly."""
    nums = [int(m.group(1)) for f in filenames for m in [re.match(r"^(\d{4})-", os.path.basename(f))] if m]
    return (max(nums) + 1) if nums else 1


def is_adr_worthy(non_obvious=False, likely_second_guessed=False, reasoning_not_apparent=False):
    """The source's test for a significant decision: any one of the three."""
    return bool(non_obvious or likely_second_guessed or reasoning_not_apparent)


def render_adr(n, title, date, status, context, decision, alternatives, consequences):
    """An ADR in the source's shape. Each part is required: a decision written down
    without what else was considered and what follows from it is half a record."""
    if not _ADR_STATUS.match(status):
        raise ValueError("status must be Proposed, Accepted, Deprecated or 'Superseded by NNNN', got %r" % (status,))
    for name, val in (("context", context), ("decision", decision), ("alternatives", alternatives), ("consequences", consequences)):
        if not val:
            raise ValueError("an ADR needs its %s" % name)
    _date(date)
    alts = ["**%s**: %s" % a if isinstance(a, (tuple, list)) else a for a in alternatives]
    cons = ["- " + c for c in consequences]
    return "\n".join(["# %04d: %s" % (n, title), "", "**Date**: %s" % _date(date).isoformat(), "**Status**: %s" % status, "",
                      "## Context", "", context.strip(), "", "## Decision", "", decision.strip(), "",
                      "## Alternatives considered", "", "\n\n".join(alts), "", "## Consequences", ""] + cons + [""])


def validate_adr(text, filename=None):
    """Problems with an ADR file: the header number and the filename agree, date and
    status are present and valid, and all four sections have content."""
    problems = []
    m = re.match(r"^# (\d{4}): (.+)$", text.split("\n", 1)[0])
    if not m:
        return ["the first line must be '# NNNN: Title'"]
    if filename:
        fm = re.match(r"^(\d{4})-([a-z0-9-]+)\.md$", os.path.basename(filename))
        if not fm:
            problems.append("filename must be NNNN-slug.md")
        else:
            if fm.group(1) != m.group(1):
                problems.append("filename number %s does not match header %s" % (fm.group(1), m.group(1)))
            if fm.group(2) != slugify(m.group(2)):
                problems.append("filename slug does not match the title")
    d = re.search(r"^\*\*Date\*\*: (\S+)$", text, re.M)
    try:
        _date(d.group(1)) if d else None
        if not d:
            problems.append("missing **Date**")
    except ValueError:
        problems.append("**Date** is not a date")
    s = re.search(r"^\*\*Status\*\*: (.+)$", text, re.M)
    if not s:
        problems.append("missing **Status**")
    elif not _ADR_STATUS.match(s.group(1).strip()):
        problems.append("**Status** must be Proposed, Accepted, Deprecated or 'Superseded by NNNN'")
    for sec in ADR_SECTIONS:
        body = re.search(r"^## %s\s*\n(.*?)(?=^## |\Z)" % re.escape(sec), text, re.M | re.S)
        if not body:
            problems.append("missing section: %s" % sec)
        elif not body.group(1).strip():
            problems.append("empty section: %s" % sec)
    return problems


def adr_index(files):
    """files: {filename: text}. The ADRs in order, plus anything wrong across them:
    a gap or a duplicate number, a file that fails validation, or a 'Superseded by'
    that points nowhere."""
    rows, problems, nums = [], [], []
    for fn in sorted(files):
        for p in validate_adr(files[fn], fn):
            problems.append("%s: %s" % (fn, p))
        m = re.match(r"^# (\d{4}): (.+)$", files[fn].split("\n", 1)[0])
        s = re.search(r"^\*\*Status\*\*: (.+)$", files[fn], re.M)
        if m:
            nums.append(int(m.group(1)))
            rows.append({"number": int(m.group(1)), "title": m.group(2), "status": s.group(1).strip() if s else None})
    for n in sorted(set(nums)):
        if nums.count(n) > 1:
            problems.append("number %04d is used twice" % n)
    if nums and sorted(set(nums)) != list(range(1, max(nums) + 1)):
        problems.append("numbers are not sequential: missing %s" % ", ".join("%04d" % k for k in range(1, max(nums) + 1) if k not in nums))
    for r in rows:
        sm = re.match(r"^Superseded by (\d{4})$", r["status"] or "")
        if sm and int(sm.group(1)) not in nums:
            problems.append("%04d is superseded by %s, which does not exist" % (r["number"], sm.group(1)))
    return {"adrs": sorted(rows, key=lambda r: r["number"]), "problems": problems}


# ---------------------------------------------------------------------------
# Row 4: interactive installer
# ---------------------------------------------------------------------------
def _questions():
    return (
        {"id": "vault", "ask": "Is this a new vault, or are you adding to one you already use?", "choices": ("new", "existing")},
        {"id": "existing", "ask": "What do you already have: a daily-notes folder, a templates folder, a Projects/Archive split? Name each one, or say none.",
         "only_if": ("vault", "existing")},
        {"id": "tracking", "ask": "Do you track tasks inside Obsidian, or in a separate task manager?", "choices": ("obsidian", "external")},
        {"id": "manager", "ask": "Which task manager?", "only_if": ("tracking", "external")},
    )


def next_question(answers):
    """One question at a time, never bundled. Returns the next unanswered question
    that applies, or None when everything needed is answered."""
    for q in _questions():
        cond = q.get("only_if")
        if cond and answers.get(cond[0]) != cond[1]:
            continue
        if q["id"] not in answers:
            return q
    return None


def scaffold_plan(answers, available_skills, skills_by_mode, skeleton_dirs=(), existing_dirs=()):
    """What setup would do, as a plan. Nothing is written. A new vault gets the
    skeleton folders that are not already there. An existing one gets only what it
    is missing, under the person's own names. Skills come from the tracking choice,
    and any the source does not ship are named rather than skipped quietly."""
    vault = answers.get("vault")
    tracking = answers.get("tracking")
    if vault not in ("new", "existing"):
        raise ValueError("vault must be 'new' or 'existing'")
    if tracking not in skills_by_mode:
        raise ValueError("tracking must be one of %s" % ", ".join(sorted(skills_by_mode)))
    have = set(existing_dirs)
    create, notes_ = [], []
    if vault == "new":
        create = [d for d in skeleton_dirs if d not in have]
    else:
        ex = answers.get("existing") or {}
        for key in ("daily", "templates", "projects"):
            if not ex.get(key):
                notes_.append("no %s folder named yet: offer to create one, using your naming" % key)
    wanted = list(skills_by_mode[tracking])
    install = [s for s in wanted if s in available_skills]
    missing = [s for s in wanted if s not in available_skills]
    steps = []
    if tracking == "obsidian":
        steps.append("Set the Tasks plugin's global filter to #task, then run the setup check: without it the day skills silently find nothing")
    else:
        steps.append("Set up an export from %s that gives plain text of open items (read only)" % (answers.get("manager") or "your task manager"))
    return {"create_dirs": create, "install_skills": install, "unavailable_skills": missing, "notes": notes_, "next_steps": steps}


STAGE_MARKER = ".staged-by-adhd-niche"
STAGE_SKIP_DIRS = (".git", "__pycache__", "node_modules")   # .git as the source does; the other two are my addition


def _dest(op):
    """The path an operation writes to: a copy's target, otherwise its first argument."""
    return op[2] if op[0] == "copy" else op[1]


def check_plan_inside(ops, claude):
    """Refuse any operation whose target is not inside the .claude folder."""
    for op in ops:
        if not os.path.abspath(_dest(op)).startswith(os.path.abspath(claude) + os.sep):
            raise ValueError("refusing to write outside %s: %s" % (claude, op))


def stage_plan(source, vault, name="template-source", skill_rel="skills/setup/SKILL.md"):
    """The source's setup.sh as a plan: copy the repo, minus .git, into
    <vault>/.claude/.<name>, and the setup skill into <vault>/.claude/skills/setup/.
    The plan lists every operation first. It refuses a missing vault and a name that
    would leave .claude, and it never plans to copy the staging folder into itself."""
    source, vault = os.path.abspath(source), os.path.abspath(vault)
    if not os.path.isdir(vault):
        raise ValueError("vault not found: %s" % vault)
    if not os.path.isdir(source):
        raise ValueError("source not found: %s" % source)
    if not re.match(r"^[A-Za-z0-9_-]+$", name):
        raise ValueError("staging name may only use letters, digits, - and _")
    claude = os.path.join(vault, ".claude")
    stage = os.path.join(claude, "." + name)
    ops = [("mkdir", stage), ("mkdir", os.path.join(claude, "skills", "setup"))]
    for dp, dns, fns in os.walk(source):
        dns[:] = sorted(d for d in dns if d not in STAGE_SKIP_DIRS and os.path.abspath(os.path.join(dp, d)) != stage)
        rel = os.path.relpath(dp, source)
        for d in dns:
            ops.append(("mkdir", os.path.normpath(os.path.join(stage, rel, d))))
        for f in sorted(fns):
            ops.append(("copy", os.path.join(dp, f), os.path.normpath(os.path.join(stage, rel, f))))
    skill = os.path.join(source, skill_rel)
    if os.path.isfile(skill):
        ops.append(("copy", skill, os.path.join(claude, "skills", "setup", "SKILL.md")))
    ops.append(("write", os.path.join(stage, STAGE_MARKER), "staged by adhd_niche.py\n"))
    check_plan_inside(ops, claude)
    return ops


def apply_stage(ops):
    """Run a plan from stage_plan. Existing files are replaced, as the source does;
    nothing outside .claude is ever in the plan."""
    for op in ops:
        if op[0] == "mkdir":
            os.makedirs(op[1], exist_ok=True)
        elif op[0] == "copy":
            os.makedirs(os.path.dirname(op[2]), exist_ok=True)
            shutil.copyfile(op[1], op[2])
        elif op[0] == "write":
            with open(op[1], "w", encoding="utf-8") as fh:
                fh.write(op[2])
    return {"operations": len(ops), "copied": sum(1 for o in ops if o[0] == "copy")}


def unstage(vault, name="template-source"):
    """Remove the staging folder, the source's 'you can delete .claude/.<name>
    afterwards'. It only removes a folder carrying this tool's marker, so it can
    never delete one you made yourself."""
    stage = os.path.join(os.path.abspath(vault), ".claude", "." + name)
    if not os.path.isdir(stage):
        return {"removed": False, "why": "nothing staged"}
    if not os.path.isfile(os.path.join(stage, STAGE_MARKER)):
        return {"removed": False, "why": "not staged by this tool: left alone"}
    shutil.rmtree(stage)
    return {"removed": True, "why": "removed"}


# ---------------------------------------------------------------------------
# Row 5: skill size
# ---------------------------------------------------------------------------
EF_TEMPLATE_WORDS = 4728      # words in ef-skill's generation-template.md, counted 2026-12-28
_PLACEHOLDER = re.compile(r"\{\{.*?\}\}|<[A-Z_]{3,}>|\bTBD\b|\bTODO\b")


def skill_size_report(text):
    """Row 5. How big a generated skill is, by section, and whether any placeholder
    was left unfilled. A size is a fact, not a quality score; no target is set."""
    parts, cur, buf = [], "(top)", []
    for line in text.split("\n"):
        m = re.match(r"^(#{1,2})\s+(.*)$", line)
        if m:
            parts.append((cur, len(" ".join(buf).split())))
            cur, buf = m.group(2).strip(), []
        else:
            buf.append(line)
    parts.append((cur, len(" ".join(buf).split())))
    return {"words": len(text.split()), "sections": [(n, w) for n, w in parts if w or n != "(top)"],
            "placeholders": _PLACEHOLDER.findall(text), "reference_template_words": EF_TEMPLATE_WORDS}


# ---------------------------------------------------------------------------
# Row 7: Obsidian setup check
# ---------------------------------------------------------------------------
_CURLY = "\u2018\u2019\u201c\u201d"
_SCRIPT_BLOCK = re.compile(r"<%[\s\S]*?%>")


def find_smart_quotes(text):
    """Line numbers where a Templater script block holds a curly quote. They arrive
    when a system text-replacement setting rewrites straight quotes, and the
    JavaScript then fails silently."""
    bad = set()
    for m in _SCRIPT_BLOCK.finditer(text):
        base = text.count("\n", 0, m.start())
        for off, line in enumerate(m.group(0).split("\n")):
            if any(c in line for c in _CURLY):
                bad.add(base + off + 1)
    return sorted(bad)


def _json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def check_obsidian_setup(vault, tracking="obsidian"):
    """Row 7. The settings the templates and day skills quietly depend on. With
    tracking inside Obsidian the Tasks global filter must be #task, or the skills
    find nothing and say nothing. Templater needs a templates folder and folder
    templates, and its scripts must have straight quotes. Reports only."""
    problems, notes_ = [], []
    ob = os.path.join(vault, ".obsidian")
    enabled = _json(os.path.join(ob, "community-plugins.json")) or []
    need = ["templater-obsidian", "dataview"] + (["obsidian-tasks-plugin"] if tracking == "obsidian" else [])
    for p in need:
        if p not in enabled:
            problems.append("plugin not enabled: %s" % p)
    plug = lambda p: _json(os.path.join(ob, "plugins", p, "data.json"))
    tasks = plug("obsidian-tasks-plugin")
    if "obsidian-tasks-plugin" in enabled:
        gf = (tasks or {}).get("globalFilter")
        if tasks is None:
            problems.append("Tasks is enabled but has no settings file yet: open its settings once")
        elif tracking == "obsidian" and gf != "#task":
            problems.append("Tasks global filter is %r, not '#task': every checkbox in the vault counts as tracked, and the day skills will not match what you expect" % gf)
        elif tracking == "external" and gf != "#task":
            notes_.append("Tasks global filter is not '#task': every checkbox in the vault counts as tracked")
    tp = plug("templater-obsidian")
    if "templater-obsidian" in enabled:
        if tp is None:
            problems.append("Templater is enabled but has no settings file yet: open its settings once")
        else:
            folder = (tp.get("templates_folder") or "").strip("/")
            if not folder:
                problems.append("Templater has no template folder location")
            elif not os.path.isdir(os.path.join(vault, folder)):
                problems.append("Templater's template folder does not exist: %s" % folder)
            else:
                for dp, _dn, fns in os.walk(os.path.join(vault, folder)):
                    for f in sorted(fns):
                        if f.endswith(".md"):
                            with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                                for ln in find_smart_quotes(fh.read()):
                                    problems.append("curly quote in a Templater script: %s line %d" % (os.path.relpath(os.path.join(dp, f), vault), ln))
            if not tp.get("folder_templates"):
                notes_.append("Templater has no folder templates: a new daily note will not get its template automatically")
    return {"problems": problems, "notes": notes_, "ok": not problems}


# ---------------------------------------------------------------------------
# Row 8: registry metadata
# ---------------------------------------------------------------------------
_KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SCHEMA_URL = "https://json.schemastore.org/claude-code-marketplace.json"


def render_marketplace(name, owner_name, plugins, owner_email=None):
    """A marketplace.json that groups skills into named plugins. plugins:
    [{name, description, source}] with a source folder relative to the repo."""
    data = {"$schema": SCHEMA_URL, "name": name, "owner": {"name": owner_name}, "plugins": [dict(p) for p in plugins]}
    if owner_email:
        data["owner"]["email"] = owner_email
    problems = validate_marketplace(data)
    if problems:
        raise ValueError("; ".join(problems))
    return json.dumps(data, indent=2) + "\n"


def validate_marketplace(data, root=None):
    """Problems with a marketplace.json. With root, each plugin's source folder must
    exist, so a registry cannot point at nothing."""
    problems = []
    if not isinstance(data, dict):
        return ["the file must hold one JSON object"]
    if not _KEBAB.match(str(data.get("name", ""))):
        problems.append("name must be lowercase words joined by hyphens")
    if not (data.get("owner") or {}).get("name"):
        problems.append("owner.name is missing")
    plugins = data.get("plugins")
    if not isinstance(plugins, list) or not plugins:
        return problems + ["plugins must be a non-empty list"]
    seen = set()
    for i, p in enumerate(plugins):
        label = p.get("name") or "plugin %d" % (i + 1) if isinstance(p, dict) else "plugin %d" % (i + 1)
        if not isinstance(p, dict):
            problems.append("%s: must be an object" % label)
            continue
        if not _KEBAB.match(str(p.get("name", ""))):
            problems.append("%s: name must be lowercase words joined by hyphens" % label)
        if p.get("name") in seen:
            problems.append("%s: listed twice" % label)
        seen.add(p.get("name"))
        if not p.get("description"):
            problems.append("%s: description is missing" % label)
        src = str(p.get("source", ""))
        if not src.startswith("./") or ".." in src.split("/"):
            problems.append("%s: source must be a folder inside the repo, written ./like-this" % label)
        elif root and not os.path.isdir(os.path.join(root, src)):
            problems.append("%s: source folder does not exist: %s" % (label, src))
    return problems


ROW_MAP = {1: "mine_journal", 2: "validate_adr", 4: "scaffold_plan", 5: "skill_size_report", 7: "check_obsidian_setup", 8: "validate_marketplace"}


def _raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def run_self_test():
    import tempfile
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))
    here = os.path.dirname(os.path.abspath(__file__))
    check("every row here maps to a callable, and rows 3 and 6 live in adhd_things",
          all(callable(globals()[v]) for v in ROW_MAP.values()) and os.path.exists(os.path.join(here, "adhd_things.py")) and sorted(ROW_MAP) == [1, 2, 4, 5, 7, 8])
    T = datetime.date(2026, 12, 28)

    # ---- row 1: the source's own examples
    ex = lambda s: extraction_test(s)
    check("1 a log entry is skipped as a log", ex("went to the AGO with Sean")["kind"] == "log" and ex("went to the AGO with Sean")["verdict"] == "skip"
          and ex("coffee needs replacing")["kind"] == "log")
    check("1 a wish is decoration, not a note", all(ex(s)["kind"] == "aspiration" and ex(s)["verdict"] == "skip" for s in ("I should meditate more", "I should learn Rust.")))
    check("1 each claim marker works on its own",
          all(_CLAIM.search(s) for s in ("that means a lot", "it implies this", "I realised it", "I realized it", "it turns out", "because of it", "which is why", "that's why", "the reason is",
                                         "I've noticed it", "I noticed it", "I think so", "I believe so", "a pattern here", "it reveals this", "it shows that", "therefore it") ) and not _CLAIM.search("went to the shop"))
    check("1 each consequence marker works on its own",
          all(_RAMIFY.search(s) for s in ("from now on", "next time", "going forward", "do instead", "rather than this", "do it differently", "watch for it", "it changes how I work",
                                          "which means I act", "so I will go", "it needs to change", "I ought to go", "I should stop now", "I should always check")) and not _RAMIFY.search("went to the shop"))
    check("1 a claim with a consequence clears the bar (the source's coffee example)",
          ex("Coffee needs to be frozen because it still ages")["verdict"] == "fleeting" and ex("Coffee needs to be frozen because it still ages")["claim"]
          and ex("Coffee needs to be frozen because it still ages")["ramification"])
    check("1 a claim with nothing changing is skipped, with the reason", ex("programming is interesting because it is")["kind"] == "claim-no-consequence" and ex("programming is interesting because it is")["verdict"] == "skip"
          and ex("programming is interesting")["kind"] in ("log", "observation") and ex("programming is interesting")["verdict"] == "skip")
    check("1 a long claim with a consequence in your own words may go straight to permanent",
          ex("I realised that I only write well after a walk, which means I should stop forcing the morning writing block and go outside first")["verdict"] == "permanent"
          and ex("I forget coats because I rush, so I will pack one")["verdict"] == "fleeting" and len(_words("I forget coats because I rush, so I will pack one")) == 11
          and ex("I forget my coat because I rush, so I will pack it")["verdict"] == "permanent")
    check("1 a decision taking shape in a personal situation is skipped even with a claim and a consequence",
          ex("I should quit my job because the team does not listen")["kind"] == "situational" and ex("I should quit my job because the team does not listen")["verdict"] == "skip"
          and "situation" in ex("I need to end things with Sam because it is not working")["reason"])
    check("1 an empty fragment is skipped", ex("")["verdict"] == "skip" and ex(None)["verdict"] == "skip" and ex("   ")["kind"] == "empty")
    ent = [{"date": "2026-12-10", "text": "Felt overwhelmed by the planning spreadsheet again today."},
           {"date": "2026-12-17", "text": "The planning spreadsheet felt overwhelming once more this week."},
           {"date": "2026-12-27", "text": "Planning spreadsheet overwhelmed me, again, nothing else to say."}]
    frag = "The planning spreadsheet overwhelmed me again."
    check("1 recurrence finds earlier entries on the same theme within the window", find_recurrence(frag, ent[:2], T) == ["2026-12-10", "2026-12-17"]
          and find_recurrence(frag, ent[:1], datetime.date(2027, 2, 20)) == [] and find_recurrence("Short one.", ent, T) == [])
    check("1 an entry dated after today is ignored, and so is the fragment's own entry",
          find_recurrence(frag, ent[:2] + [{"date": "2026-12-30", "text": "The planning spreadsheet overwhelmed me yet again."}], T) == ["2026-12-10", "2026-12-17"]
          and find_recurrence(frag, ent[:2] + [{"date": "2026-12-11", "text": frag}], T) == ["2026-12-10", "2026-12-17"]
          and find_recurrence(frag, [{"date": "2026-12-11", "text": frag}], T) == [])
    long_frag = "Dependable routines rescue chaotic mornings, breakfast planning, shoes ready, calm departures."
    check("1 two shared words, or a low overlap ratio, is not a recurrence",
          find_recurrence(frag, [{"date": "2026-12-20", "text": "The planning spreadsheet is blue."}], T) == []
          and find_recurrence(long_frag, [{"date": "2026-12-20", "text": "Breakfast planning shoes ready calm."}], T) == ["2026-12-20"]
          and find_recurrence(long_frag, [{"date": "2026-12-20", "text": "Breakfast planning shoes."}], T) == []
          and len(_content(long_frag)) >= 8)
    check("1 forms of the same word meet through the crude stem", _stem("overwhelmed") == _stem("overwhelming") == "overwhelm" and _stem("cat") == "cat" and _stem("ages") == "ages" and _stem("planning") == "plann" and _stem("walked") == "walk")
    a = assess_fragment(frag, ent[:2], T)
    check("1 a thin observation that keeps coming back becomes a fleeting note, and says how many times",
          extraction_test(frag)["verdict"] == "skip" and a["verdict"] == "fleeting" and a["kind"] == "recurrence" and "3rd time" in a["reason"]
          and "first on 2026-12-10" in a["reason"] and "again on 2026-12-17" in a["reason"])
    check("1 one earlier mention is not yet a pattern, and a log is never upgraded",
          assess_fragment(frag, ent[:1], T)["verdict"] == "skip"
          and assess_fragment("Visited the garden centre with Sam again.", [{"date": "2026-12-20", "text": "Visited the garden centre with Sam."}, {"date": "2026-12-21", "text": "Visited the garden centre again."}], T)["verdict"] == "skip"
          and len(find_recurrence("Visited the garden centre with Sam again.", [{"date": "2026-12-20", "text": "Visited the garden centre with Sam."}], T)) == 1)
    check("1 ordinals read right", [_ord(n) for n in (2, 3, 4, 11, 12, 13, 21)] == ["nd", "rd", "th", "th", "th", "th", "st"])
    j = [{"date": "2026-12-22", "text": "Coffee needs to be frozen because it still ages. Went to the shop. I should meditate more."},
         {"date": "2026-12-23", "text": "I realised that deadlines only work when somebody else cares, which means I should stop setting private deadlines for myself and use dates instead."}]
    mj = mine_journal(j, ["Coffee should be frozen because it still ages, so I will freeze it"], T)
    check("1 your own list is judged first and nothing is dropped silently", len(mj["yours"]) == 1 and mj["yours"][0]["verdict"] != "skip" and mj["yours"][0]["reason"])
    check("1 only the gap is returned, not what you already listed", [g["date"] for g in mj["gap"]] == ["2026-12-23"] and "deadlines" in mj["gap"][0]["fragment"]
          and "might also have this one" in mj["gap"][0]["framing"] and mj["message"] is None)
    check("1 nothing new means it says so plainly, and the capture rule is always attached",
          mine_journal([{"date": "2026-12-22", "text": "Went to the shop. I should meditate more."}], [], T)["message"] == "Nothing new beyond your list."
          and "Never add a heading inside the journal entry" in mj["capture_rule"])
    before = json.dumps(j)
    mine_journal(j, [], T)
    check("1 it never changes its input", json.dumps(j) == before)
    nn = [{"path": "a.md", "tags": [], "modified": "2026-12-01"}, {"path": "b.md", "tags": ["resource"], "modified": "2026-12-01"},
          {"path": "c.md", "tags": ["career", "permanent"], "modified": "2026-12-27"}, {"path": "d.md", "tags": ["fleeting"], "modified": "2026-09-01"},
          {"path": "e.md", "tags": ["fleeting"], "modified": "2026-06-01"}, {"path": "f.md", "tags": ["fleeting"], "modified": "2026-12-20"},
          {"path": "g.md", "tags": ["literature"], "has_refs": False, "modified": "2026-12-20"}, {"path": "h.md", "tags": ["literature"], "has_refs": True}]
    wk = weak_note_candidates(nn, T)
    check("1 weak-note candidates come by structure, in the source's order, stale fleeting oldest first",
          [(c["path"], c["why"]) for c in wk] == [("a.md", "untagged"), ("b.md", "legacy resource tag"), ("c.md", "declined topic tag"),
                                                   ("e.md", "stale fleeting"), ("d.md", "stale fleeting"), ("g.md", "literature without a source")])
    check("1 a fleeting note at exactly the stale limit is not yet stale",
          not any(c["path"] == "x" for c in weak_note_candidates([{"path": "x", "tags": ["fleeting"], "modified": "2026-10-29"}], T))
          and any(c["path"] == "x" for c in weak_note_candidates([{"path": "x", "tags": ["fleeting"], "modified": "2026-10-28"}], T)))

    # ---- row 2
    adr = render_adr(1, "Note maturity lifecycle", "2026-12-28", "Accepted", "Notes arrive at different stages.", "Three stages.",
                     [("No stages", "rejected: every note looks the same"), "A plain second option."], ["A fleeting backlog is a system issue.", "Maturity is a tag."])
    check("2 a rendered ADR has the header, date, status and all four sections, and validates",
          adr.startswith("# 0001: Note maturity lifecycle\n") and "**Date**: 2026-12-28" in adr and "**Status**: Accepted" in adr and all(("## " + s) in adr for s in ADR_SECTIONS)
          and validate_adr(adr, "0001-note-maturity-lifecycle.md") == [] and "**No stages**: rejected" in adr)
    check("2 rendering refuses a bad status, a missing part or a bad date",
          _raises(lambda: render_adr(1, "t", "2026-12-28", "Maybe", "c", "d", ["a"], ["x"])) and _raises(lambda: render_adr(1, "t", "2026-12-28", "Accepted", "", "d", ["a"], ["x"]))
          and _raises(lambda: render_adr(1, "t", "2026-12-28", "Accepted", "c", "d", [], ["x"])) and _raises(lambda: render_adr(1, "t", "2026-12-28", "Accepted", "c", "d", ["a"], []))
          and _raises(lambda: render_adr(1, "t", "not-a-date", "Accepted", "c", "d", ["a"], ["x"])) and render_adr(2, "t", "2026-12-28", "Superseded by 0003", "c", "d", ["a"], ["x"]))
    check("2 validation names each problem",
          validate_adr("no header") == ["the first line must be '# NNNN: Title'"]
          and "filename number 0002 does not match header 0001" in validate_adr(adr, "0002-note-maturity-lifecycle.md")
          and "filename slug does not match the title" in validate_adr(adr, "0001-other.md") and "filename must be NNNN-slug.md" in validate_adr(adr, "adr.md")
          and "missing **Date**" in validate_adr(adr.replace("**Date**: 2026-12-28\n", ""), "0001-note-maturity-lifecycle.md")
          and "**Date** is not a date" in validate_adr(adr.replace("2026-12-28", "soon"))
          and "missing **Status**" in validate_adr(adr.replace("**Status**: Accepted\n", ""))
          and "**Status** must be Proposed, Accepted, Deprecated or 'Superseded by NNNN'" in validate_adr(adr.replace("Accepted", "Done"))
          and "missing section: Consequences" in validate_adr(adr.split("## Consequences")[0])
          and "empty section: Decision" in validate_adr(adr.replace("Three stages.", "")))
    check("2 slugs and filenames", slugify("Waiting state: who or what?") == "waiting-state-who-or-what" and adr_filename(7, "Two-level scheduling") == "0007-two-level-scheduling.md"
          and _raises(lambda: slugify("!!!")))
    check("2 the next number is one past the highest, and 1 for none", next_adr_number(["0001-a.md", "0003-b.md", "notes.md", "docs/0004-c.md"]) == 5 and next_adr_number([]) == 1)
    check("2 a decision is ADR-worthy if any one of the source's three tests holds",
          is_adr_worthy(non_obvious=True) and is_adr_worthy(likely_second_guessed=True) and is_adr_worthy(reasoning_not_apparent=True) and not is_adr_worthy())
    a2 = render_adr(2, "Second", "2026-12-28", "Superseded by 0009", "c", "d", ["a"], ["x"])
    ix = adr_index({"0001-note-maturity-lifecycle.md": adr, "0002-second.md": a2})
    check("2 the index lists ADRs in order, and flags a supersede pointing nowhere", [r["number"] for r in ix["adrs"]] == [1, 2]
          and any("superseded by 0009, which does not exist" in p for p in ix["problems"]))
    ix2 = adr_index({"0001-note-maturity-lifecycle.md": adr, "0003-third.md": render_adr(3, "Third", "2026-12-28", "Accepted", "c", "d", ["a"], ["x"])})
    check("2 a gap in the numbers is reported, not filled", any("missing 0002" in p for p in ix2["problems"]))
    ix3 = adr_index({"0001-note-maturity-lifecycle.md": adr, "0001-wrong.md": adr.replace("Note maturity lifecycle", "Dup")})
    check("2 a number used twice and a bad file are both reported", any("used twice" in p for p in ix3["problems"]) and any("0001-wrong.md" in p for p in ix3["problems"])
          and adr_index({"0001-x.md": adr})["problems"] != [] and adr_index({})["problems"] == [])

    # ---- row 4
    check("4 questions come one at a time, in order, and skip the ones that do not apply",
          next_question({})["id"] == "vault" and next_question({"vault": "new"})["id"] == "tracking" and next_question({"vault": "existing"})["id"] == "existing"
          and next_question({"vault": "new", "tracking": "obsidian"}) is None and next_question({"vault": "new", "tracking": "external"})["id"] == "manager"
          and next_question({"vault": "new", "tracking": "external", "manager": "Todoist"}) is None)
    sets = {"obsidian": ["end-the-day", "brag"], "external": ["end-the-day", "start-the-day", "brag"]}
    pl_ = scaffold_plan({"vault": "new", "tracking": "obsidian"}, ["end-the-day", "brag"], sets, skeleton_dirs=["Projects", "Archive", "Daily"], existing_dirs=["Daily"])
    check("4 a new vault gets only the skeleton folders it lacks, and the right skills for how you track",
          pl_["create_dirs"] == ["Projects", "Archive"] and pl_["install_skills"] == ["end-the-day", "brag"] and pl_["unavailable_skills"] == []
          and "#task" in pl_["next_steps"][0])
    pe = scaffold_plan({"vault": "existing", "tracking": "external", "manager": "Todoist", "existing": {"daily": "Journal", "templates": ""}}, ["end-the-day"], sets, skeleton_dirs=["Projects"])
    check("4 an existing vault gets nothing created, only offers for what is missing, under your own names; skills that are not shipped are named",
          pe["create_dirs"] == [] and any("templates" in n for n in pe["notes"]) and any("projects" in n for n in pe["notes"]) and not any("daily" in n for n in pe["notes"])
          and pe["install_skills"] == ["end-the-day"] and pe["unavailable_skills"] == ["start-the-day", "brag"] and "Todoist" in pe["next_steps"][0])
    check("4 a bad answer is refused", _raises(lambda: scaffold_plan({"vault": "maybe", "tracking": "obsidian"}, [], sets)) and _raises(lambda: scaffold_plan({"vault": "new", "tracking": "pigeon"}, [], sets)))
    with tempfile.TemporaryDirectory() as td:
        src, vault = os.path.join(td, "src"), os.path.join(td, "vault")
        os.makedirs(os.path.join(src, "skills", "setup")); os.makedirs(os.path.join(src, ".git")); os.makedirs(vault); os.makedirs(os.path.join(src, "docs"))
        open(os.path.join(src, "skills", "setup", "SKILL.md"), "w").write("setup skill")
        open(os.path.join(src, "README.md"), "w").write("readme"); open(os.path.join(src, ".git", "config"), "w").write("secret")
        open(os.path.join(src, "docs", "a.md"), "w").write("doc")
        os.makedirs(os.path.join(src, "pkg", "__pycache__")); os.makedirs(os.path.join(src, "node_modules")); open(os.path.join(src, "pkg", "__pycache__", "x.pyc"), "w").write("x")
        open(os.path.join(src, "node_modules", "y.js"), "w").write("y")
        open(os.path.join(vault, "my-note.md"), "w").write("mine")
        ops = stage_plan(src, vault)
        check("4 the plan lists every operation and writes nothing", not os.path.exists(os.path.join(vault, ".claude")) and any(o[0] == "copy" for o in ops))
        check("4 nothing in the plan is outside .claude, and .git is never copied",
              all(os.path.abspath(_dest(o)).startswith(os.path.join(vault, ".claude") + os.sep) for o in ops) and not any(".git" in str(o) for o in ops)
              and not any("__pycache__" in str(o) or "node_modules" in str(o) for o in ops) and any(str(o).endswith("pkg')") or "pkg" in str(o) for o in ops))
        r = apply_stage(ops)
        st = os.path.join(vault, ".claude", ".template-source")
        check("4 applying stages the repo and installs only the setup skill, and leaves your notes alone",
              os.path.isfile(os.path.join(st, "README.md")) and os.path.isfile(os.path.join(st, "docs", "a.md")) and not os.path.exists(os.path.join(st, ".git"))
              and open(os.path.join(vault, ".claude", "skills", "setup", "SKILL.md")).read() == "setup skill" and open(os.path.join(vault, "my-note.md")).read() == "mine"
              and r["copied"] >= 3 and sorted(os.listdir(os.path.join(vault, ".claude"))) == [".template-source", "skills"])
        check("4 staging twice is safe", apply_stage(stage_plan(src, vault))["copied"] == r["copied"])
        self_plan = stage_plan(vault, vault)
        check("4 a vault inside the source does not copy the staging folder into itself",
              any(o[0] == "copy" and o[1] == os.path.join(vault, "my-note.md") for o in self_plan)
              and not any(o[0] == "copy" and o[1].startswith(os.path.join(vault, ".claude", ".template-source") + os.sep) for o in self_plan))
        check("4 an operation aimed outside .claude is refused",
              _raises(lambda: check_plan_inside([("copy", "/a", os.path.join(td, "elsewhere", "x"))], os.path.join(vault, ".claude")))
              and _raises(lambda: check_plan_inside([("mkdir", vault)], os.path.join(vault, ".claude")))
              and _raises(lambda: check_plan_inside([("write", os.path.join(vault, ".claude-evil", "x"), "c")], os.path.join(vault, ".claude")))
              and check_plan_inside([("mkdir", os.path.join(vault, ".claude", "a"))], os.path.join(vault, ".claude")) is None)
        check("4 bad input is refused", _raises(lambda: stage_plan(src, os.path.join(td, "nope"))) and _raises(lambda: stage_plan(os.path.join(td, "nope"), vault))
              and _raises(lambda: stage_plan(src, vault, name="../escape")) and _raises(lambda: stage_plan(src, vault, name="a b")))
        check("4 unstage removes only a folder this tool staged", unstage(vault)["removed"] and not os.path.exists(st) and unstage(vault)["why"] == "nothing staged")
        os.makedirs(os.path.join(vault, ".claude", ".mine")); open(os.path.join(vault, ".claude", ".mine", "x"), "w").write("keep")
        check("4 unstage leaves a folder you made alone", unstage(vault, "mine")["removed"] is False and os.path.exists(os.path.join(vault, ".claude", ".mine", "x")))

    # ---- row 5
    sample = "# Title\nintro words here\n## Part one\n" + "word " * 10 + "\n## Part two\n" + "more " * 5
    rep = skill_size_report(sample)
    check("5 words are counted by section", rep["words"] == len(sample.split()) and ("Part one", 10) in rep["sections"] and ("Part two", 5) in rep["sections"] and rep["placeholders"] == [])
    check("5 an unfilled placeholder is found", skill_size_report("a {{name}} and <USER_NAME> and TODO and TBD")["placeholders"] == ["{{name}}", "<USER_NAME>", "TODO", "TBD"]
          and skill_size_report("all filled in")["placeholders"] == [] and rep["reference_template_words"] == 4728)
    try:
        import adhd_mature as mat
        full = mat.generate_full_skill(mat.EXAMPLE_FULL_PROFILE)
        fr = skill_size_report(full)
        check("5 the shipped full example has no unfilled placeholder and a real size", fr["placeholders"] == [] and fr["words"] > 500 and len(fr["sections"]) >= 5)
    except (ImportError, AttributeError):
        check("5 the shipped full example could be sized", False)

    # ---- row 7
    with tempfile.TemporaryDirectory() as td:
        ob = os.path.join(td, ".obsidian")
        os.makedirs(os.path.join(ob, "plugins", "obsidian-tasks-plugin")); os.makedirs(os.path.join(ob, "plugins", "templater-obsidian")); os.makedirs(os.path.join(td, "templates"))
        wj = lambda p, d: open(os.path.join(ob, p), "w", encoding="utf-8").write(json.dumps(d))
        wj("community-plugins.json", ["templater-obsidian", "dataview", "obsidian-tasks-plugin"])
        wj("plugins/obsidian-tasks-plugin/data.json", {"globalFilter": "#task"})
        wj("plugins/templater-obsidian/data.json", {"templates_folder": "templates", "folder_templates": [{"folder": "Daily", "template": "templates/Daily.md"}]})
        open(os.path.join(td, "templates", "Daily.md"), "w", encoding="utf-8").write('<%* tR += "ok" %>\n')
        r = check_obsidian_setup(td)
        check("7 a correct setup passes with no problems and no notes", r == {"problems": [], "notes": [], "ok": True})
        wj("plugins/obsidian-tasks-plugin/data.json", {"globalFilter": ""})
        r = check_obsidian_setup(td)
        check("7 a missing Tasks global filter is the load-bearing failure, and it says what goes wrong",
              not r["ok"] and any("global filter" in p and "not '#task'" in p and "day skills" in p for p in r["problems"]))
        wj("plugins/obsidian-tasks-plugin/data.json", {"globalFilter": "#todo"})
        check("7 a different filter is also wrong; with an external manager it is only a note",
              not check_obsidian_setup(td)["ok"] and check_obsidian_setup(td, "external")["ok"] and any("global filter" in n for n in check_obsidian_setup(td, "external")["notes"]))
        wj("plugins/obsidian-tasks-plugin/data.json", {"globalFilter": "#task"})
        open(os.path.join(td, "templates", "Daily.md"), "w", encoding="utf-8").write('line one\n<%* tR += \u201cbad\u201d %>\n')
        r = check_obsidian_setup(td)
        check("7 a curly quote in a Templater script is found, with file and line", any("curly quote" in p and "templates/Daily.md line 2" in p for p in r["problems"]))
        check("7 curly quotes outside a script block are fine", find_smart_quotes("She said \u201chello\u201d\n<% tp.date.now() %>") == [] and find_smart_quotes("<%*\nx = \u2018a\u2019\n%>") == [2])
        wj("plugins/templater-obsidian/data.json", {"templates_folder": "", "folder_templates": []})
        check("7 no template folder is a problem; no folder templates is a note",
              any("no template folder" in p for p in check_obsidian_setup(td)["problems"]))
        wj("plugins/templater-obsidian/data.json", {"templates_folder": "templates", "folder_templates": []})
        open(os.path.join(td, "templates", "Daily.md"), "w", encoding="utf-8").write("fine\n")
        r = check_obsidian_setup(td)
        check("7 empty folder templates only produce a note", r["ok"] and any("no folder templates" in n for n in r["notes"]))
        wj("plugins/templater-obsidian/data.json", {"templates_folder": "nowhere"})
        check("7 a template folder that does not exist is a problem", any("does not exist" in p for p in check_obsidian_setup(td)["problems"]))
        wj("community-plugins.json", ["dataview"])
        r = check_obsidian_setup(td)
        check("7 plugins that are not enabled are named, including Tasks only when you track in Obsidian",
              "plugin not enabled: templater-obsidian" in r["problems"] and "plugin not enabled: obsidian-tasks-plugin" in r["problems"]
              and "plugin not enabled: obsidian-tasks-plugin" not in check_obsidian_setup(td, "external")["problems"])
        os.remove(os.path.join(ob, "plugins", "obsidian-tasks-plugin", "data.json")); wj("community-plugins.json", ["templater-obsidian", "dataview", "obsidian-tasks-plugin"])
        check("7 an enabled plugin with no settings file yet is told to open its settings", any("no settings file yet" in p and "Tasks" in p for p in check_obsidian_setup(td)["problems"]))
    with tempfile.TemporaryDirectory() as td:
        check("7 a vault with no .obsidian folder reports the plugins missing instead of crashing", not check_obsidian_setup(td)["ok"] and len(check_obsidian_setup(td)["problems"]) == 3)

    # ---- row 8
    pls = [{"name": "gtd", "description": "Task skills", "source": "./gtd"}, {"name": "brain", "description": "Notes skills", "source": "./brain"}]
    mk = render_marketplace("my-skills", "Sam", pls)
    d = json.loads(mk)
    check("8 a rendered marketplace has the schema, the owner and every plugin, and validates",
          d["$schema"] == SCHEMA_URL and d["owner"] == {"name": "Sam"} and [p["name"] for p in d["plugins"]] == ["gtd", "brain"] and validate_marketplace(d) == [] and mk.endswith("}\n"))
    check("8 an owner email is kept only if given", "email" not in d["owner"] and json.loads(render_marketplace("m", "Sam", pls, "s@example.com"))["owner"]["email"] == "s@example.com")
    check("8 names must be lowercase hyphenated, unique, and described",
          any("name must be lowercase" in p for p in validate_marketplace(dict(d, name="My Skills")))
          and any("listed twice" in p for p in validate_marketplace(dict(d, plugins=pls + [pls[0]])))
          and any("description is missing" in p for p in validate_marketplace(dict(d, plugins=[{"name": "a", "source": "./a"}])))
          and any("name must be lowercase" in p for p in validate_marketplace(dict(d, plugins=[{"name": "A_b", "description": "x", "source": "./a"}]))))
    check("8 a source must be a folder inside the repo",
          all(any("inside the repo" in p for p in validate_marketplace(dict(d, plugins=[{"name": "a", "description": "x", "source": s}]))) for s in ("gtd", "/abs/path", "./../escape", "../x", "./a/../../b"))
          and validate_marketplace(dict(d, plugins=[{"name": "a", "description": "x", "source": "./a/b"}])) == [])
    check("8 owner and plugin list are required", any("owner.name" in p for p in validate_marketplace(dict(d, owner={}))) and any("non-empty list" in p for p in validate_marketplace(dict(d, plugins=[])))
          and validate_marketplace([]) == ["the file must hold one JSON object"] and any("must be an object" in p for p in validate_marketplace(dict(d, plugins=["x"]))))
    check("8 render refuses what validate would", _raises(lambda: render_marketplace("Bad Name", "Sam", pls)) and _raises(lambda: render_marketplace("ok", "", pls)))
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "gtd"))
        check("8 with a root, a source folder that does not exist is flagged", validate_marketplace(d, td) == ["brain: source folder does not exist: ./brain"])
    mine = open(os.path.abspath(__file__), encoding="utf-8").read() if "__file__" in globals() else ""
    check("no literal em-dash in this module", "\u2014" not in mine)
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nadhd_niche.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Niche features: checks and plans (reporting only).")
    p.add_argument("--test", action="store_true", help="run the built-in self-test")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("mine", help="mine journal entries (JSON list of {date,text}) against your own list (JSON list of text)")
    s.add_argument("entries"); s.add_argument("--list"); s.add_argument("--today", default=datetime.date.today().isoformat())
    s = sub.add_parser("weak", help="find structurally weak notes in a vault (read only)")
    s.add_argument("vault"); s.add_argument("--today", default=datetime.date.today().isoformat()); s.add_argument("--limit", type=int, default=20)
    s = sub.add_parser("adr", help="check a folder of ADRs, or print the next filename")
    s.add_argument("folder"); s.add_argument("--next", metavar="TITLE")
    s = sub.add_parser("setup-check", help="check the Obsidian plugin settings")
    s.add_argument("vault"); s.add_argument("--tracking", default="obsidian", choices=("obsidian", "external"))
    s = sub.add_parser("stage", help="plan, or with --apply do, the staging of a repo into a vault's .claude folder")
    s.add_argument("source"); s.add_argument("vault"); s.add_argument("--apply", action="store_true")
    s = sub.add_parser("marketplace", help="check a marketplace.json")
    s.add_argument("file"); s.add_argument("--root")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.cmd == "mine":
        r = mine_journal(json.load(open(a.entries, encoding="utf-8")), json.load(open(a.list, encoding="utf-8")) if a.list else [], a.today)
        print(json.dumps(r, indent=2))
    elif a.cmd == "weak":
        found = []
        for dp, dn, fns in os.walk(a.vault):
            dn[:] = [d for d in dn if not d.startswith(".") and d not in ("04-Archives", "Archive", "graphify-out", "node_modules")]
            for f in fns:
                if f.endswith(".md"):
                    fp = os.path.join(dp, f)
                    try:
                        txt = open(fp, encoding="utf-8", errors="replace").read()
                    except OSError:
                        continue
                    found.append({"path": os.path.relpath(fp, a.vault), "tags": notes.note_tags(txt),
                                  "modified": datetime.date.fromtimestamp(os.path.getmtime(fp)).isoformat(), "has_refs": bool(re.search(r"^(source|url|ref)\w*:", txt, re.M | re.I))})
        c = weak_note_candidates(found, a.today)
        for x in c[:a.limit]:
            print("%-28s %s" % (x["why"], x["path"]))
        print("%d candidate(s) from %d notes" % (len(c), len(found)))
    elif a.cmd == "adr":
        if a.next:
            names = os.listdir(a.folder) if os.path.isdir(a.folder) else []
            print(adr_filename(next_adr_number(names), a.next))
        else:
            files = {f: open(os.path.join(a.folder, f), encoding="utf-8").read() for f in sorted(os.listdir(a.folder)) if re.match(r"^\d{4}-", f)}
            ix = adr_index(files)
            for r in ix["adrs"]:
                print("%04d %-12s %s" % (r["number"], r["status"], r["title"]))
            print("\n".join(ix["problems"]) or "no problems")
            return 1 if ix["problems"] else 0
    elif a.cmd == "setup-check":
        r = check_obsidian_setup(a.vault, a.tracking)
        print("\n".join(["PROBLEM " + x for x in r["problems"]] + ["NOTE " + x for x in r["notes"]]) or "all good")
        return 0 if r["ok"] else 1
    elif a.cmd == "stage":
        ops = stage_plan(a.source, a.vault)
        if a.apply:
            print(apply_stage(ops))
        else:
            print("\n".join("%s %s" % (o[0], _dest(o)) for o in ops[:15]) + ("\n... %d operations (use --apply to run them)" % len(ops)))
    elif a.cmd == "marketplace":
        probs = validate_marketplace(json.load(open(a.file, encoding="utf-8")), a.root)
        print("\n".join(probs) or "no problems")
        return 1 if probs else 0
    else:
        p.print_help()
    return 0


def _cli(argv=None):
    try:
        return main(argv)
    except (ValueError, OSError, KeyError) as e:   # a clear message, not a traceback, for bad input
        print("error: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(_cli())
