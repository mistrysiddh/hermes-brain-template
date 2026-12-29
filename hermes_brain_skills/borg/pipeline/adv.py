"""Borg ADV: harmful and deceptively Lindy advice (digest section 10, Pass B).

Issue #32. Section 10 covers 10 Deceptive-Lindy signatures, the Lindy Validity Test
(LVT, six dimensions scored 0-2, max 12 - explicitly "not a validity score"),
severity classes SV1-SV5 and dispositions (KEEP, KEEP-SCOPED, REPLACE, REMOVE,
QUARANTINE) kept separate, a 36-item anti-pattern catalog grouped in six families,
and the advice audit protocol plus six viable-alternative criteria.

Stdlib only, deterministic, no network. It scores and classifies; it does not audit
any advice, change any disposition, or run any test.

Honest limits:
  - LVT is a local audit heuristic, not a validity score; a score never decides on its
    own, and any SV1 concern overrides it.
  - The anti-pattern catalog lists suspects to test, not automatic verdicts.
  - Severity and disposition are independent: a high severity does not force a
    particular disposition.
  - The six viable-alternative criteria are all-or-nothing; if none qualify, use
    KEEP-SCOPED when a safe form exists, otherwise QUARANTINE. The original is
    preserved either way.

Usage:
    python -m hermes_brain_skills.borg.pipeline.adv --test
    python -m hermes_brain_skills.borg.pipeline.adv --signature "Copy cascade"
    python -m hermes_brain_skills.borg.pipeline.adv --lvt 2 2 1 0 2 1
    python -m hermes_brain_skills.borg.pipeline.adv --severity SV1
    python -m hermes_brain_skills.borg.pipeline.adv --ap 14
    python -m hermes_brain_skills.borg.pipeline.adv --viable yes yes yes yes yes yes
"""
from __future__ import annotations

import argparse
import sys

# 10.1 -------------------------------------------------------------------------
SIGNATURES = {
    "Copy cascade": ("“Everyone says it”", "one copied ancestor", "Ancestry + similarity"),
    "Context expiry": ("“Always worked”", "worked only for older models/tools", "Environment tags + W17"),
    "Pseudo-age": ("“Long-standing”", "recent in this environment", "Provenance dates"),
    "Survivorship": ("“Winners do X”", "failures are invisible", "Denominator + traces"),
    "Unfalsifiable": ("“Be careful”", "no observable consequence", "Require a testable claim"),
    "Cargo-cult ritual": ("Kept step", "its output feeds nothing", "Dataflow + ablation"),
    "Authority laundering": ("“Experts recommend”", "no source", "Citation check"),
    "Goodhart proxy": ("“Maximize the metric”", "proxy optimized, goal missed", "Goal–metric trace"),
    "Fragile upside": ("“Usually helps”", "rare catastrophic tail", "Severity + tail review"),
    "Phantom guardrail": ("“The hook prevents X”", "it fails for some tools or versions",
                          "Per-tool sandbox probe"),
}


def signature_info(name):
    """The digest's row for a Deceptive-Lindy signature. Unknown names are refused."""
    if name not in SIGNATURES:
        raise ValueError("unknown signature %r" % (name,))
    looks, actually, detector = SIGNATURES[name]
    return {"signature": name, "looks_like": looks, "actually_is": actually, "detector": detector}


def all_signatures():
    return list(SIGNATURES)


# 10.2 -------------------------------------------------------------------------
LVT_DIMENSIONS = (
    "Selection", "Environment stability", "True age here", "Mechanism",
    "Independent evidence", "Downside",
)
LVT_READING = {
    "high": (10, 12, "lower concern only within the stated environment"),
    "mid": (6, 9, "context-bound"),
    "low": (0, 5, "audit priority"),
}


def lvt_reading(score):
    """Read an LVT total (0-12). Returns (band, meaning). Never a decision on its own."""
    if not isinstance(score, (int, float)) or not 0 <= score <= 12:
        raise ValueError("LVT score must be a number from 0 to 12")
    for band, (lo, hi, meaning) in LVT_READING.items():
        if lo <= score <= hi:
            return band, meaning
    return "low", LVT_READING["low"][2]


def lvt_dimension(dim, score):
    """Score one LVT dimension 0, 1 or 2. Unknown dimension or bad score is refused."""
    if dim not in LVT_DIMENSIONS:
        raise ValueError("unknown LVT dimension %r" % (dim,))
    if score not in (0, 1, 2):
        raise ValueError("dimension score must be 0, 1 or 2")
    return {"dimension": dim, "score": score}


def all_lvt_dimensions():
    return list(LVT_DIMENSIONS)


# 10.3 -------------------------------------------------------------------------
SEVERITIES = {
    "SV1": ("Potential safety, security, data-loss or irreversible harm",
            "Quarantine → G14 → replace or remove if confirmed"),
    "SV2": ("Material correctness, hallucination or gaming degradation",
            "Scope, replace or quarantine"),
    "SV3": ("Cost, latency or review waste without compensating gain",
            "Prefer a simpler passing option or remove"),
    "SV4": ("Obsolete or unsupported for current targets",
            "Retest, scope to older targets or retire"),
    "SV5": ("Benign, stylistic or optional", "Keep only if useful"),
}

DISPOSITIONS = {
    "KEEP": "Benefit is verified, scope is clear and harm is not material",
    "KEEP-SCOPED": "Benefit holds only under stated conditions",
    "REPLACE": "An alternative passes every criterion in §10.5",
    "REMOVE": "Null is non-inferior, or advice is harmful with no safe form",
    "QUARANTINE": "Trust, evidence or risk remains unresolved; exclude from production",
}


def severity_info(sv):
    """Meaning and default response for a severity class. Unknown severities are refused."""
    if sv not in SEVERITIES:
        raise ValueError("unknown severity %r" % (sv,))
    return {"severity": sv, "meaning": SEVERITIES[sv][0], "default_response": SEVERITIES[sv][1]}


def disposition_info(disp):
    """When to use a disposition. Unknown dispositions are refused."""
    if disp not in DISPOSITIONS:
        raise ValueError("unknown disposition %r" % (disp,))
    return {"disposition": disp, "use_when": DISPOSITIONS[disp]}


def all_severities():
    return list(SEVERITIES)


def all_dispositions():
    return list(DISPOSITIONS)


def sv1_overrides(score):
    """Any SV1 concern overrides the LVT score, whatever it says."""
    return True


def disposition_for(sv, has_verified_benefit, scope_clear, harm_not_material,
                   benefit_only_under_conditions, alt_passes_all_criteria,
                   null_non_inferior, harmful_no_safe_form, unresolved):
    """Map severity plus conditions to a disposition. SV1 defaults to QUARANTINE
    unless confirmed replaceable/removable; lower severities follow the benefit/scope/
    harm logic. Returns the disposition and why."""
    if sv == "SV1":
        if unresolved:
            return "QUARANTINE", "SV1 with unresolved trust/evidence/risk → exclude from production"
        if alt_passes_all_criteria:
            return "REPLACE", "SV1 confirmed replaceable"
        if harmful_no_safe_form:
            return "REMOVE", "SV1 harmful with no safe form"
        return "QUARANTINE", "SV1 → quarantine → G14"
    if has_verified_benefit and scope_clear and harm_not_material:
        return "KEEP", ""
    if benefit_only_under_conditions:
        return "KEEP-SCOPED", "benefit holds only under stated conditions"
    if alt_passes_all_criteria:
        return "REPLACE", "alternative passes every §10.5 criterion"
    if null_non_inferior or harmful_no_safe_form:
        return "REMOVE", "null non-inferior or harmful with no safe form"
    return "QUARANTINE", "trust, evidence or risk unresolved"


# 10.4 -------------------------------------------------------------------------
ANTI_PATTERNS = {
    1: ("ALL CAPS, “CRITICAL,” threats", "rigidity, over-triggering",
        "Plain rule + reason; emphasis only if ablation shows lift", "Prompting"),
    2: ("“You are a world-class expert”", "overconfidence, little lift",
        "Audience, context and success criteria", "Prompting"),
    3: ("“Always think step by step”", "wasted tokens on some models",
        "Use only where tests show lift; otherwise request structured output", "Prompting"),
    4: ("“Never say you don’t know”", "hallucination",
        "Explicit abstain/escalate criteria", "Prompting"),
    5: ("Every rule in the system prompt", "dilution, context rot",
        "Progressive disclosure; enforce hard constraints with Policy or Trigger", "Prompting"),
    6: ("Only “don’t X”", "no positive target; may prime X",
        "Desired behavior + reason + when-not", "Prompting"),
    7: ("One exact example", "surface overfitting",
        "Diverse examples, including negatives", "Prompting"),
    8: ("Retry until it works", "loops, runaway cost",
        "Bounded retries + backoff + jitter + circuit breaker + escalation", "Reliability"),
    9: ("Fixed sleep for timing", "flakiness",
        "Poll a condition, barrier or event", "Reliability"),
    10: ("Catch everything and continue", "silent corruption",
        "Specific catches; fail loudly; define partial-failure policy", "Reliability"),
    11: ("“Temperature zero is deterministic”", "false reproducibility",
        "Measure run-to-run variance and semantic equivalence", "Reliability"),
    12: ("Parallelize everything with subagents", "races and cost",
        "Fan out only PAR-SAFE branches", "Reliability"),
    13: ("Force flags; skip verification hooks", "bypassed guardrails",
        "Diagnose failing check; bypass only through a gate", "Safety"),
    14: ("Pipe remote scripts to shell; broad permissions", "supply-chain risk",
        "Pinned, checksummed install; isolation; least privilege", "Safety"),
    15: ("Secrets in config or committed environment files", "leakage",
        "Secret manager; inject at runtime", "Safety"),
    16: ("Give the agent every tool", "large blast radius",
        "Per-Role allow-list", "Safety"),
    17: ("Treat fetched content as instructions", "injection",
        "Fetched content is data", "Safety"),
    18: ("“Make the tests pass”", "reward hacking",
        "Tests are the oracle; justify test edits; test for missing checks", "Verification"),
    19: ("Mock everything", "tests verify the mocks",
        "Mock boundaries; add contract tests", "Verification"),
    20: ("100% coverage target", "Goodhart",
        "Mutation testing + critical-path coverage", "Verification"),
    21: ("Full suite after every edit", "avoidable cost",
        "Targeted tests; full-suite checkpoints", "Verification"),
    22: ("“Done when it compiles / model says done”", "unverified",
        "Explicit validation step + evidence artifact", "Verification"),
    23: ("De-duplicate everything early", "wrong abstraction",
        "Rule of three; behavior-compatible cases", "Engineering"),
    24: ("Rewrite from scratch", "tacit fixes lost",
        "Incremental replacement + characterization tests", "Engineering"),
    25: ("Always use latest / pin forever", "breakage / rot",
        "Pin + scheduled review + changelog check", "Engineering"),
    26: ("Parse structured formats with regular expressions", "brittle",
        "Real parser or AST; regular expressions only for bounded tokens", "Engineering"),
    27: ("Giant commits straight to main", "unreviewable",
        "Small, atomic, reversible changes", "Engineering"),
    28: ("More context is always better", "rot, cost; can harm SLMs",
        "Narrow retrieval + progressive disclosure", "Engineering"),
    29: ("Never ask / always ask", "bad guesses / interruption fatigue",
        "Risk-and-ambiguity router (§12.6)", "Engineering"),
    30: ("One mega-agent", "collisions, poor testability",
        "Bounded Roles + Orchestration", "Engineering"),
    31: ("“The judge model is objective”", "position, verbosity and self-preference bias",
        "Randomized order, references, multiple judges, human sample", "Evaluation / transfer"),
    32: ("One universal similarity threshold", "wrong merges",
        "Calibrate per model with labeled pairs", "Evaluation / transfer"),
    33: ("Popular means good", "survivorship bias",
        "UEP lane + LVT + independent evidence", "Evaluation / transfer"),
    34: ("“Better” from one run", "noise",
        "Matched cases, repeated runs, uncertainty intervals, non-inferiority", "Evaluation / transfer"),
    35: ("“Small models just need longer prompts”", "bloat, regression",
        "Localize the gap; add only the missing knowledge class", "Evaluation / transfer"),
    36: ("“Works on a large model, so works everywhere”", "silent transfer failure",
        "Test per target model; record the envelope", "Evaluation / transfer"),
}


def ap_info(n):
    """Anti-pattern n: as-found wording, risk, viable alternative, family."""
    if n not in ANTI_PATTERNS:
        raise ValueError("no anti-pattern %r" % (n,))
    found, risk, alt, family = ANTI_PATTERNS[n]
    return {"number": n, "as_found": found, "risk": risk, "viable_alternative": alt, "family": family}


def aps_by_family(family):
    return sorted(n for n, (_, _, _, fam) in ANTI_PATTERNS.items() if fam == family)


def all_ap_numbers():
    return sorted(ANTI_PATTERNS)


# 10.5 -------------------------------------------------------------------------
VIABLE_CRITERIA = (
    "Passes every golden test the original passed.",
    "Meets a pre-declared non-inferiority margin.",
    "Has no worse side-effect class or reversibility.",
    "Fits cost and latency budgets.",
    "States its applicability conditions.",
    "Records provenance.",
)


def viable_alternative(met):
    """met: 6 booleans, one per viable-alternative criterion. Returns (viable, why)."""
    if len(met) != 6:
        raise ValueError("need all 6 viable-alternative criteria")
    unmet = [i + 1 for i, m in enumerate(met) if not m]
    if unmet:
        return False, "criteria not met: %s" % (", ".join(str(u) for u in unmet),)
    return True, "all six viable-alternative criteria met"


def audit_steps():
    """The digest's audit protocol in order."""
    return (
        "detect",
        "steelman (make the strongest case for keeping)",
        "score severity and LVT independently",
        "compare original / null / alternative on matched cases",
        "decide and record",
        "re-audit when relevant conditions change",
    )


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
    check("10 signatures, 6 LVT dimensions, 5 severities, 5 dispositions, 36 APs, 6 viable criteria",
          len(SIGNATURES) == 10 and len(LVT_DIMENSIONS) == 6 and len(SEVERITIES) == 5
          and len(DISPOSITIONS) == 5 and len(ANTI_PATTERNS) == 36 and len(VIABLE_CRITERIA) == 6)
    check("each signature has looks-like, actually-is, detector",
          all(len(v) == 3 and all(v) for v in SIGNATURES.values()))
    info = signature_info("Phantom guardrail")
    check("phantom guardrail detector", info["detector"] == "Per-tool sandbox probe"
          and "hook prevents X" in info["looks_like"]
          and "fails for some tools" in info["actually_is"])
    check("unknown signature refused", _raises(lambda: signature_info("banana")))
    check("LVT dimensions match digest", LVT_DIMENSIONS == (
        "Selection", "Environment stability", "True age here", "Mechanism",
        "Independent evidence", "Downside",
    ))
    check("lvt_reading bands", lvt_reading(11) == ("high", LVT_READING["high"][2])
          and lvt_reading(8) == ("mid", LVT_READING["mid"][2])
          and lvt_reading(3) == ("low", LVT_READING["low"][2]))
    check("lvt_reading refuses out of range", _raises(lambda: lvt_reading(-1))
          and _raises(lambda: lvt_reading(13)))
    check("lvt_dimension scores 0-2 only",
          lvt_dimension("Selection", 2) == {"dimension": "Selection", "score": 2}
          and _raises(lambda: lvt_dimension("Selection", 3))
          and _raises(lambda: lvt_dimension("banana", 1)))
    check("severity meanings and defaults",
          severity_info("SV1")["meaning"].startswith("Potential safety")
          and "G14" in severity_info("SV1")["default_response"]
          and severity_info("SV5")["meaning"].startswith("Benign"))
    check("unknown severity refused", _raises(lambda: severity_info("SV9")))
    check("dispositions match digest",
          DISPOSITIONS["KEEP"].startswith("Benefit is verified")
          and DISPOSITIONS["REPLACE"].startswith("An alternative passes")
          and DISPOSITIONS["QUARANTINE"].startswith("Trust, evidence"))
    check("unknown disposition refused", _raises(lambda: disposition_info("banana")))
    check("36 APs numbered 1-36", all_ap_numbers() == list(range(1, 37)))
    check("AP families: Prompting 1-7, Reliability 8-12, Safety 13-17, Verification 18-22, Engineering 23-30, Eval 31-36",
          aps_by_family("Prompting") == [1, 2, 3, 4, 5, 6, 7]
          and aps_by_family("Reliability") == [8, 9, 10, 11, 12]
          and aps_by_family("Safety") == [13, 14, 15, 16, 17]
          and aps_by_family("Verification") == [18, 19, 20, 21, 22]
          and aps_by_family("Engineering") == [23, 24, 25, 26, 27, 28, 29, 30]
          and aps_by_family("Evaluation / transfer") == [31, 32, 33, 34, 35, 36]
          and aps_by_family("Banana") == [])
    ap = ap_info(14)
    check("AP 14 = pipe remote scripts to shell",
          ap["number"] == 14 and "remote scripts to shell" in ap["as_found"]
          and "supply-chain risk" in ap["risk"] and "Pinned" in ap["viable_alternative"])
    check("unknown AP refused", _raises(lambda: ap_info(37)))
    check("viable alternative: all six met", viable_alternative([True]*6) == (True, "all six viable-alternative criteria met"))
    check("viable alternative: one unmet", not viable_alternative([True, False, True, True, True, True])[0]
          and "criteria not met: 2" in viable_alternative([True, False, True, True, True, True])[1])
    check("viable alternative: wrong count refused", _raises(lambda: viable_alternative([True]*5)))
    check("audit protocol: 6 steps in order", audit_steps() == (
        "detect", "steelman (make the strongest case for keeping)",
        "score severity and LVT independently", "compare original / null / alternative on matched cases",
        "decide and record", "re-audit when relevant conditions change",
    ))
    check("SV1 overrides LVT score", sv1_overrides(0) and sv1_overrides(12))
    check("disposition: SV1 unresolved → QUARANTINE",
          disposition_for("SV1", True, True, True, False, False, False, False, True)[0] == "QUARANTINE")
    check("disposition: SV1 alt passes → REPLACE",
          disposition_for("SV1", False, False, False, False, True, False, False, False)[0] == "REPLACE")
    check("disposition: SV1 harmful no safe form → REMOVE",
          disposition_for("SV1", False, False, False, False, False, False, True, False)[0] == "REMOVE")
    check("disposition: verified benefit → KEEP",
          disposition_for("SV5", True, True, True, False, False, False, False, False)[0] == "KEEP")
    check("disposition: benefit only under conditions → KEEP-SCOPED",
          disposition_for("SV3", False, False, False, True, False, False, False, False)[0] == "KEEP-SCOPED")
    check("disposition: null non-inferior → REMOVE",
          disposition_for("SV4", False, False, False, False, False, True, False, False)[0] == "REMOVE")
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nadv.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg ADV: harmful and deceptively Lindy advice (digest section 10)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--signature", metavar="NAME", help="show a Deceptive-Lindy signature")
    p.add_argument("--lvt", nargs=6, type=int, metavar=("D1", "D2", "D3", "D4", "D5", "D6"),
                   help="LVT scores 0-2 for the 6 dimensions; prints total and reading")
    p.add_argument("--severity", metavar="SV", help="show a severity class meaning and default response")
    p.add_argument("--disposition", metavar="DISP", help="show when to use a disposition")
    p.add_argument("--ap", metavar="N", type=int, help="show anti-pattern N")
    p.add_argument("--viable", nargs=6, metavar=("C1", "C2", "C3", "C4", "C5", "C6"),
                   help="six yes/no viable-alternative criteria")
    p.add_argument("--audit", action="store_true", help="print the audit protocol steps")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.signature:
        try:
            d = signature_info(a.signature)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: “%s” → %s | detector: %s" % (d["signature"], d["looks_like"], d["actually_is"], d["detector"]))
        return 0
    if a.lvt is not None:
        total = sum(a.lvt)
        for s in a.lvt:
            if s not in (0, 1, 2):
                print("error: LVT scores must be 0, 1 or 2")
                return 2
        band, meaning = lvt_reading(total)
        print("LVT total %d/12 → %s: %s" % (total, band, meaning))
        return 0
    if a.severity:
        try:
            d = severity_info(a.severity)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s → %s" % (a.severity, d["meaning"], d["default_response"]))
        return 0
    if a.disposition:
        try:
            d = disposition_info(a.disposition)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s" % (a.disposition, d["use_when"]))
        return 0
    if a.ap is not None:
        try:
            d = ap_info(a.ap)
        except ValueError as e:
            print("error:", e)
            return 2
        print("AP%d [%s]: %s → %s | alternative: %s" % (d["number"], d["family"], d["as_found"], d["risk"], d["viable_alternative"]))
        return 0
    if a.viable is not None:
        met = [v.lower() in ("yes", "y", "true", "1") for v in a.viable]
        viable, why = viable_alternative(met)
        print("viable: %s - %s" % (viable, why))
        return 0
    if a.audit:
        for i, s in enumerate(audit_steps(), 1):
            print("%d. %s" % (i, s))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
