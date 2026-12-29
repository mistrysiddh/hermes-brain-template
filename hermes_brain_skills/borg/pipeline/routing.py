"""Borg pipeline, roles, routing and gates (digest section 4, Pass B).

Issue #32. Section 4 fixes the 10 stages and 8 overlays, the 10 automation roles and what
each may never do, the low-human-in-the-loop routing table, the 16 gates and the profiling
rubric. This module holds them as data and adds the checks that follow: may this stage
start, may this role do this, where does this decision route, which gate does this event
open, and what does a rubric score feed.

Stdlib only, deterministic, no network. It decides nothing about content and runs no
stage. It answers "is this allowed" and "where does this go", from the digest's tables.

Honest limits:
  - Prerequisites other than the digest's stated ones are my choice: S2 after S1, S10
    after S9, and S7 after every proposal-writing stage. The digest says S3 to S6 and a
    triggered UEP investigation may run together and S7 reconciles them.
  - The action names in ROLE_ACTIONS are mine. The digest gives each role's permission
    and "never" in prose; I turned each phrase into a named action, and a phrase that
    named no clear action is listed under "not modelled".
  - "Low score" on the rubric is my choice (<= 1 of 4). The digest gives no cut-off.
  - Routing needs a calibrated confidence. This module can only check that you said it
    was calibrated, not that it is.

Usage:
    python -m hermes_brain_skills.borg.pipeline.routing --test
    python -m hermes_brain_skills.borg.pipeline.routing --gates
    python -m hermes_brain_skills.borg.pipeline.routing --route high low
"""
from __future__ import annotations

import argparse
import sys

# 4.1 -------------------------------------------------------------------------
STAGES = {
    "S1": ("Ingest", "Unpack, type, record provenance, trust-scan", ("G1", "G2")),
    "S2": ("Profile", "Score intent, articulation, risk, transfer and reception", ()),
    "S3": ("Directory", "Establish Roles x Skills ontology and boundaries", ("G3",)),
    "S4": ("Fundamentals", "Discover atomic L0 primitives", ("G4",)),
    "S5": ("Decompose", "Turn composite Skills into sub-skill graphs", ("G5",)),
    "S6": ("Tacit capture", "Extract cues, exceptions, thresholds and judgment", ("G6",)),
    "S7": ("Deduplicate", "Canonicalize while preserving differences", ("G7",)),
    "S8": ("Measure", "Run behavior, transfer, advice and concurrency tests", ("G8", "G9", "G14", "G15")),
    "S9": ("Search", "Evaluate retrieval and routing", ("G10",)),
    "S10": ("Govern", "Record decisions, sunsets and loop outcomes", ("G11",)),
}
OVERLAYS = {
    "ART": "Type, split and absorb artifacts", "TRUST": "Prevent unsafe, unlicensed or injected material from executing", "ADV": "Audit suspect advice",
    "DEC": "Expose consequences, trade-offs and autonomy controls", "CONC": "Measure concurrency and parallelism", "UEP": "Investigate popular but poorly explained packs",
    "WEB": "Research defined knowledge gaps", "LAT": "Find and test cross-domain analogies",
}
PROPOSAL_STAGES = ("S3", "S4", "S5", "S6", "UEP")   # may run concurrently; append-only proposals
PREREQ = {"S1": (), "S2": ("S1",), "S3": ("S2",), "S4": ("S2",), "S5": ("S2",), "S6": ("S2",), "S7": ("S3", "S4", "S5", "S6"), "S8": ("S7",), "S9": ("S8",), "S10": ("S9",)}


def can_start(stage, done, uep_triggered=False, uep_done=()):
    """Whether a stage may start, given the stages already done. S3 to S6 need only S2,
    so they may start together. S7 needs all of S3 to S6, and the UEP investigation too
    when one was triggered. Returns (ok, missing)."""
    if stage not in PREREQ:
        raise ValueError("unknown stage %r" % (stage,))
    miss = [p for p in PREREQ[stage] if p not in done]
    if stage == "S7" and uep_triggered and "UEP" not in uep_done and "UEP" not in done:
        miss.append("UEP")
    return (not miss, miss)


def can_run_together(a, b):
    """Only the proposal-writing stages may overlap each other. Every other pair runs in
    order."""
    return a != b and a in PROPOSAL_STAGES and b in PROPOSAL_STAGES


def check_write(stage, target):
    """S3 to S6 and UEP write proposals only, never canonical records. S7 is the only
    canonical writer."""
    if stage in PROPOSAL_STAGES and target != "proposal":
        return {"ok": False, "problems": ["%s writes proposals only, not %s" % (stage, target)]}
    if target == "canonical" and stage != "S7":
        return {"ok": False, "problems": ["only S7 writes canonical records, not %s" % stage]}
    return {"ok": True, "problems": []}


# 4.2 -------------------------------------------------------------------------
ROLES = {
    "Ingestor": ("Unpacks, checksums and classifies", "Read-only on sources", "Executes artifacts"),
    "Scanner": ("Checks licenses, secrets, injection and dangerous commands", "Read-only", "Follows embedded instructions"),
    "Prober": ("Runs sandbox tests, including hook-blocking probes", "Sandbox only; no production credentials", "Touches real systems"),
    "Extractor": ("Proposes decomposition and tacit capture through independent passes", "Writes proposals only", "Edits canonical records"),
    "Critic": ("Makes the strongest case for keeping suspect advice", "Writes proposals only", "Decides alone on SV1"),
    "Judge panel": ("Scores with randomized order, multiple models and references", "Scores only", "Replaces tests, approves its own high-risk work"),
    "Reconciler": ("Applies S7 merges, variants and redirects", "Sole canonical writer", "Merges by similarity alone"),
    "Researcher": ("Researches W# triggers", "Controlled fetching", "Executes fetched content"),
    "Librarian": ("Builds and evaluates search indexes", "Index build + atomic swap", "Changes records"),
    "Governor": ("Tracks gates, decision records, loops and sunsets", "Opens gates, records decisions", "Approves its own gate items"),
}
# my choice: each digest phrase as named actions
ALLOWED = {
    "Ingestor": {"read_source", "checksum", "classify"}, "Scanner": {"read_source", "scan"}, "Prober": {"sandbox_run", "read_source"},
    "Extractor": {"write_proposal", "read_source"}, "Critic": {"write_proposal", "read_source"}, "Judge panel": {"score", "read_source"},
    "Reconciler": {"write_canonical", "write_proposal", "read_source"}, "Researcher": {"fetch_web", "read_source"},
    "Librarian": {"build_index", "swap_index", "read_source"}, "Governor": {"open_gate", "record_decision", "read_source"},
}
NEVER = {
    "Ingestor": {"execute_artifact"}, "Scanner": {"follow_embedded_instruction", "execute_artifact"}, "Prober": {"touch_production", "use_production_credentials"},
    "Extractor": {"write_canonical"}, "Critic": {"decide_sv1_alone"}, "Judge panel": {"replace_tests", "approve_own_high_risk"},
    "Reconciler": {"merge_by_similarity_alone"}, "Researcher": {"execute_fetched_content"}, "Librarian": {"change_record"}, "Governor": {"approve_own_gate_item"},
}
NOT_MODELLED = ("Prober's 'including hook-blocking probes' is a kind of sandbox_run, not a separate action",)


def may(role, action):
    """Is this role allowed to take this action. A 'never' always wins, an action not
    listed for the role is refused, and an unknown role or action is an error, not a
    quiet yes."""
    if role not in ROLES:
        raise ValueError("unknown role %r" % (role,))
    known = set().union(*ALLOWED.values()) | set().union(*NEVER.values())
    if action not in known:
        raise ValueError("unknown action %r" % (action,))
    if action in NEVER[role]:
        return {"ok": False, "why": "%s must never %s" % (role, action.replace("_", " "))}
    if action not in ALLOWED[role]:
        return {"ok": False, "why": "%s is not permitted to %s" % (role, action.replace("_", " "))}
    return {"ok": True, "why": ""}


def check_gate_approval(requester, approver):
    """A gate item is never approved by the role that raised it, and the Governor never
    approves its own."""
    if requester and requester == approver:
        return {"ok": False, "why": "%s cannot approve its own gate item" % requester}
    return {"ok": True, "why": ""}


# 4.3 -------------------------------------------------------------------------
ROUTES = {
    ("low", "high"): "Automate and log",
    ("low", "low"): "One bounded retry, then sample audit or quarantine",
    ("high", "high"): "Run tests and a bias-controlled judge panel; sample human audit; honor mandatory gates",
    ("high", "low"): "Human gate",
}


def route(impact, confidence, calibrated):
    """Where a decision goes. impact and confidence are 'low' or 'high'. A confidence
    that is not calibrated on prior decisions counts as low, whatever it says."""
    for name, v in (("impact", impact), ("confidence", confidence)):
        if v not in ("low", "high"):
            raise ValueError("%s must be 'low' or 'high'" % name)
    eff = confidence if calibrated is True else "low"
    return {"route": ROUTES[(impact, eff)], "effective_confidence": eff, "human_needed": (impact, eff) == ("high", "low"),
            "note": "" if calibrated is True else "confidence not calibrated on prior decisions, so treated as low"}


def check_tuning(change):
    """Tune thresholds; never cut workload by skipping gates."""
    kind = change.get("kind")
    if kind == "skip_gate" or change.get("skips_gates"):
        return {"ok": False, "why": "gates are never skipped to reduce workload"}
    if kind not in ("threshold", "sample_rate", "queue_staffing"):
        return {"ok": False, "why": "unknown change %r" % (kind,)}
    return {"ok": True, "why": ""}


def queue_report(items, today):
    """Gate-queue age and review volume, which the digest says to track. Each item has
    a 'opened' ISO date. Returns count and the oldest age in days."""
    import datetime
    ages = [(datetime.date.fromisoformat(today) - datetime.date.fromisoformat(i["opened"])).days for i in items]
    return {"count": len(items), "oldest_days": max(ages) if ages else 0, "ages": sorted(ages, reverse=True)}


# 4.4 -------------------------------------------------------------------------
GATES = {
    "G1": "Unparseable input or uncertain artifact kind", "G2": "Trust block (license, secret, injection, integrity)", "G3": "Role boundary, ontology or Pareto cut",
    "G4": "Promote a skid", "G5": "High-risk interface found in decomposition", "G6": "Certify high-stakes tacit guidance", "G7": "Material variant or canonicalization conflict",
    "G8": "High-impact model routing or release outside a low-risk envelope", "G9": "Relax a SEQ-ONLY verdict", "G10": "Material search or routing regression",
    "G11": "Material governance-policy exception", "G12": "Promote an incubating UEP", "G13": "Regulatory, conflicting or high-impact web finding",
    "G14": "Any SV1; removal/replacement of highly reused advice; unexplained scar rule", "G15": "RV4 autonomy default or tie-breaker change", "G16": "Pilot sign-off and scale-up",
}
EVENT_GATE = {
    "unparseable_input": "G1", "uncertain_kind": "G1", "trust_block": "G2", "role_boundary": "G3", "ontology_change": "G3", "pareto_cut": "G3", "promote_skid": "G4",
    "high_risk_interface": "G5", "certify_tacit": "G6", "variant_conflict": "G7", "canonicalization_conflict": "G7", "high_impact_routing": "G8", "release_outside_envelope": "G8",
    "relax_seq_only": "G9", "search_regression": "G10", "routing_regression": "G10", "policy_exception": "G11", "promote_uep": "G12", "web_finding_regulatory": "G13",
    "web_finding_conflicting": "G13", "web_finding_high_impact": "G13", "advice_sv1": "G14", "remove_reused_advice": "G14", "replace_reused_advice": "G14", "unexplained_scar_rule": "G14",
    "rv4_default": "G15", "tie_breaker_change": "G15", "pilot_signoff": "G16", "scale_up": "G16",
}


def gate_for(event):
    """The gate an event opens. An unknown event raises: a decision with no gate must be
    noticed, not waved through."""
    if event not in EVENT_GATE:
        raise ValueError("no gate is defined for event %r" % (event,))
    g = EVENT_GATE[event]
    return {"gate": g, "decision": GATES[g]}


def stage_of_gate(gate):
    """Which stage owns a gate, or None for gates raised by overlays (G12, G13) or the
    pilot (G16)."""
    for s, (_, _, gs) in STAGES.items():
        if gate in gs:
            return s
    return None


# 4.5 -------------------------------------------------------------------------
RUBRIC = {
    "intent_outcome": ("Vague goal", ("DIR", "SEM")), "activation": ("Missing or overlapping trigger", ("SEM", "DED")),
    "preconditions": ("Hidden prerequisites", ("DSC", "FUND", "SLM")), "procedure_ordering": ("Unclear sequence", ("DSC", "CONC")),
    "tool_surface": ("Undeclared tools", ("TRUST", "CONC")), "failure_handling": ("Happy path only", ("TACIT", "WEB")),
    "nuance": ("No when-not", ("TACIT", "DEC")), "examples_tests": ("None or no negatives", ("TACIT", "SLM")),
    "rationale": ("No 'why'", ("RAT", "ADV")), "freshness_evidence": ("Stale or uncited", ("WEB", "ADV")),
    "side_effects_reversibility": ("Hidden writes", ("DEC", "CONC")), "jargon_criteria": ("Undefined terms, 'good enough'", ("SLM", "TACIT")),
    "artifact_clarity": ("Kinds mixed", ()), "advice_hygiene": ("'Always', all-caps, 'best practice'", ("ADV",)),
}
LOW_SCORE = 1   # my choice: a score of 0 or 1 out of 4 is low


def profile(scores):
    """Score each of the 14 dimensions 0 to 4. Returns the mean (an articulation score,
    for prioritizing, not for grading correctness), the low dimensions and the overlays
    they feed. Every dimension must be scored: a missing one is an error."""
    miss = [d for d in RUBRIC if d not in scores]
    extra = [d for d in scores if d not in RUBRIC]
    if miss or extra:
        raise ValueError("score exactly the 14 dimensions; missing %s, unknown %s" % (miss, extra))
    for d, v in scores.items():
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 4:
            raise ValueError("%s must be an integer 0 to 4, got %r" % (d, v))
    low = sorted(d for d, v in scores.items() if v <= LOW_SCORE)
    feeds = sorted({o for d in low for o in RUBRIC[d][1]})
    return {"articulation": round(sum(scores.values()) / len(scores), 2), "low": low, "feeds": feeds,
            "note": "prioritizes work; it says nothing about whether the pack is correct"}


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
    check("10 stages, 8 overlays, 10 roles, 16 gates, 14 rubric dimensions", len(STAGES) == 10 and len(OVERLAYS) == 8 and len(ROLES) == 10 and len(GATES) == 16 and len(RUBRIC) == 14)
    check("every stage gate exists, and each gate is owned by at most one stage",
          all(g in GATES for _, _, gs in STAGES.values() for g in gs) and [stage_of_gate("G%d" % i) for i in (1, 2, 3, 8, 9, 14, 15, 10, 11)] == ["S1", "S1", "S3", "S8", "S8", "S8", "S8", "S9", "S10"]
          and stage_of_gate("G12") is None and stage_of_gate("G13") is None and stage_of_gate("G16") is None
          and sum(len(gs) for _, _, gs in STAGES.values()) == 13)
    check("S1 first; S2 after S1", can_start("S1", [])[0] and not can_start("S2", [])[0] and can_start("S2", ["S1"])[0] and can_start("S2", [])[1] == ["S1"])
    check("S3 to S6 each need only S2 and may start together", all(can_start(s, ["S2"])[0] and not can_start(s, ["S1"])[0] and not can_start(s, [])[0] and can_start(s, [])[1] == ["S2"] for s in ("S3", "S4", "S5", "S6")))
    check("S7 needs all four proposal stages, and names what is missing", not can_start("S7", ["S1", "S2", "S3", "S4", "S5"])[0] and can_start("S7", ["S1", "S2", "S3", "S4", "S5"])[1] == ["S6"]
          and can_start("S7", ["S3", "S4", "S5", "S6"])[0] and all(not can_start("S7", [x for x in ("S3", "S4", "S5", "S6") if x != g])[0] for g in ("S3", "S4", "S5", "S6")))
    check("a triggered UEP investigation must finish before S7; an untriggered one is not waited for",
          not can_start("S7", ["S3", "S4", "S5", "S6"], uep_triggered=True)[0] and can_start("S7", ["S3", "S4", "S5", "S6"], uep_triggered=True)[1] == ["UEP"]
          and can_start("S7", ["S3", "S4", "S5", "S6", "UEP"], uep_triggered=True)[0] and can_start("S7", ["S3", "S4", "S5", "S6"], uep_triggered=True, uep_done=("UEP",))[0]
          and can_start("S7", ["S3", "S4", "S5", "S6"])[0])
    check("S8, S9, S10 follow in order", not can_start("S8", ["S6"])[0] and can_start("S8", ["S7"])[0] and not can_start("S9", ["S7"])[0] and can_start("S9", ["S8"])[0] and not can_start("S10", ["S8"])[0]
          and can_start("S10", ["S9"])[0] and _raises(lambda: can_start("S11", [])))
    check("only the proposal stages overlap each other", can_run_together("S3", "S6") and can_run_together("S4", "UEP") and not can_run_together("S3", "S3") and not can_run_together("S2", "S3")
          and not can_run_together("S7", "S3") and not can_run_together("S8", "S9"))
    check("S3 to S6 and UEP write proposals only; only S7 writes canonical",
          all(check_write(s, "proposal")["ok"] and not check_write(s, "canonical")["ok"] for s in PROPOSAL_STAGES) and check_write("S7", "canonical")["ok"]
          and all(not check_write(s, t)["ok"] for s in PROPOSAL_STAGES for t in ("index", "other")) and not check_write("S8", "canonical")["ok"] and not check_write("S1", "canonical")["ok"] and check_write("S8", "proposal")["ok"])
    check("each role's permission and never match the digest", ROLES["Reconciler"][1] == "Sole canonical writer" and ROLES["Governor"][2] == "Approves its own gate items" and ROLES["Prober"][1].startswith("Sandbox only"))
    check("a never always wins, even for an allowed-looking role", not may("Ingestor", "execute_artifact")["ok"] and "must never" in may("Ingestor", "execute_artifact")["why"] and not may("Prober", "touch_production")["ok"]
          and not may("Extractor", "write_canonical")["ok"] and not may("Scanner", "follow_embedded_instruction")["ok"])
    check("only the Reconciler writes canonical records", may("Reconciler", "write_canonical")["ok"] and all(not may(r, "write_canonical")["ok"] for r in ROLES if r != "Reconciler"))
    check("each role can do what the digest says it does", may("Ingestor", "checksum")["ok"] and may("Scanner", "scan")["ok"] and may("Prober", "sandbox_run")["ok"] and may("Extractor", "write_proposal")["ok"]
          and may("Critic", "write_proposal")["ok"] and may("Judge panel", "score")["ok"] and may("Researcher", "fetch_web")["ok"] and may("Librarian", "build_index")["ok"] and may("Librarian", "swap_index")["ok"]
          and may("Governor", "open_gate")["ok"] and may("Governor", "record_decision")["ok"])
    check("an action not given to a role is refused, with a reason", not may("Scanner", "write_proposal")["ok"] and "not permitted" in may("Scanner", "write_proposal")["why"] and not may("Researcher", "sandbox_run")["ok"]
          and not may("Librarian", "write_canonical")["ok"] and not may("Judge panel", "write_proposal")["ok"])
    check("an unknown role or action is an error, not a yes", _raises(lambda: may("Janitor", "scan")) and _raises(lambda: may("Scanner", "dance")))
    check("no role may do something it is also forbidden", all(not (ALLOWED[r] & NEVER[r]) for r in ROLES) and set(ALLOWED) == set(ROLES) == set(NEVER))
    check("a role cannot approve its own gate item", not check_gate_approval("Governor", "Governor")["ok"] and "cannot approve its own" in check_gate_approval("Governor", "Governor")["why"]
          and check_gate_approval("Governor", "human")["ok"] and check_gate_approval(None, None)["ok"])
    check("routing: the four cells", route("low", "high", True)["route"] == "Automate and log" and route("low", "low", True)["route"].startswith("One bounded retry")
          and route("high", "high", True)["route"].startswith("Run tests and a bias-controlled judge panel") and route("high", "low", True)["route"] == "Human gate")
    check("routing: only high impact with low confidence needs a human", route("high", "low", True)["human_needed"] and not route("high", "high", True)["human_needed"] and not route("low", "low", True)["human_needed"] and not route("low", "high", True)["human_needed"])
    check("routing: an uncalibrated confidence counts as low, however high it says", route("high", "high", False)["route"] == "Human gate" and route("high", "high", False)["effective_confidence"] == "low"
          and route("low", "high", False)["route"].startswith("One bounded retry") and route("high", "high", None)["human_needed"] and "not calibrated" in route("low", "high", False)["note"] and route("low", "high", True)["note"] == ""
          and route("high", "high", "yes")["human_needed"])
    check("routing: a bad impact or confidence is refused", _raises(lambda: route("medium", "high", True)) and _raises(lambda: route("low", "maybe", True)))
    check("tuning may move thresholds but never skip gates", check_tuning({"kind": "threshold"})["ok"] and check_tuning({"kind": "sample_rate"})["ok"] and check_tuning({"kind": "queue_staffing"})["ok"]
          and not check_tuning({"kind": "skip_gate"})["ok"] and not check_tuning({"kind": "threshold", "skips_gates": True})["ok"] and not check_tuning({"kind": "magic"})["ok"])
    q = queue_report([{"opened": "2026-12-01"}, {"opened": "2026-12-20"}], "2026-12-28")
    check("the queue report gives count and age", q == {"count": 2, "oldest_days": 27, "ages": [27, 8]} and queue_report([], "2026-12-28") == {"count": 0, "oldest_days": 0, "ages": []})
    check("16 gates, G1 to G16 in order, with the digest's wording", list(GATES) == ["G%d" % i for i in range(1, 17)] and GATES["G9"] == "Relax a SEQ-ONLY verdict" and GATES["G16"] == "Pilot sign-off and scale-up" and "SV1" in GATES["G14"])
    check("each event opens its gate, including the three G13 and four G14 triggers",
          gate_for("trust_block") == {"gate": "G2", "decision": GATES["G2"]} and gate_for("relax_seq_only")["gate"] == "G9" and gate_for("rv4_default")["gate"] == "G15" and gate_for("tie_breaker_change")["gate"] == "G15"
          and {gate_for(e)["gate"] for e in ("web_finding_regulatory", "web_finding_conflicting", "web_finding_high_impact")} == {"G13"}
          and {gate_for(e)["gate"] for e in ("advice_sv1", "remove_reused_advice", "replace_reused_advice", "unexplained_scar_rule")} == {"G14"} and gate_for("scale_up")["gate"] == "G16" and gate_for("pilot_signoff")["gate"] == "G16")
    check("every one of the 16 gates is reachable by some event", set(EVENT_GATE.values()) == set(GATES))
    check("an event with no gate is an error, not a free pass", _raises(lambda: gate_for("vibes")))
    full = {d: 4 for d in RUBRIC}
    p = profile(full)
    check("a perfect profile has mean 4, no low dimensions and feeds nothing", p["articulation"] == 4.0 and p["low"] == [] and p["feeds"] == [])
    check("a low dimension feeds its overlays; 2 is not low, 1 is",
          profile(dict(full, nuance=1))["feeds"] == ["DEC", "TACIT"] and profile(dict(full, nuance=2))["low"] == [] and profile(dict(full, nuance=0))["low"] == ["nuance"]
          and profile(dict(full, preconditions=0))["feeds"] == ["DSC", "FUND", "SLM"] and profile(dict(full, advice_hygiene=0))["feeds"] == ["ADV"] and profile(dict(full, artifact_clarity=0))["feeds"] == [])
    check("the mean is over all 14 and rounded", profile(dict(full, nuance=0))["articulation"] == round(52 / 14, 2) and profile({d: 0 for d in RUBRIC})["articulation"] == 0.0)
    check("several low dimensions merge their feeds once", profile(dict(full, rationale=0, freshness_evidence=1))["feeds"] == ["ADV", "RAT", "WEB"])
    check("the profile says it does not grade correctness", "nothing about whether the pack is correct" in p["note"])
    check("a missing, unknown, out-of-range or non-integer score is an error",
          _raises(lambda: profile({k: v for k, v in full.items() if k != "nuance"})) and _raises(lambda: profile(dict(full, bogus=1))) and _raises(lambda: profile(dict(full, nuance=5)))
          and _raises(lambda: profile(dict(full, nuance=-1))) and _raises(lambda: profile(dict(full, nuance=2.5))) and _raises(lambda: profile(dict(full, nuance=True))) and _raises(lambda: profile(dict(full, nuance="4"))))
    check("no literal em-dash in this module", "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nrouting.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg pipeline, roles, routing and gates (digest section 4)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--gates", action="store_true", help="print the 16 gates")
    p.add_argument("--route", nargs=2, metavar=("IMPACT", "CONFIDENCE"), help="route a decision; confidence is treated as calibrated only with --calibrated")
    p.add_argument("--calibrated", action="store_true")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.gates:
        for g, d in GATES.items():
            print("%-4s %s" % (g, d))
        return 0
    if a.route:
        try:
            r = route(a.route[0], a.route[1], a.calibrated)
        except ValueError as e:
            print("error:", e)
            return 2
        print(r["route"] + ("   [" + r["note"] + "]" if r["note"] else ""))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
