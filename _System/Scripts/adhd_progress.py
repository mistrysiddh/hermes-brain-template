#!/usr/bin/env python3
"""
Hermes Brain - ADHD Progress & tone (Table 3, section "Progress & tone", issue #102).

Rule-based checks and builders that keep progress, wording and visuals shame-free.
Stdlib only, deterministic, no network, never writes files and never edits a note.
Multi-harness compatible: no module-level path resolution, --test built in,
reporting tool (exit 0 unless --test fails).

Sources (Tom's ADHD design draft, #37, Table 3): assafkip/audhd-executive-function
(language rules, progress framing, visual design, anti-patterns, RSD) and
pholbo/getting-things-adhdone (suggest-brag-items, "never silently edit", "manual
over automated").

Row -> function map (the self-test checks every row has a callable):

   1 Tracks effort, not outcomes             effort_line, progress_line, check_outcome_metrics
   2 Completed work stays visible            render_checklist, completed_visible
   3 Brag list                               brag_candidates, brag_choices, format_brag, add_ticked
   4 Shame-free vocabulary                   BANNED, find_banned, fix_safe_phrases
   5 Shame-free visual design                check_visual_design, progress_header
   6 RSD-aware outreach                      check_outreach
   7 Asks before editing                     next_proposal, approved_edits, parse_yes
   8 Avoids automation and push nudges       trigger_policy, nudge_allowed, find_push_automation, needs_review

Honest limits:
  - The 11 banned terms come with the source's replacements, but those are
    rephrasings ("missed" -> "ready when you are"), not word swaps. A swap gives
    nonsense, so only "you need to" and "nobody responded" are fixed automatically.
    Everything else is flagged with the suggestion for a person or model to
    rewrite in context. "urgent" is flagged for a human check because the source
    bans it only "as pressure", which code cannot judge.
  - Outreach and visual checks are keyword and CSS heuristics. They catch the
    obvious cases. Passing them is not proof that a message is kind or a page is calm.
  - The brag tool finds candidates and formats bullets. A standalone one-line
    summary of the achievement is written by a person or model, not by this code.
  - Row 8 follows Tom's clarification on #102: the rule is who an automation
    reaches, not whether it is scheduled. Agent-side heartbeats and cron jobs are
    allowed; anything that pushes or nudges the user is not. "Near a notify word"
    (2 lines) is my heuristic for telling the two apart in text.
  - The push-automation scan reads text for scheduler words. It does not read
    your crontab. A scheduled job such as the hourly archive is agent-side and
    fine; the scan only asks you to look at the ones that sit near a notify word.
"""

import argparse
import colorsys
import json
import os
import re
import sys

# ---------------------------------------------------------------------------
# Rows 1, 2: effort not outcomes, completed work stays visible
# ---------------------------------------------------------------------------
OUTCOME_RE = re.compile(
    r"\b0 repl(y|ies)\b|\bno repl(y|ies)\b|\bnobody (has )?(replied|responded)\b|\breply rate\b|"
    r"\bresponse rate\b|\bconversion rate\b|\bhit rate\b|\bonly \d+ (repl|respon)", re.I)
REMAINING_RE = re.compile(r"\b(remaining|left to do|still to do|not done|undone|unfinished|\d+ (tasks? |items? |actions? )?left)\b", re.I)


def _plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def effort_line(actions=0, messages=0, period="yesterday"):
    """Row 1. What you DID, as counts. Zero counts are left out, so there is
    never a 'you sent 0'. Returns None when there is nothing to say."""
    parts = []
    if actions > 0:
        parts.append("completed " + _plural(actions, "action"))
    if messages > 0:
        parts.append("sent " + _plural(messages, "message"))
    if not parts:
        return None
    return "You %s %s." % (" and ".join(parts), period)


def progress_line(done, total):
    """Row 1. '5 of 12 done' is a win. Never what was not done. Nothing done
    yet means no line, not '0 of 12'."""
    if done <= 0 or total <= 0:
        return None
    return "%d of %d done" % (min(done, total), total)


def check_outcome_metrics(text):
    """Row 1. Outcome metrics ('0 replies received') trigger rejection
    sensitivity. Also flags 'remaining / left to do' progress framing."""
    return [{"kind": "outcome_metric", "text": m.group(0)} for m in OUTCOME_RE.finditer(text)] + \
           [{"kind": "remaining_framing", "text": m.group(0)} for m in REMAINING_RE.finditer(text)]


def render_checklist(items):
    """Row 2. Done items are struck through and stay in place, never removed."""
    out = []
    for it in items:
        out.append("- [x] ~~%s~~" % it["text"] if it.get("done") else "- [ ] %s" % it["text"])
    return "\n".join(out)


def completed_visible(before, after):
    """Row 2. Every item that was done before must still be listed, as done,
    after. Returns the ids that vanished or were un-done."""
    now = {i["id"]: i for i in after}
    return [i["id"] for i in before if i.get("done") and not (i["id"] in now and now[i["id"]].get("done"))]


# ---------------------------------------------------------------------------
# Row 3: brag list
# ---------------------------------------------------------------------------
ACHIEVEMENT_RE = re.compile(
    r"\b(shipped|fixed|decided|resolved|agreed|caught|landed|launched|merged|released|"
    r"thanked me|praised|complimented|positive feedback)\b", re.I)
_BRAG_TAG = re.compile(r"(?<!\w)#brag\b")
_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s*)?(?P<text>.+?)\s*$")
BRAG_DUP_OVERLAP = 0.6   # my choice: the source says "same underlying work", no number


def _stem(path):
    return os.path.splitext(os.path.basename(path.replace("\\", "/")))[0]


def brag_candidates(edited_notes):
    """Row 3. Bullets that read like an achievement, from today's edited notes.
    Existing #brag bullets are skipped. Read-only: the source note is never edited."""
    out = []
    for path in sorted(edited_notes):
        for n, line in enumerate(edited_notes[path].split("\n"), 1):
            m = _BULLET.match(line)
            if m and ACHIEVEMENT_RE.search(m.group("text")) and not _BRAG_TAG.search(line):
                out.append({"path": path, "line": n, "text": m.group("text"), "source": _stem(path)})
    return out


def brag_choices(candidates):
    """One checkbox list plus 'None of these', even for a single candidate, so
    declining never means ticking a real draft."""
    return [c["text"] for c in candidates] + ["None of these"]


def format_brag(summary, source_path):
    """A standalone bullet ending in a wikilink to the source, then #brag."""
    return "- %s [[%s]] #brag" % (summary.strip().rstrip("."), _stem(source_path)) if summary.strip() else None


def _words(text):
    return set(re.findall(r"[a-z0-9']{3,}", re.sub(r"\[\[.*?\]\]|#\w+", " ", text.lower())))


def near_duplicates(draft, existing_bullets):
    """Existing #brag bullets covering the same work, so the user can decide
    whether to replace the old line or skip."""
    d = _words(draft)
    return [e for e in existing_bullets if d and len(d & _words(e)) / float(len(d | _words(e))) >= BRAG_DUP_OVERLAP]


def add_ticked(daily_text, bullets, ticked):
    """Row 3. Appends only the ticked bullets, under '## Notes' if there is one.
    Nothing unticked is ever added and nothing else is edited."""
    valid = {i for i in ticked if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(bullets) and bullets[i]}
    chosen = [bullets[i] for i in sorted(valid)]
    if not chosen:
        return daily_text, []
    lines = daily_text.split("\n")
    idx = next((i for i, ln in enumerate(lines) if re.match(r"^##\s+Notes\s*$", ln)), None)
    if idx is None:
        return daily_text.rstrip("\n") + "\n" + "\n".join(chosen) + "\n", chosen
    end = next((j for j in range(idx + 1, len(lines)) if lines[j].startswith("## ")), len(lines))
    while end > idx + 1 and not lines[end - 1].strip():
        end -= 1
    return "\n".join(lines[:end] + chosen + lines[end:]), chosen


# ---------------------------------------------------------------------------
# Row 4: shame-free vocabulary (11 banned terms)
# ---------------------------------------------------------------------------
# (term, pattern, suggestion, fixed automatically)
BANNED = (
    ("overdue", r"\boverdue\b", "carried forward", False),
    ("missed", r"\bmissed\b", "ready when you are", False),
    ("failed", r"\bfailed\b", "didn't land", False),
    ("forgot", r"\bforgot(ten)?\b", "not yet done", False),
    ("dropped the ball", r"\bdropped the ball\b", None, False),
    ("behind", r"\bbehind\b", "in progress", False),
    ("urgent", r"\burgent(ly)?\b", "state the fact calmly, for example: Meeting with Alex is at 11:30am", False),
    ("you need to", r"\byou need to\b", "you could", True),
    ("you should have", r"\byou should have\b", None, False),
    ("nobody responded", r"\bnobody (?:has )?(?:responded|replied)\b", "awaiting reply", True),
    ("ghosted", r"\bghost(?:ed|ing)\b", "no reply yet", False),
)


def find_banned(text):
    """Row 4. Every banned term with its place and the source's suggestion.
    A suggestion of None means 'never say this'."""
    out = []
    for n, line in enumerate(text.split("\n"), 1):
        for term, pat, sugg, auto in BANNED:
            for m in re.finditer(pat, line, re.I):
                out.append({"term": term, "line": n, "col": m.start() + 1, "text": m.group(0),
                            "suggestion": sugg, "auto_fix": auto, "never": sugg is None})
    return out


def fix_safe_phrases(text):
    """Row 4. Fixes only the two phrase-level swaps that are always safe.
    Returns (new text, number fixed, flags still needing a person)."""
    count = 0

    def sub(pat, new):
        nonlocal text, count
        def rep(m):
            nonlocal count
            count += 1
            s = new
            return s[0].upper() + s[1:] if m.group(0)[0].isupper() else s
        text = re.sub(pat, rep, text, flags=re.I)
    sub(r"\byou need to\b", "you could")
    sub(r"\bnobody (?:has )?(?:responded|replied)\b", "awaiting reply")
    return text, count, [f for f in find_banned(text)]


# ---------------------------------------------------------------------------
# Row 5: shame-free visual design
# ---------------------------------------------------------------------------
MOTION_RE = re.compile(r"@keyframes|(?<![\w-])animation(?:-name)?\s*:|(?<![\w-])transition\s*:|<blink|<marquee|text-decoration\s*:\s*blink", re.I)
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_DECL = re.compile(r"(color|background(?:-color)?|border(?:-[a-z]+)?(?:-color)?|outline(?:-color)?)\s*:\s*([^;}]+)", re.I)
_HEX = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
NAMED = {"red": (255, 0, 0), "crimson": (220, 20, 60), "orange": (255, 165, 0), "yellow": (255, 255, 0),
         "magenta": (255, 0, 255), "lime": (0, 255, 0), "green": (0, 128, 0), "white": (255, 255, 255), "black": (0, 0, 0)}
BRIGHT_S, BRIGHT_V = 0.6, 0.7   # my choice: the source says "no bright alert colors"
DARK_MAX_V = 0.35               # my choice: "muted dark palette"


def _rgb(value):
    m = _HEX.search(value)
    if m:
        h = m.group(1)
        h = "".join(c * 2 for c in h) if len(h) == 3 else h
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    w = value.strip().lower().split()[0] if value.strip() else ""
    return NAMED.get(w)


def _is_red(rgb):
    h, s, v = colorsys.rgb_to_hsv(*(c / 255.0 for c in rgb))
    return (h < 0.04 or h > 0.96) and s >= BRIGHT_S and v >= BRIGHT_V


def _is_green(rgb):
    h, s, v = colorsys.rgb_to_hsv(*(c / 255.0 for c in rgb))
    return 0.25 <= h <= 0.45 and s >= 0.3


def _is_bright(rgb):
    _, s, v = colorsys.rgb_to_hsv(*(c / 255.0 for c in rgb))
    return s >= BRIGHT_S and v >= BRIGHT_V


def check_visual_design(html, time_classes=("factual-time", "time-indicator"), copy_classes=("copy-box",)):
    """Row 5. Static scan of a page's CSS: no animation or flashing; red only
    for factual time; green only for copy boxes; no other bright alert colors;
    a dark page background. Plus the progress bar line ('X of Y actions done')."""
    problems = []
    if MOTION_RE.search(html):
        problems.append("animation, transition or flashing found; use none")
    css = " ".join(re.findall(r"<style[^>]*>(.*?)</style>", html, re.S | re.I)) or html
    body_bg = None
    for sel, decls in _RULE.findall(css):
        sel = sel.strip()
        for prop, val in _DECL.findall(decls):
            rgb = _rgb(val)
            if rgb is None:
                continue
            if sel in ("body", "html", ":root") and prop.lower().startswith("background"):
                body_bg = rgb
            if _is_red(rgb) and not any(c in sel for c in time_classes):
                problems.append("red used on '%s'; red is only for factual time" % sel)
            elif _is_green(rgb) and _is_bright(rgb) and not any(c in sel for c in copy_classes):
                problems.append("bright green used on '%s'; green is only for the copy box" % sel)
            elif _is_bright(rgb) and not _is_red(rgb) and not _is_green(rgb):
                problems.append("bright color on '%s'; keep the palette muted" % sel)
    if body_bg is not None and max(c / 255.0 for c in body_bg) > DARK_MAX_V:
        problems.append("page background is not dark")
    if not re.search(r"\b\d+ of \d+ actions done\b", html):
        problems.append("no progress bar line like '3 of 12 actions done'")
    return {"ok": not problems, "problems": problems}


def progress_header(done, total, minutes=None, actions=None):
    """Row 5. The progress bar line and the total time estimate."""
    head = "%d of %d actions done" % (min(max(done, 0), total), total)
    if minutes is not None and actions is not None:
        return "%s\nToday: ~%d min, %s" % (head, minutes, _plural(actions, "action"))
    return head


# ---------------------------------------------------------------------------
# Row 6: RSD-aware outreach
# ---------------------------------------------------------------------------
PRESSURE_RE = re.compile(
    r"following up on my (last|previous)|just (checking|touching) (in|base)|any update\b|did you (see|get|receive) my|"
    r"per my last|\bbumping\b|circling back|haven'?t heard|still waiting|gentle reminder|\breminder:|"
    r"\bas i mentioned\b|\bwhen can i expect\b", re.I)
VALUE_RE = re.compile(
    r"\b(thought you'?d (like|find|want)|sharing|wanted to share|here'?s|here is|might help|may help|useful|"
    r"in case it helps|attached|link to|a short note on)\b", re.I)


def check_outreach(text):
    """Row 6. Outreach is framed as sharing something of value, not as asking
    for a reply. Flags pressure phrases and a message that shares nothing."""
    pressure = [m.group(0) for m in PRESSURE_RE.finditer(text)]
    value = bool(VALUE_RE.search(text))
    reasons = ["pressure phrase: '%s'" % p for p in pressure] + ([] if value else ["shares nothing of value"])
    return {"ok": not reasons, "pressure": pressure, "shares_value": value, "reasons": reasons}


# ---------------------------------------------------------------------------
# Row 7: asks before editing
# ---------------------------------------------------------------------------
_YES = {"yes", "y", "yep", "yeah", "ok", "okay", "do it", "go ahead", "sure"}


def parse_yes(answer):
    """Only a plain yes counts. Anything else, including silence, is a no."""
    return isinstance(answer, str) and answer.strip().lower().rstrip(".!") in _YES


def next_proposal(proposals, answers):
    """One decision at a time: the first proposal with no answer yet."""
    return next((p for p in proposals if p["id"] not in answers), None)


def approved_edits(proposals, answers):
    """Row 7. Only items that got an explicit yes. Unanswered, 'no' and
    unknown ids are never applied, and there is no 'yes to all'."""
    return [p for p in proposals if answers.get(p["id"]) is True]


# ---------------------------------------------------------------------------
# Row 8: avoids automation and push nudges
# ---------------------------------------------------------------------------
ON_DEMAND = ("user_invoked", "slash_command", "on_demand")
# Tom's clarification (issue #102, 2026-12-26): never push the user onto a forced
# schedule or nudge them, but agent-side heartbeats and cron jobs are fine. So
# the line is who the automation REACHES, not whether it is scheduled.
AGENT_SIDE = ("heartbeat", "cron", "agent_cron", "scheduled_job", "timer", "watchdog")
USER_FACING = ("push", "push_notification", "nudge", "reminder", "forced_schedule", "digest", "scheduled_message")
PUSH_PATTERNS = (
    ("cron", r"\bcron(?:tab|job)?\b"), ("push notification", r"push[- ]notification"),
    ("launchd", r"\blaunchd\b"), ("systemd timer", r"systemd[^\n]{0,40}\btimer\b|\.timer\b"),
    ("scheduler library", r"\bapscheduler\b|\bnode-cron\b|\bschedule\.every\b|\bsetInterval\b"),
)
USER_FACING_KINDS = ("push notification",)
_REACHES_USER = re.compile(r"\b(notify|notification|ntfy|telegram|discord|slack|send(?:s|ing)? (?:a |an )?(?:message|email|dm)|"
                           r"remind(?:er|s)?|nudge|alert the user|ping the user)\b", re.I)
NEARBY_LINES = 2   # my choice: how close a notify word must be to a scheduler to count as "the same job"


def trigger_policy(trigger, notifies_user=False):
    """Row 8. May this trigger run? On-demand always. A scheduled or agent-side
    job (heartbeat, cron, timer) is fine as long as it does not reach the user.
    Anything that pushes, nudges or forces a schedule on the user is not, however
    it is triggered. An unknown trigger is not guessed: a person says who it reaches."""
    if trigger in ON_DEMAND:
        return {"allowed": True, "audience": "user", "why": "the user asked for it"}
    if notifies_user or trigger in USER_FACING:
        return {"allowed": False, "audience": "user", "why": "it would reach the user without being asked"}
    if trigger in AGENT_SIDE:
        return {"allowed": True, "audience": "agent", "why": "agent-side work that does not reach the user"}
    return {"allowed": None, "audience": "unknown", "why": "unknown trigger: say who it reaches"}


def nudge_allowed(trigger, notifies_user=False):
    """True only when the trigger is known to be allowed (see trigger_policy)."""
    return trigger_policy(trigger, notifies_user)["allowed"] is True


def find_push_automation(files):
    """Scan text for scheduler or push words and say who each one reaches:
    'agent' (a scheduler with nothing near it that contacts the user: allowed),
    'user' (a push notification, or a scheduler within %d lines of a notify word:
    not allowed), reported with the reason. Reads text only; it does not read
    your crontab.""" % NEARBY_LINES
    out = []
    for path in sorted(files):
        lines = files[path].split("\n")
        for n, line in enumerate(lines, 1):
            for name, pat in PUSH_PATTERNS:
                if not re.search(pat, line, re.I):
                    continue
                if name in USER_FACING_KINDS:
                    aud, why = "user", "pushes to the user"
                else:
                    near = "\n".join(lines[max(0, n - 1 - NEARBY_LINES): n + NEARBY_LINES])
                    if _REACHES_USER.search(near):
                        aud, why = "user", "scheduler near a notify word: check it does not reach the user"
                    else:
                        aud, why = "agent", "scheduler with nothing near it that contacts the user"
                out.append({"path": path, "line": n, "kind": name, "audience": aud, "why": why, "text": line.strip()[:100]})
    return out


def needs_review(hits):
    """The hits that would reach the user. Agent-side ones are left out."""
    return [h for h in hits if h["audience"] == "user"]


ROW_MAP = {1: "effort_line", 2: "render_checklist", 3: "brag_candidates", 4: "find_banned",
           5: "check_visual_design", 6: "check_outreach", 7: "approved_edits", 8: "nudge_allowed"}


# ---------------------------------------------------------------------------
# Self-test and CLI
# ---------------------------------------------------------------------------
def run_self_test():
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))

    check("row map covers rows 1-8 with callables",
          sorted(ROW_MAP) == list(range(1, 9)) and all(callable(globals()[v]) for v in ROW_MAP.values()))

    # 1
    check("1 effort is counted as what you did", effort_line(3, 4) == "You completed 3 actions and sent 4 messages yesterday."
          and effort_line(0, 1) == "You sent 1 message yesterday." and effort_line(1, 0, "today") == "You completed 1 action today.")
    check("1 nothing done means no line, never 'you sent 0'", effort_line(0, 0) is None)
    check("1 progress shows what WAS done and never what was not",
          progress_line(5, 12) == "5 of 12 done" and progress_line(0, 12) is None and progress_line(15, 12) == "12 of 12 done")
    om = check_outcome_metrics("0 replies received. Reply rate is low. 3 tasks left and 5 remaining.")
    check("1 outcome metrics and remaining-framing are flagged",
          {x["kind"] for x in om} == {"outcome_metric", "remaining_framing"} and len(om) == 4)
    check("1 effort wording is not flagged", check_outcome_metrics("You sent 4 messages yesterday. 5 of 12 done.") == [])

    # 2
    items = [{"id": 1, "text": "Send invoice", "done": True}, {"id": 2, "text": "Call Sam"}]
    check("2 done items are struck through and stay in place",
          render_checklist(items) == "- [x] ~~Send invoice~~\n- [ ] Call Sam")
    check("2 a done item that vanished or was un-done is reported",
          completed_visible(items, [items[1]]) == [1]
          and completed_visible(items, [{"id": 1, "text": "x", "done": False}, items[1]]) == [1]
          and completed_visible(items, items) == [])

    # 3
    notes = {"Daily/2026-12-26.md": "- shipped the planner #brag\n- Fixed the login bug\n- lunch with Sam\n",
             "Projects/Zen.md": "1. Decided to drop the old API\n- thinking about it?"}
    cands = brag_candidates(notes)
    check("3 achievement-like bullets are found, existing #brag ones and plain notes skipped",
          [c["text"] for c in cands] == ["Fixed the login bug", "Decided to drop the old API"]
          and cands[1]["source"] == "Zen")
    check("3 there is always a 'None of these' option, even for one candidate",
          brag_choices(cands)[-1] == "None of these" and brag_choices(cands[:1]) == ["Fixed the login bug", "None of these"]
          and brag_choices([]) == ["None of these"])
    b = [format_brag("Fixed the login bug that blocked sign-ups.", "Projects/Zen.md"), format_brag("Dropped the old API.", "x/Old.md")]
    check("3 a bullet ends with the source wikilink then #brag",
          b[0] == "- Fixed the login bug that blocked sign-ups [[Zen]] #brag" and format_brag("  ", "a.md") is None)
    daily = "---\ntags: daily\n---\n## Meetings today\n\n## Notes\n- a note\n\n## Later\nx\n"
    new, added = add_ticked(daily, b, [1])
    check("3 only the ticked bullet is added, inside the Notes section",
          added == [b[1]] and b[0] not in new and new.index(b[1]) > new.index("## Notes") and new.index(b[1]) < new.index("## Later")
          and new.replace(b[1] + "\n", "") == daily)
    check("3 nothing ticked changes nothing; bad indexes are ignored",
          add_ticked(daily, b, []) == (daily, []) and add_ticked(daily, b, [7, -1, "x"]) == (daily, []))
    check("3 no Notes section: appended at the end", add_ticked("plain\n", b, [0])[0] == "plain\n" + b[0] + "\n")
    check("3 near-duplicates of an existing bullet are flagged for the user to decide",
          near_duplicates("Fixed the login bug for sign-ups", ["- Fixed the login bug for sign-ups quickly [[Zen]] #brag"]) != []
          and near_duplicates("Shipped the planner", ["- Fixed the login bug [[Zen]] #brag"]) == [])
    check("3 candidate scan never edits its input", notes["Projects/Zen.md"].startswith("1. Decided"))

    # 4
    check("4 there are exactly 11 banned terms", len(BANNED) == 11)
    txt = ("This is overdue. You missed it. It failed. You forgot. You dropped the ball. We are behind. "
           "This is urgent! You need to act. You should have called. Nobody responded. He ghosted me.")
    fb = find_banned(txt)
    check("4 every one of the 11 is found", {f["term"] for f in fb} == {b_[0] for b_ in BANNED})
    check("4 each carries the source's suggestion; 'never' terms have none",
          {f["term"]: f["suggestion"] for f in fb}["overdue"] == "carried forward"
          and {f["term"]: f["suggestion"] for f in fb}["ghosted"] == "no reply yet"
          and {f["term"] for f in fb if f["never"]} == {"dropped the ball", "you should have"})
    check("4 position is reported", find_banned("ok\nso overdue")[0]["line"] == 2 and find_banned("ok\nso overdue")[0]["col"] == 4)
    check("4 variants are caught (forgotten, ghosting, replied, urgently)",
          {f["term"] for f in find_banned("forgotten ghosting nobody has replied urgently")} == {"forgot", "ghosted", "nobody responded", "urgent"})
    check("4 a calm sentence is clean", find_banned("Carried forward from yesterday. You could call Sam. Awaiting reply.") == [])
    fixed, n, left = fix_safe_phrases("You need to call. Nobody responded. It was missed.")
    check("4 only the two safe phrases are rewritten; the rest stays flagged, not swapped",
          fixed == "You could call. Awaiting reply. It was missed." and n == 2 and [f["term"] for f in left] == ["missed"])
    check("4 capitalisation is kept", fix_safe_phrases("you need to go")[0] == "you could go"
          and fix_safe_phrases("You need to go")[0] == "You could go")

    # 5
    good = ("<style>body{background:#1a1a1f;color:#d8d8d8} .factual-time{color:#e03a3a} .copy-box{background:#2f6f4f}"
            " h1{color:#cccccc}</style><p>3 of 12 actions done</p>")
    check("5 a muted dark page with red for time and green for the copy box passes",
          check_visual_design(good)["ok"], )
    bad = check_visual_design("<style>body{background:#ffffff} .alert{color:#ff0000; animation: pulse 1s} "
                              ".btn{background:#00ff00} .tag{color:#ffff00}</style><blink>x</blink>")
    probs = " | ".join(bad["problems"])
    check("5 animation, red outside time, bright green, bright yellow, light page and a missing progress line are all flagged",
          not bad["ok"] and "animation" in probs and "red used on '.alert'" in probs and "bright green used on '.btn'" in probs
          and "bright color on '.tag'" in probs and "not dark" in probs and "progress bar" in probs)
    check("5 a transition counts as motion", "animation" in " ".join(check_visual_design("<style>a{transition: all 1s}</style>")["problems"]))
    check("5 the time-estimate header", progress_header(3, 12) == "3 of 12 actions done"
          and progress_header(3, 12, 45, 14) == "3 of 12 actions done\nToday: ~45 min, 14 actions"
          and progress_header(99, 12) == "12 of 12 actions done")
    check("5 named and 3-digit colors are read", _rgb("red") == (255, 0, 0) and _rgb("#f00") == (255, 0, 0) and _rgb("transparent") is None)

    # 6
    ok = check_outreach("Hi Sam, thought you'd like this short note on onboarding. Here's the link, no reply needed.")
    check("6 sharing something useful, with no pressure, passes", ok["ok"] and ok["shares_value"] and not ok["pressure"])
    pr = check_outreach("Just checking in - did you see my last email? Any update?")
    check("6 pressure phrases are found and a message that shares nothing is flagged",
          not pr["ok"] and len(pr["pressure"]) == 3 and "shares nothing of value" in pr["reasons"])
    check("6 a value message with a nudge phrase still fails",
          not check_outreach("Here's a useful link. Gentle reminder: I'm still waiting.")["ok"])

    # 7
    props = [{"id": "a", "text": "Fix title"}, {"id": "b", "text": "Add tag"}, {"id": "c", "text": "Move note"}]
    check("7 one decision at a time", next_proposal(props, {})["id"] == "a" and next_proposal(props, {"a": True})["id"] == "b"
          and next_proposal(props, {"a": True, "b": False, "c": True}) is None)
    check("7 only explicit yes is applied: no, silence, unknown ids and truthy strings are not",
          [p["id"] for p in approved_edits(props, {"a": True, "b": False, "z": True})] == ["a"]
          and approved_edits(props, {"a": "yes", "b": 1}) == [] and approved_edits(props, {}) == [])
    check("7 only a plain yes parses as yes",
          [parse_yes(x) for x in ("yes", " Yes. ", "do it", "OK", "no", "maybe", "", None, "yes please do not")]
          == [True, True, True, True, False, False, False, False, False])

    # 8
    check("8 on-demand triggers are allowed; user-facing pushes and nudges are not, however triggered",
          [nudge_allowed(t) for t in ("user_invoked", "slash_command", "on_demand", "push", "nudge", "reminder", "forced_schedule", "digest")]
          == [True, True, True, False, False, False, False, False])
    check("8 agent-side heartbeats and cron jobs are allowed (Tom's clarification), until they reach the user",
          [nudge_allowed(t) for t in ("heartbeat", "cron", "timer", "watchdog", "scheduled_job")] == [True] * 5
          and not nudge_allowed("cron", notifies_user=True) and not nudge_allowed("heartbeat", notifies_user=True)
          and nudge_allowed("on_demand", notifies_user=True))
    check("8 an unknown trigger is not guessed: it needs a person",
          trigger_policy("vibes")["allowed"] is None and not nudge_allowed("vibes") and not nudge_allowed("") and not nudge_allowed(None)
          and trigger_policy("cron")["audience"] == "agent" and trigger_policy("push")["audience"] == "user")
    files = {"a.md": "Run it yourself when you want.", "b.sh": "0 9 * * * crontab -l\nsend a push notification",
             "c.py": "import apscheduler\nsetInterval(x)", "d.md": "systemd timer unit",
             "e.sh": "cron job\n\n\n\n\nnothing here", "f.sh": "0 8 * * * cron\ntelegram: send a message to the user"}
    pa = find_push_automation(files)
    check("8 scheduler and push words are found with their place; plain text is not",
          {(p["path"], p["kind"]) for p in pa} >= {("b.sh", "cron"), ("b.sh", "push notification"), ("c.py", "scheduler library"),
                                                  ("d.md", "systemd timer"), ("e.sh", "cron"), ("f.sh", "cron")}
          and not any(p["path"] == "a.md" for p in pa))
    aud = {(p["path"], p["kind"]): p["audience"] for p in pa}
    check("8 a lone scheduler is agent-side; a push, or a scheduler beside a notify word, is user-facing",
          aud[("c.py", "scheduler library")] == "agent" and aud[("d.md", "systemd timer")] == "agent" and aud[("e.sh", "cron")] == "agent"
          and aud[("b.sh", "push notification")] == "user" and aud[("b.sh", "cron")] == "user" and aud[("f.sh", "cron")] == "user")
    check("8 a push is reported as a push; a lone scheduler is not described as one",
          [p["why"] for p in pa if (p["path"], p["kind"]) == ("b.sh", "push notification")] == ["pushes to the user"]
          and [p["why"] for p in pa if (p["path"], p["kind"]) == ("c.py", "scheduler library")][0].startswith("scheduler with nothing near"))
    check("8 needs_review keeps only what would reach the user, each with a reason",
          {(h["path"], h["kind"]) for h in needs_review(pa)} == {("b.sh", "cron"), ("b.sh", "push notification"), ("f.sh", "cron")}
          and all(h["why"] for h in needs_review(pa)))
    check("8 'microcron' or 'crown' inside a word is not a hit", find_push_automation({"x": "the crown and microcronic"}) == [])

    # house rules
    mine = open(__file__, encoding="utf-8").read() if "__file__" in globals() else ""
    check("this module's own text has no em-dash", "\u2014" not in mine)

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nadhd_progress.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="ADHD progress & tone checks (reporting only).")
    p.add_argument("--test", action="store_true", help="run the built-in self-test")
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("vocab", help="find banned shame words in text")
    a.add_argument("text")
    b = sub.add_parser("effort", help="effort line from counts")
    b.add_argument("--actions", type=int, default=0)
    b.add_argument("--messages", type=int, default=0)
    c = sub.add_parser("visual", help="check a page's CSS for shame-free design")
    c.add_argument("--file", required=True)
    d = sub.add_parser("outreach", help="check an outreach message")
    d.add_argument("text")
    e = sub.add_parser("push", help="scan files for scheduler and push words")
    e.add_argument("paths", nargs="+")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.test:
        return 0 if run_self_test() else 1
    if args.cmd == "vocab":
        print(json.dumps(find_banned(args.text), indent=2))
        return 0
    if args.cmd == "effort":
        print(effort_line(args.actions, args.messages) or "Nothing to report.")
        return 0
    if args.cmd == "visual":
        r = check_visual_design(open(args.file, encoding="utf-8").read())
        print("OK" if r["ok"] else "\n".join(r["problems"]))
        return 0
    if args.cmd == "outreach":
        print(json.dumps(check_outreach(args.text), indent=2))
        return 0
    if args.cmd == "push":
        files = {}
        for p_ in args.paths:
            try:
                files[p_] = open(p_, encoding="utf-8", errors="replace").read()
            except OSError:
                pass
        hits = find_push_automation(files)
        for h in hits:
            print("%s:%d %s | %s" % (h["path"], h["line"], h["kind"], h["text"]))
        print("%d hit(s)." % len(hits))
        return 0
    print("Use --test, vocab, effort, visual, outreach or push.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
