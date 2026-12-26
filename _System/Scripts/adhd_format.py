#!/usr/bin/env python3
"""
Hermes Brain - ADHD Language & format rules (Table 3, issue #104).

Builds the daily action page in the fixed section order and checks a RENDERED
page against the format rules. Stdlib only, deterministic, no network, never
writes files. Multi-harness compatible: no module-level path resolution, --test
built in, reporting tool (exit 0 unless --test fails).

Source (Tom's ADHD design draft, #37, Table 3): assafkip/audhd-executive-function,
"Structure rules" (section order, every item has, items that cannot be
pre-written) and "Progress framing".

This module reuses earlier work instead of copying it:
  - adhd_actions.render_card / validate_card / friction_order / EYES_PHRASE (#99)
  - adhd_progress.progress_header / check_outcome_metrics (#102)
What #99 and #102 check is per card or per sentence. This module checks the
finished page as a whole, which they cannot see.

Row -> function map (the self-test checks every row has a callable):

   1 Fixed section order                     SECTION_ORDER, section_for, order_cards, build_page, check_section_order
   2 Subject line in its own copy box        check_subject_boxes
   3 Flags items that can't be pre-written   eyes_text, check_eyes_flags
   4 Progress phrased as "5 of 12 done"      check_progress_phrase

Honest limits:
  - Which section a card belongs to is decided from its `kind` and time estimate.
    The source gives example items and minutes per section but no exact cut-offs.
    Two boundaries are my choice and are marked: a short DM of 3 minutes or less is
    a Quick Win (the source's ranges, 2-3 and 3-5, overlap at 3), and an email of 5
    minutes or less is a Messages follow-up, longer is an Email.
  - A card with no recognisable kind is refused with its id. It is never dropped
    silently, because an action that vanishes is the failure this system exists
    to prevent.
  - Row 3: Tom's draft says unwritable items go in a "separate section". The
    source only says to "say exactly" the phrase for those items, with a heading
    for the rule, not a page section. The default keeps them in place under their
    own section. separate_eyes=True groups them in a "Needs your eyes" section
    placed after Deep Focus and before FYI. That position is my choice.
  - check_page reads Markdown as build_page writes it. A hand-made page in a
    different shape may report problems that are really formatting differences.
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from adhd_actions import render_card, validate_card, friction_order, EYES_PHRASE  # noqa: E402
from adhd_progress import progress_header, check_outcome_metrics, REMAINING_RE  # noqa: E402

SECTION_ORDER = ("Quick Wins", "Messages", "Posts", "Emails", "Deep Focus", "FYI")
EYES_SECTION = "Needs your eyes"
QUICK_DM_MAX_MIN = 3     # my choice, see the module docstring
SHORT_EMAIL_MAX_MIN = 5  # my choice
_DEEP_KINDS = ("prep", "research", "writing")


# ---------------------------------------------------------------------------
# Row 1: fixed section order
# ---------------------------------------------------------------------------
def section_for(card):
    """Which of the six sections a card belongs to, or None if it cannot be told.
    Uses `kind` (scheduling, comment, dm, connection, email, post, prep, research,
    writing, fyi) and `est_min`."""
    kind = (card.get("kind") or "").lower()
    mins = card.get("est_min")
    if kind == "fyi":
        return "FYI"
    if kind in _DEEP_KINDS or (not kind and card.get("energy") == "Deep Focus"):
        return "Deep Focus"
    if kind == "post":
        return "Posts"
    if kind in ("scheduling", "comment"):
        return "Quick Wins"
    if kind == "dm":
        return "Quick Wins" if isinstance(mins, int) and mins <= QUICK_DM_MAX_MIN else "Messages"
    if kind == "connection":
        return "Messages"
    if kind == "email":
        return "Messages" if isinstance(mins, int) and mins <= SHORT_EMAIL_MAX_MIN else "Emails"
    return None


def order_cards(cards, separate_eyes=False):
    """Group cards into the fixed order, fastest first inside each section, empty
    sections left out. Returns (sections, unclassified_ids). Nothing is dropped:
    an unclassifiable card is reported."""
    buckets = {s: [] for s in SECTION_ORDER}
    buckets[EYES_SECTION] = []
    bad = []
    for c in cards:
        s = section_for(c)
        if s is None:
            bad.append(c.get("id"))
            continue
        if separate_eyes and not c.get("draft") and c.get("needs_eyes") and s != "FYI":
            buckets[EYES_SECTION].append(c)
        else:
            buckets[s].append(c)
    names = list(SECTION_ORDER[:5]) + ([EYES_SECTION] if separate_eyes else []) + ["FYI"]
    sections = [{"name": n, "cards": friction_order(buckets[n])} for n in names if buckets[n]]
    return sections, bad


def _render(card):
    """#99's card, plus an explicit checkbox for a check-off item (one with no
    copy box and no needs-your-eyes note), so the finished page still shows how
    it is completed."""
    text = render_card(card)
    if card.get("checkable") and not card.get("draft") and not card.get("needs_eyes"):
        text += "\n- [ ] Done"
    return text


def build_page(cards, done, total, separate_eyes=False, title="Today"):
    """Markdown for the day: progress line first, sections in the fixed order,
    FYI last and collapsed. Refuses cards it cannot place."""
    sections, bad = order_cards(cards, separate_eyes)
    if bad:
        raise ValueError("cannot place these cards (no recognisable kind): %s" % ", ".join(str(b) for b in bad))
    open_cards = [c for s in sections if s["name"] != "FYI" for c in s["cards"]]
    mins = sum(c["est_min"] for c in open_cards if isinstance(c.get("est_min"), int))
    out = ["# " + title, "", progress_header(done, total, mins, len(open_cards)), ""]
    for s in sections:
        if s["name"] == "FYI":
            out += ["<details>", "<summary>FYI</summary>", ""]
            out += [_render(c) + "\n" for c in s["cards"]]
            out += ["</details>", ""]
        else:
            out += ["## " + s["name"], ""]
            out += [_render(c) + "\n" for c in s["cards"]]
    return "\n".join(out).rstrip("\n") + "\n"


def _cards(md):
    """Split a page into [(section, card_text)] for the '### [' cards."""
    cards, section, cur = [], None, None
    for ln in md.split("\n"):
        h = re.match(r"^##\s+(.+?)\s*$", ln)
        if h:
            if cur:
                cards.append((section, "\n".join(cur)))
                cur = None
            section = h.group(1)
            continue
        if re.match(r"^<summary>FYI</summary>", ln):
            if cur:
                cards.append((section, "\n".join(cur)))
                cur = None
            section = "FYI"
            continue
        if ln.startswith("### ["):
            if cur:
                cards.append((section, "\n".join(cur)))
            cur = [ln]
        elif cur is not None:
            if ln.startswith("</details>"):
                cards.append((section, "\n".join(cur)))
                cur = None
            else:
                cur.append(ln)
    if cur:
        cards.append((section, "\n".join(cur)))
    return cards


def check_section_order(md):
    """Row 1. Headings must appear in the fixed order, once each, with nothing
    empty, and FYI last and collapsed."""
    problems = []
    heads = re.findall(r"^##\s+(.+?)\s*$", md, re.M)
    allowed = list(SECTION_ORDER[:5]) + [EYES_SECTION]
    for h in heads:
        if h not in allowed:
            problems.append("unknown section '%s'" % h)
    known = [h for h in heads if h in allowed]
    if len(known) != len(set(known)):
        problems.append("a section appears twice")
    rank = {n: i for i, n in enumerate(allowed)}
    # Needs your eyes sits after Deep Focus
    rank[EYES_SECTION] = rank["Deep Focus"] + 0.5
    ranks = [rank[h] for h in known]
    if ranks != sorted(ranks):
        problems.append("sections out of order: " + " > ".join(known))
    for i, ln in enumerate(md.split("\n")):
        if re.match(r"^##\s+", ln):
            nxt = next((x for x in md.split("\n")[i + 1:] if x.strip()), "")
            if not nxt or nxt.startswith("## ") or nxt.startswith("<details"):
                problems.append("empty section '%s'" % ln[3:].strip())
    if "<summary>FYI</summary>" in md:
        if not re.search(r"<details>\s*\n<summary>FYI</summary>", md):
            problems.append("FYI is not collapsed in a <details> block")
        if re.search(r"</details>[\s\S]*\n##\s", md):
            problems.append("a section comes after FYI")
    return problems


# ---------------------------------------------------------------------------
# Row 2: subject line in its own copy box
# ---------------------------------------------------------------------------
def check_subject_boxes(md):
    """Row 2. Every email card with a draft has a Subject: fenced box of its own,
    above the Copy: box. A subject jammed inside the body does not count."""
    problems = []
    for section, card in _cards(md):
        head = card.split("\n", 1)[0]
        if not head.startswith("### [email]"):
            continue
        sub = re.search(r"^Subject:\n```\n(.+?)\n```", card, re.M | re.S)
        body = re.search(r"^Copy:\n```\n(.+?)\n```", card, re.M | re.S)
        who = head[4:].strip()
        if body and not sub:
            problems.append("%s: email draft without a subject box" % who)
        elif sub and body:
            if card.index("Subject:") > card.index("Copy:"):
                problems.append("%s: subject box is below the body" % who)
            if re.match(r"\s*subject\s*:", body.group(1), re.I):
                problems.append("%s: subject is written inside the body box" % who)
            if "\n" in sub.group(1).strip():
                problems.append("%s: subject box holds more than one line" % who)
    return problems


# ---------------------------------------------------------------------------
# Row 3: flags items that can't be pre-written
# ---------------------------------------------------------------------------
def eyes_text(what):
    """The exact wording, for a named thing to read first."""
    what = (what or "").strip()
    if not what:
        raise ValueError("say what to read first; a vague flag is not allowed")
    return "Read %s first, then respond. %s" % (what, EYES_PHRASE)


_VAGUE = re.compile(r"\b(needs?|requires?) (review|attention|thought|a look)\b|\bTBD\b|\bto do\b|\bdraft later\b|\bcome back to\b", re.I)


def check_eyes_flags(md):
    """Row 3. A card with no copy box must carry the exact sentence. Vague
    stand-ins ('needs review', 'TBD') are flagged."""
    problems = []
    for section, card in _cards(md):
        if section == "FYI":
            continue
        head = card.split("\n", 1)[0][4:].strip()
        if re.search(r"^Copy:\n```", card, re.M) or re.search(r"^- \[[ xX]\] ", card, re.M):
            continue
        m = re.search(r"^(Read .+? first, then respond\. %s)$" % re.escape(EYES_PHRASE), card, re.M)
        if not m:
            vague = _VAGUE.search(card)
            problems.append("%s: no copy box and no exact needs-your-eyes sentence%s"
                            % (head, " (vague wording: '%s')" % vague.group(0) if vague else ""))
    return problems


# ---------------------------------------------------------------------------
# Row 4: progress phrased as "5 of 12 done"
# ---------------------------------------------------------------------------
_PHRASED = re.compile(r"\b\d+ of \d+( actions?| tasks?| items?)? done\b")
_SLASH = re.compile(r"\b\d+\s*/\s*\d+\s*(done|complete|completed|actions?|tasks?)?\b")
_PCT = re.compile(r"\b\d+\s*%\s*(done|complete|completed)\b", re.I)


def check_progress_phrase(text):
    """Row 4. Progress is stated as 'X of Y done', showing what WAS done. Flags
    'X left', 'Y remaining', '5/12' and percentages (the source states the
    'X of Y done' form only; flagging the others is my reading), and outcome
    metrics. Dates like 12/26 are not mistaken for progress."""
    problems = []
    for m in REMAINING_RE.finditer(text):
        problems.append("remaining-style framing: '%s'; say what was done instead" % m.group(0))
    for m in _SLASH.finditer(text):
        if m.group(1):   # '5/12 done' or '5/12 tasks' is progress; a bare 12/26 is a date
            problems.append("write '%s' as 'X of Y done'" % m.group(0).strip())
    for m in _PCT.finditer(text):
        problems.append("percentage progress: '%s'; use 'X of Y done'" % m.group(0))
    for x in check_outcome_metrics(text):
        if x["kind"] == "outcome_metric":
            problems.append("outcome metric: '%s'" % x["text"])
    return problems


def check_page(md):
    """All four rows on a finished page, plus the progress line at the top."""
    problems = check_section_order(md) + check_subject_boxes(md) + check_eyes_flags(md)
    first = next((ln for ln in md.split("\n")[1:] if ln.strip()), "")
    if not re.match(r"^\d+ of \d+ actions done$", first):
        problems.append("the line under the title is not 'X of Y actions done'")
    problems += check_progress_phrase(md)
    return problems


ROW_MAP = {1: "check_section_order", 2: "check_subject_boxes", 3: "check_eyes_flags", 4: "check_progress_phrase"}


# ---------------------------------------------------------------------------
# Self-test and CLI
# ---------------------------------------------------------------------------
def _card(i, kind, mins, **kw):
    c = {"id": i, "kind": kind, "platform": "email" if kind == "email" else "linkedin", "person": "Sam",
         "instruction": "Do the thing", "draft": "Hi Sam.", "link": "https://x", "est_min": mins,
         "energy": "Deep Focus" if kind in _DEEP_KINDS else "Quick Win"}
    c.update(kw)
    return c


def _raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def run_self_test():
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))

    check("row map covers rows 1-4 with callables", sorted(ROW_MAP) == [1, 2, 3, 4] and all(callable(globals()[v]) for v in ROW_MAP.values()))

    # 1 classification
    check("1 the six sections are in the source's order", SECTION_ORDER == ("Quick Wins", "Messages", "Posts", "Emails", "Deep Focus", "FYI"))
    check("1 scheduling replies and comments are Quick Wins",
          section_for(_card(1, "scheduling", 2)) == "Quick Wins" and section_for(_card(2, "comment", 2)) == "Quick Wins")
    check("1 a DM is a Quick Win at 3 minutes and a Message at 4",
          section_for(_card(1, "dm", 3)) == "Quick Wins" and section_for(_card(2, "dm", 4)) == "Messages")
    check("1 connection requests are Messages; an email is a Message up to 5 minutes and an Email after",
          section_for(_card(1, "connection", 3)) == "Messages" and section_for(_card(2, "email", 5)) == "Messages"
          and section_for(_card(3, "email", 6)) == "Emails")
    check("1 posts, deep-focus kinds and fyi go where the source puts them",
          section_for(_card(1, "post", 5)) == "Posts" and all(section_for(_card(1, k, 30)) == "Deep Focus" for k in _DEEP_KINDS)
          and section_for(_card(1, "fyi", 1)) == "FYI")
    check("1 an unknown kind is None, never guessed; a missing estimate on a DM falls to Messages",
          section_for(_card(1, "carrier-pigeon", 3)) is None and section_for(_card(1, "dm", None)) == "Messages")
    check("1 with no kind, a Deep Focus energy tag still places it", section_for({"energy": "Deep Focus"}) == "Deep Focus"
          and section_for({"energy": "Quick Win"}) is None)

    cards = [_card("fy", "fyi", 1), _card("dp", "research", 40), _card("em", "email", 9, subject="S"),
             _card("po", "post", 6), _card("m2", "dm", 5), _card("qw", "comment", 2), _card("m1", "dm", 4)]
    secs, bad = order_cards(cards)
    check("1 cards come out in the fixed order with the fastest first inside a section",
          [s["name"] for s in secs] == ["Quick Wins", "Messages", "Posts", "Emails", "Deep Focus", "FYI"]
          and [c["id"] for c in secs[1]["cards"]] == ["m1", "m2"] and bad == [])
    check("1 empty sections are left out",
          [s["name"] for s in order_cards([_card(1, "post", 5)])[0]] == ["Posts"])
    check("1 an unplaceable card is reported by id and the page refuses to build without it",
          order_cards([_card("x", "??", 1)])[1] == ["x"] and _raises(lambda: build_page([_card("x", "??", 1)], 0, 1)))

    page = build_page(cards, 5, 12)
    check("1 the built page passes every check", check_page(page) == [])
    check("1 the page starts with the progress line and a time estimate",
          page.split("\n")[2].startswith("5 of 12 actions done") and "Today: ~" in page.split("\n")[3])
    check("1 FYI is last and collapsed", "<details>\n<summary>FYI</summary>" in page and page.rstrip().endswith("</details>"))
    check("1 the time estimate counts open work only and leaves FYI out (9+6+5+2+4+40 = 66 min, 6 actions)",
          "Today: ~66 min, 6 actions" in page)
    sw = page.replace("## Quick Wins", "## @@").replace("## Messages", "## Quick Wins").replace("## @@", "## Messages")
    check("1 swapped sections are caught", any("out of order" in p for p in check_section_order(sw)))
    check("1 a duplicate, an unknown and an empty section are caught",
          any("twice" in p for p in check_section_order(page + "\n## Posts\n\n## Extras\n\n"))
          and any("unknown section 'Extras'" in p for p in check_section_order(page.replace("## Posts", "## Extras")))
          and any("empty section" in p for p in check_section_order("# T\n\n1 of 2 actions done\n\n## Posts\n\n## Emails\n\n")))
    check("1 FYI not collapsed, or followed by a section, is caught",
          any("not collapsed" in p for p in check_section_order(page.replace("<details>\n<summary>FYI</summary>", "<summary>FYI</summary>")))
          and any("after FYI" in p for p in check_section_order(page + "\n## Emails\n\nx\n")))
    se = build_page(cards[:1] + [_card("eyes", "email", 4, draft=None, needs_eyes=eyes_text("Sam's message"))] + cards[1:], 1, 5, separate_eyes=True)
    check("1 separate_eyes puts the group after Deep Focus and before FYI, and still passes",
          check_section_order(se) == [] and se.index("## Deep Focus") < se.index("## Needs your eyes") < se.index("<summary>FYI"))
    inplace = build_page([_card("eyes", "email", 4, draft=None, needs_eyes=eyes_text("Sam's message"))], 0, 1)
    check("1 by default an unwritable item stays in its own section", "## Messages" in inplace and "Needs your eyes\n" not in inplace.replace("needs your eyes.", ""))

    # 2
    check("2 a subject in its own box above the body passes", check_subject_boxes(page) == [])
    em = _card("e", "email", 9, subject="Pricing")
    one = build_page([em], 0, 1)
    check("2 an email draft with no subject box is caught",
          any("without a subject box" in p for p in check_subject_boxes(one.replace("Subject:\n```\nPricing\n```\n", ""))))
    swapped = one.replace("Subject:\n```\nPricing\n```\n", "").replace("Open:", "Subject:\n```\nPricing\n```\nOpen:")
    check("2 a subject below the body is caught", any("below the body" in p for p in check_subject_boxes(swapped)))
    inbody = build_page([_card("e", "email", 9, draft="Subject: Pricing\nHi Sam.", subject="Pricing")], 0, 1)
    check("2 a subject written inside the body box is caught", any("inside the body box" in p for p in check_subject_boxes(inbody)))
    multi = one.replace("Pricing\n```\nCopy", "Pricing\nand more\n```\nCopy")
    check("2 a two-line subject box is caught", any("more than one line" in p for p in check_subject_boxes(multi)))
    check("2 non-email cards are not asked for a subject", check_subject_boxes(build_page([_card("d", "dm", 3)], 0, 1)) == [])

    # 3
    check("3 the exact sentence names what to read first",
          eyes_text("Sarah's message") == "Read Sarah's message first, then respond. No pre-written draft - needs your eyes."
          and _raises(lambda: eyes_text("  ")))
    ok = build_page([_card("c", "email", 4, draft=None, needs_eyes=eyes_text("the contract"))], 0, 1)
    check("3 an unwritable item with the exact sentence passes", check_eyes_flags(ok) == [])
    vague = ok.replace(eyes_text("the contract"), "Needs review.")
    check("3 a vague stand-in is caught, with the vague words named",
          any("vague wording: 'Needs review'" in p for p in check_eyes_flags(vague)))
    check("3 a card with neither a copy box nor the sentence is caught",
          any("no copy box" in p for p in check_eyes_flags(ok.replace(eyes_text("the contract"), ""))))
    check("3 close-but-wrong wording is caught (missing 'Read', wrong phrase)",
          check_eyes_flags(ok.replace("Read the contract first, then respond.", "Look at the contract.")) != []
          and check_eyes_flags(ok.replace("No pre-written draft - needs your eyes.", "No draft.")) != [])
    check("3 FYI cards are not asked for a copy box",
          check_eyes_flags(build_page([_card("f", "fyi", 1, draft=None, needs_eyes=None, link="https://x")], 0, 1)) == [])
    chk = build_page([_card("t", "research", 40, draft=None, needs_eyes=None, checkable=True)], 0, 1)
    check("3 a check-off task carries an explicit checkbox and passes; remove it and it is caught",
          "- [ ] Done" in chk and check_eyes_flags(chk) == [] and check_eyes_flags(chk.replace("- [ ] Done", "")) != [])
    check("3 a check-off flag is not added to a card that already has a draft or an eyes note",
          "- [ ] Done" not in build_page([_card("t", "dm", 3, checkable=True)], 0, 1)
          and "- [ ] Done" not in build_page([_card("t", "dm", 3, draft=None, needs_eyes=eyes_text("x"), checkable=True)], 0, 1))

    # 4
    check("4 'X of Y done' passes", check_progress_phrase("5 of 12 done. 3 of 9 actions done.") == [])
    p = check_progress_phrase("7 left today and 4 remaining. 5/12 tasks. 40% done. 0 replies received.")
    joined = " | ".join(p)
    check("4 left, remaining, slash, percent and outcome wording are each caught",
          "'7 left'" in joined and "remaining" in joined and "'5/12 tasks'" in joined and "40% done" in joined and "outcome metric" in joined)
    check("4 a date is not mistaken for progress", check_progress_phrase("Due 12/26 and 3/4.") == [])
    check("4 the page's top line must be 'X of Y actions done'",
          any("not 'X of Y actions done'" in x for x in check_page(page.replace("5 of 12 actions done", "7 left"))) and check_page(page) == [])
    check("4 a page with remaining-framing is caught by check_page", any("remaining-style" in x for x in check_page(page + "\n3 tasks left\n")))

    mine = open(__file__, encoding="utf-8").read() if "__file__" in globals() else ""
    check("no em-dash in this module", "\u2014" not in mine)

    failed = [n for n, ok_ in results if not ok_]
    for n, ok_ in results:
        print(("PASS " if ok_ else "FAIL ") + n)
    print("\nadhd_format.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="ADHD language & format rules (reporting only).")
    p.add_argument("--test", action="store_true", help="run the built-in self-test")
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("page", help="build the day page from a cards JSON file")
    a.add_argument("--cards", required=True)
    a.add_argument("--done", type=int, default=0)
    a.add_argument("--total", type=int, default=0)
    a.add_argument("--separate-eyes", action="store_true")
    b = sub.add_parser("check", help="check a rendered page")
    b.add_argument("--file", required=True)
    c = sub.add_parser("progress", help="check progress wording in text")
    c.add_argument("text")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.test:
        return 0 if run_self_test() else 1
    if args.cmd == "page":
        cards = json.load(open(args.cards, encoding="utf-8"))
        try:
            print(build_page(cards, args.done, args.total or len(cards), args.separate_eyes), end="")
        except ValueError as e:
            print("Cannot build: %s" % e)
            return 2
        return 0
    if args.cmd == "check":
        probs = check_page(open(args.file, encoding="utf-8").read())
        print("\n".join(probs) if probs else "OK")
        return 0
    if args.cmd == "progress":
        probs = check_progress_phrase(args.text)
        print("\n".join(probs) if probs else "OK")
        return 0
    print("Use --test, page, check or progress.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
