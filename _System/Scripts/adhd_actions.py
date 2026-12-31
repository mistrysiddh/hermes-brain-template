#!/usr/bin/env python3
"""
Hermes Brain — ADHD Actions & Drafting (Table 3, section "Actions & drafting", issue #99).

Rule-based checks and builders that keep an action list copy-paste ready,
friction-ordered and shame-free. Stdlib only, deterministic, no network, never
writes files. Multi-harness compatible: no module-level path resolution,
--test built in, reporting tool (exit 0 unless --test fails).

Source for the rows: Tom's ADHD design draft (#37) Table 3, section
"Actions & drafting", which follows assafkip/audhd-executive-function (MIT).
The ten quality-gate tests, the A1-A7 rules, the anti-patterns and the
language rules below follow that repo's SKILL.md wording.

Row -> function map (the self-test checks every row has a callable):

   1 The one rule: copy-paste, click, or check off   check_actionable
   2 Copy-paste-ready drafts                         validate_card (draft / needs_eyes)
   3 Drafts written in your voice                    voice_profile, voice_fit
   4 Rich action cards                               validate_card, render_card
   5 Links to open each target                       build_link, link_task_note
   6 Recovery drafts for risk signals                recovery_candidates
   7 No cross-references                             find_cross_refs
   8 Dashboards demoted below actions                check_layout, check_dashboards
   9 Empty sections omitted                          omit_empty
  10 Sequential dependencies carried by the system   release_ready
  11 Carried-forward items never stacked             spread_carried
  12 Shows recent wins before scary tasks            wins_line, insert_wins
  13 A7: friction-ordered output                     friction_order
  14 Anti-patterns named                             ANTI_PATTERNS, find_antipatterns
  15 10-item quality gate                            quality_gate
  16 Profile template fields                         profile_template, validate_profile
  17 Screenshots / one-word replies as input         parse_quick_reply, parse_attachment

Honest limits:
  - This module does NOT write messages. It checks, orders and renders cards
    that something else drafted. voice_fit only measures style drift against
    2-3 sample messages; it cannot write in your voice.
  - Recovery drafts are a plain template and are marked voice_pass=True so a
    voice pass happens before sending.
  - parse_attachment records that an image arrived. It does not read the image.
  - Word lists are the source repo's. "urgent" is flagged for a human check
    because the source only bans it "as pressure", which code cannot judge.
  - The link row's two-way task<->note link is a pure function returning both
    sides; it does not edit files.
"""

import argparse
import collections
import datetime
import json
import re
import sys
import urllib.parse

ENERGY_TAGS = ("Quick Win", "Deep Focus", "People", "Admin")
EYES_PHRASE = "No pre-written draft - needs your eyes."

# Minutes of friction by channel kind, used only when a card has no estimate.
CHANNEL_MIN = {"scheduling": 2, "comment": 2, "dm": 5, "post": 5, "email": 10}
UNKNOWN_MIN = 10 ** 6


def _date(value):
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------
SHAME_RE = re.compile(r"\b(overdue|missed|failed|forgot|dropped|behind|urgent)\b", re.I)
XREF_RE = re.compile(
    r"\bsee (the )?(section|above|below|file)\b|\bsee above\b"
    r"|\bcopy[- ]?paste from (section|file)\b|\brefer to (file|section)\b|\bcopy from\b", re.I)
OPTIONS_RE = re.compile(
    r"\boption [a-z0-9]\b|\bwhich (one )?(would|do) you prefer\b|\byou could either\b"
    r"|\bpick one of\b|\bchoose between\b", re.I)
QUESTION_TASK_RE = re.compile(r"\b(would you like to|do you want to|shall we)\b", re.I)
OUTCOME_RE = re.compile(r"\b0 repl(y|ies)\b|\bno repl(y|ies)\b|\bnobody replied\b|\breply rate\b", re.I)
ABSTRACT_RE = re.compile(r"^\s*(follow up|reach out|check in|touch base)\b", re.I)

ANTI_PATTERNS = (
    "dashboard without actions",
    "pipeline counts without per-person actions",
    "see above or see file",
    "options to evaluate",
    "questions as tasks",
    "empty sections",
    "abstract task names",
    "stacking pressure",
    "outcome metrics",
    "sequential dependencies held by the user",
)


def find_cross_refs(text):
    """A1: never 'see section above' / 'copy from X'."""
    return [m.group(0) for m in XREF_RE.finditer(text or "")]


def find_antipatterns(text):
    """Text-level anti-patterns plus shame words. Returns [(name, match)]."""
    out = []
    for m in XREF_RE.finditer(text or ""):
        out.append(("see above or see file", m.group(0)))
    for m in OPTIONS_RE.finditer(text or ""):
        out.append(("options to evaluate", m.group(0)))
    for m in QUESTION_TASK_RE.finditer(text or ""):
        out.append(("questions as tasks", m.group(0)))
    for m in OUTCOME_RE.finditer(text or ""):
        out.append(("outcome metrics", m.group(0)))
    for m in SHAME_RE.finditer(text or ""):
        out.append(("shame or pressure language", m.group(0)))
    return out


def _card_text(card):
    return " ".join(str(card.get(k, "")) for k in
                    ("instruction", "subject", "draft", "needs_eyes", "owed"))


# ---------------------------------------------------------------------------
# Rows 1, 2, 4: the one rule, drafts, cards
# ---------------------------------------------------------------------------
def check_actionable(card):
    """A0: the user must be able to copy-paste it, click it, or check it off."""
    return bool(card.get("draft") or card.get("needs_eyes")
                or card.get("link") or card.get("checkable"))


def validate_card(card):
    """Return a list of problems for one action card."""
    p = []
    if not check_actionable(card):
        p.append("not copy-paste, click or check-off (A0)")
    if not card.get("draft"):
        ne = card.get("needs_eyes")
        if not ne:
            p.append("no draft and no needs-your-eyes note")
        elif EYES_PHRASE not in ne or not ne.startswith("Read "):
            p.append("needs_eyes must read: 'Read [X] first, then respond. %s'" % EYES_PHRASE)
    if ABSTRACT_RE.match(card.get("instruction") or "") and not card.get("draft"):
        p.append("abstract task name: the action is the text, not 'follow up'")
    if card.get("platform") == "email" and card.get("draft") and not card.get("subject"):
        p.append("email draft without a subject line")
    for field in ("platform", "instruction", "link"):
        if not card.get(field):
            p.append("missing %s" % field)
    if card.get("platform") not in (None, "task") and not card.get("person"):
        p.append("missing person")
    if not isinstance(card.get("est_min"), int) or card.get("est_min", 0) <= 0:
        p.append("missing time estimate")
    if card.get("energy") not in ENERGY_TAGS:
        p.append("missing or unknown energy tag")
    if len(re.findall(r"[.!?](\s|$)", (card.get("instruction") or "").strip())) > 1:
        p.append("instruction is more than one sentence")
    return p


def render_card(card):
    """Markdown for one card. Copy boxes are fenced blocks; an email subject
    gets its own box above the body."""
    lines = ["### [%s] %s%s" % (card.get("platform", "?"), card.get("person", ""),
                                " (%s)" % card["company"] if card.get("company") else ""),
             card.get("instruction", ""),
             "Time: ~%s min | Energy: %s" % (card.get("est_min", "?"), card.get("energy", "?"))]
    if card.get("subject"):
        lines += ["Subject:", "```", card["subject"], "```"]
    if card.get("draft"):
        lines += ["Copy:", "```", card["draft"], "```"]
    elif card.get("needs_eyes"):
        lines.append(card["needs_eyes"])
    if card.get("link"):
        lines.append("Open: %s" % card["link"])
    if card.get("last_interaction") or card.get("owed"):
        lines.append("Last: %s | Owed: %s" % (card.get("last_interaction", "-"), card.get("owed", "-")))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Row 3: voice
# ---------------------------------------------------------------------------
GREETINGS = ("hi", "hey", "hello", "yo", "dear", "morning")
_EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def _sentences(text):
    return [s.strip() for s in re.split(r"[.!?]+\s+|[.!?]+$|\n+", text.strip()) if s.strip()]


def _words(text):
    return re.findall(r"[A-Za-z0-9'\u2019]+", text)


def _signoff(msg):
    s = _sentences(msg)
    if len(s) > 1 and len(_words(s[-1])) <= 2:
        return s[-1].strip(" ,!.").lower()
    return None


def _greeting(msg):
    w = _words(msg)
    return w[0].lower() if w and w[0].lower() in GREETINGS else None


def voice_profile(messages):
    """Learn a small style profile from 2-3 of the user's real messages."""
    if not 2 <= len(messages) <= 3:
        raise ValueError("give 2 or 3 real messages, got %d" % len(messages))
    sent = [s for m in messages for s in _sentences(m)]
    words = [w for m in messages for w in _words(m)]
    greets = collections.Counter(g for g in (_greeting(m) for m in messages) if g)
    signs = collections.Counter(s for s in (_signoff(m) for m in messages) if s)
    g = greets.most_common(1)[0] if greets else (None, 0)
    s = signs.most_common(1)[0] if signs else (None, 0)
    return {
        "avg_sentence_words": round(len(words) / max(1, len(sent)), 2),
        "contraction_rate": round(sum(1 for w in words if "'" in w or "\u2019" in w) / max(1, len(words)), 3),
        "uses_exclamation": any("!" in m for m in messages),
        "emoji": sum(len(_EMOJI_RE.findall(m)) for m in messages),
        "greeting": g[0] if g[1] >= 2 else None,
        "signoff": s[0] if s[1] >= 2 else None,
    }


def voice_fit(draft, profile):
    """Style-drift check against a profile. Returns {score, notes}."""
    notes, applied = [], 0
    if profile.get("greeting"):
        applied += 1
        if _greeting(draft) != profile["greeting"]:
            notes.append("greeting differs from yours ('%s')" % profile["greeting"])
    if profile.get("signoff"):
        applied += 1
        if _signoff(draft) != profile["signoff"]:
            notes.append("sign-off differs from yours ('%s')" % profile["signoff"])
    applied += 1
    if not profile.get("uses_exclamation") and "!" in draft:
        notes.append("uses '!' and your samples do not")
    applied += 1
    if not profile.get("emoji") and _EMOJI_RE.search(draft):
        notes.append("uses emoji and your samples do not")
    ws, ss = _words(draft), _sentences(draft)
    applied += 1
    avg = len(ws) / max(1, len(ss))
    base = profile.get("avg_sentence_words") or avg
    if not (0.5 * base <= avg <= 2.0 * base):
        notes.append("sentence length %.1f vs your %.1f words" % (avg, base))
    if len(ws) >= 20 and profile.get("contraction_rate", 0) > 0.03:
        applied += 1
        if not any("'" in w or "\u2019" in w for w in ws):
            notes.append("no contractions, and you use them")
    return {"score": round(1 - len(notes) / applied, 2), "notes": notes}


def voice_apply(draft, profile):
    """Apply a learned voice profile to a draft: greeting, sign-off, exclamation,
    emoji and contraction style. Returns the adjusted draft and a list of
    changes made. A model would do this better; this is a rule-based nudge so
    a human can finish it."""
    out = draft
    changes = []

    if profile.get("greeting"):
        g = _greeting(out)
        if g and g != profile["greeting"]:
            out = out.replace(g, profile["greeting"], 1)
            changes.append("greeting -> %s" % profile["greeting"])
        elif not g:
            out = "%s %s" % (profile["greeting"], out)
            changes.append("added greeting %s" % profile["greeting"])

    if profile.get("signoff"):
        s = _signoff(out)
        if s and s != profile["signoff"]:
            out = out.replace(s, profile["signoff"], 1)
            changes.append("sign-off -> %s" % profile["signoff"])
        elif not s:
            out = out.rstrip() + " " + profile["signoff"]
            changes.append("added sign-off %s" % profile["signoff"])

    if not profile.get("uses_exclamation") and "!" in out:
        out = out.replace("!", "")
        changes.append("removed exclamation marks")

    if not profile.get("emoji") and _EMOJI_RE.search(out):
        out = _EMOJI_RE.sub("", out)
        changes.append("removed emoji")

    return {"draft": out.strip(), "changes": changes}


# ---------------------------------------------------------------------------
# Row 5: links
# ---------------------------------------------------------------------------
def build_link(kind, target, subject=None, body=None):
    """kind: post | dm | email. Returns a URL to open the target."""
    if kind == "post":
        return target
    if kind == "dm":
        return target  # the platform's compose URL, supplied by the caller
    if kind == "email":
        q = {}
        if subject:
            q["subject"] = subject
        if body:
            q["body"] = body
        qs = urllib.parse.urlencode(q, quote_via=urllib.parse.quote)
        return "mailto:%s%s" % (target, "?" + qs if qs else "")
    raise ValueError("unknown link kind: %r" % kind)


def link_task_note(task_id, note_path):
    """Two-way link: both sides of a task <-> note reference."""
    return {"task": {"id": task_id, "note": note_path},
            "note": {"path": note_path, "task": task_id}}


# ---------------------------------------------------------------------------
# Row 6: recovery drafts for risk signals (A6)
# ---------------------------------------------------------------------------
def recovery_draft(contact):
    first = (contact.get("name") or "there").split()[0]
    topic = contact.get("topic") or "what we talked about"
    return ("Hi %s, I was thinking about %s and wanted to share one thing that might help. "
            "No rush on a reply." % (first, topic))


def recovery_candidates(contacts, sent_log, now, cooling_days=14):
    """Cooling contacts get a recovery draft, after checking sent mail so a
    contact you already replied to is not chased."""
    now = _date(now)
    out = []
    for c in contacts:
        last = _date(c.get("last_interaction"))
        if last is None or (now - last).days < cooling_days:
            continue
        since = _date(c.get("last_inbound")) or last
        replied = any(s.get("to") == c.get("id") and _date(s.get("at")) and _date(s.get("at")) > since
                      for s in sent_log)
        if replied:
            continue
        out.append({"id": "recover-%s" % c.get("id"), "person": c.get("name"),
                    "draft": recovery_draft(c), "voice_pass": True,
                    "reason": "no contact for %d days" % (now - last).days})
    return out


# ---------------------------------------------------------------------------
# Rows 8, 9: layout
# ---------------------------------------------------------------------------
def omit_empty(sections):
    """A section with zero items is left out entirely."""
    return [s for s in sections if s.get("items") or s.get("rows")]


def check_layout(sections):
    """Dashboards must come after every action section and be collapsed."""
    problems = []
    seen_dashboard = False
    for s in sections:
        if s.get("kind") == "dashboard":
            seen_dashboard = True
            if not s.get("collapsed"):
                problems.append("dashboard '%s' is not collapsed" % s.get("name"))
        elif seen_dashboard:
            problems.append("action section '%s' comes after a dashboard" % s.get("name"))
    return problems


def check_dashboards(dashboards, action_ids, contacts=None):
    """Every dashboard row links to a real action. A downtrend without one is
    a broken row. No contact is left in limbo."""
    problems = []
    ids = set(action_ids)
    for d in dashboards:
        for r in d.get("rows", []):
            aid = r.get("action_id")
            if aid not in ids:
                kind = "downtrend row" if r.get("trend") == "down" else "row"
                problems.append("broken %s '%s': no real action" % (kind, r.get("label")))
    for c in contacts or []:
        if not c.get("closed") and c.get("action_id") not in ids:
            problems.append("limbo contact '%s'" % c.get("name"))
    return problems


# ---------------------------------------------------------------------------
# Row 10: sequential dependencies carried by the system
# ---------------------------------------------------------------------------
_OUT_RE = re.compile(r"\{out:([\w-]+)\}")


def release_ready(actions, done_ids, outputs=None):
    """Show an action only when everything it needs is done, with earlier
    outputs filled in so the user never holds intermediate state."""
    outputs = outputs or {}
    done = set(done_ids)
    ready, held = [], []
    for a in actions:
        needs = set(a.get("needs") or [])
        text = a.get("draft") or ""
        refs = set(_OUT_RE.findall(text))
        if (needs - done) or any(r not in outputs for r in refs):
            held.append({"id": a.get("id"), "waiting_on": sorted((needs - done) | {r for r in refs if r not in outputs})})
            continue
        b = dict(a)
        b["draft"] = _OUT_RE.sub(lambda m: str(outputs[m.group(1)]), text)
        ready.append(b)
    return {"ready": ready, "held": held}


# ---------------------------------------------------------------------------
# Row 11: carried-forward items never stacked
# ---------------------------------------------------------------------------
def spread_carried(items):
    """Never list 3+ carried-forward items together. Carried items are spread
    across the list, with different energy types next to each other first.
    Returns {items, unavoidable}."""
    carried = [i for i in items if i.get("carried")]
    fresh = [i for i in items if not i.get("carried")]
    if not fresh:
        return {"items": list(items), "unavoidable": len(carried) >= 3}
    by_energy = collections.OrderedDict()
    for c in carried:
        by_energy.setdefault(c.get("energy"), []).append(c)
    mixed = []
    while any(by_energy.values()):
        for k in list(by_energy):
            if by_energy[k]:
                mixed.append(by_energy[k].pop(0))
    slots = [[] for _ in fresh]
    for n, c in enumerate(mixed):
        slots[n % len(slots)].append(c)
    out = []
    for f, s in zip(fresh, slots):
        out.append(f)
        out.extend(s)
    run = longest = 0
    for i in out:
        run = run + 1 if i.get("carried") else 0
        longest = max(longest, run)
    return {"items": out, "unavoidable": longest >= 3}


# ---------------------------------------------------------------------------
# Row 12: recent wins before scary tasks
# ---------------------------------------------------------------------------
def wins_line(sent, replies):
    """Effort first. Zero replies is not shown (outcome metrics trigger RSD)."""
    if sent <= 0:
        return None
    line = "You sent %d message%s this week." % (sent, "" if sent == 1 else "s")
    if replies > 0:
        line += " %d got replies." % replies
    return line


def insert_wins(items, line):
    """Put the wins line directly before the first scary item."""
    if not line:
        return list(items)
    for n, i in enumerate(items):
        if i.get("scary"):
            return list(items[:n]) + [{"kind": "wins", "text": line}] + list(items[n:])
    return list(items)


# ---------------------------------------------------------------------------
# Row 13: A7 friction order
# ---------------------------------------------------------------------------
def _friction(card):
    return card.get("est_min") or CHANNEL_MIN.get(card.get("kind"), UNKNOWN_MIN)


def friction_order(cards):
    """Lowest friction first: 2-minute scheduling replies, then 5-minute DMs,
    then 10-minute emails. Stable for ties."""
    return sorted(cards, key=_friction)


def is_friction_sorted(cards):
    f = [_friction(c) for c in cards]
    return all(a <= b for a, b in zip(f, f[1:]))


# ---------------------------------------------------------------------------
# Row 15: the 10-item quality gate
# ---------------------------------------------------------------------------
GATE_TESTS = ("copy-paste", "link", "time", "context", "zero-decision",
              "no-shame", "crack", "inline", "order", "independence")


def quality_gate(cards, pending_ids=(), followup_ids=()):
    """Run the ten tests. Returns {test: (passed, detail)} and an overall flag."""
    ids = {c.get("id") for c in cards}
    sec = {c.get("id"): c.get("section") for c in cards}
    text = " ".join(_card_text(c) for c in cards)
    res = {}
    bad = [c.get("id") for c in cards if not (c.get("draft") or (c.get("needs_eyes") and EYES_PHRASE in c["needs_eyes"]))]
    res["copy-paste"] = (not bad, "no draft or marked needs-eyes: %s" % bad if bad else "ok")
    bad = [c.get("id") for c in cards if not c.get("link")]
    res["link"] = (not bad, "no link: %s" % bad if bad else "ok")
    bad = [c.get("id") for c in cards if not isinstance(c.get("est_min"), int) or c.get("est_min") <= 0]
    res["time"] = (not bad, "no estimate: %s" % bad if bad else "ok")
    bad = [c.get("id") for c in cards if c.get("person") and not (c.get("last_interaction") and c.get("owed"))]
    res["context"] = (not bad, "missing last interaction or what is owed: %s" % bad if bad else "ok")
    bad = [c.get("id") for c in cards if len(c.get("choices") or []) > 1]
    hits = OPTIONS_RE.findall(text) + QUESTION_TASK_RE.findall(text)
    res["zero-decision"] = (not bad and not hits, "choices to make: %s" % (bad or hits) if (bad or hits) else "ok")
    hits = [m.group(0) for m in SHAME_RE.finditer(text)]
    res["no-shame"] = (not hits, "shame or pressure words: %s" % hits if hits else "ok")
    missing = sorted(set(pending_ids) - ids) + sorted(set(followup_ids) - ids)
    res["crack"] = (not missing, "not surfaced: %s" % missing if missing else "ok")
    hits = find_cross_refs(text)
    res["inline"] = (not hits, "cross-references: %s" % hits if hits else "ok")
    res["order"] = (is_friction_sorted(cards), "ok" if is_friction_sorted(cards) else "not friction-first")
    bad = [c.get("id") for c in cards for n in (c.get("needs") or [])
           if n in sec and sec[n] != c.get("section")]
    res["independence"] = (not bad, "depends on another section: %s" % bad if bad else "ok")
    return {"tests": res, "passed": all(v[0] for v in res.values())}


# ---------------------------------------------------------------------------
# Row 16: profile template
# ---------------------------------------------------------------------------
PROFILE_SECTIONS = ("Actionable definition", "What Works", "What Fails",
                    "Energy Patterns", "Interaction Style", "Your Tools", "Your Voice")


def profile_template():
    parts = ["# User profile (stays local)\n"]
    for s in PROFILE_SECTIONS:
        parts.append("## %s\n" % s)
        if s == "Actionable definition":
            parts.append("\n".join("- <fill in>" for _ in range(4)) + "\n")
        elif s == "Your Voice":
            parts.append("> <fill in: paste a real message>\n\n> <fill in: paste a real message>\n")
        else:
            parts.append("<fill in>\n")
    return "\n".join(parts)


def validate_profile(text):
    problems = []
    sections = {}
    cur = None
    for line in text.split("\n"):
        m = re.match(r"^##\s+(.*)", line)
        if m:
            cur = m.group(1).strip()
            sections[cur] = []
        elif cur:
            sections[cur].append(line)
    for s in PROFILE_SECTIONS:
        if s not in sections:
            problems.append("missing section: %s" % s)
    ad = sections.get("Actionable definition")
    if ad is not None and sum(1 for l in ad if l.strip().startswith("- ")) != 4:
        problems.append("Actionable definition needs exactly 4 bullets")
    vo = sections.get("Your Voice")
    if vo is not None:
        quotes = [l for l in vo if l.strip().startswith(">")]
        if not 2 <= len(quotes) <= 3:
            problems.append("Your Voice needs 2-3 real messages")
    unfilled = text.count("<fill in")
    if unfilled:
        problems.append("%d unfilled placeholder(s)" % unfilled)
    return problems


# ---------------------------------------------------------------------------
# Row 17: one-word replies and attachments
# ---------------------------------------------------------------------------
_QUICK = {"do it": "approve", "posted": "done", "done": "done", "sent": "done",
          "skip": "carry", "later": "carry"}


def parse_quick_reply(text, card_id):
    key = re.sub(r"[^a-z ]", "", (text or "").lower()).strip()
    action = _QUICK.get(key)
    return {"action": action, "card": card_id} if action else None


def carry_forward(card):
    """Skipping moves a card to 'carried forward' with no commentary."""
    b = dict(card)
    b["carried"] = True
    return b


def parse_attachment(att, card_id):
    """A screenshot counts as input. The image is not read; it is attached to
    the card and nothing is marked done."""
    if (att or {}).get("kind") == "image":
        return {"action": "attach", "card": card_id, "interpreted": False}
    return None


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------
ROW_MAP = {
    1: "check_actionable", 2: "validate_card", 3: "voice_apply", 4: "render_card",
    5: "build_link", 6: "recovery_candidates", 7: "find_cross_refs",
    8: "check_layout", 9: "omit_empty", 10: "release_ready", 11: "spread_carried",
    12: "wins_line", 13: "friction_order", 14: "find_antipatterns",
    15: "quality_gate", 16: "validate_profile", 17: "parse_quick_reply",
}


def run_self_test():
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))

    def card(i, **kw):
        d = {"id": i, "section": "quick", "platform": "email", "person": "Sam Lee",
             "company": "Acme", "instruction": "Send the scheduling reply.",
             "subject": "Re: Tuesday", "draft": "Hi Sam, Tuesday 3pm works.",
             "link": "mailto:sam@example.com", "est_min": 2, "energy": "Quick Win",
             "last_interaction": "2026-12-20", "owed": "a time"}
        d.update(kw)
        return d

    check("row map covers rows 1-17", sorted(ROW_MAP) == list(range(1, 18)))
    check("every mapped function exists", all(callable(globals().get(n)) for n in ROW_MAP.values()))

    # 1, 2, 4
    check("good card has no problems", validate_card(card(1)) == [])
    check("A0: nothing to copy, click or check fails",
          not check_actionable({"instruction": "think about it"}))
    check("A0: a checkable item passes", check_actionable({"checkable": True}))
    check("card without draft or eyes note flagged",
          any("no draft" in p for p in validate_card(card(1, draft=None))))
    ok_eyes = "Read Sam's message first, then respond. " + EYES_PHRASE
    check("needs-eyes in the exact form is accepted",
          validate_card(card(1, draft=None, subject=None, needs_eyes=ok_eyes)) == [])
    check("vague needs-eyes is rejected",
          any("needs_eyes must read" in p for p in validate_card(card(1, draft=None, needs_eyes="look at it"))))
    check("abstract task name flagged",
          any("abstract" in p for p in validate_card(card(1, draft=None, needs_eyes=ok_eyes, instruction="Follow up with Jay."))))
    check("email draft needs a subject",
          any("subject" in p for p in validate_card(card(1, subject=None))))
    check("missing estimate flagged", any("estimate" in p for p in validate_card(card(1, est_min=None))))
    check("bad energy tag flagged", any("energy" in p for p in validate_card(card(1, energy="Fun"))))
    check("two-sentence instruction flagged",
          any("one sentence" in p for p in validate_card(card(1, instruction="Send it. Then wait."))))
    r = render_card(card(1))
    check("subject box comes before the body", r.index("Subject:") < r.index("Copy:"))
    check("card shows link, time and energy", "Open: mailto:sam@example.com" in r and "~2 min" in r and "Quick Win" in r)

    # 3 voice
    msgs = ["hey sam, quick one. can't do tue, thu works? cheers",
            "hey priya, thanks for the intro! i'll send notes tmrw. cheers",
            "hey lee, no worries, we'll sort it. cheers"]
    prof = voice_profile(msgs)
    check("profile finds greeting and sign-off", prof["greeting"] == "hey" and prof["signoff"] == "cheers")
    check("profile records contractions and exclamation", prof["contraction_rate"] > 0 and prof["uses_exclamation"])
    check("one message is not enough", _raises(lambda: voice_profile(["hey"])))
    check("four messages are too many", _raises(lambda: voice_profile(["a b", "c d", "e f", "g h"])))
    check("a draft in your style fits", voice_fit("hey lee, thu works. cheers", prof)["score"] == 1.0)
    stiff = voice_fit("Dear Mr. Lee, I am writing to inform you that the meeting has been rescheduled. Sincerely, Jordan.", prof)
    check("a stiff draft is flagged", stiff["score"] < 1.0 and len(stiff["notes"]) >= 2)

    prof3 = voice_profile(msgs)
    applied = voice_apply("thursday works", prof3)
    check("voice_apply adds greeting", "hey" in applied["draft"])
    check("voice_apply adds sign-off", applied["draft"].endswith("cheers"))
    check("voice_apply lists changes", applied["changes"])

    noexc = voice_apply("hey sam, thursday works!", {"greeting": "hey", "signoff": "cheers", "uses_exclamation": False, "emoji": 0})
    check("voice_apply removes exclamation", "!" not in noexc["draft"])

    # 5 links
    check("email link is a mailto with a quoted subject",
          build_link("email", "sam@example.com", subject="Re: Tue 3pm") == "mailto:sam@example.com?subject=Re%3A%20Tue%203pm")
    check("post link is the post url", build_link("post", "https://example.com/p/1") == "https://example.com/p/1")
    check("unknown link kind rejected", _raises(lambda: build_link("fax", "x")))
    tl = link_task_note("T1", "Notes/sam.md")
    check("task and note link both ways", tl["task"]["note"] == "Notes/sam.md" and tl["note"]["task"] == "T1")

    # 6 recovery
    contacts = [{"id": "c1", "name": "Ana Cruz", "last_interaction": "2026-11-01", "topic": "the pilot"},
                {"id": "c2", "name": "Bo Li", "last_interaction": "2026-11-01"},
                {"id": "c3", "name": "Cy Ng", "last_interaction": "2026-12-22"}]
    sent = [{"to": "c2", "at": "2026-12-10"}]
    rec = recovery_candidates(contacts, sent, "2026-12-24")
    check("cooling contact gets a draft", [r["person"] for r in rec] == ["Ana Cruz"])
    check("already replied contact is skipped", all(r["person"] != "Bo Li" for r in rec))
    check("recent contact is not chased", all(r["person"] != "Cy Ng" for r in rec))
    check("recovery draft is shame-free and flagged for a voice pass",
          rec[0]["voice_pass"] and not find_antipatterns(rec[0]["draft"]))

    # 7, 14 text lint
    check("see-above is caught", find_cross_refs("Paste the text from section 2, see above.") != [])
    check("clean text passes", find_cross_refs("Paste this: Hi Sam.") == [])
    check("copy-from caught", find_cross_refs("copy from the file") != [])
    names = [n for n, _ in find_antipatterns("Option A or option B? Would you like to reply? 0 replies. You are overdue.")]
    check("anti-pattern finder sees options, question-task, outcome metric, shame",
          {"options to evaluate", "questions as tasks", "outcome metrics", "shame or pressure language"} <= set(names))
    check("10 anti-patterns named", len(ANTI_PATTERNS) == 10)
    check("'carried forward' is not flagged", find_antipatterns("Carried forward from yesterday.") == [])

    # 8, 9 layout
    secs = [{"name": "Quick Wins", "kind": "actions", "items": [1]},
            {"name": "Health", "kind": "dashboard", "collapsed": True, "rows": [1]}]
    check("dashboard last and collapsed is fine", check_layout(secs) == [])
    check("dashboard above actions flagged", any("after a dashboard" in p for p in check_layout(secs[::-1])))
    check("uncollapsed dashboard flagged",
          any("not collapsed" in p for p in check_layout([{"name": "H", "kind": "dashboard", "collapsed": False}])))
    dash = [{"name": "Health", "rows": [{"label": "Ana", "trend": "down", "action_id": "a1"},
                                         {"label": "Bo", "trend": "down"},
                                         {"label": "Total", "action_id": "zz"}]}]
    dp = check_dashboards(dash, ["a1"], contacts=[{"name": "Cy", "action_id": "a9"}, {"name": "Di", "closed": True}])
    check("row without a real action is broken", any("broken row 'Total'" in p for p in dp))
    check("downtrend without an action is named as broken", any("downtrend row 'Bo'" in p for p in dp))
    check("limbo contact flagged, closed contact not",
          any("limbo contact 'Cy'" in p for p in dp) and not any("Di" in p for p in dp))
    check("linked row passes", not any("'Ana'" in p for p in dp))
    check("empty sections omitted",
          [s["name"] for s in omit_empty([{"name": "A", "items": []}, {"name": "B", "items": [1]}])] == ["B"])

    # 10 dependencies
    acts = [card("a", draft="Hi Sam, call is booked for {out:slot}.", needs=["s"]), card("b")]
    rr = release_ready(acts, done_ids=[], outputs={})
    check("dependent action is held until its prerequisite is done",
          [a["id"] for a in rr["ready"]] == ["b"] and rr["held"][0]["waiting_on"] == ["s", "slot"])
    rr = release_ready(acts, done_ids=["s"], outputs={"slot": "Thu 3pm"})
    check("earlier output is carried into the next draft",
          [a["id"] for a in rr["ready"]] == ["a", "b"] and "Thu 3pm" in rr["ready"][0]["draft"])
    check("missing output keeps the action held",
          release_ready(acts, done_ids=["s"], outputs={})["held"][0]["id"] == "a")

    # 11 carried
    items = [{"id": i, "carried": i in (1, 2, 3), "energy": e} for i, e in
             enumerate(["Admin", "Admin", "People", "Quick Win", "Quick Win", "Admin"], 1)]
    sp = spread_carried(items)
    runs = _longest_carried_run(sp["items"])
    check("never 3+ carried together when it can be avoided", runs < 3 and not sp["unavoidable"])
    check("spreading keeps every item", len(sp["items"]) == 6)
    allcar = [{"id": i, "carried": True, "energy": "Admin"} for i in range(4)]
    check("all-carried list is flagged, not hidden", spread_carried(allcar)["unavoidable"])
    many = [{"id": i, "carried": True, "energy": "Admin"} for i in range(6)] + \
           [{"id": 10, "carried": False}, {"id": 11, "carried": False}]
    check("too many carried for the room is flagged", spread_carried(many)["unavoidable"])

    # 12 wins
    check("wins line with replies", wins_line(6, 2) == "You sent 6 messages this week. 2 got replies.")
    check("zero replies is not shown", wins_line(4, 0) == "You sent 4 messages this week.")
    check("singular message", wins_line(1, 0) == "You sent 1 message this week.")
    check("nothing sent -> no line", wins_line(0, 0) is None)
    seq = insert_wins([{"id": 1}, {"id": 2, "scary": True}, {"id": 3}], "You sent 4 messages this week.")
    check("wins sit right before the first scary item", [i.get("id", "wins") for i in seq] == [1, "wins", 2, 3])
    check("no scary item -> nothing inserted", len(insert_wins([{"id": 1}], "x")) == 1)

    # 13 friction
    fr = friction_order([card("e", est_min=10, kind="email"), card("s", est_min=2, kind="scheduling"), card("d", est_min=5, kind="dm")])
    check("2-min scheduling, then 5-min DM, then 10-min email", [c["id"] for c in fr] == ["s", "d", "e"])
    byk = friction_order([{"id": "e", "kind": "email"}, {"id": "s", "kind": "scheduling"}, {"id": "d", "kind": "dm"}])
    check("channel default is used when there is no estimate", [c["id"] for c in byk] == ["s", "d", "e"])
    check("unknown friction sorts last", friction_order([{"id": "x"}, card("s", est_min=2)])[-1]["id"] == "x")

    # 15 quality gate
    good = [card("a", est_min=2), card("b", est_min=5, kind="dm", section="quick")]
    g = quality_gate(good, pending_ids=["a", "b"], followup_ids=[])
    check("gate has 10 tests", len(g["tests"]) == 10 and tuple(g["tests"]) == GATE_TESTS)
    check("a clean list passes all ten", g["passed"])
    check("copy-paste test fails with no draft",
          not quality_gate([card("a", draft=None)])["tests"]["copy-paste"][0])
    check("link test fails with no link", not quality_gate([card("a", link=None)])["tests"]["link"][0])
    check("time test fails with no estimate", not quality_gate([card("a", est_min=None)])["tests"]["time"][0])
    check("context test fails with no last interaction",
          not quality_gate([card("a", last_interaction=None)])["tests"]["context"][0])
    check("zero-decision test fails with choices",
          not quality_gate([card("a", choices=["x", "y"])])["tests"]["zero-decision"][0])
    check("no-shame test fails on 'overdue'",
          not quality_gate([card("a", instruction="This is overdue.")])["tests"]["no-shame"][0])
    check("crack test fails when a pending action is missing",
          not quality_gate(good, pending_ids=["a", "zzz"])["tests"]["crack"][0])
    check("crack test fails when a meeting follow-up is missing",
          not quality_gate(good, followup_ids=["m1"])["tests"]["crack"][0])
    check("inline test fails on 'see above'",
          not quality_gate([card("a", instruction="Paste it, see above.")])["tests"]["inline"][0])
    check("order test fails when not friction-first",
          not quality_gate([card("a", est_min=10), card("b", est_min=2)])["tests"]["order"][0])
    check("independence test fails on a cross-section dependency",
          not quality_gate([card("a", section="x"), card("b", section="y", needs=["a"])])["tests"]["independence"][0])
    check("independence passes inside one section",
          quality_gate([card("a", section="x"), card("b", section="x", needs=["a"], est_min=3)])["tests"]["independence"][0])

    # 16 profile
    tpl = profile_template()
    check("template has all 7 sections", all(("## " + s) in tpl for s in PROFILE_SECTIONS))
    check("untouched template is flagged as unfilled", any("unfilled" in p for p in validate_profile(tpl)))
    filled = tpl.replace("<fill in: paste a real message>", "hey sam, thu works. cheers").replace("<fill in>", "ok")
    check("a filled profile validates", validate_profile(filled) == [])
    check("wrong bullet count flagged",
          any("4 bullets" in p for p in validate_profile(filled.replace("- ok\n", "", 1))))
    check("one voice sample flagged",
          any("2-3 real messages" in p for p in validate_profile(filled.replace("> hey sam, thu works. cheers\n", "", 1))))
    check("missing section flagged",
          any("missing section: Your Tools" in p for p in validate_profile(filled.replace("## Your Tools", "## Other"))))

    # 17 quick replies
    check("'do it' approves", parse_quick_reply("Do it", "c1") == {"action": "approve", "card": "c1"})
    check("'posted!' is done", parse_quick_reply("posted!", "c1")["action"] == "done")
    check("'skip' carries forward", parse_quick_reply("skip", "c1")["action"] == "carry")
    check("a normal sentence is not a quick reply", parse_quick_reply("I think we should rethink this", "c1") is None)
    check("carry_forward adds no commentary", carry_forward(card("a")).get("carried") and "note" not in carry_forward(card("a")))
    check("screenshot is attached, not interpreted",
          parse_attachment({"kind": "image"}, "c1") == {"action": "attach", "card": "c1", "interpreted": False})
    check("a screenshot never marks anything done", parse_attachment({"kind": "image"}, "c1")["action"] != "done")

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print("%s %s" % ("PASS" if ok else "FAIL", n))
    print("\n%d/%d passed" % (len(results) - len(failed), len(results)))
    return not failed


def _raises(fn):
    try:
        fn()
    except (ValueError, KeyError):
        return True
    return False


def _longest_carried_run(items):
    run = longest = 0
    for i in items:
        run = run + 1 if i.get("carried") else 0
        longest = max(longest, run)
    return longest


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def parse_args(argv=None):
    p = argparse.ArgumentParser(description="ADHD actions & drafting checks (reporting only).")
    p.add_argument("--test", action="store_true", help="run the built-in self-test")
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("lint", help="find anti-patterns, cross-references and shame words in text")
    a.add_argument("text")
    b = sub.add_parser("gate", help="run the 10-item quality gate on a cards JSON file")
    b.add_argument("--cards", required=True)
    c = sub.add_parser("render", help="render the cards in a JSON file as markdown")
    c.add_argument("--cards", required=True)
    sub.add_parser("profile-template", help="print the user-profile template")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.test:
        return 0 if run_self_test() else 1
    if args.cmd == "lint":
        print(json.dumps(find_antipatterns(args.text)))
        return 0
    if args.cmd in ("gate", "render"):
        with open(args.cards, encoding="utf-8") as fh:
            cards = json.load(fh)
        if args.cmd == "render":
            print("\n\n".join(render_card(c) for c in friction_order(cards)))
            return 0
        g = quality_gate(cards)
        for name in GATE_TESTS:
            ok, detail = g["tests"][name]
            print("%s %-14s %s" % ("PASS" if ok else "FAIL", name, detail))
        print("\nAll ten passed." if g["passed"] else "\nGate not passed.")
        return 0
    if args.cmd == "profile-template":
        print(profile_template())
        return 0
    print("Use --test, lint, gate, render or profile-template.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
