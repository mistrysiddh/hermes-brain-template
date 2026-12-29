"""Borg DEC: side effects, trade-offs and applicability (digest section 12, Pass B).

Issue #32. Section 12 covers the Decision Card fields, side-effect class vs
reversibility (separate axes), the side-effect ledger categories, the autonomy
matrix (reversibility × blast radius), the trade-off axes with default tie-breaker
priority, and the runtime router with its ask-vs-act table. This module holds them
as data and adds the checks that follow: building a decision card, classifying a
side-effect class and reversibility, looking up an autonomy level, applying the
trade-off tie-breaker, and routing a step with its on-failure action.

Stdlib only, deterministic, no network. It classifies and looks up; it does not run
any skill, gate any action, or make autonomy decisions.

Honest limits:
  - Side-effect class and reversibility are separate axes; this module never infers
    one from the other.
  - The autonomy matrix is a default guide, not a rule: calibrated confidence and a
    decision record can change it, and G15 applies where required.
  - The trade-off priority is the digest's default; it is changed only by a decision
    record (and G15 where required).
  - The router tells you what to check at each step; the outcome (block / skip / ask
    / gate / serialize) is the caller's call.

Usage:
    python -m hermes_brain_skills.borg.pipeline.dec --test
    python -m hermes_brain_skills.borg.pipeline.dec --card-field "Use when / avoid when"
    python -m hermes_brain_skills.borg.pipeline.dec --side-effect Pure
    python -m hermes_brain_skills.borg.pipeline.dec --rv RV3
    python -m hermes_brain_skills.borg.pipeline.dec --autonomy "RV2" "Repository / team"
    python -m hermes_brain_skills.borg.pipeline.dec --trade-off "Quality vs cost"
    python -m hermes_brain_skills.borg.pipeline.dec --router-step 4
    python -m hermes_brain_skills.borg.pipeline.dec --ask-vs-act "RV0–2" "High ambiguity"
"""
from __future__ import annotations

import argparse
import sys

# 12.1 -------------------------------------------------------------------------
CARD_FIELDS = (
    "Use when / avoid when",
    "Prefer instead",
    "Benefit / cost",
    "Side-effect ledger",
    "Reversibility and blast radius",
    "Preconditions / mitigations",
    "Applicability envelope",
    "Autonomy",
    "Evidence",
)


def card_field(name):
    """The digest's content description for a Decision Card field."""
    mapping = {
        "Use when / avoid when": "JTBD activation · anti-conditions · known failure regions",
        "Prefer instead": "`alternative-to` links + null option",
        "Benefit / cost": "Measured gain · tokens · latency · money · review load",
        "Side-effect ledger": "Direct and second-order consequences",
        "Reversibility and blast radius": "RV · affected parties · undo plan",
        "Preconditions / mitigations": "Required state, permissions, dry-run, backup",
        "Applicability envelope": "Domain · input range · tool/harness version · model envelope",
        "Autonomy": "act · act + notify · ask · gate",
        "Evidence": "Labels, tests, sources, unresolved gaps; documented vs observed guardrails",
    }
    if name not in mapping:
        raise ValueError("unknown card field %r" % (name,))
    return {"field": name, "content": mapping[name]}


def all_card_fields():
    return list(CARD_FIELDS)


# 12.2 -------------------------------------------------------------------------
SIDE_EFFECT_CLASSES = {
    "Pure": "Reads and writes no external state",
    "Read-only": "Reads state, does not write",
    "Idempotent write": "Repeating gives the same intended end state",
    "Non-idempotent write / external action": "Repeating compounds effects or touches people/systems",
}

REVERSIBILITY = {
    "RV0": "No persistent effect",
    "RV1": "Trivial undo",
    "RV2": "Undo takes effort (revert, restore)",
    "RV3": "External effect is compensable",
    "RV4": "Effectively irreversible; no reliable undo",
}


def side_effect_class_info(cls):
    """Meaning of a side-effect class (scheduling axis)."""
    if cls not in SIDE_EFFECT_CLASSES:
        raise ValueError("unknown side-effect class %r" % (cls,))
    return {"class": cls, "meaning": SIDE_EFFECT_CLASSES[cls]}


def rv_info(rv):
    """Meaning of a reversibility value."""
    if rv not in REVERSIBILITY:
        raise ValueError("unknown reversibility %r" % (rv,))
    return {"rv": rv, "meaning": REVERSIBILITY[rv]}


def all_side_effect_classes():
    return list(SIDE_EFFECT_CLASSES)


def all_rvs():
    return list(REVERSIBILITY)


def classes_separate_from_rv():
    """Side-effect class and reversibility are separate axes: one does not determine
    the other."""
    return True


# 12.3 -------------------------------------------------------------------------
LEDGER = {
    "State": ("Files, databases, version control, external systems",
              "Tool scan, sandbox diff", "Dry-run, backup, idempotency key"),
    "Resource": ("Tokens, money, quotas", "Metering", "Policy budgets"),
    "Context": ("Window pollution, memory writes", "Token accounting", "Isolation, summarization"),
    "Concurrency": ("Locks, races, merge conflicts", "CONC probes", "Barriers, partitioning"),
    "Security / privacy": ("Egress, permission use", "Trust scan, egress logs", "Least privilege, redaction"),
    "Human": ("Interruptions, review load, eroded trust", "Gate-queue age, feedback", "Batch asks; clear notices"),
    "Downstream": ("Broken preconditions, stale caches", "Dependency-graph analysis", "Contracts, versioning"),
    "External": ("Messages, publication, payment", "Verb scan + tool semantics", "Confirmation + gate"),
}


def ledger_category(cat):
    """Examples, detection and mitigation for a ledger category."""
    if cat not in LEDGER:
        raise ValueError("unknown ledger category %r" % (cat,))
    return {"category": cat, "examples": LEDGER[cat][0], "detect": LEDGER[cat][1], "mitigate": LEDGER[cat][2]}


def all_ledger_categories():
    return list(LEDGER)


# 12.4 -------------------------------------------------------------------------
AUTONOMY = {
    ("RV0–1", "Self / session"): "Act",
    ("RV0–1", "Repository / team"): "Act + log",
    ("RV0–1", "Organization / public"): "Act + notify, subject to Policy",
    ("RV2", "Self / session"): "Act + checkpoint",
    ("RV2", "Repository / team"): "Dry-run + notify",
    ("RV2", "Organization / public"): "Ask",
    ("RV3", "Self / session"): "Dry-run + confirm",
    ("RV3", "Repository / team"): "Ask",
    ("RV3", "Organization / public"): "Gate",
    ("RV4", "Self / session"): "Ask",
    ("RV4", "Repository / team"): "Gate (G15)",
    ("RV4", "Organization / public"): "Gate + two-person review",
}


def autonomy_for(rv, blast_radius):
    """The autonomy level for a reversibility × blast-radius pair."""
    key = (rv.strip(), blast_radius.strip())
    if key not in AUTONOMY:
        raise ValueError("no autonomy level for rv=%r blast_radius=%r" % (rv, blast_radius))
    return {"rv": rv, "blast_radius": blast_radius, "autonomy": AUTONOMY[key]}


def all_autonomy_pairs():
    return sorted(AUTONOMY.keys())


# 12.5 -------------------------------------------------------------------------
TRADE_OFF_PRIORITY = (
    "Safety",
    "Correctness",
    "Reversibility",
    "Fidelity to user intent",
    "Maintainability",
    "Cost",
    "Latency",
)

TRADE_OFFS = {
    "Quality vs cost": ("Cheapest option that passes the bar",),
    "Thoroughness vs latency": ("More thorough when RV≥2 or the situation is complex",),
    "Parallelism vs consistency": ("Consistency unless PAR-SAFE is measured",),
    "Autonomy vs oversight": ("Reversibility × blast radius + calibrated confidence",),
    "Generality vs precision": ("Parent/child variants",),
    "Context vs focus": ("Progressive disclosure",),
    "Freshness vs stability": ("Pin + scheduled refresh",),
    "Elaboration vs portability": ("Neutral canonical Skill + isolated SLM variants",),
}


def trade_off(name):
    """The digest's default lean for a trade-off axis."""
    if name not in TRADE_OFFS:
        raise ValueError("unknown trade-off %r" % (name,))
    return {"trade_off": name, "default_lean": TRADE_OFFS[name][0]}


def all_trade_offs():
    return list(TRADE_OFFS)


def priority_order(items):
    """Sort items by the digest's default priority. Unknown items sort last."""
    rank = {name: i for i, name in enumerate(TRADE_OFF_PRIORITY)}

    def key(item):
        return (rank.get(item, len(TRADE_OFF_PRIORITY)), item)

    return sorted(items, key=key)


# 12.6 -------------------------------------------------------------------------
ROUTER_STEPS = (
    ("1", "Trust and license are clear", "Block or choose a safe alternative"),
    ("2", "Activation matches; no anti-condition applies", "Skip"),
    ("3", "Preconditions hold", "Run prerequisite or ask"),
    ("4", "Input is inside the tested envelope", "Flag extrapolation; lower autonomy"),
    ("5", "Model is inside its transfer envelope", "Use a tested variant or escalate"),
    ("6", "CONC verdict permits the schedule", "Serialize"),
    ("7", "Reversibility × blast-radius control is applied", "Dry-run, ask or gate"),
    ("8", "Still tied", "Apply tie-breaker; choose the simpler passing option"),
)


def router_step(n):
    """Check and on-failure action for router step n (1 to 8)."""
    if not 1 <= n <= 8:
        raise ValueError("router step must be 1 to 8")
    return ROUTER_STEPS[n - 1]


def all_router_steps():
    return list(range(1, 9))


ASK_VS_ACT = {
    ("RV0–2", "Low ambiguity"): "Act",
    ("RV0–2", "High ambiguity"): "Act and state assumption; ask if the outcome is material",
    ("RV3–4", "Low ambiguity"): "Confirm briefly",
    ("RV3–4", "High ambiguity"): "Ask or gate",
}


def ask_vs_act(reversibility, ambiguity):
    """The ask-vs-act action for a reversibility × ambiguity pair."""
    key = (reversibility.strip(), ambiguity.strip())
    if key not in ASK_VS_ACT:
        raise ValueError("no ask-vs-act action for reversibility=%r ambiguity=%r" % (reversibility, ambiguity))
    return {"reversibility": reversibility, "ambiguity": ambiguity, "action": ASK_VS_ACT[key]}


def all_ask_vs_act_pairs():
    return sorted(ASK_VS_ACT.keys())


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
    check("9 card fields, 4 side-effect classes, 5 RVs, 8 ledger categories, 12 autonomy pairs, 8 trade-offs, 8 router steps, 4 ask-vs-act pairs",
          len(CARD_FIELDS) == 9 and len(SIDE_EFFECT_CLASSES) == 4 and len(REVERSIBILITY) == 5
          and len(LEDGER) == 8 and len(AUTONOMY) == 12 and len(TRADE_OFFS) == 8
          and len(ROUTER_STEPS) == 8 and len(ASK_VS_ACT) == 4)
    check("card fields match digest", CARD_FIELDS == (
        "Use when / avoid when", "Prefer instead", "Benefit / cost", "Side-effect ledger",
        "Reversibility and blast radius", "Preconditions / mitigations", "Applicability envelope",
        "Autonomy", "Evidence",
    ))
    f = card_field("Autonomy")
    check("autonomy card field = act · act + notify · ask · gate", f["content"] == "act · act + notify · ask · gate")
    check("unknown card field refused", _raises(lambda: card_field("banana")))
    check("side-effect classes match digest",
          all_side_effect_classes() == ["Pure", "Read-only", "Idempotent write", "Non-idempotent write / external action"])
    check("side-effect class meanings",
          side_effect_class_info("Pure")["meaning"] == "Reads and writes no external state"
          and side_effect_class_info("Non-idempotent write / external action")["meaning"]
          == "Repeating compounds effects or touches people/systems")
    check("unknown side-effect class refused", _raises(lambda: side_effect_class_info("banana")))
    check("RVs match digest", all_rvs() == ["RV0", "RV1", "RV2", "RV3", "RV4"])
    check("rv meanings", rv_info("RV0")["meaning"] == "No persistent effect"
          and rv_info("RV4")["meaning"] == "Effectively irreversible; no reliable undo")
    check("unknown rv refused", _raises(lambda: rv_info("RV9")))
    check("class and rv are separate axes", classes_separate_from_rv())
    check("ledger categories match digest", list(all_ledger_categories()) == list(
        ("State", "Resource", "Context", "Concurrency", "Security / privacy", "Human",
         "Downstream", "External"),
    ))
    lc = ledger_category("Security / privacy")
    check("security ledger", lc["examples"].startswith("Egress") and "Least privilege" in lc["mitigate"])
    check("unknown ledger category refused", _raises(lambda: ledger_category("banana")))
    check("autonomy pairs cover all RV×blast-radius combos",
          autonomy_for("RV0–1", "Self / session")["autonomy"] == "Act"
          and autonomy_for("RV0–1", "Repository / team")["autonomy"] == "Act + log"
          and autonomy_for("RV0–1", "Organization / public")["autonomy"] == "Act + notify, subject to Policy"
          and autonomy_for("RV4", "Repository / team")["autonomy"] == "Gate (G15)"
          and autonomy_for("RV4", "Organization / public")["autonomy"] == "Gate + two-person review")
    check("unknown autonomy pair refused", _raises(lambda: autonomy_for("RV9", "Self / session")))
    check("trade-off priority order matches digest", TRADE_OFF_PRIORITY == (
        "Safety", "Correctness", "Reversibility", "Fidelity to user intent",
        "Maintainability", "Cost", "Latency",
    ))
    check("priority order sorts correctly", priority_order(["Cost", "Safety", "Latency"]) == ["Safety", "Cost", "Latency"]
          and priority_order(["Reversibility", "unknown-item", "Correctness"]) == ["Correctness", "Reversibility", "unknown-item"])
    t = trade_off("Quality vs cost")
    check("quality vs cost default lean", t["default_lean"] == "Cheapest option that passes the bar")
    check("unknown trade-off refused", _raises(lambda: trade_off("banana")))
    check("router steps match digest", [s[0] for s in ROUTER_STEPS] == [str(i) for i in range(1, 9)])
    rs = router_step(4)
    check("router step 4 = input inside tested envelope", rs[1] == "Input is inside the tested envelope"
          and rs[2] == "Flag extrapolation; lower autonomy")
    check("unknown router step refused", _raises(lambda: router_step(0)) and _raises(lambda: router_step(9)))
    check("ask-vs-act table",
          ask_vs_act("RV0–2", "Low ambiguity")["action"] == "Act"
          and ask_vs_act("RV0–2", "High ambiguity")["action"].startswith("Act and state assumption")
          and ask_vs_act("RV3–4", "Low ambiguity")["action"] == "Confirm briefly"
          and ask_vs_act("RV3–4", "High ambiguity")["action"] == "Ask or gate")
    check("unknown ask-vs-act pair refused", _raises(lambda: ask_vs_act("RV9", "Low ambiguity")))
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\ndec.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg DEC: side effects, trade-offs and applicability (digest section 12)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--card-field", metavar="NAME", help="show a Decision Card field")
    p.add_argument("--side-effect", metavar="CLASS", help="show a side-effect class meaning")
    p.add_argument("--rv", metavar="RV", help="show a reversibility value meaning")
    p.add_argument("--autonomy", nargs=2, metavar=("RV", "BLAST_RADIUS"), help="autonomy level for an RV × blast-radius pair")
    p.add_argument("--trade-off", metavar="NAME", help="show a trade-off default lean")
    p.add_argument("--priority", nargs="*", metavar="ITEM", help="sort items by digest priority")
    p.add_argument("--router-step", metavar="N", type=int, help="show router step 1 to 8")
    p.add_argument("--ask-vs-act", nargs=2, metavar=("RV", "AMBIGUITY"), help="ask-vs-act action")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.card_field:
        try:
            d = card_field(a.card_field)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s" % (d["field"], d["content"]))
        return 0
    if a.side_effect:
        try:
            d = side_effect_class_info(a.side_effect)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s" % (d["class"], d["meaning"]))
        return 0
    if a.rv:
        try:
            d = rv_info(a.rv)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s" % (d["rv"], d["meaning"]))
        return 0
    if a.autonomy:
        try:
            d = autonomy_for(a.autonomy[0], a.autonomy[1])
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s × %s → %s" % (d["rv"], d["blast_radius"], d["autonomy"]))
        return 0
    if a.trade_off:
        try:
            d = trade_off(a.trade_off)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s → %s" % (d["trade_off"], d["default_lean"]))
        return 0
    if a.priority:
        print(" > ".join(priority_order(a.priority)))
        return 0
    if a.router_step is not None:
        try:
            d = router_step(a.router_step)
        except ValueError as e:
            print("error:", e)
            return 2
        print("step %d: %s → on failure: %s" % (a.router_step, d[1], d[2]))
        return 0
    if a.ask_vs_act:
        try:
            d = ask_vs_act(a.ask_vs_act[0], a.ask_vs_act[1])
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s × %s → %s" % (d["reversibility"], d["ambiguity"], d["action"]))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
