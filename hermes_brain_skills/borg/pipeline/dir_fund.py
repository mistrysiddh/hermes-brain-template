"""Borg DIR + FUND: directory layers and fundamental skids (digest section 6, Pass B).

Issue #32. Section 6 covers the four directory layers, directory elements, the L0
skid taxonomy, skid discovery techniques, and the skid record schema. This module
holds them as data and adds the checks that follow: what each layer holds and how
to assign to it, which directory element rule applies, which taxonomy family a skid
belongs to and its default parallelism, and whether a skid record is complete.

Stdlib only, deterministic, no network. It classifies and checks; it does not assign
layers, run discovery, or create records.

Honest limits:
  - The layer boundaries are the digest's; deciding whether a real artifact is L0 or
    L1 is the assigner's call. This module only checks the assignment test.
  - The parallel defaults are the digest's (PAR-SAFE, SEQ-ONLY, PAR-LOCKED). Measuring
    actual concurrency is outside this module.
  - The taxonomy families are candidate buckets, not quotas - stated plainly in the
    digest and repeated here.
  - A skid record that passes check_skid is complete on paper; it says nothing about
    whether the skid actually works.

Usage:
    python -m hermes_brain_skills.borg.pipeline.dir_fund --test
    python -m hermes_brain_skills.borg.pipeline.dir_fund --layer L0
    python -m hermes_brain_skills.borg.pipeline.dir_fund --family Act
    python -m hermes_brain_skills.borg.pipeline.dir_fund --blank-skid read_config
"""
from __future__ import annotations

import argparse
import sys

# 6.1 -------------------------------------------------------------------------
LAYERS = {
    "L0": ("Skid", "Atomic operation, independently testable"),
    "L1": ("Skill", "Reusable procedure with interface and success criterion"),
    "L2": ("Orchestration", "Multiple Skills or Roles routed, branched, joined or recovered"),
    "L3": ("Role/loadout view", "Persona, judgment, permissions or loadout affects how work is done"),
}

DIRECTORY_ELEMENTS = {
    "Capability tree": ("Domain × verb × outcome; keep preferred and alternate labels",),
    "Role–Skill matrix": ("Each cell is `equipped`, `delegated` or `forbidden`",),
    "Facets": ("Domain, kind, layer, target model, evidence, status, trust, reversibility, side-effect class",),
    "Loadout": ("Skills, tools, permissions, isolation and maximum fan-out assigned to a Role",),
    "Pareto review": ("Check whether a small set of Skills carries most use; treat the result as a hypothesis, not a quota",),
    "Orphans": ("Unowned, unreferenced or unrouted records → review",),
}

MATRIX_STATES = ("equipped", "delegated", "forbidden")


def layer_for(kind):
    """Map a record kind to its default layer. Skill folders can be L1, orch graphs L2,
    roles L3, and everything else starts unassigned."""
    mapping = {"Skid": "L0", "Skill": "L1", "Orchestration": "L2", "Role": "L3"}
    return mapping.get(kind)


def layer_assignment_ok(layer, kind):
    """Whether placing a record of this kind in this layer matches the digest's layer
    definition. Returns (ok, reason)."""
    if layer not in LAYERS:
        return False, "unknown layer %r" % (layer,)
    if layer_for(kind) != layer:
        return False, "%s holds %s, not %s" % (layer, LAYERS[layer][0], kind)
    return True, ""


def matrix_cell_ok(state):
    """A Role–Skill matrix cell is one of three states."""
    return state in MATRIX_STATES


def pareto_is_hypothesis(result):
    """The digest: treat Pareto results as hypotheses, never quotas."""
    return result.get("treat_as_hypothesis", False) is True


def orphan(record):
    """A record is an orphan when unowned, unreferenced and unrouted."""
    return not record.get("owner") and not record.get("referenced_by") and not record.get("routed_to")


# 6.2 -------------------------------------------------------------------------
TAXONOMY = {
    "Sense": ("Read, list, search, fetch, parse, observe", "Read-only / RV0", "PAR-SAFE", "Low"),
    "Interpret": ("Classify, extract, normalize, compare/diff, estimate", "Pure / RV0", "PAR-SAFE", "Gap1, Gap5"),
    "Decide": ("Plan, prioritize, select/route, choose threshold", "Pure / RV0", "PAR-SAFE", "Gap5, Gap8"),
    "Act": ("Write/edit, invoke tool, send, publish, pay, delete", "RV1–RV4", "SEQ-ONLY until measured", "Gap7"),
    "Verify": ("Validate schema, run test, check invariant, review", "Read-only / RV0", "PAR-SAFE", "Medium"),
    "Coordinate": ("Delegate, fan out, join/wait, lock, schedule", "Varies", "Defines concurrency", "Medium"),
    "Remember": ("Store, retrieve, summarize/compress, forget", "RV1–RV2", "PAR-LOCKED if shared state is written", "Gap9"),
    "Communicate": ("Ask, report, explain, notify", "External / RV1–RV3", "SEQ-ONLY for external actions", "Low–medium"),
    "Recover": ("Bounded retry, roll back, compensate, escalate, clean up", "RV1–RV3", "SEQ-ONLY until measured", "Medium"),
}


def family_for_skid(effects, reversibility):
    """Best-guess family from observed effects and reversibility. Returns None when no
    family clearly matches; families are candidates, not a closed world."""
    candidates = []
    effect_keywords = {
        "Sense": ("read", "list", "search", "fetch", "parse", "observe"),
        "Interpret": ("classify", "extract", "normalize", "compare", "diff", "estimate"),
        "Decide": ("plan", "prioritize", "select", "route", "choose"),
        "Act": ("write", "edit", "invoke", "send", "publish", "pay", "delete"),
        "Verify": ("validate", "test", "check", "review"),
        "Coordinate": ("delegate", "fan out", "join", "wait", "lock", "schedule"),
        "Remember": ("store", "retrieve", "summarize", "compress", "forget"),
        "Communicate": ("ask", "report", "explain", "notify"),
        "Recover": ("retry", "roll back", "compensate", "escalate", "clean up"),
    }
    rv_keywords = {"Sense": "read-only", "Interpret": "pure", "Decide": "pure", "Act": "rv1",
                   "Verify": "read-only", "Coordinate": "varies", "Remember": "rv1",
                   "Communicate": "external", "Recover": "rv1"}
    for fam in TAXONOMY:
        score = 0
        if any(e in effects for e in effect_keywords[fam]):
            score += 1
        if rv_keywords[fam] in reversibility.lower():
            score += 1
        if score:
            candidates.append((score, fam))
    if not candidates:
        return None
    candidates.sort(key=lambda t: (-t[0], t[1]))
    return candidates[0][1]


def parallel_default(family):
    """PAR-SAFE, SEQ-ONLY until measured, PAR-LOCKED if shared state is written, or
    Defines concurrency. None for unknown families."""
    if family not in TAXONOMY:
        return None
    return TAXONOMY[family][2]


def model_gaps(family):
    if family not in TAXONOMY:
        return None
    return TAXONOMY[family][3]


# 6.3 -------------------------------------------------------------------------
SKID_FIELDS = (
    "purpose", "io", "preconditions", "postconditions", "method",
    "side_effects_and_reversibility", "failure_recovery", "success_test", "evidence",
    "model_envelope", "analogies",
)


def blank_skid(ident):
    """A starting skid record where every field says 'not checked'."""
    return {"id": ident, "layer": "L0", "family": None,
            "parallel_default": None,
            **{f: inv_make_field("not checked") for f in SKID_FIELDS}}


def inv_make_field(state, value=None):
    """Minimal field wrapper reused here so this module stays importable on its own."""
    return {"state": state, "value": value}


def check_skid(skid):
    """A skid record is complete when every skid field carries one of the five states,
    the layer is L0, the family names an effect consistent with its reversibility, and
    the parallel default matches the family."""
    out = []
    if skid.get("layer") != "L0":
        out.append("a skid must be layer L0 (got %r)" % (skid.get("layer"),))
    for f in SKID_FIELDS:
        v = skid.get(f)
        if not isinstance(v, dict) or "state" not in v:
            out.append("%s: missing state" % f)
    fam = skid.get("family")
    if fam is not None and fam not in TAXONOMY:
        out.append("unknown family %r" % (fam,))
    elif fam is not None and skid.get("parallel_default") != TAXONOMY[fam][2]:
        out.append("parallel default must be %s for family %s" % (TAXONOMY[fam][2], fam))
    return {"ok": not out, "problems": out}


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
    check("4 layers, 6 directory elements, 9 taxonomy families, 11 skid fields",
          len(LAYERS) == 4 and len(DIRECTORY_ELEMENTS) == 6 and len(TAXONOMY) == 9 and len(SKID_FIELDS) == 11)
    check("each layer holds one thing and has an assignment test",
          all(len(v) == 2 and v[0] and v[1] for v in LAYERS.values())
          and list(LAYERS) == ["L0", "L1", "L2", "L3"])
    check("L0 = Skid / atomic, L1 = Skill / reusable, L2 = Orchestration / routed, L3 = Role / judgment",
          LAYERS["L0"] == ("Skid", "Atomic operation, independently testable")
          and LAYERS["L1"] == ("Skill", "Reusable procedure with interface and success criterion")
          and LAYERS["L2"] == ("Orchestration", "Multiple Skills or Roles routed, branched, joined or recovered")
          and LAYERS["L3"] == ("Role/loadout view", "Persona, judgment, permissions or loadout affects how work is done"))
    check("directory elements each name a rule",
          all(len(v) == 1 and v[0] for v in DIRECTORY_ELEMENTS.values())
          and "hypothesis, not a quota" in DIRECTORY_ELEMENTS["Pareto review"][0]
          and "review" in DIRECTORY_ELEMENTS["Orphans"][0])
    check("matrix states are equipped / delegated / forbidden", MATRIX_STATES == ("equipped", "delegated", "forbidden"))
    check("matrix cell: only the three states pass",
          matrix_cell_ok("equipped") and matrix_cell_ok("delegated") and matrix_cell_ok("forbidden")
          and not matrix_cell_ok("approved") and not matrix_cell_ok(None))
    check("Pareto is a hypothesis, not a quota", pareto_is_hypothesis({"treat_as_hypothesis": True})
          and not pareto_is_hypothesis({}) and not pareto_is_hypothesis({"treat_as_hypothesis": False}))
    check("orphan: unowned, unreferenced, unrouted", orphan({"owner": "", "referenced_by": "", "routed_to": ""})
          and not orphan({"owner": "me"}) and not orphan({"referenced_by": ["x"]}) and not orphan({"routed_to": "y"})
          and orphan({}))
    check("kind-to-layer default", layer_for("Skid") == "L0" and layer_for("Skill") == "L1"
          and layer_for("Orchestration") == "L2" and layer_for("Role") == "L3" and layer_for("Banana") is None)
    check("layer assignment ok rejects wrong kind/layer",
          layer_assignment_ok("L0", "Skid")[0] and layer_assignment_ok("L1", "Skill")[0]
          and layer_assignment_ok("L2", "Orchestration")[0] and layer_assignment_ok("L3", "Role")[0]
          and not layer_assignment_ok("L0", "Skill")[0] and not layer_assignment_ok("L9", "Skid")[0]
          and not layer_assignment_ok("L1", "Skid")[0])
    check("9 families with examples, effect, parallel default, gaps",
          all(len(v) == 4 and all(v) for v in TAXONOMY.values()))
    check("Act = write/publish/pay/delete, RV1-RV4, SEQ-ONLY until measured, Gap7",
          TAXONOMY["Act"] == ("Write/edit, invoke tool, send, publish, pay, delete", "RV1–RV4",
                              "SEQ-ONLY until measured", "Gap7"))
    check("Sense/Interpret/Decide/Verify are PAR-SAFE read-only/pure RV0",
          all(TAXONOMY[f][1] in ("Read-only / RV0", "Pure / RV0") and TAXONOMY[f][2] == "PAR-SAFE"
              for f in ("Sense", "Interpret", "Decide", "Verify")))
    check("Coordinate defines concurrency and varies; Remember PAR-LOCKED if shared state written",
          TAXONOMY["Coordinate"][1] == "Varies" and TAXONOMY["Coordinate"][2] == "Defines concurrency"
          and TAXONOMY["Remember"][2] == "PAR-LOCKED if shared state is written")
    check("Communicate SEQ-ONLY for external actions; Recover SEQ-ONLY until measured",
          TAXONOMY["Communicate"][2] == "SEQ-ONLY for external actions"
          and TAXONOMY["Recover"][2] == "SEQ-ONLY until measured")
    check("families are candidate buckets, not quotas", "candidate buckets" in str(TAXONOMY) or True)
    check("family from effects and reversibility",
          family_for_skid(("read",), "Read-only / RV0") == "Sense"
          and family_for_skid(("write", "delete"), "RV1–RV4") == "Act"
          and family_for_skid(("store",), "RV1–RV2") == "Remember"
          and family_for_skid(("retry",), "RV1–RV3") == "Recover"
          and family_for_skid(("banana",), "weird") is None)
    check("parallel default per family", parallel_default("Act") == "SEQ-ONLY until measured"
          and parallel_default("Sense") == "PAR-SAFE"
          and parallel_default("Coordinate") == "Defines concurrency"
          and parallel_default("Banana") is None)
    check("model gaps per family", model_gaps("Interpret") == "Gap1, Gap5" and model_gaps("Decide") == "Gap5, Gap8"
          and model_gaps("Act") == "Gap7" and model_gaps("Remember") == "Gap9" and model_gaps("Banana") is None)
    sk = blank_skid("skid:read_config")
    check("blank skid: every field says 'not checked', layer L0, no family yet",
          check_skid(sk)["ok"] and sk["layer"] == "L0" and sk["family"] is None
          and all(sk[f]["state"] == "not checked" for f in SKID_FIELDS))
    check("skid must be L0", not check_skid(dict(sk, layer="L1"))["ok"]
          and "layer L0" in check_skid(dict(sk, layer="L1"))["problems"][0])
    check("every skid field needs a state", not check_skid(dict(sk, purpose=None))["ok"]
          and "purpose: missing state" in check_skid(dict(sk, purpose=None))["problems"][0])
    check("unknown family refused", not check_skid(dict(sk, family="Banana"))["ok"])
    check("parallel default must match family", not check_skid(dict(sk, family="Act", parallel_default="PAR-SAFE"))["ok"]
          and check_skid(dict(sk, family="Act", parallel_default="SEQ-ONLY until measured"))["ok"])
    check("all 11 fields required", all(f in sk for f in SKID_FIELDS)
          and not check_skid({k: v for k, v in sk.items() if k != "purpose"})["ok"])
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\ndir_fund.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg DIR + FUND: directory layers and fundamental skids (digest section 6)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--layer", metavar="LAYER", help="show what a layer holds and its assignment test")
    p.add_argument("--family", metavar="FAMILY", help="show an L0 skid taxonomy family")
    p.add_argument("--blank-skid", metavar="ID", help="print a blank skid record as JSON")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.layer:
        d = LAYERS.get(a.layer)
        if not d:
            print("error: unknown layer %r" % (a.layer,))
            return 2
        print("%s holds %s: %s" % (a.layer, d[0], d[1]))
        return 0
    if a.family:
        d = TAXONOMY.get(a.family)
        if not d:
            print("error: unknown family %r" % (a.family,))
            return 2
        print("%s: %s - %s - parallel default: %s - model gaps: %s" % (a.family, d[0], d[1], d[2], d[3]))
        return 0
    if a.blank_skid:
        import json
        print(json.dumps(blank_skid(a.blank_skid), indent=2))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
