#!/usr/bin/env python3
"""
Hermes Brain - People and relationship context (social needs), split out of
adhd_notes.py on Tom's guidance (issue #101, 2026-12-26).

Tom's point: ADHD support is mostly about expertise and work-related graphs.
Notes about people have different requirements, so they are kept in their own
module, with their own tests, instead of inside the functional notes module.
He also plans to bring in agent skills on social mediation, conflict resolution,
coordination and negotiation, to keep functional need and social need apart.
This module is the home for that side. Row 5 (relationship memory) was all it
held at first. Tom's later reply on #101 (2026-12-30) added: metadata on notes is
good, and one note per person is good for indexing people, with extra notes
connected to it, and the same idea for single projects or tasks. The person-note
index below is built from that. It is an addition to row 5, not a table row.

Stdlib only, deterministic, no network, never writes files. Multi-harness
compatible: no module-level path resolution, --test built in.

Row (from #101): 5 Relationship memory    relationship_block, attach_relationship_context
Added after Tom's 2026-12-30 reply:        is_person_note, contact_from_note, check_person_note,
                                           person_index, contacts_from_notes

Honest limits:
  - The person-note layout is MY design, not from a source: a note tagged `person`
    (or under a people/ folder) with frontmatter `name`, `company`, `last`, `owed`.
    `last` and `owed` are free text, the same as the contact dict. Nothing here
    counts interactions or classifies the relationship: no source asks for that.
  - Notes that link to a person are found by a [[wikilink]] to the person's file
    name or `name`. A person mentioned in plain text is not found.
  - Missing facts are said to be missing. Nothing is inferred about a person.
  - Matching a person to a task is by whole-word name. It does not resolve
    nicknames, and two people with the same first name will both match.
  - The no-person-notes convention (flat tags instead of a note per person)
    stays in adhd_notes.check_conventions, as it is a notes-structure rule. It
    is still a switch pending Tom's answer on its default.
"""

import argparse
import json
import os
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


# ---------------------------------------------------------------------------
# Person notes: one note per person, indexed, with the notes connected to it
# ---------------------------------------------------------------------------
_FM_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.S)
_WIKI_RE = re.compile(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]")
PERSON_FIELDS = ("company", "last", "owed")


def parse_frontmatter(text):
    """Frontmatter as {key: text}, with `tags` as a lower-case list. Flat keys only.
    Returns ({}, text) when there is none."""
    m = _FM_RE.match(text or "")
    if not m:
        return {}, text or ""
    fm, lines = {}, m.group(1).split("\n")
    i = 0
    while i < len(lines):
        km = re.match(r"^([A-Za-z_][\w-]*):[ \t]*(.*)$", lines[i])
        i += 1
        if not km:
            continue
        key, val = km.group(1), km.group(2).strip()
        if key == "tags":
            tags = []
            if val:
                tags = [t.strip().strip("'\"#") for t in val.strip("[]").split(",")]
            else:
                while i < len(lines) and re.match(r"^\s*-\s*\S", lines[i]):
                    tags.append(re.sub(r"^\s*-\s*", "", lines[i]).strip().strip("'\"#"))
                    i += 1
            fm["tags"] = [t.lower() for t in tags if t]
        else:
            fm[key] = val.strip("'\"")
    return fm, text[m.end():]


def is_person_note(path, text):
    """A note tagged `person` in its frontmatter, or one inside a people/ folder."""
    fm, _body = parse_frontmatter(text)
    norm = (path or "").replace("\\", "/").lower()
    return "person" in fm.get("tags", []) or norm.startswith("people/") or "/people/" in norm


def _stem(path):
    return os.path.splitext(os.path.basename(path or ""))[0]


def contact_from_note(path, text):
    """The contact dict (name, company, last, owed) from one person note. The name
    is the frontmatter `name`, else the first # heading, else the file name. A
    field that is not in the note is left out, so relationship_block says it is
    missing."""
    fm, body = parse_frontmatter(text)
    name = fm.get("name")
    if not name:
        h = re.search(r"^#\s+(.+)$", body, re.M)
        name = h.group(1).strip() if h else _stem(path)
    out = {"name": name, "path": path}
    for k in PERSON_FIELDS:
        if (fm.get(k) or "").strip():
            out[k] = fm[k].strip()
    return out


def check_person_note(path, text):
    """Problems with one person note: no frontmatter, not tagged person, no
    name that could be found. Missing company, last or owed are not problems;
    they are reported by person_index as `missing`."""
    fm, _body = parse_frontmatter(text)
    problems = []
    if not fm:
        problems.append("no frontmatter: add --- name, tags ---")
    elif "person" not in fm.get("tags", []):
        problems.append("tags does not include person")
    if not fm.get("name") and not re.search(r"^#\s+\S", parse_frontmatter(text)[1], re.M):
        problems.append("no name: set `name:` or a # heading (the file name is only a fallback)")
    return problems


def person_index(notes):
    """notes: {path: text}. One entry per person note, sorted by name:
    name, path, contact, missing (which of company/last/owed are not set),
    linked_from (notes that link to this person, not the person note itself) and
    links_to (the other notes this person note links to, which are the extra
    connected notes). Notes that only mention a name in plain text are not found."""
    persons = [(path, contact_from_note(path, text)) for path, text in sorted(notes.items()) if is_person_note(path, text)]
    out = []
    for path, c in persons:
        keys = {_stem(path).lower(), c["name"].lower()}
        linked = sorted(q for q, t in notes.items() if q != path and any(
            os.path.splitext(os.path.basename(w.strip()))[0].lower() in keys or w.strip().lower() in keys
            for w in _WIKI_RE.findall(parse_frontmatter(t)[1])))
        outgoing = []
        for w in _WIKI_RE.findall(parse_frontmatter(notes[path])[1]):
            w = w.strip()
            if w and w not in outgoing:
                outgoing.append(w)
        out.append({"name": c["name"], "path": path, "contact": c,
                    "missing": [k for k in PERSON_FIELDS if k not in c],
                    "linked_from": linked, "links_to": outgoing})
    return sorted(out, key=lambda e: (e["name"].lower(), e["path"]))


def contacts_from_notes(notes):
    """The contact dicts for attach_relationship_context, taken from person notes."""
    return [e["contact"] for e in person_index(notes)]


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

    # person notes (Tom on #101, 2026-12-30)
    JN = "---\nname: Jane Smith\ncompany: Acme\nlast: Call Tuesday.\nowed: Send pricing doc.\ntags:\n  - person\n---\n# Jane Smith\nMet at the expo. See [[Acme pitch]] and [[Expo 2026]].\n"
    notes = {"People/Jane Smith.md": JN,
             "Projects/Acme pitch.md": "# Acme pitch\nSend the deck to [[Jane Smith]].\n",
             "Daily/2026-12-24.md": "Lunch with [[People/Jane Smith|Jane]] today.\nAlso [[Expo 2026]].\n",
             "Daily/2026-12-25.md": "Texted Jane about the deck.\n",
             "Expo 2026.md": "# Expo 2026\n"}
    idx = person_index(notes)
    check("person: only the person note is indexed, and its contact has the fields it set",
          len(idx) == 1 and idx[0]["name"] == "Jane Smith" and idx[0]["contact"] == {"name": "Jane Smith", "path": "People/Jane Smith.md", "company": "Acme", "last": "Call Tuesday.", "owed": "Send pricing doc."})
    check("person: notes that link to the person are found by file name or by path, and a plain-text mention is not",
          idx[0]["linked_from"] == ["Daily/2026-12-24.md", "Projects/Acme pitch.md"])
    check("person: the extra notes connected to the person note are its own links, in order", idx[0]["links_to"] == ["Acme pitch", "Expo 2026"])
    check("person: nothing is missing when company, last and owed are set", idx[0]["missing"] == [])
    sam = person_index({"people/Sam.md": "---\ntags: [person]\n---\nSam from the gym.\n"})
    check("person: a person note with no name field falls back to the file name, and says what is missing",
          sam[0]["name"] == "Sam" and sam[0]["missing"] == ["company", "last", "owed"])
    check("person: a # heading names the person before the file name does",
          person_index({"people/x.md": "# Sam Lee\n"})[0]["name"] == "Sam Lee")
    check("person: a note is a person note by tag or by folder, not by chance",
          is_person_note("a.md", "---\ntags: [Person, x]\n---\n") and is_person_note("Notes/People/a.md", "hi") and not is_person_note("a.md", "---\ntags: [project]\n---\n") and not is_person_note("People-notes.md", "hi"))
    check("person: the person tag is read as a plain value, in a list, or one per line",
          is_person_note("a.md", "---\ntags: person\n---\n") and is_person_note("a.md", "---\ntags:\n  - x\n  - person\n---\n"))
    check("person: checking a note flags no frontmatter, no person tag and no name",
          check_person_note("p.md", JN) == [] and any("frontmatter" in x for x in check_person_note("p.md", "just text"))
          and any("person" in x for x in check_person_note("p.md", "---\nname: A\ntags: [x]\n---\n"))
          and any("no name" in x for x in check_person_note("p.md", "---\ntags: [person]\n---\nno heading\n")))
    check("person: the contacts from notes feed straight into the task context",
          attach_relationship_context([{"title": "Email Jane Smith the deck"}], contacts_from_notes(notes))[0]["context"].split("\n")
          == ["Jane Smith / Acme", "Last: Call Tuesday.", "Owed: Send pricing doc."])
    check("person: two notes with the same name are both kept, not merged",
          len(person_index({"people/a/Sam.md": "# Sam\n", "people/b/Sam.md": "# Sam\n"})) == 2)
    check("person: no person notes gives an empty index, and the input is not modified",
          person_index({"a.md": "x"}) == [] and notes["People/Jane Smith.md"] == JN)
    check("person: a quoted value and a value with a colon are read whole",
          parse_frontmatter("---\nlast: 'Call: Tue'\n---\n")[0]["last"] == "Call: Tue")
    two = person_index({"people/js.md": "---\nname: Jane Smith\ntags: [person]\n---\n# Other heading\nSee [[people/js]] and [[Acme]] and [[Acme]].\n",
                        "Daily/d.md": "Spoke to [[Jane Smith]].\n"})
    check("person: the frontmatter name beats the heading and the file name, and a link by that name is found",
          two[0]["name"] == "Jane Smith" and two[0]["linked_from"] == ["Daily/d.md"])
    check("person: a person note that links to itself is not listed as linked from itself, and a repeated link is listed once",
          "people/js.md" not in two[0]["linked_from"] and two[0]["links_to"] == ["people/js", "Acme"])
    check("person: the index is sorted by name, not by path",
          [e["name"] for e in person_index({"people/a.md": "# Zed\n", "people/b.md": "# Alice\n"})] == ["Alice", "Zed"])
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
    p.add_argument("--index", metavar="VAULT", help="list the person notes in a vault, with the notes linked to each")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.contact:
        print(relationship_block(json.load(open(a.contact, encoding="utf-8"))))
        return 0
    if a.index:
        notes = _vault_notes(a.index)
        found = person_index(notes)
        for e in found:
            print("%s (%s)%s" % (e["name"], e["path"], "  missing: " + ", ".join(e["missing"]) if e["missing"] else ""))
            print("  linked from: %s" % (", ".join(e["linked_from"]) or "nothing"))
            print("  links to: %s" % (", ".join(e["links_to"]) or "nothing"))
        for path in sorted(notes):
            if is_person_note(path, notes[path]):
                for prob in check_person_note(path, notes[path]):
                    print("%s: %s" % (path, prob))
        print("%d person note(s)." % len(found))
        return 0
    print("Use --test, --contact FILE or --index VAULT.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
