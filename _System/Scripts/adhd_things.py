#!/usr/bin/env python3
"""
Hermes Brain - Things3 export (ADHD design draft, issue #107, rows 3 and 6).

The Python half of a read-only Things3 to Obsidian export: it reads the
tab-separated text the three AppleScripts print, builds the Markdown note, and
generates the completed-today script with your excluded areas filled in safely.

Stdlib only, deterministic, no network. It never runs osascript and never
touches Things3.

Row -> function map (the self-test checks every row has a callable):
  3 macOS Things3 exporter                       parse_export, build_note, export_to_note
  6 Three Things3 AppleScripts + area filter     render_completed_script, filter_groups,
                                                 parse_date_arg, the scripts in things3/

Source for the rows: Tom's ADHD design draft (#37), Table 3, "Niche features found
in the repo", from pholbo/getting-things-adhdone (MIT). The AppleScripts are that
repo's, copied unchanged (see things3/NOTICE.md). The Python here is my own.

Honest limits:
  - The AppleScripts need macOS and Things3. I have neither, so they have NOT been
    run. This module is tested on sample text in the format the scripts are written
    to print, not on real output. If a real export differs, the parser will skip
    short lines rather than guess, and the first thing to check is that.
  - AppleScript prints dates in your Mac's own format. A date is shown as a Tasks
    date only when it matches a format listed here; any other is kept as plain text
    in brackets, so the Tasks plugin never reads a wrong date.
  - The area filter lives inside the AppleScript (it sees the area, which the
    printed output no longer carries). filter_groups filters on the printed group
    name instead, which is a project or an area.
  - Export lines carry no #task tag, so with the Tasks global filter set to #task
    (see adhd_niche.check_obsidian_setup) they are not counted as tracked tasks.
"""

import argparse
import datetime
import os
import re
import sys

EXPORT_COLUMNS = ("group", "name", "due", "tags", "created")       # things_export.applescript
TODAY_COLUMNS = ("name", "created")                                  # things_today.applescript
COMPLETED_COLUMNS = ("group", "name", "tags", "completed")           # things_completed_today.applescript
SCRIPT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else ".", "things3")
EXCLUDED_PROPERTY = re.compile(r'^property excludedAreas : \{.*\}$', re.M)
_DATE_FORMATS = (   # AppleScript's "as string" in common English locales; anything else stays text
    "%A, %d %B %Y at %H:%M:%S", "%A, %B %d, %Y at %I:%M:%S %p", "%A, %B %d, %Y at %H:%M:%S",
    "%d %B %Y at %H:%M:%S", "%d/%m/%Y", "%Y-%m-%d", "%d %B %Y", "%B %d, %Y",
)


def parse_export(text, columns=EXPORT_COLUMNS):
    """Row 3. Tab-separated lines into dicts. A blank line, or a line with fewer
    fields than the script prints, is skipped, never padded or guessed. An empty
    group becomes 'No Area' (as the source does)."""
    out = []
    for line in (text or "").split("\n"):
        line = line.rstrip("\r")
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < len(columns):
            continue
        row = {c: parts[i].strip() for i, c in enumerate(columns)}
        if not row.get("name"):
            continue
        if "group" in row and not row["group"]:
            row["group"] = "No Area"
        out.append(row)
    return out


def normalize_date(s):
    """An ISO date for a recognised AppleScript date string, else None."""
    s = (s or "").strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _due_suffix(due):
    if not due:
        return ""
    iso = normalize_date(due)
    return " \U0001F4C5 %s" % iso if iso else " (due: %s)" % due


def build_note(items):
    """Row 3. A Markdown snapshot grouped by project or area, groups sorted, items
    in the order given. Not a tracked task list: lines carry no #task tag."""
    groups = {}
    for it in items:
        groups.setdefault(it.get("group") or "No Area", []).append(it)
    out = ["---", "tags:", "  - things3-export", "obsidianUIMode: preview", "---", "",
           "# Things3 export", "",
           "A snapshot of open Things3 to-dos. It is overwritten each time the export runs, so do not edit it by hand.", ""]
    for g in sorted(groups):
        out += ["## " + g, ""]
        out += ["- [ ] %s%s" % (it["name"], _due_suffix(it.get("due"))) for it in groups[g]]
        out.append("")
    return "\n".join(out)


def export_to_note(raw_text):
    items = parse_export(raw_text)
    note = build_note(items)
    return {"note": note, "count": len(items), "groups": len({i["group"] for i in items}),
            "summary": "Wrote %d to-dos across %d groups." % (len(items), len({i["group"] for i in items}))}


def filter_groups(items, excluded):
    """Row 6. Drop items whose printed group is in the excluded list (case
    insensitive). An empty list keeps everything."""
    ex = {e.strip().lower() for e in excluded or [] if e.strip()}
    return [i for i in items if i.get("group", "").strip().lower() not in ex]


def parse_date_arg(s):
    """Row 6. The YYYY-MM-DD the completed-today script takes. Empty means today.
    A bad date is refused here, because the script slices the text by position and
    would quietly read the wrong day."""
    if s in (None, ""):
        return None
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        raise ValueError("date must be YYYY-MM-DD, got %r" % (s,))
    return datetime.date.fromisoformat(s).isoformat()


def _applescript_string(name):
    if not name.strip() or re.search(r'["\\\x00-\x1f]', name):
        raise ValueError("area name %r cannot go into an AppleScript string" % (name,))
    return '"%s"' % name.strip()


def render_completed_script(excluded_areas, template=None):
    """Row 6. The completed-today script with its excludedAreas line set to your
    areas. Names with a quote, backslash or control character are refused, so a
    name can never break out of the string and add AppleScript."""
    if template is None:
        with open(os.path.join(SCRIPT_DIR, "things_completed_today.applescript"), encoding="utf-8") as fh:
            template = fh.read()
    vals = ", ".join(_applescript_string(a) for a in excluded_areas)
    if len(EXCLUDED_PROPERTY.findall(template)) != 1:
        raise ValueError("the template must have exactly one 'property excludedAreas' line")
    return EXCLUDED_PROPERTY.sub(lambda m: "property excludedAreas : {%s}" % vals, template, count=1)


def group_completed(items):
    """The completed items by group, for a log of what got done."""
    out = {}
    for it in items:
        out.setdefault(it["group"], []).append(it["name"])
    return dict(sorted(out.items()))


ROW_MAP = {3: "export_to_note", 6: "render_completed_script"}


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
    check("every row maps to a callable", all(callable(globals()[v]) for v in ROW_MAP.values()))
    raw = "Home\tBuy milk\t\tshopping, errands\tMonday, 14 December 2026 at 09:00:00\n\n" \
          "Work\tSend report\tMonday, 4 January 2027 at 00:00:00\t\tFriday, 1 January 2027 at 10:00:00\n" \
          "\tInbox thing\t\t\tx\nshort\tline\nWork\t\t\t\t\n"
    it = parse_export(raw)
    check("3 each line becomes a row with its five fields", it[0] == {"group": "Home", "name": "Buy milk", "due": "", "tags": "shopping, errands", "created": "Monday, 14 December 2026 at 09:00:00"})
    check("3 an empty group becomes No Area", it[2]["group"] == "No Area" and it[2]["name"] == "Inbox thing")
    check("3 blank lines, short lines and nameless rows are skipped, not padded", len(it) == 3)
    check("3 the other two scripts' columns parse the same way",
          parse_export("Call mum\tMonday, 14 December 2026 at 09:00:00", TODAY_COLUMNS)[0]["name"] == "Call mum"
          and parse_export("Home\tDone it\ttag\tMonday, 14 December 2026 at 09:00:00", COMPLETED_COLUMNS)[0]["completed"].startswith("Monday"))
    check("3 Windows line endings are handled", parse_export("A\tb\t\t\tc\r\n")[0]["name"] == "b" and parse_export("") == [] and parse_export(None) == [])
    check("3 a recognised due date becomes an ISO date; an unknown one stays text and is not a date",
          _due_suffix("Monday, 4 January 2027 at 00:00:00") == " \U0001F4C5 2027-01-04"
          and _due_suffix("04.01.2027") == " (due: 04.01.2027)" and _due_suffix("") == ""
          and normalize_date("Monday, January 4, 2027 at 12:00:00 AM") == "2027-01-04" and normalize_date("2027-01-04") == "2027-01-04")
    note = build_note(it)
    check("3 the note has frontmatter, groups sorted, and the items under their group",
          note.startswith("---\ntags:\n  - things3-export\nobsidianUIMode: preview\n---")
          and note.index("## Home") < note.index("## No Area") < note.index("## Work")
          and "- [ ] Send report \U0001F4C5 2027-01-04" in note and "- [ ] Buy milk\n" in note)
    check("3 no line carries #task, so the Tasks global filter ignores the snapshot", "#task" not in note)
    ex = export_to_note(raw)
    check("3 the pipeline reports its count", ex["count"] == 3 and ex["groups"] == 3 and ex["summary"] == "Wrote 3 to-dos across 3 groups.")
    check("6 the group filter is case insensitive, and empty keeps everything",
          [i["name"] for i in filter_groups(it, ["home"])] == ["Send report", "Inbox thing"] and len(filter_groups(it, [])) == 3 and len(filter_groups(it, None)) == 3
          and len(filter_groups(it, [" ", ""])) == 3)
    check("6 a date argument must be a real YYYY-MM-DD; none means today",
          parse_date_arg("2026-12-28") == "2026-12-28" and parse_date_arg("") is None and parse_date_arg(None) is None
          and _raises(lambda: parse_date_arg("20261228")) and _raises(lambda: parse_date_arg("28-12-2026")) and _raises(lambda: parse_date_arg("2026-02-30")) and _raises(lambda: parse_date_arg("2026-12-28x")))
    tpl = open(os.path.join(SCRIPT_DIR, "things_completed_today.applescript"), encoding="utf-8").read() if os.path.exists(SCRIPT_DIR) else None
    if tpl is None:
        results.append(("6 SKIP the shipped scripts were not found", False))
    else:
        r = render_completed_script(["Personal", "Health"], tpl)
        check("6 the shipped completed script has exactly one excludedAreas line, and the default is unchanged by rendering it",
              len(EXCLUDED_PROPERTY.findall(tpl)) == 1 and render_completed_script(["Personal"], tpl) == tpl)
        check("6 your areas replace the list; nothing else in the script changes",
              'property excludedAreas : {"Personal", "Health"}' in r and r.replace('{"Personal", "Health"}', '{"Personal"}') == tpl)
        check("6 an empty list excludes nothing", "property excludedAreas : {}" in render_completed_script([], tpl))
        check("6 an area name that could break out of the string is refused",
              all(_raises(lambda n=n: render_completed_script([n], tpl)) for n in ('Home" & (do shell script "x") & "', "a\\b", "a\nb", "", "  ")))
        check("6 a template without exactly one property line is refused", _raises(lambda: render_completed_script(["A"], "no property here"))
              and _raises(lambda: render_completed_script(["A"], tpl + "\n" + 'property excludedAreas : {"X"}')))
    scripts = {f: open(os.path.join(SCRIPT_DIR, f), encoding="utf-8").read() for f in os.listdir(SCRIPT_DIR) if f.endswith(".applescript")} if os.path.exists(SCRIPT_DIR) else {}
    check("6 all three scripts ship, are read-only, and print the columns this module parses",
          sorted(scripts) == ["things_completed_today.applescript", "things_export.applescript", "things_today.applescript"]
          and not any(re.search(r"\b(delete|make new|set status|move)\b", s) for s in scripts.values())
          and "groupName & tab & todoName & tab & dueStr & tab & tagStr & tab & createdStr" in scripts["things_export.applescript"]
          and "todoName & tab & createdStr" in scripts["things_today.applescript"]
          and "groupName & tab & todoName & tab & tagStr & tab & (compDate as string)" in scripts["things_completed_today.applescript"])
    check("6 the notice says plainly that the scripts were not run here",
          "Not run by the maintainer" in open(os.path.join(SCRIPT_DIR, "NOTICE.md"), encoding="utf-8").read() and "MIT" in open(os.path.join(SCRIPT_DIR, "NOTICE.md"), encoding="utf-8").read())
    check("the grouping helper keeps each group's names", group_completed(parse_export("B\tx\t\tc\nA\ty\t\tc\nB\tz\t\tc", ("group", "name", "tags", "completed"))) == {"A": ["y"], "B": ["x", "z"]}
          and list(group_completed(parse_export("B\tx\t\tc\nA\ty\t\tc", ("group", "name", "tags", "completed")))) == ["A", "B"])
    mine = open(os.path.abspath(__file__), encoding="utf-8").read() if "__file__" in globals() else ""
    check("no literal em-dash in this module", "\u2014" not in mine)
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nadhd_things.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Things3 export: the Python half (reporting only).")
    p.add_argument("--test", action="store_true", help="run the built-in self-test")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("note", help="turn raw export text into a Markdown note")
    s.add_argument("raw")
    s.add_argument("out")
    s = sub.add_parser("script", help="print the completed-today script with your excluded areas")
    s.add_argument("--exclude", action="append", default=[])
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.cmd == "note":
        r = export_to_note(open(a.raw, encoding="utf-8").read())
        with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(r["note"])
        print(r["summary"] + " -> " + a.out)
    elif a.cmd == "script":
        print(render_completed_script(a.exclude))
    else:
        p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
