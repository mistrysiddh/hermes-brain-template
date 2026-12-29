"""Borg RAT: skill and process rationales (digest section 17, Pass B).

Issue #32. Section 17 covers rationale capture sources (5 sources each with method
and output), the decision-record template, and 16 process-design decisions each
with why and revisit-when. This module holds them as data and adds the checks that
follow: describing a capture source, validating a decision record, looking up a
process decision, and listing rationales by type.

Stdlib only, deterministic, no network. It classifies and looks up; it does not
capture any rationale, write any decision record, or decide anything.

Honest limits:
  - The capture sources list methods, not implementations; extracting a reason or
    running an ablation is the caller's responsibility.
  - A decision record is a template; filling it requires real context, options and
    evidence, none of which this module supplies.
  - The process-design decisions are defaults with revisit triggers; whether a
    revisit is actually due is the caller's judgment.

Usage:
    python -m hermes_brain_skills.borg.pipeline.rat --test
    python -m hermes_brain_skills.borg.pipeline.rat --capture-source "Because / so that"
    python -m hermes_brain_skills.borg.pipeline.rat --record "title" "forward" "context" "options" "decision" "rationale" "evidence" "consequences" "envelope" "sunset" "tests"
    python -m hermes_brain_skills.borg.pipeline.rat --process-decision "Trust-scan before execution"
    python -m hermes_brain_skills.borg.pipeline.rat --rat-type "forward"
"""
from __future__ import annotations

import argparse
import sys

# 17.1 -------------------------------------------------------------------------
CAPTURE_SOURCES = {
    "Because / so that": ("Extract explicit reason", "Forward decision record (author-stated)"),
    "Emphatic rule without a reason": ("Chesterton + ablation + advice audit",
                                       "Reverse decision record or advice disposition"),
    "Commits, issues, pull requests, forks": ("Repository archaeology",
                                              "Reverse decision record + citations"),
    "Variant disagreement": ("Compare claim-matched evidence",
                             "Canonical-choice record + dissent"),
    "Probe surprise / model failure": ("Explain competing hypotheses; test on held-out cases",
                                       "Reverse decision record + sunset"),
}


def capture_source(name):
    """The digest's method and output for a rationale capture source."""
    if name not in CAPTURE_SOURCES:
        raise ValueError("unknown capture source %r" % (name,))
    return {"source": name, "method": CAPTURE_SOURCES[name][0], "output": CAPTURE_SOURCES[name][1]}


def all_capture_sources():
    return list(CAPTURE_SOURCES)


def source_for_output(output):
    """Best-guess capture source from an output keyword. Returns None when no source
    clearly matches."""
    output = (output or "").lower()
    hints = {
        "Because / so that": ("explicit reason", "forward decision record", "author-stated"),
        "Emphatic rule without a reason": ("chesterton", "ablation", "advice audit", "reverse decision record"),
        "Commits, issues, pull requests, forks": ("repository archaeology", "citations"),
        "Variant disagreement": ("claim-matched evidence", "canonical-choice", "dissent"),
        "Probe surprise / model failure": ("competing hypotheses", "held-out", "sunset"),
    }
    for source, keys in hints.items():
        if any(k in output for k in keys):
            return source
    return None


# Decision-record template ------------------------------------------------------
RECORD_FIELDS = (
    "title", "status", "type", "context", "options", "decision",
    "rationale", "evidence_label", "consequences", "applicability_envelope", "sunset",
    "enforcing_tests_or_metrics",
)

RAT_TYPES = ("forward", "reverse", "meta", "advice", "tie-breaker")


def new_record(title, status, rtype, context, options, decision, rationale,
               evidence_label, consequences, applicability_envelope, sunset,
               enforcing_tests_or_metrics):
    """Build a decision record from the digest's template fields. Type must be one
    of forward / reverse / meta / advice / tie-breaker."""
    if rtype not in RAT_TYPES:
        raise ValueError("record type must be one of: %s" % (", ".join(RAT_TYPES),))
    return {
        "title": title, "status": status, "type": rtype, "context": context,
        "options": options, "decision": decision, "rationale": rationale,
        "evidence_label": evidence_label, "consequences": consequences,
        "applicability_envelope": applicability_envelope, "sunset": sunset,
        "enforcing_tests_or_metrics": enforcing_tests_or_metrics,
    }


def record_fields():
    """The digest's decision-record template fields."""
    return list(RECORD_FIELDS)


def check_record(record):
    """A decision record is well-formed when it carries every template field as a
    non-empty string and a valid type. It says nothing about whether the decision
    is right."""
    out = []
    for f in RECORD_FIELDS:
        v = record.get(f)
        if not isinstance(v, str) or not v.strip():
            out.append("%s: missing or empty" % f)
    if record.get("type") not in RAT_TYPES:
        out.append("type must be one of: %s" % (", ".join(RAT_TYPES),))
    return {"ok": not out, "problems": out}


# 17.2 -------------------------------------------------------------------------
PROCESS_DECISIONS = {
    "Trust-scan before execution": ("Untrusted code or instructions must not act",
                                    "Threat model or sandbox changes"),
    "Type before deduplication": ("Unlike kinds can appear textually similar", "Ontology changes"),
    "Keep golden originals": ("Transformations remain auditable and reversible; R0 baseline remains available",
                              "Retention or license changes"),
    "Use behavior evidence for behavior claims": ("Text and documentation state intent", "Test oracle changes"),
    "Probe guardrails per tool and version": ("Documented blocking may not hold in practice",
                                              "Harness version changes"),
    "Collapse copy cascades": ("Repetition isn't independence", None),
    "Separate advice audit from tacit extraction": ("Judging and extracting are different jobs", None),
    "Require a null option": ("Exposes cargo cults and unnecessary complexity", None),
    "Compile decision cards from measurements": ("Avoids optimistic hand-written claims", None),
    "Use overlays, not extra stages": ("Preserves stage boundaries", None),
    "Make parallel lanes append-only": ("Prevents write conflicts before reconciliation",
                                        "Storage model changes"),
    "Localize gaps before elaborating": ("Prevents bloat and model regression", "Gap taxonomy fails"),
    "Treat unmeasured as sequential; gate irreversible actions": ("Risk is asymmetric",
                                                                  "Evidence supports a relaxation"),
    "Test analogies in their target domain": ("Similar structure does not guarantee similar behavior",
                                              "Target evidence changes"),
    "Evaluate retrieval and routing separately": ("Relevant result != correct selection",
                                                  "Evaluation goals change"),
    "Fix a tie-breaker order": ("Keeps trade-offs consistent and auditable", "Through G15"),
}


def process_decision(name):
    """The digest's why and revisit-when for a process-design decision."""
    if name not in PROCESS_DECISIONS:
        raise ValueError("unknown process decision %r" % (name,))
    return {"decision": name, "why": PROCESS_DECISIONS[name][0],
            "revisit_when": PROCESS_DECISIONS[name][1]}


def all_process_decisions():
    return list(PROCESS_DECISIONS)


def decisions_with_revisit():
    """Decisions that have a revisit trigger (not None)."""
    return sorted(name for name, (_, revisit) in PROCESS_DECISIONS.items() if revisit)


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
    check("5 capture sources, 12 record fields, 5 RAT types, 16 process decisions",
          len(CAPTURE_SOURCES) == 5 and len(RECORD_FIELDS) == 12 and len(RAT_TYPES) == 5
          and len(PROCESS_DECISIONS) == 16)
    check("each capture source has method and output",
          all(len(v) == 2 and v[0] and v[1] for v in CAPTURE_SOURCES.values()))
    s = capture_source("Because / so that")
    check("because/so that = extract explicit reason / forward decision record",
          s["method"] == "Extract explicit reason"
          and s["output"] == "Forward decision record (author-stated)")
    check("unknown capture source refused", _raises(lambda: capture_source("banana")))
    check("source from output",
          source_for_output("forward decision record author-stated explicit reason") == "Because / so that"
          and source_for_output("repository archaeology citations") == "Commits, issues, pull requests, forks"
          and source_for_output("competing hypotheses held-out sunset") == "Probe surprise / model failure"
          and source_for_output("zzz qqq xyz") is None)
    check("12 record fields match digest", RECORD_FIELDS == (
        "title", "status", "type", "context", "options", "decision",
        "rationale", "evidence_label", "consequences", "applicability_envelope",
        "sunset", "enforcing_tests_or_metrics",
    ))
    check("5 RAT types", RAT_TYPES == ("forward", "reverse", "meta", "advice", "tie-breaker"))
    rec = new_record("t", "s", "forward", "c", "o", "d", "r", "e", "cons", "env", "sun", "tests")
    check("new record carries all fields",
          rec["title"] == "t" and rec["type"] == "forward" and rec["sunset"] == "sun"
          and set(rec) == set(RECORD_FIELDS))
    check("unknown record type refused", _raises(lambda: new_record("t", "s", "bogus", "c", "o", "d", "r", "e", "c", "e", "s", "t")))
    check("check_record: complete record passes", check_record(rec)["ok"])
    check("check_record: missing field fails", not check_record(dict(rec, title=""))["ok"]
          and "title: missing or empty" in check_record(dict(rec, title=""))["problems"][0])
    check("check_record: invalid type fails", not check_record(dict(rec, type="bogus"))["ok"])
    check("each process decision has why and revisit-when",
          all(len(v) == 2 and v[0] for v in PROCESS_DECISIONS.values()))
    pd = process_decision("Trust-scan before execution")
    check("trust-scan = untrusted code must not act / threat model or sandbox changes",
          pd["why"].startswith("Untrusted code") and pd["revisit_when"] == "Threat model or sandbox changes")
    pd = process_decision("Collapse copy cascades")
    check("collapse copy cascades = repetition isn't independence / no revisit",
          pd["why"] == "Repetition isn't independence" and pd["revisit_when"] is None)
    check("unknown process decision refused", _raises(lambda: process_decision("banana")))
    check("decisions with revisit: 11 of 16",
          decisions_with_revisit() == ["Evaluate retrieval and routing separately",
                                       "Fix a tie-breaker order",
                                       "Keep golden originals",
                                       "Localize gaps before elaborating",
                                       "Make parallel lanes append-only",
                                       "Probe guardrails per tool and version",
                                       "Test analogies in their target domain",
                                       "Treat unmeasured as sequential; gate irreversible actions",
                                       "Trust-scan before execution",
                                       "Type before deduplication",
                                       "Use behavior evidence for behavior claims"])
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nrat.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg RAT: skill and process rationales (digest section 17)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--capture-source", metavar="NAME", help="show a capture source method and output")
    p.add_argument("--record", nargs=12, metavar=("TITLE", "STATUS", "TYPE", "CONTEXT", "OPTIONS", "DECISION",
                                                   "RATIONALE", "EVIDENCE_LABEL", "CONSEQUENCES",
                                                   "APPLICABILITY_ENVELOPE", "SUNSET", "ENFORCING"),
                   help="build a decision record from all 12 template fields")
    p.add_argument("--record-fields", action="store_true", help="print the decision-record template fields")
    p.add_argument("--rat-type", metavar="TYPE", help="show a RAT type")
    p.add_argument("--process-decision", metavar="NAME", help="show a process decision why and revisit-when")
    p.add_argument("--revisit", action="store_true", help="print decisions that have a revisit trigger")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.capture_source:
        try:
            d = capture_source(a.capture_source)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s | output: %s" % (d["source"], d["method"], d["output"]))
        return 0
    if a.record is not None:
        try:
            d = new_record(*a.record)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s [%s]: %s -> %s" % (d["title"], d["type"], d["context"], d["decision"]))
        return 0
    if a.record_fields:
        for f in RECORD_FIELDS:
            print("- %s" % f)
        return 0
    if a.rat_type:
        if a.rat_type not in RAT_TYPES:
            print("error: record type must be one of: %s" % (", ".join(RAT_TYPES),))
            return 2
        print(a.rat_type)
        return 0
    if a.process_decision:
        try:
            d = process_decision(a.process_decision)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: why=%s | revisit when=%s" % (d["decision"], d["why"], d["revisit_when"]))
        return 0
    if a.revisit:
        for d in decisions_with_revisit():
            print("- %s" % d)
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
