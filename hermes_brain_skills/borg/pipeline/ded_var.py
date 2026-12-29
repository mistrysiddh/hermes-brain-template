"""Borg DED + VAR: canonicalize without erasing differences (digest section 9, Pass B).

Issue #32. Section 9 covers the 5-level similarity stack (block, exact, lexical/dense,
structural, behavioral, ancestry) and the discrepancy-to-resolution table. This module
holds them as data and adds the checks that follow: which level a comparison is at,
what its candidate signal means, whether two items can be considered duplicates, and
how a discrepancy resolves.

Stdlib only, deterministic, no network. It classifies and suggests; it never auto-merges
and it does not run any comparison itself.

Honest limits:
  - Similarity thresholds (0.92, 0.80) are starting points and must be calibrated per
    model on labeled pairs; this module does not calibrate.
  - Behavioral equivalence (level 4) remains uncertain when tests are weak.
  - Level 2 is "candidate only, never auto-merge" - stated in the digest and repeated
    here.
  - The resolution table suggests outcomes, not decisions: material conflicts remain
    visible and go to G7.

Usage:
    python -m hermes_brain_skills.borg.pipeline.ded_var --test
    python -m hermes_brain_skills.borg.pipeline.ded_var --level 2
    python -m hermes_brain_skills.borg.pipeline.ded_var --discrepancy naming
    python -m hermes_brain_skills.borg.pipeline.ded_var --dedupe-check identical
"""
from __future__ import annotations

import argparse
import sys

# 9.1 -------------------------------------------------------------------------
SIMILARITY_STACK = (
    ("0 Block", "Partition by kind, layer and domain", "-", "Reduced candidate set"),
    ("1 Exact", "Hash or normalized structured equality", "Identical", "Duplicate candidate"),
    ("2 Lexical/dense", "MinHash + embedding similarity",
     "Starting point: ≥0.92 duplicate candidate; 0.80–0.92 variant candidate; <0.80 distinct",
     "Candidate only; never auto-merge"),
    ("3 Structural", "AST, schema, procedure graph or signature comparison", "Same shape and I/O", "Candidate"),
    ("4 Behavioral", "Run each on the same golden tests", "Each passes the other's tests", "Equivalence evidence"),
    ("5 Ancestry", "Fork lineage + similarity cluster", "Shared ancestor", "Count cluster as one source"),
)


def level_for(index):
    """The digest's row for similarity-stack index 0 to 5."""
    if not 0 <= index <= 5:
        raise ValueError("similarity level must be 0 to 5")
    return SIMILARITY_STACK[index]


def dup_verdict(signal):
    """Interpret a level-2 similarity signal: ≥0.92 duplicate candidate,
    0.80–0.92 variant candidate, <0.80 distinct. Always a candidate, never a decision."""
    try:
        s = float(signal)
    except (TypeError, ValueError):
        raise ValueError("similarity signal must be a number")
    if s >= 0.92:
        return "duplicate candidate"
    if s >= 0.80:
        return "variant candidate"
    return "distinct"


def is_auto_merge(level_index):
    """No level permits auto-merge. Level 2 is explicitly never auto-merge."""
    return False


def can_consolidate(level_index, signal=None, tests_mutual_pass=False):
    """Whether consolidation is supported: level 1 identical always; level 4 with mutual
    pass gives equivalence evidence; everything else stays a candidate. Never auto-merge."""
    if level_index == 1:
        return {"ok": True, "why": "exact match - duplicate candidate"}
    if level_index == 4 and tests_mutual_pass:
        return {"ok": True, "why": "mutual golden-test pass - equivalence evidence"}
    return {"ok": False, "why": "candidate only; inspect before consolidating"}


# 9.2 -------------------------------------------------------------------------
DISCREPANCY_RESOLUTION = {
    "naming": ("Alternate label", "add altLabel"),
    "activation/scope": ("Keep both with conditions; parent/child only if justified",
                         "conditions + optional parent/child link"),
    "defaults/thresholds": ("Claim-matched evidence + decision record",
                            "evidence + ADR"),
    "failures/examples": ("Union distinct failures; retain negative examples",
                          "∪ failures; keep negatives"),
    "tacit judgment": ("Dissent log + corroboration + lateral check", "dissent + corroboration + LAT"),
    "model-specific steps": ("`target:` variant + model envelope", "target: + envelope"),
    "ordering/parallel": ("Measure; keep stricter schedule until verified",
                          "measure + stricter until verified"),
    "reversibility": ("Prefer lower reversibility risk; link `alternative-to`",
                      "lower RV + alternative-to link"),
    "advice": ("ADV audit; scope by condition", "ADV → KEEP-SCOPED by condition"),
    "tools/permissions": ("Narrowest passing scope; record variant",
                          "narrowest passing + variant record"),
    "kind packaging": ("One capability, multiple typed entrypoints",
                       "one capability + typed entrypoints"),
    "stated != observed": ("Behavior governs; reverse decision record; pin version",
                           "behavior governs + reverse ADR + pin version"),
}


def resolution_for(discrepancy):
    """The digest's resolution for a discrepancy type. Unknown discrepancies are refused."""
    key = discrepancy.strip().lower()
    if key not in DISCREPANCY_RESOLUTION:
        raise ValueError("unknown discrepancy %r" % (discrepancy,))
    meaning, action = DISCREPANCY_RESOLUTION[key]
    return {"discrepancy": discrepancy, "resolution": meaning, "action": action}


def all_discrepancies():
    return list(DISCREPANCY_RESOLUTION)


def goes_to_g7(discrepancy):
    """Material conflicts remain visible and go to G7; naming/format differences do not."""
    material = {"stated != observed", "tacit judgment", "advice", "defaults/thresholds"}
    return discrepancy.strip().lower() in material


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
    check("6 similarity rows and 12 discrepancy resolutions",
          len(SIMILARITY_STACK) == 6 and len(DISCREPANCY_RESOLUTION) == 12)
    check("each stack row has level, method, signal and output",
          all(len(r) == 4 and all(r) for r in SIMILARITY_STACK)
          and SIMILARITY_STACK[0][0] == "0 Block"
          and SIMILARITY_STACK[5][0] == "5 Ancestry")
    check("level 2 never auto-merge", "never auto-merge" in SIMILARITY_STACK[2][3])
    check("level for index 0 to 5",
          level_for(0)[0] == "0 Block" and level_for(3)[0] == "3 Structural" and level_for(5)[0] == "5 Ancestry")
    check("unknown level refused", _raises(lambda: level_for(6)) and _raises(lambda: level_for(-1)))
    check("dup verdict thresholds",
          dup_verdict(0.95) == "duplicate candidate" and dup_verdict(0.92) == "duplicate candidate"
          and dup_verdict(0.85) == "variant candidate" and dup_verdict(0.80) == "variant candidate"
          and dup_verdict(0.79) == "distinct")
    check("dup verdict: non-number refused", _raises(lambda: dup_verdict("high")))
    check("no level auto-merges", all(not is_auto_merge(i) for i in range(6)))
    check("consolidate: exact always, behavioral with mutual pass",
          can_consolidate(1)["ok"] and can_consolidate(4, tests_mutual_pass=True)["ok"]
          and not can_consolidate(2)["ok"] and not can_consolidate(4, tests_mutual_pass=False)["ok"])
    check("consolidate never auto-merges", "never auto-merge" in can_consolidate(2)["why"]
          or "candidate only" in can_consolidate(2)["why"])
    check("each discrepancy names a resolution and an action",
          all(len(v) == 2 and v[0] and v[1] for v in DISCREPANCY_RESOLUTION.values()))
    r = resolution_for("naming")
    check("naming → alternate label + add altLabel", r["resolution"] == "Alternate label"
          and r["action"] == "add altLabel")
    r = resolution_for("stated != observed")
    check("stated != observed → behavior governs", "Behavior governs" in r["resolution"]
          and "reverse ADR" in r["action"] and "pin version" in r["action"])
    check("unknown discrepancy refused", _raises(lambda: resolution_for("banana")))
    check("G7: material conflicts go to G7",
          goes_to_g7("stated != observed") and goes_to_g7("tacit judgment") and goes_to_g7("advice")
          and not goes_to_g7("naming") and not goes_to_g7("ordering/parallel"))
    check("resolution table covers digest's discrepancy types",
          set(DISCREPANCY_RESOLUTION) == {"naming", "activation/scope", "defaults/thresholds", "failures/examples",
                                          "tacit judgment", "model-specific steps", "ordering/parallel",
                                          "reversibility", "advice", "tools/permissions", "kind packaging",
                                          "stated != observed"})
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nded_var.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg DED + VAR: canonicalize without erasing differences (digest section 9)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--level", metavar="INDEX", type=int, help="show similarity-stack level 0 to 5")
    p.add_argument("--dup", metavar="SIMILARITY", help="classify a level-2 similarity signal (0 to 1)")
    p.add_argument("--discrepancy", metavar="TYPE", help="show the resolution for a discrepancy type")
    p.add_argument("--consolidate", nargs=2, metavar=("LEVEL", "MUTUAL_PASS"), help="can level consolidate? pass true/false")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.level is not None:
        try:
            d = level_for(a.level)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s | signal: %s | output: %s" % d)
        return 0
    if a.dup is not None:
        try:
            print(dup_verdict(a.dup))
        except ValueError as e:
            print("error:", e)
            return 2
        return 0
    if a.discrepancy:
        try:
            d = resolution_for(a.discrepancy)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s → %s (%s)" % (d["discrepancy"], d["resolution"], d["action"]))
        return 0
    if a.consolidate:
        level = int(a.consolidate[0])
        mutual = a.consolidate[1].lower() in ("true", "1", "yes")
        print(can_consolidate(level, tests_mutual_pass=mutual)["why"])
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
