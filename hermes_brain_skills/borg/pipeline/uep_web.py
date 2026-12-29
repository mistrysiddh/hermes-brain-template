"""Borg UEP and WEB: under-explained packs and web research (digest section 16, Pass B).

Issue #32. Section 16 covers the UEP (Under-Explained Pack) playbook - 11 steps
each with a method and gate - the 20 web-research triggers W1-W20, and the research
policy rules with their practices. This module holds them as data and adds the
checks that follow: describing a UEP step, classifying a trigger, scoring a policy
rule, and building a web-research provenance record.

Stdlib only, deterministic, no network. It classifies and looks up; it does not
run any sandbox test, fetch any URL, or make any research decision.

Honest limits:
  - The UEP playbook lists steps and gates; running the tests, mapping the ablated
    elements, and deciding promotion are the caller's responsibility.
  - A trigger names when to search; it does not guarantee a source exists or is
    reliable.
  - Research policy is guidance, not enforcement; independence (two sources) and
    provenance storage are the caller's duties.

Usage:
    python -m hermes_brain_skills.borg.pipeline.uep_web --test
    python -m hermes_brain_skills.borg.pipeline.uep_web --uep-step 3
    python -m hermes_brain_skills.borg.pipeline.uep_web --trigger W7
    python -m hermes_brain_skills.borg.pipeline.uep_web --policy-rule "Source selection"
    python -m hermes_brain_skills.borg.pipeline.uep_web --provenance "query" "url"
"""
from __future__ import annotations

import argparse
import sys

# 16.1 -------------------------------------------------------------------------
UEP_STEPS = (
    ("1. Freeze", "Verbatim original + sandboxed behavioral and metamorphic tests", None),
    ("2. Probe", "Black-box sweeps, edge cases, differential tests against peers", None),
    ("3. Infer contract", "Extract invariants from observed runs", None),
    ("4. Ablate", "Remove one element at a time -> load-bearing map", None),
    ("5. Archaeology", "Releases, issues, forks, commits", "W12"),
    ("6. Explain, then verify", "Draft competing rationales; test on held-out cases", None),
    ("7. Tacit + advice audit", "Apply sections 8 and 10, including model failures and analogies", "G6, G14"),
    ("8. Decompose", "Apply section 7, static concurrency analysis and draft decision card", "G5"),
    ("9. Canonicalize", "Apply section 9; keep verbatim original", "G7"),
    ("10. Transfer-test", "Apply section 11 per target model", "G8"),
    ("11. Record + promote", "Reverse decision record + sunset", "G11, G12"),
)


def uep_step(n):
    """The digest's step n (1 to 11) of the UEP playbook."""
    if not 1 <= n <= 11:
        raise ValueError("UEP step must be 1 to 11")
    return UEP_STEPS[n - 1]


def all_uep_steps():
    return list(range(1, 12))


def gate_for_step(n):
    """The gate a UEP step opens, or None when none is defined."""
    if not 1 <= n <= 11:
        raise ValueError("UEP step must be 1 to 11")
    return UEP_STEPS[n - 1][2]


def uep_guards():
    """The digest's guards: never rewrite without behavioral tests, keep the original,
    sunset reconstructed rationales."""
    return (
        "never rewrite without behavioral tests",
        "keep the original",
        "sunset reconstructed rationales",
    )


# 16.2 -------------------------------------------------------------------------
TRIGGERS = {
    "W1": ("Entity, specification or standard is unidentified",),
    "W2": ("Threshold or magic number lacks a basis",),
    "W3": ("Version, deprecation or unpinned dependency may be stale",),
    "W4": ("A term is ambiguous or unfamiliar",),
    "W5": ("Procedure or failure handling is too thin to test",),
    "W6": ("High-stakes claim has weak evidence",),
    "W7": ("Tacit gap, contradiction or Lindy claim needs grounding",),
    "W8": ("SLM failure suggests a factual gap",),
    "W9": ("Orphan skid lacks external context",),
    "W10": ("Runtime \"insufficient detail\" escalation",),
    "W11": ("A material field has low confidence",),
    "W12": ("A UEP or unexplained scar rule needs investigation",),
    "W13": ("Harness syntax or behavior is unknown",),
    "W14": ("Tool effects, permissions, rate limits or known bugs are unclear",),
    "W15": ("Join, ordering or partial-failure rule is unclear",),
    "W16": ("License or security advisory needs checking",),
    "W17": ("Advice currency for current models or tools is uncertain",),
    "W18": ("A tested replacement candidate is needed",),
    "W19": ("Reversibility or blast radius is unknown",),
    "W20": ("Target-model capability is uncertain; search informs a prior, not a transfer result",),
}


def trigger_info(code):
    """The digest's search condition for a web-research trigger."""
    if code not in TRIGGERS:
        raise ValueError("unknown trigger %r" % (code,))
    return {"trigger": code, "search_when": TRIGGERS[code][0]}


def all_triggers():
    """The digest's search conditions W1-W20, in numeric order."""
    return sorted(TRIGGERS, key=lambda c: int(c[1:]))


def trigger_for_condition(condition):
    """Best-guess trigger from a condition keyword. Returns None when no trigger
    clearly matches."""
    condition = (condition or "").lower()
    hints = {
        "W1": ("unidentified", "entity", "specification", "standard"),
        "W2": ("magic number", "threshold", "basis"),
        "W3": ("stale", "deprecation", "unpinned", "version"),
        "W4": ("ambiguous", "unfamiliar", "term"),
        "W5": ("thin", "procedure", "failure handling"),
        "W6": ("weak evidence", "high-stakes"),
        "W7": ("lindy", "contradiction", "tacit"),
        "W8": ("slm failure", "factual gap"),
        "W9": ("orphan", "external context"),
        "W10": ("insufficient detail",),
        "W11": ("low confidence", "material field"),
        "W12": ("uep", "scar rule"),
        "W13": ("harness", "syntax", "behavior is unknown"),
        "W14": ("tool", "permissions", "rate limit", "bug"),
        "W15": ("join", "ordering", "partial-failure"),
        "W16": ("license", "security advisory"),
        "W17": ("advice currency", "models", "tools"),
        "W18": ("replacement candidate",),
        "W19": ("reversibility", "blast radius"),
        "W20": ("target-model", "capability", "prior"),
    }
    for code, keys in hints.items():
        if any(k in condition for k in keys):
            return code
    return None


# 16.3 -------------------------------------------------------------------------
POLICY_RULES = {
    "Source selection": ("Prefer official specifications and regulators for normative claims; primary papers and repositories for original methods; credible secondary sources for context; community sources for usage signals",),
    "Independence": ("Seek two independent sources for material claims when feasible; copies count once",),
    "Claim labels": ("Fact / opinion / usage signal / behavior report",),
    "Issue trackers": ("Treat as reports that suggest probes, not as facts or proof",),
    "Provenance": ("Store query, URL, retrieval time, relevant excerpt, version and checksum",),
    "Conflicts": ("Preserve both claims; reconcile in S7; use G13 if regulatory, conflicting or high-impact",),
    "Budget": ("Cap queries per trigger; stop when the gap closes or the budget runs out; mark unresolved fields unknown",),
}


def policy_rule_info(name):
    """The digest's practice for a research policy rule."""
    if name not in POLICY_RULES:
        raise ValueError("unknown policy rule %r" % (name,))
    return {"rule": name, "practice": POLICY_RULES[name][0]}


def all_policy_rules():
    return list(POLICY_RULES)


def provenance_record(query, url, retrieved_at, excerpt, version, checksum):
    """Build a provenance record: query, URL, retrieval time, relevant excerpt,
    version and checksum. This is data only; this module does not fetch or store."""
    return {
        "query": query,
        "url": url,
        "retrieved_at": retrieved_at,
        "excerpt": excerpt,
        "version": version,
        "checksum": checksum,
    }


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
    check("11 UEP steps, 20 triggers, 7 policy rules",
          len(UEP_STEPS) == 11 and len(TRIGGERS) == 20 and len(POLICY_RULES) == 7)
    check("each UEP step has step, method and gate",
          all(len(s) == 3 and s[0] and s[1] for s in UEP_STEPS))
    check("UEP step 1 = Freeze / verbatim original / no gate",
          UEP_STEPS[0][0] == "1. Freeze" and "Verbatim original" in UEP_STEPS[0][1]
          and UEP_STEPS[0][2] is None)
    check("UEP step 11 = Record + promote / reverse decision record + sunset / G11, G12",
          UEP_STEPS[10][0] == "11. Record + promote"
          and "Reverse decision record + sunset" in UEP_STEPS[10][1]
          and UEP_STEPS[10][2] == "G11, G12")
    check("unknown UEP step refused", _raises(lambda: uep_step(0)) and _raises(lambda: uep_step(12)))
    check("step gates: step 5 -> W12, step 7 -> G6,G14, step 8 -> G5, step 9 -> G7",
          gate_for_step(5) == "W12" and gate_for_step(7) == "G6, G14"
          and gate_for_step(8) == "G5" and gate_for_step(9) == "G7")
    check("step with no gate -> None", gate_for_step(1) is None and gate_for_step(2) is None)
    check("UEP guards: no rewrite without tests, keep original, sunset rationales",
          "never rewrite without behavioral tests" in uep_guards()
          and "keep the original" in uep_guards()
          and "sunset reconstructed rationales" in uep_guards())
    check("each trigger has a search condition", all(len(v) == 1 and v[0] for v in TRIGGERS.values()))
    t = trigger_info("W7")
    check("W7 = tacit gap / contradiction / Lindy claim", "tacit gap" in t["search_when"].lower()
          and "Lindy claim" in t["search_when"])
    check("unknown trigger refused", _raises(lambda: trigger_info("W99")))
    check("20 triggers W1-W20", all_triggers() == ["W%d" % i for i in range(1, 21)])
    check("trigger from condition",
          trigger_for_condition("Lindy claim needs grounding") == "W7"
          and trigger_for_condition("license or security advisory") == "W16"
          and trigger_for_condition("target-model capability uncertain") == "W20"
          and trigger_for_condition("zzz qqq xyz") is None)
    check("each policy rule has a practice", all(len(v) == 1 and v[0] for v in POLICY_RULES.values()))
    pr = policy_rule_info("Independence")
    check("Independence = two independent sources; copies count once",
          "two independent sources" in pr["practice"] and "copies count once" in pr["practice"])
    check("unknown policy rule refused", _raises(lambda: policy_rule_info("banana")))
    check("7 policy rules match digest",
          all_policy_rules() == ["Source selection", "Independence", "Claim labels",
                                 "Issue trackers", "Provenance", "Conflicts", "Budget"])
    pr = provenance_record("query", "http://example.com", "2026-12-29T07:00Z",
                           "excerpt text", "v1.2", "abc123")
    check("provenance record: all six fields",
          pr["query"] == "query" and pr["url"] == "http://example.com"
          and pr["retrieved_at"] == "2026-12-29T07:00Z" and pr["excerpt"] == "excerpt text"
          and pr["version"] == "v1.2" and pr["checksum"] == "abc123")
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nuep_web.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg UEP and WEB: under-explained packs and web research (digest section 16)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--uep-step", metavar="N", type=int, help="show UEP playbook step 1 to 11")
    p.add_argument("--trigger", metavar="CODE", help="show a web-research trigger W1-W20")
    p.add_argument("--trigger-for", metavar="CONDITION", help="best-guess trigger from a condition keyword")
    p.add_argument("--policy-rule", metavar="NAME", help="show a research policy rule")
    p.add_argument("--provenance", nargs=6, metavar=("QUERY", "URL", "RETRIEVED_AT", "EXCERPT", "VERSION", "CHECKSUM"),
                   help="build a provenance record")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.uep_step is not None:
        try:
            d = uep_step(a.uep_step)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s | gate: %s" % (d[0], d[1], d[2]))
        return 0
    if a.trigger:
        try:
            d = trigger_info(a.trigger)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s" % (d["trigger"], d["search_when"]))
        return 0
    if a.trigger_for:
        print(trigger_for_condition(a.trigger_for) or "no trigger matches")
        return 0
    if a.policy_rule:
        try:
            d = policy_rule_info(a.policy_rule)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s" % (d["rule"], d["practice"]))
        return 0
    if a.provenance is not None:
        print(provenance_record(*a.provenance))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
