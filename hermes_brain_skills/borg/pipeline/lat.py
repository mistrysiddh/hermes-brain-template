"""Borg LAT: lateral knowledge (digest section 15, Pass B).

Issue #32. Section 15 covers the lateral knowledge protocol (5 steps: detect, map,
bound, test, promote), its uses, and a starter analogy library of 12 source-domain
practices mapped to agent-skill counterparts, each with a known limit. This module
holds them as data and adds the checks that follow: stepping through the protocol,
describing an analogy, and classifying whether an analogy has been promoted.

Stdlib only, deterministic, no network. It classifies and looks up; it does not run
any analogy test, promote anything, or decide transfer.

Honest limits:
  - The protocol lists steps, not an algorithm; mapping and bounding are the
    caller's judgment.
  - The analogy library states "hypotheses, not facts"; a mapped counterpart is a
    candidate to test, not a proven equivalence.
  - Promotion keeps domain variants; this module records the state but does not
    perform promotion.

Usage:
    python -m hermes_brain_skills.borg.pipeline.lat --test
    python -m hermes_brain_skills.borg.pipeline.lat --protocol-step 3
    python -m hermes_brain_skills.borg.pipeline.lat --analogy "Aviation pre-flight checklist"
    python -m hermes_brain_skills.borg.pipeline.lat --uses
"""
from __future__ import annotations

import argparse
import sys

# 15.1 -------------------------------------------------------------------------
PROTOCOL = (
    ("1. Detect", "Match inputs, outputs, invariants and failure modes across domains, not wording", "Candidate"),
    ("2. Map", "Entity ↔ entity; failure ↔ failure; threshold and unit ↔ threshold and unit", "Mapping on `analogous-to` edge"),
    ("3. Bound", "State where transfer breaks: cost, latency, law, failure asymmetry, reversibility", "Limits"),
    ("4. Test", "Target-domain golden tests + null", "Verified or rejected"),
    ("5. Promote", "Share the L0 skid but retain domain variants", "Canonical + variants; failed analogies remain negative results"),
)


def protocol_step(n):
    """The digest's step n (1 to 5) of the lateral knowledge protocol."""
    if not 1 <= n <= 5:
        raise ValueError("protocol step must be 1 to 5")
    return PROTOCOL[n - 1]


def all_protocol_steps():
    return list(range(1, 6))


def protocol_uses():
    """The digest's uses for lateral knowledge."""
    return (
        "borrow cues for tacit capture",
        "find advice alternatives",
        "reframe small-model explanations",
        "expand search beyond shared vocabulary",
    )


# 15.2 -------------------------------------------------------------------------
ANALOGIES = {
    "Aviation pre-flight checklist": ("Preconditions checklist", "Good for stable procedures, not novel diagnosis"),
    "Electrical circuit breaker": ("Bounded retries + trip + escalate", "Thresholds do not transfer"),
    "Emergency triage": ("Severity-first work routing", "Severity scales differ"),
    "Accounting reversing entries": ("Compensating action", "External effects may be irreversible"),
    "Differential diagnosis": ("Gap localization; explain-then-verify", "Test costs and available evidence differ"),
    "Two-person rule": ("RV4 gates", "Human fatigue and rubber-stamping"),
    "Andon cord": ("Any agent may halt on anomaly", "Cost of halting must be bounded"),
    "Incident command roles": ("Orchestration Roles and blast containment", "Agent Roles are cheap to spawn"),
    "Mise en place": ("Gather context before acting", "Over-gathering wastes context"),
    "Canary release": ("Staged rollout of Skill variants", "Low traffic yields weak evidence"),
    "Peer review": ("Judge panel + critic", "Models can share biases"),
    "Industrial interlock testing": ("Verify a hook really blocks", "Re-test each harness version"),
}


def analogy_info(name):
    """The digest's counterpart and known limit for a starter analogy."""
    if name not in ANALOGIES:
        raise ValueError("unknown analogy %r" % (name,))
    return {"analogy": name, "counterpart": ANALOGIES[name][0], "known_limit": ANALOGIES[name][1]}


def all_analogies():
    return list(ANALOGIES)


def analogy_limit_known(name):
    """Whether the analogy carries a stated known limit (all do in the digest)."""
    return name in ANALOGIES and bool(ANALOGIES[name][1])


# Promotion state tracked locally, not persisted by this module.
PROMOTED = {}


def promote(analogy, canonical_id, variant_ids):
    """Record an analogy as promoted: share the L0 skid, retain domain variants.
    Returns the promotion record. Failed analogies remain negative results, not
    promotions."""
    if analogy not in ANALOGIES:
        raise ValueError("unknown analogy %r" % (analogy,))
    PROMOTED[analogy] = {
        "analogy": analogy,
        "canonical_id": canonical_id,
        "variant_ids": list(variant_ids),
        "status": "promoted",
    }
    return PROMOTED[analogy]


def is_promoted(analogy):
    """Whether an analogy has been promoted (in this module's memory only)."""
    return PROMOTED.get(analogy, {}).get("status") == "promoted"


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
    check("5 protocol steps, 4 uses, 12 analogies",
          len(PROTOCOL) == 5 and len(protocol_uses()) == 4 and len(ANALOGIES) == 12)
    check("each protocol step has step, method and record", all(len(p) == 3 and all(p) for p in PROTOCOL))
    check("step 1 = Detect / match inputs outputs invariants / Candidate",
          PROTOCOL[0][0] == "1. Detect" and "inputs, outputs, invariants and failure modes" in PROTOCOL[0][1])
    check("step 5 = Promote / share L0 skid retain variants / canonical + variants",
          PROTOCOL[4][0] == "5. Promote" and "Share the L0 skid" in PROTOCOL[4][1])
    check("unknown protocol step refused", _raises(lambda: protocol_step(0)) and _raises(lambda: protocol_step(6)))
    check("protocol uses match digest",
          list(protocol_uses()) == ["borrow cues for tacit capture", "find advice alternatives",
                                    "reframe small-model explanations", "expand search beyond shared vocabulary"])
    check("each analogy has counterpart and known limit",
          all(len(v) == 2 and v[0] and v[1] for v in ANALOGIES.values()))
    a = analogy_info("Aviation pre-flight checklist")
    check("aviation checklist = preconditions checklist / stable procedures not novel diagnosis",
          a["counterpart"] == "Preconditions checklist"
          and "stable procedures" in a["known_limit"])
    a = analogy_info("Industrial interlock testing")
    check("industrial interlock = verify a hook blocks / re-test each harness version",
          a["counterpart"] == "Verify a hook really blocks"
          and "Re-test each harness version" in a["known_limit"])
    check("unknown analogy refused", _raises(lambda: analogy_info("banana")))
    check("12 analogies match digest", all_analogies() == [
        "Aviation pre-flight checklist", "Electrical circuit breaker", "Emergency triage",
        "Accounting reversing entries", "Differential diagnosis", "Two-person rule",
        "Andon cord", "Incident command roles", "Mise en place", "Canary release",
        "Peer review", "Industrial interlock testing",
    ])
    check("every analogy has a known limit", all(analogy_limit_known(n) for n in all_analogies()))
    check("promote records canonical and variants",
          promote("Andon cord", "halt:agent", ["halt:agent:legacy"])["status"] == "promoted"
          and promote("Andon cord", "halt:agent", ["halt:agent:legacy"])["canonical_id"] == "halt:agent")
    check("is_promoted reflects promotion", is_promoted("Andon cord")
          and not is_promoted("Canary release"))
    check("promote unknown analogy refused", _raises(lambda: promote("banana", "x", [])))
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nlat.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg LAT: lateral knowledge (digest section 15)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--protocol-step", metavar="N", type=int, help="show protocol step 1 to 5")
    p.add_argument("--uses", action="store_true", help="print the protocol uses")
    p.add_argument("--analogy", metavar="NAME", help="show an analogy's counterpart and known limit")
    p.add_argument("--promote", nargs=3, metavar=("ANALOGY", "CANONICAL_ID", "VARIANT_IDS"),
                   help="promote an analogy: variant ids are comma-separated")
    p.add_argument("--is-promoted", metavar="NAME", help="check if an analogy is promoted")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.protocol_step is not None:
        try:
            print(protocol_step(a.protocol_step))
        except ValueError as e:
            print("error:", e)
            return 2
        return 0
    if a.uses:
        for u in protocol_uses():
            print("- %s" % u)
        return 0
    if a.analogy:
        try:
            d = analogy_info(a.analogy)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s → %s | limit: %s" % (d["analogy"], d["counterpart"], d["known_limit"]))
        return 0
    if a.promote:
        analogy, canonical, variants = a.promote
        variant_list = [v.strip() for v in variants.split(",") if v.strip()]
        try:
            d = promote(analogy, canonical, variant_list)
        except ValueError as e:
            print("error:", e)
            return 2
        print("promoted %s → canonical %s, variants %s" % (d["analogy"], d["canonical_id"], d["variant_ids"]))
        return 0
    if a.is_promoted is not None:
        print("yes" if is_promoted(a.is_promoted) else "no")
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
