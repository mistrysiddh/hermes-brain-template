"""Borg Loops: all stop-ruled (digest section 18, Pass B).

Issue #32. Section 18 covers 20 stop-ruled loops (LP1-LP20) each with Trigger → path
and Stop, plus a meta-loop. Every loop also permits "accept as-is, with a sunset
date," recorded in an ADR. This module holds them as data and adds the checks that
follow: describing a loop, classifying a loop by trigger, and recording an
accept-as-is sunset.

Stdlib only, deterministic, no network. It classifies and looks up; it does not run
any loop, invoke any gate, or record any ADR.

Honest limits:
  - The loops list triggers and stop conditions; actually executing a loop or
    invoking a gate is the caller's responsibility.
  - "Accept as-is with a sunset date" is a permitted escape hatch, not a
    recommendation; recording an ADR is the caller's duty.
  - The meta-loop is quarterly by convention; the cadence is the caller's choice.

Usage:
    python -m hermes_brain_skills.borg.pipeline.loops --test
    python -m hermes_brain_skills.borg.pipeline.loops --loop LP3
    python -m hermes_brain_skills.borg.pipeline.loops --loop-for "unknown harness"
    python -m hermes_brain_skills.borg.pipeline.loops --sunset "LP5" "2027-06-30" "still valid"
"""
from __future__ import annotations

import argparse
import sys
import datetime

# Section 18 --------------------------------------------------------------------
LOOPS = {
    "LP1": ("Low confidence", "one bounded stage retry", "Threshold met or gate invoked"),
    "LP2": ("New atom", "S5 <-> S4", "Promoted or rejected"),
    "LP3": ("Contradiction", "S6 + S8", "Resolved, scoped or archived"),
    "LP4": ("Transfer failure", "localize -> rung/WEB -> retest", "Bar met or escalation record"),
    "LP5": ("UEP detected", "section 16.1", "Promoted, incubating or archived"),
    "LP6": ("Reception drift", "re-quadrant", "Reclassified"),
    "LP7": ("Routing regression", "S9 -> relevant source stage", "Metrics recover or limitation recorded"),
    "LP8": ("Runtime gap, race or escalation", "relevant S4-S9 work", "Fix shipped or risk accepted"),
    "LP9": ("New web evidence", "update claims/tests/index", "Reconciled and indexed"),
    "LP10": ("Golden test/tool change", "re-measure concurrency", "Verdict stable in stated envelope"),
    "LP11": ("Unknown harness", "W13 -> adapter", "Validated or quarantined"),
    "LP12": ("Capture gap", "new S6 pass", "section 8.3 stop rules met"),
    "LP13": ("New practice/incident", "SECI/AAR", "Nuance recorded and tested"),
    "LP14": ("License/security advisory", "trust rescan", "Cleared or quarantined"),
    "LP15": ("Advice verdict challenged", "section 10.5", "Reaffirmed or revised"),
    "LP16": ("Model, tool or harness version change", "rerun transfer/advice/guardrail tests", "Envelopes refreshed"),
    "LP17": ("Incident or envelope breach", "refresh card", "Fields evidenced"),
    "LP18": ("New pack", "S1-S10", "Registered or rejected"),
    "LP19": ("Sunset/scheduled review", "S10", "Renewed or retired"),
    "LP20": ("Analogy proposed", "target-domain test", "Verified or rejected with reason"),
    "Meta-loop": ("Quarterly review of thresholds, gates, calibration, human load and tie-breakers",
                  "Changes logged; next review scheduled", None),
}


def loop_info(loop_id):
    """The digest's trigger, path and stop for a loop. Unknown loops are refused."""
    if loop_id not in LOOPS:
        raise ValueError("unknown loop %r" % (loop_id,))
    return {"loop": loop_id, "trigger": LOOPS[loop_id][0],
            "path": LOOPS[loop_id][1], "stop": LOOPS[loop_id][2]}


def all_loops():
    return sorted(LOOPS)


def loop_for_trigger(trigger):
    """Best-guess loop from a trigger keyword. Returns None when no loop clearly
    matches."""
    trigger = (trigger or "").lower()
    hints = {
        "LP1": ("low confidence", "bounded stage retry"),
        "LP2": ("new atom",),
        "LP3": ("contradiction",),
        "LP4": ("transfer failure",),
        "LP5": ("uep", "under-explained pack"),
        "LP6": ("reception drift", "re-quadrant"),
        "LP7": ("routing regression",),
        "LP8": ("runtime gap", "race", "escalation"),
        "LP9": ("new web evidence",),
        "LP10": ("golden test", "tool change", "concurrency"),
        "LP11": ("unknown harness",),
        "LP12": ("capture gap",),
        "LP13": ("new practice", "incident", "seci", "aar"),
        "LP14": ("license", "security advisory", "trust rescan"),
        "LP15": ("advice verdict", "challenged"),
        "LP16": ("model", "tool", "harness version change"),
        "LP17": ("incident", "envelope breach", "refresh card"),
        "LP18": ("new pack",),
        "LP19": ("sunset", "scheduled review"),
        "LP20": ("analogy proposed",),
        "Meta-loop": ("quarterly review", "thresholds", "gates", "calibration", "human load", "tie-breakers"),
    }
    for loop_id, keys in hints.items():
        if any(k in trigger for k in keys):
            return loop_id
    return None


def stop_rules():
    """The digest's universal escape hatch: every loop permits accept-as-is with a
    sunset date, recorded in an ADR."""
    return ("accept as-is, with a sunset date, recorded in an ADR",)


def accept_as_is(loop_id, sunset_date, reason):
    """Record an accept-as-is sunset for a loop. Returns the ADR record data; the
    actual ADR write is the caller's responsibility."""
    if loop_id not in LOOPS:
        raise ValueError("unknown loop %r" % (loop_id,))
    try:
        datetime.date.fromisoformat(sunset_date)
    except ValueError:
        raise ValueError("sunset_date must be ISO YYYY-MM-DD")
    return {"loop": loop_id, "action": "accept_as_is_with_sunset",
            "sunset_date": sunset_date, "reason": reason,
            "record_in": "ADR"}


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
    check("20 loops LP1-LP20 plus meta-loop", len(LOOPS) == 21)
    check("each loop has trigger, path and stop",
          all(len(v) == 3 and v[0] and v[1] for v in LOOPS.values()))
    check("LP1 = Low confidence / one bounded stage retry / threshold met or gate invoked",
          LOOPS["LP1"] == ("Low confidence", "one bounded stage retry", "Threshold met or gate invoked"))
    check("LP20 = Analogy proposed / target-domain test / verified or rejected with reason",
          LOOPS["LP20"] == ("Analogy proposed", "target-domain test", "Verified or rejected with reason"))
    check("meta-loop = quarterly review / changes logged; next review scheduled / None",
          LOOPS["Meta-loop"][0].startswith("Quarterly review")
          and LOOPS["Meta-loop"][1] == "Changes logged; next review scheduled"
          and LOOPS["Meta-loop"][2] is None)
    check("unknown loop refused", _raises(lambda: loop_info("LP99")))
    check("loop info returns trigger/path/stop",
          loop_info("LP3") == {"loop": "LP3", "trigger": "Contradiction", "path": "S6 + S8",
                               "stop": "Resolved, scoped or archived"})
    check("loop for trigger",
          loop_for_trigger("UEP detected") == "LP5"
          and loop_for_trigger("unknown harness") == "LP11"
          and loop_for_trigger("advice verdict challenged") == "LP15"
          and loop_for_trigger("zzz qqq xyz") is None)
    check("all 20 numbered loops reachable by trigger",
          all(loop_for_trigger(k[0]) is not None for k in (
              ("low confidence",), ("new atom",), ("contradiction",), ("transfer failure",), ("uep",),
              ("reception drift",), ("routing regression",), ("runtime gap",), ("new web evidence",),
              ("golden test",), ("unknown harness",), ("capture gap",), ("new practice",),
              ("license",), ("advice verdict",), ("model",), ("incident",), ("new pack",),
              ("sunset",), ("analogy proposed",),
          )))
    check("stop rules: accept as-is sunset recorded in ADR",
          stop_rules() == ("accept as-is, with a sunset date, recorded in an ADR",))
    adr = accept_as_is("LP5", "2027-06-30", "still valid for current envelope")
    check("accept-as-is record: loop, action, sunset date, reason, ADR",
          adr["loop"] == "LP5" and adr["action"] == "accept_as_is_with_sunset"
          and adr["sunset_date"] == "2027-06-30" and adr["reason"] == "still valid for current envelope"
          and adr["record_in"] == "ADR")
    check("accept-as-is: unknown loop refused", _raises(lambda: accept_as_is("LP99", "2027-01-01", "x")))
    check("accept-as-is: bad sunset date refused", _raises(lambda: accept_as_is("LP1", "not-a-date", "x")))
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nloops.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg Loops: all stop-ruled (digest section 18)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--loop", metavar="LOOP_ID", help="show a loop's trigger, path and stop")
    p.add_argument("--loop-for", metavar="TRIGGER", help="best-guess loop from a trigger keyword")
    p.add_argument("--sunset", nargs=3, metavar=("LOOP_ID", "SUNSET_DATE", "REASON"),
                   help="record an accept-as-is sunset for a loop")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.loop:
        try:
            d = loop_info(a.loop)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: trigger=%s | path=%s | stop=%s" % (d["loop"], d["trigger"], d["path"], d["stop"]))
        return 0
    if a.loop_for:
        print(loop_for_trigger(a.loop_for) or "no loop matches")
        return 0
    if a.sunset is not None:
        loop_id, sunset_date, reason = a.sunset
        try:
            d = accept_as_is(loop_id, sunset_date, reason)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s -> %s on %s: %s (record in %s)" % (d["loop"], d["action"], d["sunset_date"], d["reason"], d["record_in"]))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
