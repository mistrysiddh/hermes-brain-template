#!/usr/bin/env python3
"""
Hermes Brain - People and relationship context (social needs), split out of
adhd_notes.py on Tom's guidance (issue #101, 2026-12-26).

Tom's point: ADHD support is mostly about expertise and work-related graphs.
Notes about people have different requirements, so they are kept in their own
module, with their own tests, instead of inside the functional notes module.
He also plans to bring in agent skills on social mediation, conflict resolution,
coordination and negotiation, to keep functional need and social need apart.
This module is the home for that side. It only holds what #101 row 5 already
had; nothing social is added here beyond it.

Stdlib only, deterministic, no network, never writes files. Multi-harness
compatible: no module-level path resolution, --test built in.

Row (from #101): 5 Relationship memory    relationship_block, attach_relationship_context

Honest limits:
  - Missing facts are said to be missing. Nothing is inferred about a person.
  - Matching a person to a task is by whole-word name. It does not resolve
    nicknames, and two people with the same first name will both match.
  - The no-person-notes convention (flat tags instead of a note per person)
    stays in adhd_notes.check_conventions, as it is a notes-structure rule. It
    is still a switch pending Tom's answer on its default.
"""

import argparse
import json
import re
import sys


def relationship_block(contact):
    """Inline context for a person-related task: last interaction and what is
    owed. Missing facts are said to be missing, never guessed."""
    head = contact["name"] + (" / %s" % contact["company"] if contact.get("company") else "")
    last = (contact.get("last") or "").strip() or "no interaction logged yet."
    owed = (contact.get("owed") or "").strip() or "nothing logged."
    return "%s\nLast: %s\nOwed: %s" % (head, last, owed)


def attach_relationship_context(tasks, contacts):
    """Adds a context block to tasks that name a known person (by `person`, or by
    whole-word name in the title). Other tasks are returned unchanged."""
    out = []
    for t in tasks:
        who = t.get("person")
        if not who:
            hay = t.get("title", "")
            who = next((c["name"] for c in contacts
                        if re.search(r"\b%s\b" % re.escape(c["name"]), hay, re.I)), None)
        c = next((c for c in contacts if c["name"].lower() == (who or "").lower()), None)
        out.append(dict(t, context=relationship_block(c)) if c else dict(t))
    return out


ROW_MAP = {5: "relationship_block"}


def run_self_test():
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))

    check("row 5 maps to a callable in this module", all(callable(globals()[v]) for v in ROW_MAP.values()))
    jane = {"name": "Jane Smith", "company": "Acme", "last": "Call Tuesday. She liked the demo.", "owed": "Send pricing doc."}
    rb = relationship_block(jane)
    check("5 the block shows the name, last interaction and what is owed",
          rb.split("\n") == ["Jane Smith / Acme", "Last: Call Tuesday. She liked the demo.", "Owed: Send pricing doc."])
    check("5 missing facts are said to be missing, not invented",
          "no interaction logged yet" in relationship_block({"name": "Sam"}) and "nothing logged" in relationship_block({"name": "Sam"})
          and relationship_block({"name": "Sam"}).startswith("Sam\n"))
    check("5 a blank last or owed is treated as missing too",
          "no interaction logged yet" in relationship_block({"name": "Sam", "last": "   "}) and "nothing logged" in relationship_block({"name": "Sam", "owed": ""}))
    tk = attach_relationship_context([{"title": "Email Jane Smith the deck"}, {"title": "Buy milk"},
                                      {"title": "x", "person": "jane smith"}], [jane])
    check("5 person-related tasks get the context, others do not",
          "context" in tk[0] and "context" not in tk[1] and "context" in tk[2] and tk[0]["context"].startswith("Jane Smith"))
    check("5 a name inside another word does not match",
          "context" not in attach_relationship_context([{"title": "Samantha lunch"}], [{"name": "Sam"}])[0]
          and "context" in attach_relationship_context([{"title": "Lunch with Sam today"}], [{"name": "Sam"}])[0])
    src = [{"title": "Email Jane Smith"}]
    attach_relationship_context(src, [jane])
    check("5 the input tasks are not modified", "context" not in src[0])
    check("5 an unknown person named in `person` adds nothing", "context" not in attach_relationship_context([{"title": "x", "person": "Nobody"}], [jane])[0])
    mine = open(__file__, encoding="utf-8").read() if "__file__" in globals() else ""
    check("no literal em-dash in this module", "\u2014" not in mine)
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nadhd_people.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="People and relationship context (reporting only).")
    p.add_argument("--test", action="store_true", help="run the built-in self-test")
    p.add_argument("--contact", help="JSON file with one contact: name, company, last, owed")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.contact:
        print(relationship_block(json.load(open(a.contact, encoding="utf-8"))))
        return 0
    print("Use --test or --contact FILE.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
