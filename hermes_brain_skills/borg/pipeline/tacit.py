"""Borg TACIT: nuance and judgment capture (digest section 8, Pass B).

Issue #32. Section 8 covers tacit-capture methods and their yield, the signal
lexicon (surface wording → likely meaning → route), and the Closed-World checklist
of 16 slots plus its measurement rules and priority order. This module holds those
tables and adds the checks that follow: which method yields what, what a signal
routes to, whether all Closed-World slots are filled or explicitly empty, and how
to score capture-recapture and agent lift.

Stdlib only, deterministic, no network. It probes and scores; it does not run any
interview, mine any history, or fill any slot.

Honest limits:
  - Methods are suggestions, not guarantees: a method's yield is what it *can*
    surface, not what it will surface in your case.
  - Signal routes are routes, not commands: finding "always" means consider LVT,
    not run it blindly.
  - The Closed-World checklist's 16 slots are the digest's list; whether a real
    skill needs every slot is the caller's call.
  - Capture-recapture and agent lift are estimates with stated caveats; they don't
    prove coverage or value.

Usage:
    python -m hermes_brain_skills.borg.pipeline.tacit --test
    python -m hermes_brain_skills.borg.pipeline.tacit --method "Simulated CTA/ACTA"
    python -m hermes_brain_skills.borg.pipeline.tacit --signal "always / must"
    python -m hermes_brain_skills.borg.pipeline.tacit --closed-world 10 12 3
    python -m hermes_brain_skills.borg.pipeline.tacit --lift 0.12 0.04
"""
from __future__ import annotations

import argparse
import sys

# 8.1 -------------------------------------------------------------------------
METHODS = {
    "Simulated CTA/ACTA": ("Cues, task difficulty, expert/novice differences",),
    "CDM/RPD incident probes": ("Decision points, cues, what changed the decision",),
    "Decision tables": ("Condition → threshold → action",),
    "Trace mining + ablation": ("Load-bearing steps",),
    "Hook/rule/script mining": ("Matchers, vetoes, retries, assertions, magic numbers",),
    "Change history / fork archaeology": ("Scars, rejected alternatives",),
    "Target-model failure mining": ("Curse-of-knowledge gaps",),
    "Repertory grid / contrast pairs": ("Discrimination criteria",),
    "AAR / EASCI": ("Lessons from operation",),
    "Documented-vs-observed comparisons": ("Harness quirks and tool-specific exceptions",),
    "Lateral borrowing": ("Cues from a better-documented analogue",),
    "Issue-tracker review": ("Reported failure modes; each report becomes a probe, not a fact",),
}


def method_yield(method):
    """What a tacit-capture method surfaces. Unknown methods are refused."""
    if method not in METHODS:
        raise ValueError("unknown method %r" % (method,))
    return {"method": method, "yields": METHODS[method][0]}


def all_methods():
    return list(METHODS)


# 8.2 -------------------------------------------------------------------------
SIGNALS = {
    "usually / by default": ("Hidden exception", "Elicit the exception"),
    "unless / only if": ("When-not boundary", "Decision table"),
    "ALL CAPS / NEVER": ("Incident scar or ritual", "Chesterton → ADV"),
    "always / must": ("Rule or over-generalization", "LVT"),
    "best practice / experts say": ("Authority laundering", "ADV + W17"),
    "Magic number": ("Threshold or cargo cult", "W2 + sensitivity test"),
    "before / after / in parallel": ("Dependency or barrier", "CONC"),
    "delete / send / publish / pay": ("External or hard-to-reverse effect", "DEC + reversibility review"),
    "Undefined jargon": ("Hidden prerequisite", "Glossary + skid probe + Gap1"),
    "Bad / don't / negative example": ("Discrimination cue", "Cue library + positive alternative"),
    "Because / so that": ("Rationale", "Forward decision record"),
    "Clean / good / enough": ("Hidden acceptance criterion", "Elicit rubric"),
    "Retry / timeout / exception handling": ("Failure and recovery path", "Record bounds; check AP8/AP10"),
    "TODO / deprecated / commented-out": ("Rejected alternative", "Reverse decision record"),
    "Workaround / “for some reason”": ("Documented ≠ observed", "Probe and record the scar"),
    "Happy-path-only description": ("Untested behavior", "Probe + W5"),
}


def signal_route(signal):
    """Likely meaning and route for a signal. Unknown signals are refused."""
    if signal not in SIGNALS:
        raise ValueError("unknown signal %r" % (signal,))
    return {"signal": signal, "meaning": SIGNALS[signal][0], "route": SIGNALS[signal][1]}


def all_signals():
    return list(SIGNALS)


# 8.3 -------------------------------------------------------------------------
CLOSED_WORLD_SLOTS = (
    "activation", "anti", "pre", "assumed knowledge", "defaults+why",
    "thresholds+source", "cues", "when-not", "edges", "failures+recovery",
    "ordering/parallel", "side effects+RV", "quality", "escalation", "rejected alts",
    "rationale",
)


def closed_world_report(filled, explicitly_empty=None):
    """filled: slots with content. explicitly_empty: slots deliberately left blank.
    Returns coverage, the unaccounted slots, and whether coverage is complete (100%
    filled or explicitly empty)."""
    filled = set(filled)
    explicitly_empty = set(explicitly_empty or ())
    bad = filled & explicitly_empty
    covered = filled | explicitly_empty
    unaccounted = sorted(s for s in CLOSED_WORLD_SLOTS if s not in covered)
    complete = len(covered) == len(CLOSED_WORLD_SLOTS) and not bad
    coverage = round(100.0 * len(covered) / len(CLOSED_WORLD_SLOTS), 1)
    return {
        "slots": len(CLOSED_WORLD_SLOTS),
        "filled": len(filled),
        "explicitly_empty": len(explicitly_empty),
        "covered": len(covered),
        "coverage": coverage,
        "complete": complete,
        "unaccounted": unaccounted,
        "note": "empty ≠ unchecked",
    }


def capture_recapture(n1, n2, m):
    """Chapman estimate: N̂ = (n1+1)(n2+1)/(m+1) − 1. n1 and n2 are items found on
    two independent passes; m is the overlap. m must be >= 1."""
    if m < 1:
        raise ValueError("overlap m must be at least 1")
    return (n1 + 1) * (n2 + 1) / (m + 1) - 1


def third_pass(new_found, total_found):
    """Whether a third pass (different prompt) still adds material: < 5% new means
    stop, per the digest's heuristic. Returns (stop, pct_new)."""
    if total_found == 0:
        return (False, 0.0)
    pct = 100.0 * new_found / total_found
    return (pct < 5.0, pct)


def agent_lift(with_nuances, without_nuances):
    """Agent lift = improvement with nuances vs without. > noise means keep; prune
    otherwise - but keep safety-critical items even without lift."""
    return with_nuances - without_nuances


PRIORITY = (
    "high-stakes",
    "irreversible",
    "high-variance",
    "UEP",
    "CONC-risk",
    "low-coverage",
    "SLM-fail",
    "reusable primitives",
)


def priority_order(items):
    """Sort items by the digest's priority. Unknown items sort last."""
    rank = {name: i for i, name in enumerate(PRIORITY)}

    def key(item):
        return (rank.get(item, len(PRIORITY)), item)

    return sorted(items, key=key)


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
    check("12 methods, 16 signals, 16 Closed-World slots, 8 priority tiers",
          len(METHODS) == 12 and len(SIGNALS) == 16 and len(CLOSED_WORLD_SLOTS) == 16 and len(PRIORITY) == 8)
    check("each method names a yield", all(len(v) == 1 and v[0] for v in METHODS.values()))
    check("12 method names match the digest",
          all(m in METHODS for m in (
              "Simulated CTA/ACTA", "CDM/RPD incident probes", "Decision tables",
              "Trace mining + ablation", "Hook/rule/script mining",
              "Change history / fork archaeology", "Target-model failure mining",
              "Repertory grid / contrast pairs", "AAR / EASCI",
              "Documented-vs-observed comparisons", "Lateral borrowing", "Issue-tracker review",
          )))
    check("each signal names meaning and route", all(len(v) == 2 and v[0] and v[1] for v in SIGNALS.values()))
    check("16 signal names match the digest",
          all(s in SIGNALS for s in (
              "usually / by default", "unless / only if", "ALL CAPS / NEVER", "always / must",
              "best practice / experts say", "Magic number", "before / after / in parallel",
              "delete / send / publish / pay", "Undefined jargon", "Bad / don't / negative example",
              "Because / so that", "Clean / good / enough", "Retry / timeout / exception handling",
              "TODO / deprecated / commented-out", 'Workaround / “for some reason”',
              "Happy-path-only description",
          )))
    check("signal route examples",
          signal_route("always / must") == {"signal": "always / must", "meaning": "Rule or over-generalization", "route": "LVT"}
          and signal_route("Magic number")["route"] == "W2 + sensitivity test")
    check("unknown method and signal are refused", _raises(lambda: method_yield("banana")) and _raises(lambda: signal_route("banana")))
    check("16 Closed-World slots match the digest",
          CLOSED_WORLD_SLOTS == (
              "activation", "anti", "pre", "assumed knowledge", "defaults+why",
              "thresholds+source", "cues", "when-not", "edges", "failures+recovery",
              "ordering/parallel", "side effects+RV", "quality", "escalation", "rejected alts",
              "rationale",
          ))
    r = closed_world_report(
        ["activation", "pre", "cues", "edges", "rationale"],
        explicitly_empty=["anti", "pre"],
    )
    check("closed world: overlap counts once, coverage and unaccounted correct",
          r["filled"] == 5 and r["explicitly_empty"] == 2 and r["covered"] == 6
          and r["coverage"] == 37.5 and r["complete"] is False
          and "pre" not in r["unaccounted"] and len(r["unaccounted"]) == 10)
    r = closed_world_report(list(CLOSED_WORLD_SLOTS), [])
    check("closed world: all filled is complete", r["complete"] is True and r["coverage"] == 100.0 and r["unaccounted"] == [])
    r = closed_world_report([], list(CLOSED_WORLD_SLOTS))
    check("closed world: all explicitly empty is complete", r["complete"] is True and r["filled"] == 0 and r["explicitly_empty"] == 16)
    check("capture-recapture Chapman formula", abs(capture_recapture(10, 12, 3) - 34.75) < 1e-9
          and abs(capture_recapture(5, 5, 5) - 5.0) < 1e-9)
    check("capture-recapture: m must be >= 1", _raises(lambda: capture_recapture(5, 5, 0)))
    check("third pass: <5% new means stop", third_pass(2, 100)[0] is True and third_pass(6, 100)[0] is False
          and abs(third_pass(5, 100)[1] - 5.0) < 1e-9)
    check("third pass: zero found means don't stop", third_pass(1, 0)[0] is False)
    check("agent lift: improvement minus baseline", abs(agent_lift(0.72, 0.64) - 0.08) < 1e-9)
    check("priority order matches digest", priority_order(["low-coverage", "high-stakes", "UEP"]) == ["high-stakes", "UEP", "low-coverage"]
          and priority_order(["unknown-thing", "irreversible"]) == ["irreversible", "unknown-thing"])
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\ntacit.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg TACIT: nuance and judgment capture (digest section 8)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--method", metavar="METHOD", help="show what a tacit-capture method yields")
    p.add_argument("--signal", metavar="SIGNAL", help="show a signal's meaning and route")
    p.add_argument("--closed-world", nargs="*", metavar="SLOT", help="slots filled; --empty for explicitly empty")
    p.add_argument("--empty", nargs="*", metavar="SLOT", default=[], help="slots explicitly left empty")
    p.add_argument("--capture-recapture", nargs=3, type=float, metavar=("N1", "N2", "M"), help="Chapman estimate")
    p.add_argument("--third-pass", nargs=2, type=float, metavar=("NEW", "TOTAL"), help="third-pass new-vs-total")
    p.add_argument("--lift", nargs=2, type=float, metavar=("WITH", "WITHOUT"), help="agent lift")
    p.add_argument("--priority", nargs="*", metavar="ITEM", help="sort items by digest priority")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.method:
        try:
            d = method_yield(a.method)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s → %s" % (d["method"], d["yields"]))
        return 0
    if a.signal:
        try:
            d = signal_route(a.signal)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s → %s → %s" % (d["signal"], d["meaning"], d["route"]))
        return 0
    if a.closed_world is not None:
        r = closed_world_report(a.closed_world, a.empty)
        print("coverage %d/%d (%.1f%%) complete=%s" % (r["covered"], r["slots"], r["coverage"], r["complete"]))
        if r["unaccounted"]:
            print("unaccounted:", ", ".join(r["unaccounted"]))
        return 0
    if a.capture_recapture:
        n1, n2, m = a.capture_recapture
        try:
            print("capture-recapture N̂ = %.2f" % capture_recapture(n1, n2, m))
        except ValueError as e:
            print("error:", e)
            return 2
        return 0
    if a.third_pass:
        new, total = a.third_pass
        stop, pct = third_pass(new, total)
        print("third pass: %.1f%% new → %s" % (pct, "stop" if stop else "continue"))
        return 0
    if a.lift:
        w, wo = a.lift
        print("agent lift = %.2f" % agent_lift(w, wo))
        return 0
    if a.priority:
        print(" → ".join(priority_order(a.priority)))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
