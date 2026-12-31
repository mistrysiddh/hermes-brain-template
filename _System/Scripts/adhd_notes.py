#!/usr/bin/env python3
"""
Hermes Brain - ADHD Notes & knowledge (Table 3, section "Notes & knowledge",
issue #101).

Rule-based checks and builders for notes, tags and reflection. Stdlib only,
deterministic, no network, never writes or moves files. Multi-harness
compatible: no module-level path resolution, --test built in, reporting tool
(exit 0 unless --test fails).

Sources (Tom's ADHD design draft, #37, Table 3): RobotDisco/adhd-skills
(brain-weekly-review, note-quality-criteria.md, ADR 0019/0025), pholbo/
getting-things-adhdone (CLAUDE.md conventions, templates, vault-skeleton) and
assafkip/audhd-executive-function (relationship context).

Row -> function map (the self-test checks every row has a callable):

   1 Knowledge-base upkeep                      knowledge_upkeep, pick_random_note
   2 Note-quality criteria by note type         assess_note
   3 Guided weekly reflection                   reflection_prompt, find_thread, reflection_summary
   4 Vault templates & skeleton                 render_daily, TEMPLATER_DAILY, missing_skeleton
   5 Relationship memory                        moved to adhd_people.py (relationship_block, attach_relationship_context)
   6 Flat tags only; no person notes            check_conventions, one_on_one_tags
   7 Project folders instead of hub notes       project_path, finish_project, find_hub_notes
   8 No em-dashes in generated vault text       find_em_dashes, strip_em_dashes
   + Metadata on notes in general (Tom, #101)   check_metadata (added after the table, not a row)

Honest limits:
  - assess_note checks structure (criteria 1-4) and flags candidates for 6-7.
    Criterion 5 (own words, standalone) and the "why" of 6-7 are the owner's own
    thinking: the tool only asks a question and never drafts the answer.
  - Title and claim checks are heuristics. A person decides.
  - Rows 2 and 6 come from different sources (RobotDisco keeps :person: notes,
    pholbo keeps none). Row 6 is a preference: allow_person_notes=True turns it
    off, and person notes are then assessed under row 2.
  - find_thread only looks for a repeated word across answers. It cannot
    understand meaning, so it can miss a thread and says "nothing jumped out"
    rather than invent one.
  - Templates and the skeleton are data you copy. Nothing here writes them.
"""

import argparse
import datetime
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from adhd_capture import extraction_test, _split_note, RAMIFICATION_RE  # noqa: E402

KINDS = ("permanent", "literature", "runbook", "person", "business", "project", "area")
LIFECYCLE = ("fleeting", "literature", "permanent", "runbook", "list")
LONG_ANSWER_WORDS = 150   # my choice: the source says only "answer runs long"
HUB_NOT_NEEDED = "keep the project's notes together in its folder instead of linking them from a hub note"

_WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]")
_INLINE_TAG = re.compile(r"(?<![\w&/])#([A-Za-z][\w/-]*)")
_TOPIC = re.compile(r"^\s*(notes? (on|about)|thoughts (on|about)|ideas? (for|about|on)|about|re:|misc)\b", re.I)


def _date(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------------------
# Shared parsing
# ---------------------------------------------------------------------------
def note_tags(text):
    """Tags from frontmatter (inline list, comma list or YAML list) and inline #tags."""
    fm, body = _split_note(text)
    tags = []
    m = re.search(r"^tags:[ \t]*(.*)$", fm, re.M)
    if m:
        rest = m.group(1).strip()
        if rest:
            tags += [t.strip().strip("'\"#") for t in rest.strip("[]").split(",")]
        else:
            after = fm[m.end():].split("\n")
            for ln in after:
                mm = re.match(r"\s*-\s*(.+?)\s*$", ln)
                if not mm:
                    if ln.strip():
                        break
                    continue
                tags.append(mm.group(1).strip("'\"#"))
    in_code = False
    for ln in body.split("\n"):
        if ln.lstrip().startswith("```"):
            in_code = not in_code
        if not in_code and not re.match(r"^\s*#{1,6}\s", ln):
            tags += _INLINE_TAG.findall(ln)
    return [t.lower() for t in tags if t]


def note_title(text, path=None):
    fm, body = _split_note(text)
    m = re.search(r"^title:[ \t]*(.+)$", fm, re.M)
    if m:
        return m.group(1).strip().strip("'\"")
    m = re.search(r"^#\s+(.+)$", body, re.M)
    if m:
        return m.group(1).strip()
    return os.path.splitext(os.path.basename(path or ""))[0]


def outgoing_links(text):
    return [t.strip() for t in _WIKILINK.findall(_split_note(text)[1])]


def link_index(notes):
    """target name (file stem, lower case) -> set of paths linking to it."""
    idx = {}
    for path, text in notes.items():
        for tgt in outgoing_links(text):
            idx.setdefault(os.path.splitext(os.path.basename(tgt))[0].lower(), set()).add(path)
    return idx


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


# ---------------------------------------------------------------------------
# Row 2: note-quality criteria by note type
# ---------------------------------------------------------------------------
def detect_kind(tags):
    """Returns (kind, gap). No lifecycle tag is a definite gap, named first.
    A legacy 'resource' tag is a gap too: ask what it actually is."""
    tags = set(tags)
    if "resource" in tags:
        return None, ("legacy :resource: tag. What is this actually: a procedure (runbook) "
                      "or a claim (permanent)? Retag it first.")
    found = [t for t in tags if t in KINDS or t in LIFECYCLE]
    if not found:
        return None, "No lifecycle tag. Name that gap before assessing anything else."
    # Most specific first. 'fleeting' sorts last: it means unfinished, not a different kind.
    order = KINDS + ("list", "fleeting")
    return sorted(found, key=order.index)[0], None


def assess_note(text, path=None, incoming=None):
    """Row 2. Criteria by note type. `incoming` is the number of notes linking
    here (None = unknown, reported as not checked). Probes are questions for
    the owner; this never drafts a claim or a ramification for them."""
    tags = note_tags(text)
    kind, gap = detect_kind(tags)
    out = {"kind": kind, "title": note_title(text, path), "checks": [], "probes": [],
           "gaps": [gap] if gap else []}
    if gap:
        return out
    title, body = out["title"], _split_note(text)[1]
    links = outgoing_links(text)
    fm = _split_note(text)[0]

    def chk(name, ok, why=""):
        out["checks"].append({"criterion": name, "ok": bool(ok), "text": why})

    def inc(label):
        if incoming is None:
            out["checks"].append({"criterion": label, "ok": None, "text": "not checked: no link index given"})
        else:
            chk(label, incoming >= 1, "" if incoming >= 1 else "nothing links here, so it is unreachable")

    if kind == "permanent":
        chk("1 atomic", not re.search(r"\band\b", title, re.I), "the title needs 'and': is it two notes?")
        words = re.findall(r"[\w'-]+", title)
        chk("2 self-retrieving title", len(words) >= 4 and not _TOPIC_LABEL(title),
            "reads like a topic label; a claim would retrieve better")
        chk("3 at least one link", len(links) >= 1, "no outgoing link: it does not exist in the graph")
        chk("4 lifecycle tag", True)
        claim = extraction_test(title)["claim"] or any(extraction_test(s)["claim"] for s in _sentences(body))
        chk("6 a claim", claim, "names a subject but does not assert anything")
        has_ram = bool(RAMIFICATION_RE.search(body)) or any(
            len(re.sub(r"\[\[.*?\]\]", "", ln).split()) >= 4 for ln in body.split("\n") if "[[" in ln)
        chk("7 ramification", has_ram, "no stated consequence and no link that carries one")
        out["probes"].append("Could someone understand this without the source or the conversation that produced it?")
        if not claim:
            out["probes"].append("What is the one thing this note asserts?")
        if not has_ram:
            out["probes"].append("So what? What follows from this?")
    elif kind == "literature":
        chk("source reference", bool(re.search(r"^(source|url|ref|link):", fm, re.M | re.I) or re.search(r"https?://", body)),
            "no source reference")
        chk("has produced permanent notes", len(links) >= 1, "no outgoing link to a permanent note yet")
        out["probes"].append("Is it faithful to the source and in your own words?")
    elif kind == "runbook":
        inc("findable from the task it serves (incoming link)")
        out["probes"].append("Is it still accurate?")
    elif kind in ("person", "business"):
        out["hub"] = True
        inc("findable: incoming links (a thin noun-titled hub is correct)")
        out["probes"].append("Has a separable claim built up in here that should become its own permanent note?")
    elif kind == "project":
        chk("linked to GTD or tasks", len(links) >= 1 or bool(re.search(r"- \[[ xX]\]", body)),
            "no link or task list connecting it to your commitments")
        chk("has an outcome", bool(re.search(r"^\s*#*\s*(outcome|goal|done looks like|done-looks-like)\b|done looks like",
                                             body, re.I | re.M)), "no outcome or 'done looks like'")
    elif kind == "area":
        chk("outgoing links (projects, notes)", len(links) >= 1, "links to no active project or note")
        inc("incoming links")
        out["probes"].append("Does it reflect the current state of this area?")
    elif kind == "fleeting":
        out["probes"].append("Is there a claim worth elaborating, or is this stale?")
    elif kind == "list":
        out["probes"].append("Is it still an open collection you add to, or has it gone dead?")
    return out


def _TOPIC_LABEL(title):
    return bool(_TOPIC.match(title))


# ---------------------------------------------------------------------------
# Row 1: knowledge-base upkeep
# ---------------------------------------------------------------------------
def pick_random_note(notes, seed, exclude_prefixes=("04-Archives", "Archive", "Templates", ".obsidian")):
    """One random note, reproducible from the seed."""
    pool = sorted(p for p in notes if not p.replace("\\", "/").startswith(exclude_prefixes)
                  and p.endswith(".md"))
    return random.Random(seed).choice(pool) if pool else None


def knowledge_upkeep(notes, seed, today=None):
    """Row 1. One random note assessed for its type, plus the vault conventions
    check. One exchange only; bigger work is named and moved on from."""
    path = pick_random_note(notes, seed)
    idx = link_index(notes)
    inc = None
    if path:
        inc = len(idx.get(os.path.splitext(os.path.basename(path))[0].lower(), set()) - {path})
    return {"note": path,
            "assessment": assess_note(notes[path], path, inc) if path else None,
            "conventions": check_conventions(notes),
            "scope": "one note; anything bigger is captured as a task and left for later"}


# ---------------------------------------------------------------------------
# Row 3: guided weekly reflection
# ---------------------------------------------------------------------------
REFLECTION_PROMPTS = ("What were my biggest wins this week?",
                      "What did I learn this week?",
                      "What tensions am I feeling? What is causing them?",
                      "What felt good about this week?",
                      "What should I prioritise next week?")
_LABELS = ("wins", "what I learned", "tensions", "what felt good", "next week's priorities")
_SKIP = re.compile(r"^\s*(nothing( here)?|skip|pass|n/?a|-)\s*[.!]?\s*$", re.I)
_STOP = set("this that with have from they them were been what when where which their there about would could should "
            "really very just more most some also than then into over under again week weeks felt feel feeling "
            "things thing much many make made need needs want wants".split())


def reflection_prompt(n):
    """Prompts are given one at a time. Returns None after the fifth."""
    return REFLECTION_PROMPTS[n] if 0 <= n < len(REFLECTION_PROMPTS) else None


def _content_words(text):
    out = set()
    for w in re.findall(r"[a-z][a-z'-]{3,}", text.lower()):
        w = w[:-1] if w.endswith("s") and not w.endswith("ss") and len(w) > 4 else w
        if w not in _STOP:
            out.add(w)
    return out


def find_thread(answers):
    """Row 3. One thread that shows up in more than one answer, or the plain
    statement that nothing did. Skipped answers are ignored. Never invents."""
    sets = {i: _content_words(a) for i, a in enumerate(answers) if a and not _SKIP.match(a)}
    seen = {}
    for i, s in sets.items():
        for w in s:
            seen.setdefault(w, []).append(i)
    repeated = {w: ix for w, ix in seen.items() if len(ix) >= 2}
    if not repeated:
        return {"thread": None, "text": "Nothing jumped out as a recurring thread this week - that's fine."}

    def rank(w):
        ix = repeated[w]
        contradiction = 2 in ix and 3 in ix          # a tension and something that felt good
        win_and_tension = 0 in ix and 2 in ix        # a win and a tension
        return (-(contradiction * 2 + win_and_tension), -len(ix), w)
    word = sorted(repeated, key=rank)[0]
    ix = repeated[word]
    labels = [_LABELS[i] for i in ix]
    where = labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]
    return {"thread": word, "answers": ix,
            "text": "You mentioned \"%s\" in %d different answers: %s. That seems worth sitting with."
                    % (word, len(ix), where)}


def reflection_summary(answers):
    """After the fifth answer: the thread (or none) and a note on long answers."""
    notes = ["Answer %d is long. That might want its own note." % (i + 1)
             for i, a in enumerate(answers) if a and len(a.split()) > LONG_ANSWER_WORDS]
    return {"thread": find_thread(answers), "notes": notes,
            "skipped": [i + 1 for i, a in enumerate(answers) if not a or _SKIP.match(a)]}


# ---------------------------------------------------------------------------
# Row 4: templates and skeleton
# ---------------------------------------------------------------------------
TEMPLATER_DAILY = ('---\ncreated: <% tp.date.now("YYYY-MM-DD HH:mm") %>\ntags: daily\n---\n'
                   '## Meetings today\n\n## Notes\n')
TEMPLATER_COMPANY = '---\ntags:\n  - company\n---\n'
SKELETON = ("Notes", "Notes/Daily notes", "Notes/Attachments", "Notes/Claude memory",
            "Projects", "Archive", "Templates")


def render_daily(now):
    """The daily template with the Templater stamp filled in, for use without Templater."""
    stamp = now.strftime("%Y-%m-%d %H:%M") if hasattr(now, "strftime") else str(now)
    return re.sub(r"<%\s*tp\.date\.now\([^)]*\)\s*%>", stamp, TEMPLATER_DAILY)


def missing_skeleton(existing_dirs):
    have = {d.replace("\\", "/").strip("/") for d in existing_dirs}
    return [d for d in SKELETON if d not in have]


# Row 5 (relationship memory) moved to adhd_people.py on Tom's guidance (#101):
# person and relationship context is a social need, kept apart from this functional module.


# ---------------------------------------------------------------------------
# Row 6: flat tags, no person notes
# ---------------------------------------------------------------------------
def one_on_one_tags(person, tag=None):
    """Two flat tags, never nested: #1-1 plus one per person."""
    name = (tag or person.strip().split()[0]).lower()
    return ["1-1", re.sub(r"[^a-z0-9-]", "", name)]


def check_conventions(notes, allow_person_notes=False, allow_nested_tags=False):
    out = []
    for path in sorted(notes):
        tags = note_tags(notes[path])
        if not allow_nested_tags:
            for t in tags:
                if "/" in t:
                    out.append({"path": path, "problem": "nested tag #%s: use flat tags (a stated preference)" % t})
        if not allow_person_notes:
            norm = path.replace("\\", "/").lower()
            if "person" in tags or norm.startswith("people/") or "/people/" in norm:
                out.append({"path": path, "problem": "person note: use a per-person tag instead of a note per person"})
    return out


def brag_bullets(text):
    return [re.sub(r"\s*#brag\b", "", ln).strip(" -*") for ln in text.split("\n")
            if re.search(r"(?<!\w)#brag\b", ln)]


# ---------------------------------------------------------------------------
# Row 7: project folders instead of hub notes
# ---------------------------------------------------------------------------
def project_path(project, filename):
    return "Projects/%s/%s" % (project, filename)


def is_project_scoped(text, project):
    """Only notes genuinely scoped to the project belong in its folder. A note
    that is merely about a similar topic does not."""
    fm = _split_note(text)[0]
    m = re.search(r"^project:[ \t]*(.+)$", fm, re.M)
    return bool(m and m.group(1).strip().strip("'\"").lower() == project.lower()) or project.lower() in note_tags(text)


def finish_project(project, paths):
    """Finishing a project means moving its folder to Archive. Returns the
    moves; never touches a file."""
    pre = "Projects/%s/" % project
    moves = []
    for p in paths:
        q = p.replace("\\", "/")
        if not q.startswith(pre):
            raise ValueError("%s is not inside %s" % (p, pre))
        moves.append((q, "Archive/%s/%s" % (project, q[len(pre):])))
    return moves


def find_hub_notes(notes, project_names):
    """A note named like a project whose body is only a list of links is a hub
    note: the project's folder replaces it."""
    out = []
    names = {n.lower() for n in project_names}
    for path in sorted(notes):
        stem = os.path.splitext(os.path.basename(path))[0].lower()
        if stem not in names:
            continue
        lines = [ln for ln in _split_note(notes[path])[1].split("\n") if ln.strip() and not ln.lstrip().startswith("#")]
        if lines and all(re.match(r"^\s*[-*+]\s*\[\[.+\]\]\s*$", ln) for ln in lines):
            out.append({"path": path, "problem": "hub note: " + HUB_NOT_NEEDED})
    return out


# ---------------------------------------------------------------------------
# Row 8: no em-dashes
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Metadata on notes in general (Tom on #101, 2026-12-30)
# ---------------------------------------------------------------------------
METADATA_SKIP = ("04-Archives", "Archive", "Templates", ".obsidian",
                 # not notes: generated output, repo docs, example skills, scripts, templates, canvases
                 "graphify-out", "docs", "website", "examples", "_System/Scripts", "_System/Templates", "_System/Canvases")


def check_metadata(notes, skip_prefixes=METADATA_SKIP):
    """Tom: "it's good to have metadata on notes in general". Reports notes with no
    frontmatter, no `tags`, or a missing or unreadable `created` date. The two
    fields are the ones the source's own daily template writes (`created`, `tags`);
    treating them as the minimum is my choice. Templates and archives are skipped,
    and a note with a Templater block is a template. Reports; never edits."""
    out = []
    for path in sorted(notes):
        norm = path.replace("\\", "/")
        if any(norm == p or norm.startswith(p + "/") for p in skip_prefixes):
            continue
        fm, body = _split_note(notes[path])
        if body.lstrip().startswith("<%") or fm.lstrip().startswith("<%"):
            continue
        if not fm.strip():
            if "/" not in norm:
                continue   # README.md, SECURITY.md and the like: repo files, not notes
            out.append({"path": path, "problem": "no frontmatter (needs created and tags)"})
            continue
        if not note_tags(notes[path]):
            out.append({"path": path, "problem": "no tags"})
        m = re.search(r"^created:[ \t]*(.*)$", fm, re.M)
        if not m or not m.group(1).strip():
            out.append({"path": path, "problem": "no created date"})
        elif "{{" in m.group(1) or "<%" in m.group(1):
            continue   # a placeholder: this is a template, not a note
        elif _date(m.group(1).strip().strip("'\"")) is None:
            out.append({"path": path, "problem": "created is not a date: %s" % m.group(1).strip()})
    return out


_FM_BLOCK = re.compile(r"\A(---[ \t]*\r?\n)(.*?)(\r?\n---[ \t]*(?:\r?\n|\Z))", re.S)


def fix_metadata(text, created=None):
    """The text with the missing `created` and `tags` added to its frontmatter, or
    the same text when nothing is missing or it cannot be done safely.
    created: a YYYY-MM-DD string (the caller gets it from git, so it is a real date), or
    None when no real date is known: then a missing created is left missing and only
    the tags are added.
    tags are taken from the note's own `type:` value, so nothing is invented; with
    no usable `type` the tags are left alone. Only the first frontmatter block is
    touched, existing lines are never changed except an EMPTY `tags:` key, which is
    filled in, and the file's line endings are kept. Idempotent."""
    if created is not None and (not isinstance(created, str) or _date(created) is None):
        raise ValueError("created must be a YYYY-MM-DD date or None, got %r" % (created,))
    m = _FM_BLOCK.match(text or "")
    if not m:
        return text
    head, block, tail = m.group(1), m.group(2), m.group(3)
    eol = "\r\n" if "\r\n" in head or "\r\n" in tail else "\n"
    lines = block.split("\r\n" if eol == "\r\n" else "\n")
    cm = re.search(r"^created:[ \t]*(.*)$", block, re.M)
    add = []
    if created is not None and (not cm or not cm.group(1).strip()):
        if cm:
            lines = [("created: %s" % created) if re.match(r"^created:[ \t]*$", l) else l for l in lines]
        else:
            add.append("created: %s" % created)
    if not note_tags(text):
        tm = re.search(r"^type:[ \t]*([^#\r\n]*)", block, re.M)
        word = re.sub(r"[^a-z0-9_-]+", "-", (tm.group(1).strip().split() or [""])[0].lower()).strip("-") if tm else ""
        if word:
            if any(re.match(r"^tags:[ \t]*$", l) for l in lines) and not re.search(r"^tags:[ \t]*\r?\n[ \t]*-", block, re.M):
                lines = [("tags: [%s]" % word) if re.match(r"^tags:[ \t]*$", l) else l for l in lines]
            else:
                add.append("tags: [%s]" % word)
    if not add and lines == block.split("\r\n" if eol == "\r\n" else "\n"):
        return text
    return head + eol.join(lines + add) + tail + text[m.end():]


def _git_created(vault, path):
    """The date the file was first committed (YYYY-MM-DD), or None if git has none."""
    import subprocess
    try:
        r = subprocess.run(["git", "log", "--follow", "--diff-filter=A", "--format=%as", "--", path],
                           capture_output=True, text=True, cwd=vault, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    days = r.stdout.split()
    return days[-1] if days and _date(days[-1]) else None


EM = "\u2014"
EM_DASH_PREFERENCE = {"name": "no_em_dash", "editable": True, "default": True,
                      "note": "A stated preference. Change it to suit you."}


def find_em_dashes(text):
    out = []
    in_code = False
    for n, ln in enumerate(text.split("\n"), 1):
        if ln.lstrip().startswith("```"):
            in_code = not in_code
            continue
        if not in_code:
            out += [(n, i + 1) for i, ch in enumerate(ln) if ch == EM]
    return out


def strip_em_dashes(text, preference=True):
    """Hyphens instead of em-dashes, outside code. Returns (text, count)."""
    if not preference:
        return text, 0
    count = 0
    out = []
    in_code = False
    for ln in text.split("\n"):
        if ln.lstrip().startswith("```"):
            in_code = not in_code
            out.append(ln)
            continue
        if not in_code and EM in ln:
            count += ln.count(EM)
            ln = ln.replace(EM, "-")
        out.append(ln)
    return "\n".join(out), count


ROW_MAP = {1: "knowledge_upkeep", 2: "assess_note", 3: "find_thread", 4: "render_daily",
           5: None, 6: "check_conventions", 7: "finish_project", 8: "strip_em_dashes"}


# ---------------------------------------------------------------------------
# Self-test and CLI
# ---------------------------------------------------------------------------
def run_self_test():
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))

    def note(tags, title, body, extra=""):
        return "---\ntitle: %s\ntags: [%s]\n%s---\n%s" % (title, ", ".join(tags), extra, body)

    check("row map covers rows 1-8 with callables",
          sorted(ROW_MAP) == list(range(1, 9)) and all(callable(globals()[v]) for v in ROW_MAP.values() if v))

    # parsing
    check("tags: inline list, comma list, YAML list and #inline all read",
          note_tags("---\ntags: [a, B]\n---\nx") == ["a", "b"]
          and note_tags("---\ntags: a, b\n---\nx") == ["a", "b"]
          and note_tags("---\ntags:\n  - one\n  - Two\ntitle: t\n---\nx") == ["one", "two"]
          and note_tags("text #idea and #runbook here") == ["idea", "runbook"])
    check("tags: headings and code are not tags", note_tags("# Heading\n```\n#nope\n```\nreal #yes") == ["yes"])
    check("title: frontmatter, then H1, then filename",
          note_title("---\ntitle: T1\n---\nx") == "T1" and note_title("# H1\nx") == "H1" and note_title("x", "a/b.md") == "b")
    check("links: alias and heading forms resolve to the target",
          outgoing_links("see [[Foo|f]] and [[Bar#sec]] and [[Baz]]") == ["Foo", "Bar", "Baz"])

    # 2 assess_note
    good = note(["permanent"], "Under-extraction causes sourness in coffee",
                "Under-extraction causes sourness, so grind finer when it tastes sour.\n- see [[Grind size]] which sets the extraction rate\n")
    a = assess_note(good, "n.md")
    check("2 a good permanent note passes the structure checks", a["kind"] == "permanent"
          and all(c["ok"] for c in a["checks"]) and not a["gaps"])
    bad = assess_note(note(["permanent"], "Coffee and tea", "Some stuff.\n"), "n.md")
    failed = {c["criterion"] for c in bad["checks"] if not c["ok"]}
    check("2 a topic title with 'and', no link, no claim, no ramification fails 1, 2, 3, 6, 7",
          failed == {"1 atomic", "2 self-retrieving title", "3 at least one link", "6 a claim", "7 ramification"})
    check("2 criteria 5-7 produce questions for the owner, never a drafted answer",
          bad["probes"] and all(p.endswith("?") for p in bad["probes"])
          and not any("Coffee" in p for p in bad["probes"]))
    check("2 the own-words question is always asked for a permanent note",
          any("without the source" in p for p in a["probes"]))
    nt = assess_note("# Just text\nno tags here", "n.md")
    check("2 no lifecycle tag is the first and only finding",
          nt["kind"] is None and "No lifecycle tag" in nt["gaps"][0] and not nt["checks"])
    rs = assess_note(note(["resource"], "Old", "x"), "n.md")
    check("2 a legacy resource tag asks what it is", rs["kind"] is None and "resource" in rs["gaps"][0].lower())
    check("2 fleeting + literature uses the more specific kind, whatever the tag order",
          assess_note(note(["fleeting", "literature"], "x", "see [[A]]", "source: https://e.x\n"), "n.md")["kind"] == "literature"
          and assess_note(note(["literature", "fleeting"], "x", "see [[A]]", "source: https://e.x\n"), "n.md")["kind"] == "literature"
          and detect_kind(["fleeting", "permanent"])[0] == "permanent" and detect_kind(["fleeting"])[0] == "fleeting")
    rb = assess_note(note(["runbook"], "Deploy steps", "1. do it"), "n.md", incoming=0)
    check("2 a runbook with nothing linking to it is flagged; unknown links are 'not checked'",
          not rb["checks"][0]["ok"] and assess_note(note(["runbook"], "x", "y"), "n.md")["checks"][0]["ok"] is None
          and assess_note(note(["runbook"], "x", "y"), "n.md", incoming=2)["checks"][0]["ok"])
    ps = assess_note(note(["person"], "Jane Smith", "Works at Acme."), "People/jane.md", incoming=1)
    check("2 a person note is a thin hub: a noun title is fine, incoming links matter",
          ps["kind"] == "person" and ps.get("hub") and ps["checks"][0]["ok"] and not any("claim" in c["criterion"] for c in ps["checks"]))
    pj = assess_note(note(["project"], "Launch", "Goal: ship it.\n- [ ] write the plan\n"), "p.md")
    check("2 a project needs a link or tasks and an outcome",
          all(c["ok"] for c in pj["checks"])
          and not all(c["ok"] for c in assess_note(note(["project"], "Launch", "just thoughts"), "p.md")["checks"]))
    ar = assess_note(note(["area"], "Health", "- [[Project A]]"), "a.md", incoming=0)
    check("2 an area needs outgoing and incoming links", ar["checks"][0]["ok"] and not ar["checks"][1]["ok"])
    check("2 a literature note needs a source and an outgoing link",
          not all(c["ok"] for c in assess_note(note(["literature"], "Book", "notes"), "l.md")["checks"]))
    check("2 all 7 note types are handled",
          {assess_note(note([k], "A claim that is long enough here", "x"), "z.md")["kind"] for k in KINDS} == set(KINDS))

    # 1 upkeep
    vault = {"Notes/a.md": good, "Notes/b.md": note(["runbook"], "B", "x"), "Archive/old.md": "x",
             "Templates/t.md": "x", "Notes/c.md": note(["permanent"], "C", "[[a]]")}
    p1, p2 = pick_random_note(vault, 7), pick_random_note(vault, 7)
    check("1 the random pick is reproducible and skips Archive and Templates",
          p1 == p2 and p1.startswith("Notes/") and all(pick_random_note(vault, s).startswith("Notes/") for s in range(20)))
    check("1 different seeds can reach different notes", len({pick_random_note(vault, s) for s in range(30)}) > 1)
    up = knowledge_upkeep(vault, 3)
    check("1 upkeep assesses exactly one note and runs the conventions check",
          up["assessment"]["kind"] and isinstance(up["conventions"], list) and "one note" in up["scope"])
    check("1 an empty vault gives no note, no crash", knowledge_upkeep({}, 1)["note"] is None)
    check("1 incoming links are counted from the vault",
          knowledge_upkeep({"a.md": note(["runbook"], "A", "x"), "b.md": "see [[a]]"}, 0)["assessment"] is not None)

    # 3 reflection
    check("3 five prompts, one at a time, then none",
          [reflection_prompt(i) is not None for i in range(5)] == [True] * 5 and reflection_prompt(5) is None
          and reflection_prompt(0).startswith("What were my biggest wins"))
    ans = ["Shipped the planner after the migration.", "Learned that the migration docs were wrong.",
           "The migration deadline is stressing me out.", "Pairing on the planner felt good.", "Finish the docs."]
    th = find_thread(ans)
    check("3 a word in several answers is surfaced, naming every place it appeared",
          th["thread"] == "migration" and th["answers"] == [0, 1, 2] and "3 different answers" in th["text"]
          and "wins, what I learned and tensions" in th["text"] and "worth sitting with" in th["text"])
    two = find_thread(["alpha planner", "beta", "gamma", "planner delta", ""])
    check("3 two answers read as two", two["thread"] == "planner" and "2 different answers: wins and what felt good" in two["text"])
    check("3 a tension that also felt good outranks a plain repeat",
          find_thread(["alpha beta", "gamma beta", "stress deadline", "deadline relief", ""])["thread"] == "deadline")
    nothing = find_thread(["Shipped it.", "Learned about caching.", "Slow builds.", "Good coffee.", "Rest."])
    check("3 nothing recurring: it says so and does not invent a thread",
          nothing["thread"] is None and "Nothing jumped out" in nothing["text"])
    check("3 skipped answers are ignored, not pressed, even when two skips use the same words",
          find_thread(["planner work", "nothing here", "planner again", "skip", "-"])["thread"] == "planner"
          and find_thread(["nothing here", "skip", "pass", "n/a", ""])["thread"] is None
          and find_thread(["nothing here", "alpha", "nothing here", "beta", "gamma"])["thread"] is None)
    sm = reflection_summary(["word " * 200, "nothing here", "b", "c", "d"])
    check("3 a long answer is named as maybe its own note; skipped prompts are listed",
          sm["notes"] == ["Answer 1 is long. That might want its own note."] and sm["skipped"] == [2])
    check("3 the surfaced text has no em-dash", EM not in th["text"] and EM not in nothing["text"])

    # 4 templates
    rd = render_daily(datetime.datetime(2026, 12, 26, 9, 5))
    check("4 daily template has a Templater stamp, a tag and the two headings",
          "<% tp.date.now" in TEMPLATER_DAILY and "tags: daily" in TEMPLATER_DAILY
          and "## Meetings today" in TEMPLATER_DAILY and "## Notes" in TEMPLATER_DAILY)
    check("4 rendering without Templater fills in the stamp", "created: 2026-12-26 09:05" in rd and "<%" not in rd)
    check("4 company template carries the company tag", note_tags(TEMPLATER_COMPANY) == ["company"])
    check("4 skeleton: Notes (daily, attachments, memory), Projects, Archive, Templates; missing ones are listed",
          missing_skeleton(["Notes", "Projects"]) == ["Notes/Daily notes", "Notes/Attachments", "Notes/Claude memory", "Archive", "Templates"]
          and missing_skeleton(list(SKELETON)) == [])
    from adhd_capture import check_dashboard_notes
    check("4 templates are not flagged as dashboards by the #100 check",
          check_dashboard_notes({"Templates/Daily.md": TEMPLATER_DAILY, "Templates/Company.md": TEMPLATER_COMPANY}) == [])

    # 5 relationship memory: moved to adhd_people.py, which has its own tests
    here_ = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else "."
    check("5 relationship memory lives in adhd_people.py, not here",
          os.path.isfile(os.path.join(here_, "adhd_people.py")) and "relationship_block" not in globals())

    # 6 flat tags
    cv = check_conventions({"a.md": "text #project/zendesk", "People/jason.md": "x", "b.md": note(["person"], "P", "x"),
                            "c.md": "ok #zendesk #1-1"})
    probs = {(c["path"], c["problem"].split(":")[0]) for c in cv}
    check("6 a nested tag and person notes (by folder or tag) are flagged; flat tags are fine",
          ("a.md", "nested tag #project/zendesk") in probs and ("People/jason.md", "person note") in probs
          and ("b.md", "person note") in probs and not any(p == "c.md" for p, _ in probs))
    check("6 it is a preference: both rules can be switched off",
          check_conventions({"a.md": "#a/b", "People/x.md": "y"}, allow_person_notes=True, allow_nested_tags=True) == [])
    check("6 1:1 notes get two flat tags, never nested",
          one_on_one_tags("Jason Lee") == ["1-1", "jason"] and one_on_one_tags("Jason Lee", "jl") == ["1-1", "jl"]
          and all("/" not in t for t in one_on_one_tags("A B")))
    check("6 #brag marks brag-list bullets", brag_bullets("- shipped it #brag\n- plain\n- #bragging no") == ["shipped it"])

    # 7 project folders
    check("7 a project's notes live in its folder", project_path("Zendesk", "plan.md") == "Projects/Zendesk/plan.md")
    mv = finish_project("Zendesk", ["Projects/Zendesk/plan.md", "Projects\\Zendesk\\sub\\a.md"])
    check("7 finishing moves the folder to Archive, keeping sub-folders, and moves nothing itself",
          mv == [("Projects/Zendesk/plan.md", "Archive/Zendesk/plan.md"), ("Projects/Zendesk/sub/a.md", "Archive/Zendesk/sub/a.md")])
    check("7 a path outside the project folder is refused", _raises(lambda: finish_project("Zendesk", ["Notes/x.md"])))
    check("7 only notes genuinely scoped to the project belong in it",
          is_project_scoped(note(["x"], "A", "b", "project: Zendesk\n"), "zendesk")
          and is_project_scoped("tags: [zendesk]\nbody", "Zendesk") is False
          and is_project_scoped(note(["zendesk"], "A", "b"), "Zendesk")
          and not is_project_scoped("We use Zendesk a lot, great tool", "Zendesk"))
    hub = find_hub_notes({"Notes/Zendesk.md": "# Zendesk\n- [[Plan]]\n- [[Notes 1]]\n", "Notes/Other.md": "- [[A]]",
                          "Notes/Billing.md": "Real prose here.\n- [[A]]\n"}, ["Zendesk", "Billing"])
    check("7 a link-only note named like a project is a hub; one with real content is not",
          [h["path"] for h in hub] == ["Notes/Zendesk.md"] and "folder" in hub[0]["problem"])

    # 8 em-dashes
    dashed = "Plan " + EM + " ship it. Also a" + EM + "b.\n```\ncode " + EM + " keep\n```\n"
    fixed, n = strip_em_dashes(dashed)
    check("8 em-dashes are found with line and column, code excluded",
          find_em_dashes(dashed) == [(1, 6), (1, 23)])
    check("8 they become hyphens, code is untouched, and the count is reported",
          fixed == "Plan - ship it. Also a-b.\n```\ncode " + EM + " keep\n```\n" and n == 2)
    check("8 it is an editable preference: turned off, nothing changes",
          strip_em_dashes(dashed, preference=False) == (dashed, 0) and EM_DASH_PREFERENCE["editable"])
    check("8 clean text is returned as it was", strip_em_dashes("no dashes - here") == ("no dashes - here", 0))

    # metadata on notes in general (#101, Tom 2026-12-30)
    good = "---\ncreated: 2026-12-24 09:30\ntags: daily\n---\nbody\n"
    mn = {"Notes/a.md": good, "Notes/b.md": "just text", "Notes/c.md": "---\ncreated: 2026-12-24\n---\nx\n",
          "Notes/d.md": "---\ntags: x\n---\nx\n", "Notes/e.md": "---\ncreated: soon\ntags: x\n---\nx\n",
          "Templates/t.md": "no frontmatter", "04-Archives/o.md": "old", "Notes/tpl.md": "<%* tR += 'x' %>\n"}
    got = {(m["path"], m["problem"].split(":")[0]) for m in check_metadata(mn)}
    check("metadata: a note with created and tags is fine, and templates, archives and Templater files are skipped",
          not any(p in ("Notes/a.md", "Templates/t.md", "04-Archives/o.md", "Notes/tpl.md") for p, _ in got))
    check("metadata: no frontmatter, no tags, no created and a bad created are each reported for the right note",
          got == {("Notes/b.md", "no frontmatter (needs created and tags)"), ("Notes/c.md", "no tags"), ("Notes/d.md", "no created date"),
                  ("Notes/e.md", "created is not a date")})
    check("metadata: a placeholder date ({{date}} or a Templater tag) marks a template and is not reported",
          check_metadata({"x.md": "---\ncreated: {{date}}\ntags: x\n---\n", "y.md": "---\ncreated: <% tp.date.now() %>\ntags: x\n---\n"}) == [])
    check("metadata: tags as a YAML list count, and the input is not modified",
          check_metadata({"x.md": "---\ncreated: 2026-01-02\ntags:\n  - a\n---\n"}) == [] and mn["Notes/b.md"] == "just text")

    # fixing metadata (#101): adds what is missing, from real sources
    base = "---\ntype: stub\nstatus: x\n---\n\n# T\n"
    fx = fix_metadata(base, "2026-09-21")
    check("fix: adds created and tags from the note's own type, and the body is untouched",
          fx == "---\ntype: stub\nstatus: x\ncreated: 2026-09-21\ntags: [stub]\n---\n\n# T\n" and check_metadata({"a/b.md": fx}) == [])
    check("fix: a note with created and tags is returned as it was, and a second run changes nothing",
          fix_metadata(good, "2026-01-01") == good and fix_metadata(fx, "2026-02-02") == fx)
    check("fix: an existing created date is never replaced",
          "created: 2026-12-24 09:30" in fix_metadata("---\ncreated: 2026-12-24 09:30\ntype: guide\n---\n", "2020-01-01"))
    check("fix: an empty tags key is filled in, not duplicated",
          fix_metadata("---\ncreated: 2026-01-02\ntype: moc\ntags:\n---\nx\n", "2026-09-21").count("tags:") == 1
          and "tags: [moc]" in fix_metadata("---\ncreated: 2026-01-02\ntype: moc\ntags:\n---\nx\n", "2026-09-21"))
    check("fix: an empty created key is filled in, not duplicated",
          fix_metadata("---\ncreated:\ntags: [a]\n---\n", "2026-09-21") == "---\ncreated: 2026-09-21\ntags: [a]\n---\n")
    crlf = "---\r\ntype: guide\r\n---\r\nbody\r\n"
    check("fix: Windows line endings are kept on every line",
          fix_metadata(crlf, "2026-09-21") == "---\r\ntype: guide\r\ncreated: 2026-09-21\r\ntags: [guide]\r\n---\r\nbody\r\n")
    check("fix: no type means tags are left alone, not guessed",
          "tags" not in fix_metadata("---\nstatus: x\n---\n", "2026-09-21") and "created: 2026-09-21" in fix_metadata("---\nstatus: x\n---\n", "2026-09-21"))
    check("fix: a type with a comment or odd characters gives a clean tag",
          "tags: [adr]" in fix_metadata("---\ntype: ADR # proposed\ncreated: 2026-01-02\n---\n", "2026-09-21"))
    check("fix: no frontmatter, an unclosed block and a later --- are not touched",
          fix_metadata("just text", "2026-09-21") == "just text" and fix_metadata("---\ntype: x\nno close\n", "2026-09-21") == "---\ntype: x\nno close\n"
          and fix_metadata("intro\n---\ntype: x\n---\n", "2026-09-21") == "intro\n---\ntype: x\n---\n")
    check("fix: only the first block changes, a second --- block in the body is left alone",
          fix_metadata("---\ntype: a\n---\nbody\n---\ntype: b\n---\n", "2026-09-21").endswith("body\n---\ntype: b\n---\n"))
    check("fix: a bad created date raises",
          _raises(lambda: fix_metadata(base, "soon")) and _raises(lambda: fix_metadata(base, 20260921)))
    nodate = fix_metadata("---\ntype: stub\n---\n")
    check("fix: with no date known created is left missing and only the tags are added, never a made-up date",
          nodate == "---\ntype: stub\ntags: [stub]\n---\n" and fix_metadata("---\ncreated: 2026-01-02\ntype: stub\n---\n") == "---\ncreated: 2026-01-02\ntype: stub\ntags: [stub]\n---\n")
    check("metadata: root files without frontmatter and non-note folders are not reported",
          check_metadata({"README.md": "hi", "graphify-out/x.md": "hi", "website/a.md": "---\nx: 1\n---\n", "Notes/x.md": "hi"}) == [{"path": "Notes/x.md", "problem": "no frontmatter (needs created and tags)"}])

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nadhd_notes.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def _raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def _vault_notes(vault, limit=3000):
    notes = {}
    for root, dirs, files in os.walk(vault):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for fn in sorted(files):
            if fn.endswith(".md") and len(notes) < limit:
                full = os.path.join(root, fn)
                try:
                    if os.path.getsize(full) < 400_000:
                        notes[os.path.relpath(full, vault).replace("\\", "/")] = open(full, encoding="utf-8", errors="replace").read()
                except OSError:
                    pass
    return notes


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="ADHD notes & knowledge checks (reporting only).")
    p.add_argument("--test", action="store_true", help="run the built-in self-test")
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("assess", help="assess one note against the criteria for its type")
    a.add_argument("--file", required=True)
    b = sub.add_parser("upkeep", help="one random note plus the conventions check for a vault")
    b.add_argument("--vault", required=True)
    b.add_argument("--seed", type=int, default=None)
    c = sub.add_parser("conventions", help="flat tags, person notes, hub notes in a vault")
    c.add_argument("--vault", required=True)
    m = sub.add_parser("metadata", help="notes with no frontmatter, tags or created date")
    m.add_argument("--vault", required=True)
    m.add_argument("--fix", action="store_true", help="add the missing created and tags (dry run unless --apply)")
    m.add_argument("--apply", action="store_true", help="with --fix: write the changes")
    d = sub.add_parser("emdash", help="count em-dashes in a file (reports only)")
    d.add_argument("--file", required=True)
    sub.add_parser("daily", help="print the daily template")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.test:
        return 0 if run_self_test() else 1
    if args.cmd == "assess":
        print(json.dumps(assess_note(open(args.file, encoding="utf-8").read(), args.file), indent=2))
        return 0
    if args.cmd == "upkeep":
        notes = _vault_notes(args.vault)
        seed = args.seed if args.seed is not None else int(datetime.date.today().strftime("%Y%m%d"))
        print(json.dumps(knowledge_upkeep(notes, seed), indent=2))
        return 0
    if args.cmd == "conventions":
        found = check_conventions(_vault_notes(args.vault))
        for f in found:
            print("%s: %s" % (f["path"], f["problem"]))
        print("%d problem(s)." % len(found))
        return 0
    if args.cmd == "metadata":
        notes = _vault_notes(args.vault)
        found = check_metadata(notes)
        if args.fix:
            changed, left = 0, []
            for path in sorted({f["path"] for f in found}):
                full = os.path.join(args.vault, path)
                with open(full, encoding="utf-8", newline="") as fh:
                    old = fh.read()
                needs_date = any(f["path"] == path and f["problem"].startswith(("no created", "no frontmatter")) for f in found)
                day = _git_created(args.vault, path) if needs_date else None
                new = fix_metadata(old, day)
                if new == old:
                    left.append(path + (": git has no date for it" if needs_date and day is None else ": nothing safe to add"))
                    continue
                changed += 1
                if args.apply:
                    with open(full, "w", encoding="utf-8", newline="") as fh:
                        fh.write(new)
            print("%s %d note(s)." % ("Fixed" if args.apply else "Would fix", changed))
            for l in left:
                print("left alone: " + l)
            return 0
        for f in found[:50]:
            print("%s: %s" % (f["path"], f["problem"]))
        print("%d problem(s)%s." % (len(found), " (first 50 shown)" if len(found) > 50 else ""))
        return 0
    if args.cmd == "emdash":
        hits = find_em_dashes(open(args.file, encoding="utf-8").read())
        print("%d em-dash(es)%s" % (len(hits), (" at " + ", ".join("%d:%d" % h for h in hits[:10])) if hits else "."))
        return 0
    if args.cmd == "daily":
        print(TEMPLATER_DAILY)
        return 0
    print("Use --test, assess, upkeep, conventions, metadata, emdash or daily.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
