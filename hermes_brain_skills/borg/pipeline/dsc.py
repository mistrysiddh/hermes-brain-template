"""Borg DSC: decomposing skills into explicit and implicit sub-skills (digest section 7, Pass B).

Issue #32. Section 7 covers decomposition rules (split / preserve interfaces / isolate
effects / name fan-out / fan-in / feed back / stop), an implicit sub-skill checklist
(10 probe items with likely skid families), and cues that a step is implicit. This
module holds them as data and adds the checks that follow: whether a unit should
split, which implicit sub-skills a description suggests probing, and which implicit
cues appear in a text.

Stdlib only, deterministic, no network. It probes and classifies; it does not split
anything or write any sub-skill.

Honest limits:
  - Whether to split is a judgment call. The digest's seven rules are tests, not a
    decision: answering yes to one doesn't force a split, and answering no doesn't
    forbid one.
  - The implicit sub-skill checklist is a probe list - "not every Skill requires every
    item", stated plainly in the digest and repeated here.
  - The implicit cues are hints, not diagnoses. Finding one cue means probe, not act.
  - A unit that passes the split rules is a candidate to split; it says nothing about
    whether the sub-skills would actually be better.

Usage:
    python -m hermes_brain_skills.borg.pipeline.dsc --test
    python -m hermes_brain_skills.borg.pipeline.dsc --rule "Split when"
    python -m hermes_brain_skills.borg.pipeline.dsc --checklist-item 3
    python -m hermes_brain_skills.borg.pipeline.dsc --scan-text "set up the environment and make sure it is clean"
"""
from __future__ import annotations

import argparse
import sys

# 7.1 -------------------------------------------------------------------------
DECOMPOSITION_RULES = {
    "Split when": ("A unit has a distinct outcome, independent test, reuse value, model-capacity need or risk boundary",
                   "distinct_outcome OR independent_test OR reuse_value OR model_capacity OR risk_boundary"),
    "Preserve interfaces": ("Each sub-skill has I/O, preconditions, postconditions and validation",
                            "io AND preconditions AND postconditions AND validation"),
    "Put routing in Orchestration": ("Branching, delegation and joins do not live inside a Skill",
                                     "no_branching_in_skill AND no_delegation_in_skill AND no_joins_in_skill"),
    "Isolate effects": ("Each write, send, delete, payment or publication gets its own node, reversibility class and undo plan",
                        "own_node AND reversibility_class AND undo_plan"),
    "Name fan-out / fan-in": ("Make independent branches, barriers and joins explicit",
                              "branches_named AND barriers_named AND joins_named"),
    "Feed back": ("New atom → S4; contradiction → S6/S8; model failure → S8",
                  "new_atom_to_S4 OR contradiction_to_S6_S8 OR model_failure_to_S8"),
    "Stop": ("Stop when further splitting adds no reuse, testability, transfer clarity or risk isolation",
             "no_new_reuse AND no_new_testability AND no_new_transfer_clarity AND no_new_risk_isolation"),
}


def split_tests(rule_name):
    """The digest's test expression for a decomposition rule. It describes what to
    check, not a boolean decision."""
    if rule_name not in DECOMPOSITION_RULES:
        raise ValueError("unknown decomposition rule %r" % (rule_name,))
    return DECOMPOSITION_RULES[rule_name][1]


def all_rules():
    return list(DECOMPOSITION_RULES)


# 7.2 -------------------------------------------------------------------------
IMPLICIT_SUBSKILLS = (
    (1, "Clarify intent and scope", "What exactly counts as done?", ("Interpret", "Communicate")),
    (2, "Check preconditions and permissions", "What must already be true or allowed?", ("Verify",)),
    (3, "Gather context", "What must be read first?", ("Sense", "Remember")),
    (4, "Select a method or plan", "Which approach, and why not the others?", ("Decide",)),
    (5, "Execute", "Which actions, and in what order?", ("Act",)),
    (6, "Verify against criteria", "How is success observed?", ("Verify",)),
    (7, "Detect and recover from failure", "What breaks, and what happens then?", ("Recover",)),
    (8, "Report or hand off", "Who needs what, in what format?", ("Communicate",)),
    (9, "Clean up", "What temporary state, locks or files remain?", ("Recover", "Act")),
    (10, "Escalate", "When should it stop and ask?", ("Communicate", "Decide")),
)


def implicit_item(n):
    """The probe question and likely skid families for implicit sub-skill n."""
    for num, name, question, families in IMPLICIT_SUBSKILLS:
        if num == n:
            return {"number": num, "name": name, "probe": question, "families": list(families)}
    raise ValueError("no implicit sub-skill %r" % (n,))


def implicit_by_family(family):
    """Which checklist items probe a given skid family."""
    return sorted(num for num, _, _, families in IMPLICIT_SUBSKILLS if family in families)


def all_implicit_items():
    return [implicit_item(n) for n in range(1, 11)]


# 7.3 -------------------------------------------------------------------------
IMPLICIT_CUES = (
    "a verb without a method (“set up the environment”)",
    "“make sure” without a validation method",
    "quality words (“clean”, “robust”)",
    "assumed expertise",
    "undefined jargon",
    "undeclared tools",
    "implied undo (“revert if needed”)",
    "unordered but dependent steps",
    "“etc.”",
    "a description that doesn't match the body",
)


def scan_text_for_cues(text):
    """Return the implicit cues that surface in a text. Each cue is matched by
    concrete indicators (e.g. "make sure", quality words, "etc."), not by the cue
    description itself. Finding a cue means probe, not act."""
    low = (text or "").lower()
    hits = []
    if any(v in low for v in ("set up", "configure", "handle", "manage", "deal with", "sort out")):
        hits.append("a verb without a method (“set up the environment”)")
    if "make sure" in low:
        hits.append("“make sure” without a validation method")
    if any(w in low for w in ("clean", "robust", "good", "enough", "nice", "proper")):
        hits.append("quality words (“clean”, “robust”)")
    if "assumed expertise" in low or "you know" in low or "obviously" in low:
        hits.append("assumed expertise")
    if "etc" in low:
        hits.append("“etc.”")
    if "revert" in low or "roll back" in low:
        hits.append("implied undo (“revert if needed”)")
    if any(w in low for w in ("jargon", "acronym", "initialism")):
        hits.append("undefined jargon")
    if any(w in low for w in ("tool", "command", "script")) and "uses" not in low and "calls" not in low:
        hits.append("undeclared tools")
    if any(w in low for w in ("first", "then", "after", "before", "also", "and")):
        hits.append("unordered but dependent steps")
    if "doesn't match" in low or "does not match" in low or "differs from" in low:
        hits.append("a description that doesn't match the body")
    return hits


def cues_list():
    return list(IMPLICIT_CUES)


def _raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def run_self_test():
    import os
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))
    check("7 decomposition rules, 10 implicit sub-skills, 10 implicit cues",
          len(DECOMPOSITION_RULES) == 7 and len(IMPLICIT_SUBSKILLS) == 10 and len(IMPLICIT_CUES) == 10)
    check("each rule names a test expression",
          all(len(v) == 2 and v[0] and v[1] for v in DECOMPOSITION_RULES.values())
          and list(DECOMPOSITION_RULES)[0] == "Split when"
          and list(DECOMPOSITION_RULES)[-1] == "Stop")
    check("split-when names five triggers",
          "distinct_outcome" in split_tests("Split when") and "independent_test" in split_tests("Split when")
          and "reuse_value" in split_tests("Split when") and "model_capacity" in split_tests("Split when")
          and "risk_boundary" in split_tests("Split when"))
    check("isolate effects names node, reversibility, undo",
          "own_node" in split_tests("Isolate effects") and "reversibility_class" in split_tests("Isolate effects")
          and "undo_plan" in split_tests("Isolate effects"))
    check("feed back names the three sinks",
          "new_atom_to_S4" in split_tests("Feed back") and "contradiction_to_S6_S8" in split_tests("Feed back")
          and "model_failure_to_S8" in split_tests("Feed back"))
    check("unknown rule is refused", _raises(lambda: split_tests("banana")))
    check("each implicit sub-skills item: number, name, probe, families",
          all(len(r) == 4 and isinstance(r[0], int) and r[1] and r[2] and r[3]
              for r in IMPLICIT_SUBSKILLS)
          and [r[0] for r in IMPLICIT_SUBSKILLS] == list(range(1, 11)))
    item = implicit_item(3)
    check("item 3 is Gather context", item["number"] == 3 and item["name"] == "Gather context"
          and item["probe"] == "What must be read first?" and item["families"] == ["Sense", "Remember"])
    check("implicit_item(10) is Escalate", implicit_item(10)["name"] == "Escalate"
          and implicit_item(10)["families"] == ["Communicate", "Decide"])
    check("unknown implicit item is refused", _raises(lambda: implicit_item(11))
          and _raises(lambda: implicit_item(0)))
    check("items by family", implicit_by_family("Verify") == [2, 6] and implicit_by_family("Act") == [5, 9]
          and implicit_by_family("Communicate") == [1, 8, 10] and implicit_by_family("Recover") == [7, 9]
          and implicit_by_family("Decide") == [4, 10] and implicit_by_family("Interpret") == [1]
          and implicit_by_family("Sense") == [3] and implicit_by_family("Remember") == [3]
          and implicit_by_family("Banana") == [])
    check("10 cues, each non-empty", len(IMPLICIT_CUES) == 10 and all(c.strip() for c in IMPLICIT_CUES)
          and "make sure" in IMPLICIT_CUES[1] and "etc" in IMPLICIT_CUES[8])
    cues = scan_text_for_cues("set up the environment and make sure it is clean")
    check("scan finds 'set up the environment' verb-without-method and 'clean' quality word",
          any("verb without a method" in c for c in cues) and any("quality words" in c for c in cues))
    cues = scan_text_for_cues("everything is fine")
    check("scan finds nothing when no cues present", cues == [])
    check("scan on empty text returns none", scan_text_for_cues("") == [])
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\ndsc.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg DSC: decomposing skills into explicit and implicit sub-skills (digest section 7)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--rule", metavar="RULE", help="show the test expression for a decomposition rule")
    p.add_argument("--checklist-item", metavar="N", type=int, help="show implicit sub-skill N")
    p.add_argument("--scan-text", metavar="TEXT", help="scan a text for implicit-step cues")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.rule:
        try:
            print(split_tests(a.rule))
        except ValueError as e:
            print("error:", e)
            return 2
        return 0
    if a.checklist_item is not None:
        try:
            d = implicit_item(a.checklist_item)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%d. %s - %s - families: %s" % (d["number"], d["name"], d["probe"], ", ".join(d["families"])))
        return 0
    if a.scan_text is not None:
        hits = scan_text_for_cues(a.scan_text)
        for c in hits:
            print("- %s" % c)
        if not hits:
            print("no implicit-step cues found")
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
