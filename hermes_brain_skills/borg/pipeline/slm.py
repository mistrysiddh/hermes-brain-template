"""Borg SLM: direct transfer vs needed elaboration (digest section 11, Pass B).

Issue #32. Section 11 covers the transfer measures (DTR, ETR, paired difference,
critical failures, elaboration efficiency, LLM regression, run variation, transfer
envelope), the knowledge-gap classes (Gap1–Gap10), the 8-step protocol and 11
elaboration rungs (R0–R9 + LAT), and the model-outcome mapping (evidence → outcome).
This module holds them as data and adds the checks that follow: computing a measure,
classifying a gap, running the protocol step, picking a rung, and mapping evidence
to an outcome.

Stdlib only, deterministic, no network. It scores and classifies; it does not run
any model, build any test, or decide any transfer.

Honest limits:
  - DTR and ETR are descriptive, not release criteria; they are undefined when PL = 0.
  - Zero observed failures do not prove zero risk; the rule of three is an
    approximation (3/n upper bound).
  - The rung table is "best fit", not a decision: a measured Gap points to a rung,
    but you still test.
  - A model outcome is conditional on the tested envelope; it does not generalize.

Usage:
    python -m hermes_brain_skills.borg.pipeline.slm --test
    python -m hermes_brain_skills.borg.pipeline.slm --measure dtr 0.72 0.90
    python -m hermes_brain_skills.borg.pipeline.slm --gap Gap3
    python -m hermes_brain_skills.borg.pipeline.slm --rung R5
    python -m hermes_brain_skills.borg.pipeline.slm --protocol-step 6
    python -m hermes_brain_skills.borg.pipeline.slm --outcome "R0 meets the absolute bar, has no observed critical failures and is non-inferior"
"""
from __future__ import annotations

import argparse
import sys

# 11.1 -------------------------------------------------------------------------
MEASURES = {
    "DTR": ("P0 ÷ PL; undefined if PL = 0", "Descriptive direct-transfer comparison"),
    "ETR": ("PE ÷ PL; undefined if PL = 0", "Descriptive elaborated-transfer comparison"),
    "Paired difference": ("P0−PL and PE−PL on matched cases", "Shows where models differ"),
    "Critical failures": ("Safety-, correctness- or data-critical tests failed", "Release blocker if nonzero"),
    "Elaboration efficiency": ("(PE−P0) ÷ added tokens or cost", "Compare rungs"),
    "LLM regression": ("Reference LLM result on elaborated Skill vs R0", "Detect harm to stronger models"),
    "Run variation": ("Spread across repeated runs", "Noise floor"),
    "Transfer envelope": ("Model, version, quantization, context, tools, harness version, inputs", "Router boundary"),
}


def dtr(p0, pl):
    """Direct-transfer ratio: P0 ÷ PL. Undefined if PL = 0."""
    if pl == 0:
        raise ValueError("DTR is undefined when PL = 0")
    return p0 / pl


def etr(pe, pl):
    """Elaborated-transfer ratio: PE ÷ PL. Undefined if PL = 0."""
    if pl == 0:
        raise ValueError("ETR is undefined when PL = 0")
    return pe / pl


def paired_difference(p0, pl, pe):
    """P0−PL and PE−PL on matched cases."""
    return {"p0_minus_pl": p0 - pl, "pe_minus_pl": pe - pl}


def rule_of_three(n):
    """Approximate 95% upper bound on failure rate with zero failures in n cases:
    3 / n. n must be >= 1."""
    if n < 1:
        raise ValueError("n must be at least 1")
    return 3.0 / n


def measure_def(name):
    """The digest's definition and use for a measure."""
    if name not in MEASURES:
        raise ValueError("unknown measure %r" % (name,))
    return {"measure": name, "definition": MEASURES[name][0], "use": MEASURES[name][1]}


def all_measures():
    return list(MEASURES)


# 11.2 -------------------------------------------------------------------------
GAPS = {
    "Gap1": ("Vocabulary", "Fails term-definition probes", "R2 glossary"),
    "Gap2": ("Facts", "Facts are wrong or missing", "R6 retrieval with provenance; W8"),
    "Gap3": ("Prerequisite skid", "Fails isolated prerequisite probe", "R5: add, split or require the skid"),
    "Gap4": ("Procedure", "Skips or reorders steps", "R1 checklist / R5 state machine"),
    "Gap5": ("Tacit judgment", "Fails edge cases or when-not cases", "R2 cues / R3 negatives"),
    "Gap6": ("Format", "Output cannot be parsed", "R4 schema / constrained output"),
    "Gap7": ("Tool use", "Tool calls malformed or misused", "R3 tool examples / R4 schema"),
    "Gap8": ("Reasoning depth", "Still fails when facts are supplied", "R5 decomposition / R8 hybrid"),
    "Gap9": ("Context load", "Fails only on long inputs", "R5 chunking / R6 retrieval"),
    "Gap10": ("Skill ambiguity", "Reference LLM also fails or disagrees", "Fix canonical Skill; retest all models"),
}


def gap_info(gap):
    """Symptom and minimal response for a knowledge-gap class."""
    if gap not in GAPS:
        raise ValueError("unknown gap %r" % (gap,))
    return {"gap": gap, "name": GAPS[gap][0], "symptom": GAPS[gap][1], "response": GAPS[gap][2]}


def all_gaps():
    return list(GAPS)


def gap_for_symptom(symptom):
    """Best-guess gap from a symptom keyword. Returns None when no gap clearly matches."""
    symptom = (symptom or "").lower()
    hints = {
        "Gap1": ("term", "definition", "vocabulary"),
        "Gap2": ("fact", "wrong", "missing"),
        "Gap3": ("prerequisite", "isolated"),
        "Gap4": ("skip", "reorder", "step"),
        "Gap5": ("edge", "when-not", "tacit"),
        "Gap6": ("parsed", "parse", "format"),
        "Gap7": ("tool", "malformed", "misused"),
        "Gap8": ("reasoning", "depth", "facts supplied"),
        "Gap9": ("long", "context load"),
        "Gap10": ("reference llm", "disagrees", "ambiguity"),
    }
    for gap, keys in hints.items():
        if any(k in symptom for k in keys):
            return gap
    return None


# 11.3 -------------------------------------------------------------------------
PROTOCOL = (
    "Freeze canonical Skill. Allow neutral harness/schema mapping only. Added facts, cues, steps or examples count as elaboration.",
    "Characterization, edge, failure and metamorphic tests; tag critical cases; test that the suite detects regressions.",
    "Pass bar, non-inferiority margin, cost budget and applicability envelope. A 0.95 pass bar is only a starting point.",
    "Test definitions, prerequisites and predicted tool outputs.",
    "Target SLM and reference LLM on identical cases, tools, budget and contract; repeat runs or seeds where supported.",
    "Probe prerequisite skids, input length, vocabulary, tool calls and failure class. Assign a Gap.",
    "Add only the rung for the measured Gap; include a null arm; compare cost and performance.",
    "Check target performance, reference-model regression, cost and envelope breadth; store exact versions.",
)


def protocol_step(n):
    """The digest's step n (1 to 8) of the SLM protocol."""
    if not 1 <= n <= 8:
        raise ValueError("protocol step must be 1 to 8")
    return PROTOCOL[n - 1]


def all_protocol_steps():
    return list(range(1, 9))


RUNGS = {
    "R0": ("Canonical Skill unchanged", "Direct-transfer baseline"),
    "R1": ("Numbered checklist", "Procedure/order gap"),
    "R2": ("Glossary, cues, exceptions, when-not", "Vocabulary/tacit gap"),
    "R3": ("Examples, including negatives and tool calls", "Judgment/tool-use gap"),
    "R4": ("Schema or constrained output", "Format gap"),
    "R5": ("State machine, skid split or chunking", "Procedure, prerequisite, reasoning or context gap"),
    "R6": ("Retrieval grounding with provenance", "Missing or volatile facts"),
    "R7": ("Verifier + bounded retry", "Independently detectable errors"),
    "R8": ("Hybrid model routing", "Target remains below the bar"),
    "R9": ("Distillation candidate", "Stable, high-volume task where training may pay off"),
    "LAT": ("Reframe via a tested analogue", "Gap1, Gap5 or Gap8; analogy must pass target-domain tests"),
}


def rung_info(rung):
    """The change and best fit for an elaboration rung."""
    if rung not in RUNGS:
        raise ValueError("unknown rung %r" % (rung,))
    return {"rung": rung, "change": RUNGS[rung][0], "best_fit": RUNGS[rung][1]}


def rung_for_gap(gap):
    """Best-fit rung(s) for a gap class. The digest's mapping is a starting point."""
    mapping = {
        "Gap1": ("R2",),
        "Gap2": ("R6",),
        "Gap3": ("R5",),
        "Gap4": ("R1", "R5"),
        "Gap5": ("R2", "R3"),
        "Gap6": ("R4",),
        "Gap7": ("R3", "R4"),
        "Gap8": ("R5", "R8"),
        "Gap9": ("R5", "R6"),
        "Gap10": ("fix-canonical",),
    }
    return mapping.get(gap, ())


def all_rungs():
    return list(RUNGS)


# 11.4 -------------------------------------------------------------------------
OUTCOMES = {
    "R0 meets the absolute bar, has no observed critical failures and is non-inferior": ("slm-direct", "within the tested envelope"),
    "Minimal target-specific variant passes without reference-model regression": ("slm-elaborated", "keep as a separate variant"),
    "Gap2 dominates and facts are volatile": ("slm-grounded", "use retrieval and refresh sources"),
    "Gap10": ("fix-canonical", "revise the shared Skill"),
    "Gap8 persists or the bar is unmet": ("hybrid / llm-only", "route and escalate"),
    "High tacit load or RV≥3": ("guarded", "add verifier and escalation; G8"),
    "Independent leaves, risky join": ("mixed", "SLM at leaves, stronger model at join"),
    "Stable, high-volume, costly elaboration": ("distill-candidate", "evaluate training separately"),
}


def outcome_for(evidence):
    """Map a piece of evidence to a model outcome. Unknown evidence is refused."""
    if evidence not in OUTCOMES:
        raise ValueError("unknown evidence %r" % (evidence,))
    outcome, note = OUTCOMES[evidence]
    return {"evidence": evidence, "outcome": outcome, "note": note}


def all_outcomes():
    return list(OUTCOMES)


def outcome_conditional_note():
    """The digest's honesty caveat: outcomes are conditional on the tested envelope."""
    return ("outcomes are conditional on the tested envelope; they do not generalize")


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
    check("8 measures, 10 gaps, 8 protocol steps, 11 rungs, 8 outcomes",
          len(MEASURES) == 8 and len(GAPS) == 10 and len(PROTOCOL) == 8 and len(RUNGS) == 11 and len(OUTCOMES) == 8)
    check("each measure has a definition and a use", all(len(v) == 2 and v[0] and v[1] for v in MEASURES.values()))
    check("DTR / ETR definitions mention PL = 0",
          "undefined if PL = 0" in MEASURES["DTR"][0] and "undefined if PL = 0" in MEASURES["ETR"][0])
    check("unknown measure refused", _raises(lambda: measure_def("banana")))
    check("dtr computation and undefined pl=0",
          abs(dtr(0.72, 0.90) - 0.8) < 1e-9 and _raises(lambda: dtr(0.5, 0)))
    check("etr computation and undefined pl=0",
          abs(etr(0.84, 0.90) - 0.9333333333333333) < 1e-9 and _raises(lambda: etr(0.5, 0)))
    pd = paired_difference(0.72, 0.90, 0.84)
    check("paired difference", abs(pd["p0_minus_pl"] - (-0.18)) < 1e-9 and abs(pd["pe_minus_pl"] - (-0.06)) < 1e-9)
    check("rule of three: 3/n", abs(rule_of_three(30) - 0.1) < 1e-9 and abs(rule_of_three(100) - 0.03) < 1e-9)
    check("rule of three: n must be >= 1", _raises(lambda: rule_of_three(0)))
    check("each gap has name, symptom, response", all(len(v) == 3 and all(v) for v in GAPS.values()))
    g = gap_info("Gap3")
    check("gap3 = Prerequisite skid / fails isolated prerequisite probe / R5",
          g["name"] == "Prerequisite skid" and "isolated prerequisite probe" in g["symptom"] and "R5" in g["response"])
    check("unknown gap refused", _raises(lambda: gap_info("Gap99")))
    check("gap from symptom", gap_for_symptom("fails term-definition probes") == "Gap1"
          and gap_for_symptom("output cannot be parsed") == "Gap6"
          and gap_for_symptom("reference llm disagrees") == "Gap10"
          and gap_for_symptom("nothing matches") is None)
    check("protocol step 1 freezes R0", protocol_step(1).startswith("Freeze canonical Skill"))
    check("protocol step 8 stores versions", protocol_step(8).endswith("store exact versions."))
    check("protocol steps 1 to 8", protocol_step(4).startswith("Test definitions"))
    check("unknown protocol step refused", _raises(lambda: protocol_step(0)) and _raises(lambda: protocol_step(9)))
    check("each rung has a change and a best fit", all(len(v) == 2 and v[0] and v[1] for v in RUNGS.values()))
    r = rung_info("R2")
    check("rung R2 = Glossary/cues/exceptions/when-not → Vocabulary/tacit gap",
          "Glossary, cues" in r["change"] and "Vocabulary/tacit gap" in r["best_fit"])
    check("unknown rung refused", _raises(lambda: rung_info("R99")))
    check("rung for gap mapping",
          rung_for_gap("Gap1") == ("R2",) and rung_for_gap("Gap2") == ("R6",)
          and rung_for_gap("Gap3") == ("R5",) and rung_for_gap("Gap4") == ("R1", "R5")
          and rung_for_gap("Gap5") == ("R2", "R3") and rung_for_gap("Gap6") == ("R4",)
          and rung_for_gap("Gap7") == ("R3", "R4") and rung_for_gap("Gap8") == ("R5", "R8")
          and rung_for_gap("Gap9") == ("R5", "R6") and rung_for_gap("Gap10") == ("fix-canonical",))
    check("unknown gap rung is empty", rung_for_gap("Gap99") == ())
    check("each outcome has an outcome and a note", all(len(v) == 2 and v[0] and v[1] for v in OUTCOMES.values()))
    o = outcome_for("R0 meets the absolute bar, has no observed critical failures and is non-inferior")
    check("direct-transfer outcome", o["outcome"] == "slm-direct" and o["note"] == "within the tested envelope")
    check("gap10 → fix-canonical", outcome_for("Gap10")["outcome"] == "fix-canonical" and outcome_for("Gap10")["note"] == "revise the shared Skill")
    check("unknown evidence refused", _raises(lambda: outcome_for("banana")))
    check("outcome is conditional", "conditional on the tested envelope" in outcome_conditional_note())
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nslm.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg SLM: direct transfer vs needed elaboration (digest section 11)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--measure", metavar="NAME", help="show a transfer measure definition")
    p.add_argument("--dtr", nargs=2, type=float, metavar=("P0", "PL"), help="compute DTR = P0 / PL")
    p.add_argument("--etr", nargs=2, type=float, metavar=("PE", "PL"), help="compute ETR = PE / PL")
    p.add_argument("--gap", metavar="GAP", help="show a knowledge-gap class")
    p.add_argument("--gap-for", metavar="SYMPTOM", help="best-guess gap from a symptom keyword")
    p.add_argument("--protocol-step", metavar="N", type=int, help="show protocol step 1 to 8")
    p.add_argument("--rung", metavar="RUNG", help="show an elaboration rung")
    p.add_argument("--rung-for", metavar="GAP", help="best-fit rung(s) for a gap")
    p.add_argument("--outcome", metavar="EVIDENCE", help="map evidence to a model outcome")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.measure:
        try:
            d = measure_def(a.measure)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s | use: %s" % (d["measure"], d["definition"], d["use"]))
        return 0
    if a.dtr is not None:
        p0, pl = a.dtr
        try:
            print("DTR = %.4f" % dtr(p0, pl))
        except ValueError as e:
            print("error:", e)
            return 2
        return 0
    if a.etr is not None:
        pe, pl = a.etr
        try:
            print("ETR = %.4f" % etr(pe, pl))
        except ValueError as e:
            print("error:", e)
            return 2
        return 0
    if a.gap:
        try:
            d = gap_info(a.gap)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s (%s): %s → %s" % (d["gap"], d["name"], d["symptom"], d["response"]))
        return 0
    if a.gap_for:
        print(gap_for_symptom(a.gap_for) or "no gap matches")
        return 0
    if a.protocol_step is not None:
        try:
            print(protocol_step(a.protocol_step))
        except ValueError as e:
            print("error:", e)
            return 2
        return 0
    if a.rung:
        try:
            d = rung_info(a.rung)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s → %s" % (d["rung"], d["change"], d["best_fit"]))
        return 0
    if a.rung_for:
        print(", ".join(rung_for_gap(a.rung_for)) or "no rung")
        return 0
    if a.outcome:
        try:
            d = outcome_for(a.outcome)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s → %s (%s)" % (d["evidence"], d["outcome"], d["note"]))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
