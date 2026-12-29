"""Borg Operations: repository layout, dashboard, failure modes, pilot (digest section 19, Pass B).

Issue #32. Section 19 covers the repository layout, the dashboard (primary metric +
guard against gaming per area), failure modes and their guards, the pilot-before-scale
requirements (G16), and a worked trace. This module holds them as data and adds the
checks that follow: describing a layout element, scoring a dashboard area, classifying
a failure mode, checking pilot requirements, and tracing a worked stage.

Stdlib only, deterministic, no network. It classifies and looks up; it does not
operate any repository, run any dashboard, or gate any pilot.

Honest limits:
  - The repository layout is a convention, not a requirement; actual placement is the
    caller's choice.
  - Dashboard guards are principles, not alerts; measuring and acting on them is the
    caller's responsibility.
  - Failure-mode guards are mitigations, not guarantees; whether one applies is the
    caller's judgment.
  - The pilot minimums are entry criteria; passing them does not certify scale.

Usage:
    python -m hermes_brain_skills.borg.pipeline.operations --test
    python -m hermes_brain_skills.borg.pipeline.operations --layout-element "skills/"
    python -m hermes_brain_skills.borg.pipeline.operations --dashboard-area "Advice"
    python -m hermes_brain_skills.borg.pipeline.operations --failure-mode "Unsafe or unlicensed pack executes"
    python -m hermes_brain_skills.borg.pipeline.operations --pilot-requirement "Scope"
    python -m hermes_brain_skills.borg.pipeline.operations --trace-stage "S1"
"""
from __future__ import annotations

import argparse
import sys

# 19.1 -------------------------------------------------------------------------
LAYOUT = {
    "roles/": "Role definitions and loadouts",
    "skills/": "Skill definitions",
    "fundamentals/": "L0 skid primitives",
    "orchestrations/": "Orchestration graphs",
    "triggers/": "Trigger and event configs",
    "policies/": "Policy and permission files",
    "tools/": "Tool-binding definitions",
    "resources/": "References, templates, examples, scripts, memory, glossaries, tests",
    "nuances/": "Tacit cues, thresholds, when-not, quality criteria",
    "advice/": "Advice with disposition, severity and LVT",
    "decision-cards/": "RAT decision records",
    "analogies/": "Cross-domain mappings and their limits",
    "variants/": "Golden, SLM and domain variants",
    "incubating/": "UEP packs under investigation",
    "quarantine/": "Unresolved trust/evidence/risk",
    "rejected/": "Removed or superseded artifacts",
    "proposals/": "Append-only stage proposals (S3-S6, UEP)",
    "adapters/": "Harness versions and adapter configs",
    "adrs/": "Forward, reverse, meta, advice and tie-breaker records",
    "evals/": "Retrieval, routing, safety, transfer and lateral evaluations",
    "probes/": "Skid, knowledge, parallel, AB and guardrail probes",
    "indexes/": "Identity, semantics, graph, operational, execution/decision, model fit, advice",
    "traces/": "Worked traces and stage records",
    "web-enrichments/": "Provenance records for web-fetched content",
    "registry.yaml": "Artifact registry",
    "categories.yaml": "Category taxonomy",
    "redirects.yaml": "Superseded ID redirects",
    "model-envelopes.yaml": "Model applicability envelopes",
    "CODEOWNERS": "Code ownership",
}


def layout_element(name):
    """The digest's description for a repository layout element."""
    if name not in LAYOUT:
        raise ValueError("unknown layout element %r" % (name,))
    return {"element": name, "description": LAYOUT[name]}


def all_layout_elements():
    return sorted(LAYOUT)


# 19.2 -------------------------------------------------------------------------
DASHBOARD = {
    "Intake / trust": ("Classification confidence, sandbox coverage, quarantines",
                       "Audited false negatives; guardrail probes per tool type"),
    "Directory / skids": ("Orphans, reuse, capability coverage", "Reuse is behavior-supported"),
    "Decomposition / tacit": ("Isolated effects, slot coverage, estimated unfound items",
                              "Third-pass novelty, dissent"),
    "Deduplication": ("Duplicate and variant rates, copy clusters",
                      "Lost variants, broken redirects"),
    "Advice": ("Null-arm wins, deceptive-Lindy rate, SV1 time-to-resolution",
               "SV1 escapes, stale verdicts"),
    "Transfer": ("DTR/ETR, Gap distribution, elaboration efficiency",
                 "LLM regression, out-of-envelope use"),
    "Search": ("Recall@K, nDCG, MRR", "Routing errors and collisions"),
    "Concurrency": ("Speedup, cost amplification, excess divergence",
                    "Compare with serial variation and final-state diffs"),
    "Governance / HITL": ("Overdue sunsets, calibration, gate-queue age, reviews per gate",
                          "Sampled error rate of auto-approvals"),
}


def dashboard_area(name):
    """The digest's primary measure and guard for a dashboard area."""
    if name not in DASHBOARD:
        raise ValueError("unknown dashboard area %r" % (name,))
    return {"area": name, "primary_measure": DASHBOARD[name][0], "guard": DASHBOARD[name][1]}


def all_dashboard_areas():
    return list(DASHBOARD)


# 19.3 -------------------------------------------------------------------------
FAILURE_MODES = {
    "Unsafe or unlicensed pack executes": "Trust scan + sandbox + G2",
    "Documented guardrail doesn't block": "Per-tool, per-version probes; LP16",
    "Popularity/repetition read as validity": "Copy-ancestry clustering + LVT + UEP",
    "Useful fence removed or replacement is worse": "Chesterton + steelman + golden original + section 10.5",
    "Cargo cult survives": "Null arm in every comparison",
    "Verdicts or envelopes go stale": "Environment tags + LP16",
    "Elaboration bloats prompts or harms stronger models": "Gap localization + efficiency + regression checks",
    "SLM used out of scope": "Envelope check in router",
    "Ambiguous Skill blamed on the SLM": "Gap10 -> fix canonical Skill",
    "Irreversible action runs autonomously": "Reversibility x blast radius + G15 + undo plan",
    "Deduplication erases a meaningful difference": "Typed variants + original + redirects",
    "Tacit knowledge is missed": "Closed-world slots + independent passes + source spans",
    "Noise called a race, lift or transfer": "Matched cases + repeated baseline + uncertainty",
    "Good retrieval returns wrong Skill": "Separate routing evaluations + collision matrix",
    "Analogy accepted without proof": "Keep 'inferred' until LP20 passes",
    "Judge-model bias distorts scores": "Randomized order + multiple judges + human sample",
    "Gate load grows": "Measure human review volume; tune thresholds, never skip gates",
    "Loop never ends": "Stop rules + sunset record",
}


def failure_guard(failure):
    """The digest's guard for a failure mode."""
    if failure not in FAILURE_MODES:
        raise ValueError("unknown failure mode %r" % (failure,))
    return {"failure": failure, "guard": FAILURE_MODES[failure]}


def all_failure_modes():
    return list(FAILURE_MODES)


# 19.4 -------------------------------------------------------------------------
PILOT_REQUIREMENTS = {
    "Scope": ("1 domain", "Calibration is manageable"),
    "Artifact coverage": (">=1 example per family and kind", "Absorption coverage"),
    "Under-Explained Packs": (">=3", "UEP playbook"),
    "Parallel workflows": (">=2 declared", "Concurrency measurement"),
    "Deliberately unsafe pack": (">=1", "Trust quarantine works"),
    "Hook claimed to block": (">=1, probed across tool types", "Phantom-guardrail detection"),
    "Anti-pattern-seeded pack": (">=1", "Advice-audit recall"),
    "Target SLMs": (">=2", "Gap localization"),
    "Cross-domain analogy pair": (">=1", "Lateral protocol"),
    "Exit": ("Calibrate thresholds; review failures and human load", "G16"),
}


def pilot_requirement(name):
    """The digest's minimum and what it demonstrates for a pilot requirement."""
    if name not in PILOT_REQUIREMENTS:
        raise ValueError("unknown pilot requirement %r" % (name,))
    return {"requirement": name, "minimum": PILOT_REQUIREMENTS[name][0],
            "demonstrates": PILOT_REQUIREMENTS[name][1]}


def all_pilot_requirements():
    return list(PILOT_REQUIREMENTS)


# 19.5 -------------------------------------------------------------------------
WORKED_TRACE = {
    "S1": ("Split the pack into a Skill, Trigger, Tool-binding and lint-config Resource. Sandbox scan passes.",),
    "S2": ("Low articulation; high independently checked reception -> UEP lane. \"Use --no-verify if the hook is slow\" triggers an advice audit.",),
    "S4-S6": ("Skids: run linter (Verify), stage files (Act, RV1), commit (Act, RV2). Implicit sub-skills: clean up temporary files; escalate after repeated lint failures.",),
    "S7": ("Merge behavior-equivalent duplicates. Keep a monorepo-specific Skill as a 'variant-of'.",),
    "S8": ("Probe the guardrail by tool type. It blocks commits through one tool but not another in the tested harness: documented != observed. Advice audit prefers diagnosing the failure and gating bypasses. A small model skips a procedure step -> R1 variant. Repository writes remain SEQ-ONLY until measured.",),
    "S9-S10": ("Index with a decision card: RV2, checkpoint before action, null = manual commit. Record the hook limitation and sunset review for the next harness version.",),
}


def worked_trace_stage(stage):
    """The digest's worked-trace entry for a stage."""
    if stage not in WORKED_TRACE:
        raise ValueError("unknown stage %r" % (stage,))
    return {"stage": stage, "trace": WORKED_TRACE[stage][0]}


def all_worked_trace_stages():
    return list(WORKED_TRACE)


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
    check("29 layout elements, 9 dashboard areas, 18 failure modes, 10 pilot requirements, 6 worked-trace stages",
          len(LAYOUT) == 29 and len(DASHBOARD) == 9 and len(FAILURE_MODES) == 18
          and len(PILOT_REQUIREMENTS) == 10 and len(WORKED_TRACE) == 6)
    check("each layout element has a description", all(isinstance(v, str) and v.strip() for v in LAYOUT.values()))
    le = layout_element("skills/")
    check("skills/ = Skill definitions", le["description"] == "Skill definitions")
    check("unknown layout element refused", _raises(lambda: layout_element("banana/")))
    check("each dashboard area has a primary measure and a guard",
          all(len(v) == 2 and v[0] and v[1] for v in DASHBOARD.values()))
    da = dashboard_area("Advice")
    check("Advice = null-arm wins, deceptive-Lindy rate, SV1 time-to-resolution / SV1 escapes, stale verdicts",
          "Null-arm wins" in da["primary_measure"] and "SV1 escapes" in da["guard"])
    check("unknown dashboard area refused", _raises(lambda: dashboard_area("banana")))
    check("each failure mode has a guard", all(isinstance(v, str) and v.strip() for v in FAILURE_MODES.values()))
    fg = failure_guard("Unsafe or unlicensed pack executes")
    check("unsafe pack = trust scan + sandbox + G2", fg["guard"] == "Trust scan + sandbox + G2")
    check("unknown failure mode refused", _raises(lambda: failure_guard("banana")))
    check("each pilot requirement has a minimum and demonstrates",
          all(len(v) == 2 and v[0] and v[1] for v in PILOT_REQUIREMENTS.values()))
    pr = pilot_requirement("Scope")
    check("Scope = 1 domain / calibration is manageable",
          pr["minimum"] == "1 domain" and pr["demonstrates"] == "Calibration is manageable")
    check("unknown pilot requirement refused", _raises(lambda: pilot_requirement("banana")))
    check("each worked trace stage has a trace", all(isinstance(v, tuple) and len(v) == 1 and v[0].strip() for v in WORKED_TRACE.values()))
    wt = worked_trace_stage("S8")
    check("S8 = probe guardrail by tool type / documented != observed / SEQ-ONLY until measured",
          "Probe the guardrail by tool type" in wt["trace"]
          and "documented != observed" in wt["trace"]
          and "SEQ-ONLY until measured" in wt["trace"])
    check("unknown worked-trace stage refused", _raises(lambda: worked_trace_stage("banana")))
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\noperations.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg Operations: repository layout, dashboard, failure modes, pilot (digest section 19)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--layout-element", metavar="NAME", help="show a repository layout element")
    p.add_argument("--dashboard-area", metavar="NAME", help="show a dashboard area measure and guard")
    p.add_argument("--failure-mode", metavar="NAME", help="show a failure mode guard")
    p.add_argument("--pilot-requirement", metavar="NAME", help="show a pilot requirement minimum and what it demonstrates")
    p.add_argument("--trace-stage", metavar="STAGE", help="show a worked-trace stage")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.layout_element:
        try:
            d = layout_element(a.layout_element)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s" % (d["element"], d["description"]))
        return 0
    if a.dashboard_area:
        try:
            d = dashboard_area(a.dashboard_area)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: measure=%s | guard=%s" % (d["area"], d["primary_measure"], d["guard"]))
        return 0
    if a.failure_mode:
        try:
            d = failure_guard(a.failure_mode)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s -> %s" % (d["failure"], d["guard"]))
        return 0
    if a.pilot_requirement:
        try:
            d = pilot_requirement(a.pilot_requirement)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: minimum=%s | demonstrates=%s" % (d["requirement"], d["minimum"], d["demonstrates"]))
        return 0
    if a.trace_stage:
        try:
            d = worked_trace_stage(a.trace_stage)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s" % (d["stage"], d["trace"]))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
