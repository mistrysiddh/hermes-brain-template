"""Borg vocabulary and project codes (digest section 1, Pass B).

Issue #32. Section 1 defines the project codes, the acronyms, the terms that are easy
to confuse and the core mental models. This module holds them as data you can look
up, and adds a few checks that catch the confusions the digest warns about.

Stdlib only, deterministic, no network.

Honest limits:
  - The digest says its codes are labels for this reference, not industry standards.
    They are used here the same way.
  - lint_text is a pattern check over wording. It flags a bare "CI" or "F1" and an
    out-of-range code like "G17", and nothing else. It cannot tell whether a term is
    used correctly in context. The code families S, W, L, F, C and R are NOT range
    checked, because S3, W3C, L2 and R2 are everyday words outside this system.
    Which families are checked is my choice.
  - The skill tuple check reuses the section 0 field states (invariants.py), so a
    component can be "unknown" or "not checked" and still count as answered.

Usage:
    python -m hermes_brain_skills.borg.pipeline.vocabulary --test
    python -m hermes_brain_skills.borg.pipeline.vocabulary --lookup CI
    python -m hermes_brain_skills.borg.pipeline.vocabulary --lint FILE
"""
from __future__ import annotations

import argparse
import json
import re
import sys

try:
    from . import invariants as inv
except ImportError:   # run as a plain script
    import invariants as inv

CODES = {
    "ART": "Artifact intake and absorption", "TRUST": "Security, licensing, integrity and sandboxing",
    "DIR": "Role-Skill directory", "FUND": "Fundamental-primitive discovery", "DSC": "Decomposition",
    "DED": "De-duplication", "VAR": "Variations and discrepancies", "TACIT": "Tacit-knowledge and nuance capture",
    "ADV": "Advice audit, including anti-patterns and deceptive Lindy", "DEC": "Decision aids",
    "RAT": "Rationale capture", "SLM": "Small-model transfer testing", "SEM": "Semantic search and routing",
    "UEP": "Under-Explained Pack: high reception, low articulation", "WEB": "Triggered internet research",
    "CONC": "Concurrency and parallelism", "LAT": "Lateral, cross-domain knowledge",
}
# prefix -> (first, last, what it numbers, section)
RANGES = {
    "S": (1, 10, "pipeline stage", "4.1"), "G": (1, 16, "human gate", "4.4"), "LP": (1, 20, "feedback loop", "18"),
    "W": (1, 20, "web trigger", "16.2"), "AP": (1, 36, "advice anti-pattern", "10.4"), "F": (1, 3, "artifact family", "3.1"),
    "L": (0, 3, "catalog view", "6.1"), "R": (0, 9, "elaboration rung", "11.3"), "Gap": (1, 10, "knowledge-gap class", "11.2"),
    "RV": (0, 4, "reversibility class", "12.2"), "SV": (1, 5, "advice-severity class", "10.3"), "C": (1, 2, "concurrency level", "13"),
}
RANGE_CHECKED = ("G", "LP", "AP", "Gap", "RV", "SV")   # my choice: the others collide with everyday names (S3, W3C, L2, R2)
SCHEDULING = {"PAR-SAFE": "Safe to parallelize within tested bounds", "PAR-LOCKED": "Parallelism requires locks, partitions or equivalent controls",
              "SEQ-ONLY": "Run sequentially under current evidence", "UNMEASURED": "Not adequately tested; treat as SEQ-ONLY"}
TERMS = {
    "Skid": "Atomic, reusable L0 primitive with one interface and one success test",
    "Loadout": "Skills, tools, permissions and fan-out limit assigned to a Role",
    "Pack": "Source bundle as received", "Record": "One typed catalog entry", "F1 score": "Harmonic mean of precision and recall; distinct from Artifact Family 1",
}
ACRONYMS = {
    "4C/ID": "Four-Component Instructional Design", "A/B": "Controlled comparison; here, original / null / alternative", "AAR": "After-Action Review",
    "ACTA": "Applied Cognitive Task Analysis", "CTA": "Cognitive Task Analysis", "ADR": "Architecture Decision Record", "API": "Application Programming Interface",
    "CLI": "Command-Line Interface", "AST": "Abstract Syntax Tree", "BDI": "Belief-Desire-Intention", "BM25": "Best Match 25, a keyword-retrieval ranking function",
    "CDM": "Critical Decision Method", "RPD": "Recognition-Primed Decision", "CI": "Confidence Interval", "CoT": "Chain-of-Thought", "DAG": "Directed Acyclic Graph",
    "DIKW": "Data-Information-Knowledge-Wisdom", "DRY": "Don't Repeat Yourself", "SSOT": "Single Source of Truth", "DSM": "Dependency Structure Matrix",
    "DTR": "Direct Transfer Ratio", "ETR": "Elaborated Transfer Ratio", "EASCI": "Experience-Articulation-Structuring-Consolidation-Innovation", "ECE": "Expected Calibration Error",
    "FMEA": "Failure Mode and Effects Analysis", "HITL": "Human-In-The-Loop", "HTN": "Hierarchical Task Network", "I/O": "Input/Output", "JSON": "JavaScript Object Notation",
    "YAML": "YAML Ain't Markup Language", "KCS": "Knowledge-Centered Service", "KG": "Knowledge Graph", "URL": "Uniform Resource Locator", "LLM": "Large Language Model",
    "SLM": "Small Language Model", "LVT": "Lindy Validity Test", "MCDA": "Multi-Criteria Decision Analysis", "MCP": "Model Context Protocol", "MDL": "Minimum Description Length",
    "MECE": "Mutually Exclusive, Collectively Exhaustive", "MRR": "Mean Reciprocal Rank", "nDCG": "normalized Discounted Cumulative Gain", "OODA": "Observe-Orient-Decide-Act",
    "PDCA": "Plan-Do-Check-Act", "PPR": "Personalized PageRank", "PR": "Pull Request", "RAG": "Retrieval-Augmented Generation", "Recall@K": "Share of relevant items found among the top K search results",
    "RRF": "Reciprocal Rank Fusion", "SECI": "Socialization-Externalization-Combination-Internalization", "SemVer": "Semantic Versioning: major.minor.patch",
    "SKOS": "Simple Knowledge Organization System", "SPDX": "Software Package Data Exchange", "SRE": "Site Reliability Engineering",
    "STRIPS": "Stanford Research Institute Problem Solver", "ICS": "Incident Command System", "ID": "Identifier", "JTBD": "Jobs-To-Be-Done",
}
CONFUSABLE = {
    "F1": "Artifact Family 1 here; write the precision-recall metric as 'F1 score'.",
    "CI": "Confidence Interval here. Write 'Continuous Integration' in full.",
    "Trigger": "`activation` field, Trigger kind (hook), or W# web trigger. Qualify which one.",
    "Policy": "`policy` field on a Skill, or a standalone Policy kind.",
    "Golden": "Golden test (behavior oracle), golden variant (verbatim original, R0 baseline) or golden query (search evaluation).",
    "Alternative": "variant-of = coexist; replaces = supersede; alternative-to = choose by context; analogous-to = cross-domain mapping, which must be tested.",
    "Verdict": "Scheduling (PAR-SAFE...), advice (KEEP...) or model (slm-direct...). Prefix with the domain.",
    "Severity": "How harmful advice could be (SV1-SV5).", "Disposition": "What to do about advice (KEEP...QUARANTINE). Independent of severity.",
    "Side effect": "Scheduling class (section 13) or full consequence ledger (section 12).", "Gap#": "Knowledge-gap class; not a Knowledge Graph.",
    "Seed": "Sampling seed for noise, or PageRank seed node for graph search.", "Elaboration": "Knowledge added to help a model.", "Articulation": "How clearly a pack explains itself.",
    "Reception": "Use, stars, forks and retention. Independent of validity.", "Validity": "Correctness. Independent of reception.", "Evidence": "Support for a claim.",
    "Confidence": "Calibrated score used to route work.", "Layer": "L0-L3 catalog view.", "Overlay": "Cross-cutting module.", "Concurrent": "Progress that overlaps.",
    "Parallel": "Work that executes simultaneously.", "Ontology": "Hierarchy plus typed relations, constraints and evidence.", "Taxonomy": "Hierarchy alone.",
    "Skill": "Reusable procedure with an interface (L1).", "Skid": "Atomic primitive (L0).", "Documented": "What a pack or harness says should happen.",
    "Observed": "What a sandbox probe shows happened.", "Pack": "Source bundle as received.", "Record": "Typed catalog entry.",
}
RELATIONS = {"variant-of": ("coexist", False), "replaces": ("supersede", False), "alternative-to": ("choose by context", False), "analogous-to": ("cross-domain mapping", True)}
MODELS = ("Skill tuple", "Behavior is the oracle", "Noise before signal", "Repetition is not evidence", "Chesterton - steelman - test", "Null option",
          "Localize, then elaborate", "One-way / two-way doors", "Finite test envelope", "Analogy is a hypothesis", "Work / Span", "OODA / PDCA")
SKILL_TUPLE = (("M", "Procedure"), ("R", "Resources"), ("C", "Conditions"), ("P", "Policy"), ("T", "Target model"), ("N", "Nuances"), ("X", "Execution"), ("E", "Evidence"), ("D", "Decision card"))
LAYER_NOTE = "L0-L2 describe increasing composition. L3 is the Role/loadout view, not a claim that every Role is larger than every Orchestration. A Role may equip Skills at any layer."

_CODE_TOKEN = re.compile(r"\b(%s)(\d+)\b" % "|".join(sorted(RANGE_CHECKED, key=len, reverse=True)))


def valid_code(token):
    """True if a numbered code is inside its family's range: G1-G16, LP1-LP20, W1-W20,
    AP1-AP36, S1-S10, F1-F3, L0-L3, R0-R9, Gap1-Gap10, RV0-RV4, SV1-SV5, C1-C2."""
    m = re.match(r"^(Gap|LP|AP|RV|SV|[SGWFLRC])(\d+)$", token or "")
    if not m:
        return False
    lo, hi = RANGES[m.group(1)][:2]
    return lo <= int(m.group(2)) <= hi and str(int(m.group(2))) == m.group(2)


def describe_code(token):
    """What a numbered code numbers and where it is defined, or None."""
    if not valid_code(token):
        return None
    prefix = re.match(r"^[A-Za-z]+", token).group(0)
    _, _, what, sect = RANGES[prefix]
    return "%s (section %s)" % (what, sect)


def schedule_verdict(verdict):
    """Resolve a scheduling verdict to how to run. UNMEASURED means SEQ-ONLY."""
    if verdict not in SCHEDULING:
        raise ValueError("not a scheduling verdict: %r" % (verdict,))
    return "SEQ-ONLY" if verdict == "UNMEASURED" else verdict


def relation_rule(kind):
    """What a relation between records means, and whether it must be tested. Only
    analogous-to must be, which is invariant 10."""
    if kind not in RELATIONS:
        raise ValueError("relation must be one of: %s" % ", ".join(RELATIONS))
    meaning, tested = RELATIONS[kind]
    return {"kind": kind, "meaning": meaning, "must_be_tested": tested}


def lookup(term):
    """Everything the vocabulary says about a term: its code or acronym meaning, its
    disambiguation, its numbered-code meaning. An unknown term returns found=False,
    never a guess."""
    out = {"term": term, "found": False}
    for src, key in ((CODES, "code"), (ACRONYMS, "acronym"), (TERMS, "term_def"), (SCHEDULING, "scheduling"), (CONFUSABLE, "confusable")):
        if term in src:
            out[key] = src[term]
            out["found"] = True
    d = describe_code(term)
    if d:
        out["numbered_code"] = d
        out["found"] = True
    return out


def lint_text(text):
    """Wording the digest warns about. A bare CI (not near 'confidence interval'),
    a bare F1 (not 'F1 score' or an artifact family), and a code outside its range
    such as G17 or AP40. Returns line numbers and a reason. Pattern-only, see the
    module note."""
    out = []
    for i, line in enumerate((text or "").split("\n"), 1):
        low = line.lower()
        for m in re.finditer(r"\bCI\b", line):
            if "confidence interval" not in low and "continuous integration" not in low:
                out.append({"line": i, "term": "CI", "why": CONFUSABLE["CI"]})
                break
        for m in re.finditer(r"\bF1\b(?!\s*score)", line):
            if not re.search(r"F1\s*[-\u2013]\s*F3|artifact famil|family", line, re.I):
                out.append({"line": i, "term": "F1", "why": CONFUSABLE["F1"]})
                break
        for m in _CODE_TOKEN.finditer(line):
            if not valid_code(m.group(0)):
                lo, hi = RANGES[m.group(1)][:2]
                out.append({"line": i, "term": m.group(0), "why": "%s runs %s%d to %s%d" % (RANGES[m.group(1)][2], m.group(1), lo, m.group(1), hi)})
    return out


def check_skill_tuple(skill):
    """The Skill tuple has nine components (M, R, C, P, T, N, X, E, D). Each must be
    present and carry one of the five uncertainty states from section 0, so an empty
    component says so rather than hiding."""
    return inv.check_record(skill, [k for k, _ in SKILL_TUPLE])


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
    check("17 project codes, 4 scheduling verdicts, 12 mental models, 9 tuple parts", len(CODES) == 17 and len(SCHEDULING) == 4 and len(MODELS) == 12 and len(SKILL_TUPLE) == 9 and [k for k, _ in SKILL_TUPLE] == list("MRCPTNXED"))
    check("the numbered families match the digest", {k: v[:2] for k, v in RANGES.items()} == {"S": (1, 10), "G": (1, 16), "LP": (1, 20), "W": (1, 20), "AP": (1, 36), "F": (1, 3), "L": (0, 3), "R": (0, 9), "Gap": (1, 10), "RV": (0, 4), "SV": (1, 5), "C": (1, 2)})
    edges = [("G1", True), ("G16", True), ("G17", False), ("G0", False), ("LP20", True), ("LP21", False), ("AP36", True), ("AP37", False), ("S10", True), ("S11", False), ("S0", False),
             ("W20", True), ("W21", False), ("F3", True), ("F4", False), ("L0", True), ("L3", True), ("L4", False), ("R0", True), ("R9", True), ("R10", False), ("Gap10", True), ("Gap11", False),
             ("RV0", True), ("RV4", True), ("RV5", False), ("SV1", True), ("SV5", True), ("SV6", False), ("SV0", False), ("C2", True), ("C3", False), ("G01", False), ("X1", False), ("", False), (None, False)]
    bad = [(t, e) for t, e in edges if valid_code(t) != e]
    check("every range edge is exact, one inside and one outside: %s" % (bad or "ok"), not bad)
    check("a code says what it numbers and where it is defined", describe_code("G3") == "human gate (section 4.4)" and describe_code("AP12") == "advice anti-pattern (section 10.4)"
          and describe_code("RV2") == "reversibility class (section 12.2)" and describe_code("G99") is None)
    check("UNMEASURED means SEQ-ONLY; the others stand; an unknown verdict is refused",
          schedule_verdict("UNMEASURED") == "SEQ-ONLY" and schedule_verdict("PAR-SAFE") == "PAR-SAFE" and schedule_verdict("PAR-LOCKED") == "PAR-LOCKED" and schedule_verdict("SEQ-ONLY") == "SEQ-ONLY"
          and _raises(lambda: schedule_verdict("MAYBE")) and "treat as SEQ-ONLY" in SCHEDULING["UNMEASURED"])
    check("only analogous-to must be tested", [relation_rule(k)["must_be_tested"] for k in RELATIONS] == [False, False, False, True]
          and relation_rule("replaces")["meaning"] == "supersede" and relation_rule("variant-of")["meaning"] == "coexist" and _raises(lambda: relation_rule("same-as")))
    check("lookup finds a code, an acronym, a confusable and a numbered code; an unknown term is not guessed",
          lookup("TRUST")["code"].startswith("Security") and lookup("MRR")["acronym"] == "Mean Reciprocal Rank" and "Continuous Integration" in lookup("CI")["confusable"]
          and lookup("CI")["acronym"] == "Confidence Interval" and lookup("G3")["numbered_code"] == "human gate (section 4.4)" and lookup("PAR-SAFE")["scheduling"].startswith("Safe")
          and lookup("Skid")["term_def"].startswith("Atomic") and lookup("zzz") == {"term": "zzz", "found": False})
    check("the key definitions are the digest's", ACRONYMS["CI"] == "Confidence Interval" and ACRONYMS["DTR"] == "Direct Transfer Ratio" and ACRONYMS["ETR"] == "Elaborated Transfer Ratio" and len(ACRONYMS) == 58
          and CODES["UEP"].startswith("Under-Explained Pack") and "Artifact Family 1" in TERMS["F1 score"])
    check("a bare CI is flagged; one with its meaning written out is not",
          [x["term"] for x in lint_text("Run CI on the branch")] == ["CI"] and lint_text("The 95% CI (confidence interval) is wide") == [] and lint_text("Continuous Integration (CI) passed") == [])
    check("a bare F1 is flagged; F1 score and the artifact family are not",
          [x["term"] for x in lint_text("we measured F1 on the set")] == ["F1"] and lint_text("the F1 score was 0.8") == [] and lint_text("Artifact families F1-F3") == [] and lint_text("F1 is the first artifact family") == [])
    check("a code out of range is flagged, in range is not, and everyday names like S3 and W3C are left alone",
          [x["term"] for x in lint_text("gate G17 and AP40")] == ["G17", "AP40"] and lint_text("gate G16 and AP36 and LP20") == [] and lint_text("store it in S3, per W3C, on L2 cache, via R2") == [] and lint_text("an S11 phone, a W40 engine, an L4 cache, an R10 router, a C3 plane, an F5 tornado") == []
          and [x["term"] for x in lint_text("see Gap11, RV5 and SV6, LP21")] == ["Gap11", "RV5", "SV6", "LP21"])
    check("lint reports the right line number and says what is wrong", lint_text("fine\nfine\nG20")[0]["line"] == 3 and "human gate runs G1 to G16" in lint_text("G20")[0]["why"] and lint_text("") == [] and lint_text(None) == [])
    tup = {k: inv.make_field("known", "x") for k, _ in SKILL_TUPLE}
    check("a skill tuple with all nine parts answered passes, including honest unknowns",
          check_skill_tuple(tup)["ok"] and check_skill_tuple(dict(tup, N=inv.make_field("unknown"), E=inv.make_field("not checked")))["ok"])
    r = check_skill_tuple({k: v for k, v in tup.items() if k != "D"})
    check("a missing part, or a bare value, fails", not r["ok"] and r["problems"][0].startswith("D: missing") and not check_skill_tuple(dict(tup, M="a procedure"))["ok"])
    check("the layer note says L3 is a view, not a bigger layer", "L3 is the Role/loadout view" in LAYER_NOTE and "not a claim" in LAYER_NOTE)
    check("no literal em-dash in this module", "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nvocabulary.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg vocabulary (digest section 1)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--lookup", metavar="TERM")
    p.add_argument("--lint", metavar="FILE", help="flag bare CI / F1 and out-of-range codes in a text file")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.lookup:
        print(json.dumps(lookup(a.lookup), indent=2))
        return 0
    if a.lint:
        hits = lint_text(open(a.lint, encoding="utf-8").read())
        for h in hits:
            print("line %d: %s - %s" % (h["line"], h["term"], h["why"]))
        print("%d finding(s)" % len(hits))
        return 1 if hits else 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
