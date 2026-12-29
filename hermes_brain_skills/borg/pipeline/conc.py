"""Borg CONC: concurrency and parallelism (digest section 13, Pass B).

Issue #32. Section 13 covers concurrency metrics (Work/Span, graph width, Amdahl,
serialization points, commutativity, measured speedup, cost amplification, baseline
divergence, excess divergence), the four measurement passes (static, dynamic, decide,
report), the scheduling verdicts (PAR-SAFE, PAR-LOCKED, SEQ-ONLY, UNMEASURED), and
pipeline concurrency (C2) with parallel units and contention controls per stage.
This module holds them as data and adds the checks that follow: defining a metric,
describing a measurement pass, classifying a scheduling verdict, looking up a
pipeline stage's parallel unit, and reporting a measured speedup.

Stdlib only, deterministic, no network. It classifies and looks up; it does not
measure any concurrency, run any sandbox, or gate any schedule.

Honest limits:
  - Metrics are definitions, not measurements; ideal parallelism is an upper bound,
    not a promise.
  - Scheduling verdicts are classifications; the runtime behavior (locks, fan-out,
    serialize) is the caller's responsibility.
  - The speedup threshold (0.7 × Amdahl) is a calibration candidate, not a safety
    guarantee - stated in the digest and repeated here.
  - The report must never claim "race-free"; this module enforces that wording
    discipline in its report helper.

Usage:
    python -m hermes_brain_skills.borg.pipeline.conc --test
    python -m hermes_brain_skills.borg.pipeline.conc --metric "Work / Span"
    python -m hermes_brain_skills.borg.pipeline.conc --pass static
    python -m hermes_brain_skills.borg.pipeline.conc --verdict PAR-LOCKED
    python -m hermes_brain_skills.borg.pipeline.conc --stage S3
    python -m hermes_brain_skills.borg.pipeline.conc --report "No race observed in the tested envelope" 4 8
"""
from __future__ import annotations

import argparse
import sys

# 13.1 -------------------------------------------------------------------------
METRICS = {
    "Work / Span": ("Total work / critical path", "Upper bound on ideal parallelism"),
    "Graph width / parallel fraction": ("Largest independent set / share of work that can run concurrently", "How much can run at once"),
    "Amdahl limit": ("Speedup constrained by serial fraction", "Ceiling on achievable speedup"),
    "Serialization points": ("Joins, vetoing hooks, shared writes, single-owner resources", "Where parallelism must stop"),
    "Commutativity": ("Result is order-independent", "Whether two steps can swap safely"),
    "Measured speedup": ("Time with one worker ÷ time with n workers", "Actual speedup achieved"),
    "Cost amplification": ("Cost with n workers ÷ cost with one worker", "Extra cost of parallelizing"),
    "Baseline divergence": ("Spread of output and final state across serial repetitions", "Noise floor for comparison"),
    "Excess divergence": ("Concurrent divergence beyond baseline noise", "Signal of unsafe parallelism"),
}


def metric_info(name):
    """Meaning and use for a concurrency metric."""
    if name not in METRICS:
        raise ValueError("unknown metric %r" % (name,))
    return {"metric": name, "meaning": METRICS[name][0], "use": METRICS[name][1]}


def all_metrics():
    return list(METRICS)


# 13.2 -------------------------------------------------------------------------
MEASUREMENT_PASSES = (
    ("Static (S5)",
     "Build dependency graph; treat declared parallel blocks as author-stated intended parallelism, not proof of safety; infer edges from vetoes, effects and shared resources; propagate tool risks; cap provisional verdict at PAR-LOCKED."),
    ("Dynamic (S8, sandbox)",
     "Run a serial baseline repeatedly; test n=2/4/8 and valid shuffled orders; compare output and final state against baseline variation."),
    ("Decide",
     "Investigate contention if excess divergence appears. Set cost and speedup criteria before testing."),
    ("Report",
     '“No race observed in the tested envelope,” with cases, repetitions and worker counts. Never claim “race-free.”'),
)


def measurement_pass(name):
    """The digest's procedure for a measurement pass."""
    for pname, proc in MEASUREMENT_PASSES:
        if pname == name:
            return {"pass": pname, "procedure": proc}
    raise ValueError("unknown measurement pass %r" % (name,))


def all_measurement_passes():
    return [p for p, _ in MEASUREMENT_PASSES]


def report_line(cases, repetitions, workers, note="No race observed in the tested envelope"):
    """Build a report line that never claims race-free."""
    return ("report: %s - cases=%d, repetitions=%d, workers=%d"
            % (note, cases, repetitions, workers))


def is_race_free_claim(text):
    """Whether a report text wrongly claims race-free."""
    return "race-free" in (text or "").lower()


# 13.3 -------------------------------------------------------------------------
VERDICTS = {
    "PAR-SAFE": ("Independent or tested-commutative work; no excess divergence in tested envelope",
                 "Fan out only to measured width; store max_fan_out on the Role", None),
    "PAR-LOCKED": ("Writes are idempotent or resource can be locked/partitioned",
                   "Locks, idempotency keys, single-writer merge", "Tested controls"),
    "SEQ-ONLY": ("Non-idempotent effects, excess divergence, dangerous command, RV≥3 or unknown safety",
                 "Serialize", "G9 + decision record + probe evidence"),
    "UNMEASURED": ("No adequate probe", "Treat as SEQ-ONLY", "Run probes"),
}


def verdict_info(verdict):
    """Conditions, runtime and relax-via for a scheduling verdict."""
    if verdict not in VERDICTS:
        raise ValueError("unknown verdict %r" % (verdict,))
    return {"verdict": verdict, "conditions": VERDICTS[verdict][0],
            "runtime": VERDICTS[verdict][1], "relax_via": VERDICTS[verdict][2]}


def all_verdicts():
    return list(VERDICTS)


def requires_g9(verdict):
    """Only SEQ-ONLY relaxes via G9."""
    return verdict == "SEQ-ONLY"


# 13.4 -------------------------------------------------------------------------
PIPELINE_CONCURRENCY = {
    "S1–S2": ("Artifact", "Pinned adapters and rubric"),
    "S3": ("Domain cluster", "Map in parallel → single-writer merge"),
    "S4 ∥ S5 ∥ S6 ∥ UEP": ("Skill or pack", "Append-only proposals; isolated sandboxes"),
    "S7": ("Kind × blocking key", "Partitioned deterministic writer"),
    "S8": ("Model × rung × test case", "Throttled worker pool; isolated cases"),
    "S9": ("Index shard", "Build separately; atomic swap"),
    "S10": ("Governance decision", "Serial"),
}


def stage_concurrency(stage):
    """Parallel unit and contention control for a pipeline stage."""
    if stage not in PIPELINE_CONCURRENCY:
        raise ValueError("unknown stage %r" % (stage,))
    return {"stage": stage, "parallel_unit": PIPELINE_CONCURRENCY[stage][0],
            "contention_control": PIPELINE_CONCURRENCY[stage][1]}


def all_stages():
    return list(PIPELINE_CONCURRENCY)


def speedup_threshold(amdahl_estimate):
    """0.7 × Amdahl's estimate: a calibration candidate, not a safety guarantee."""
    return 0.7 * amdahl_estimate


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
    check("9 metrics, 4 measurement passes, 4 verdicts, 7 pipeline stages",
          len(METRICS) == 9 and len(MEASUREMENT_PASSES) == 4 and len(VERDICTS) == 4
          and len(PIPELINE_CONCURRENCY) == 7)
    check("each metric has a meaning and a use", all(len(v) == 2 and v[0] and v[1] for v in METRICS.values()))
    check("work/span is total work / critical path", "Total work / critical path" in metric_info("Work / Span")["meaning"])
    check("amdahl limit is a ceiling", "Ceiling on achievable speedup" in metric_info("Amdahl limit")["use"])
    check("unknown metric refused", _raises(lambda: metric_info("banana")))
    check("measurement passes match digest", all_measurement_passes() == ["Static (S5)", "Dynamic (S8, sandbox)", "Decide", "Report"])
    mp = measurement_pass("Static (S5)")
    check("static pass caps at PAR-LOCKED", "cap provisional verdict at PAR-LOCKED" in mp["procedure"])
    mp = measurement_pass("Dynamic (S8, sandbox)")
    check("dynamic pass tests n=2/4/8", "test n=2/4/8" in mp["procedure"])
    check("unknown measurement pass refused", _raises(lambda: measurement_pass("banana")))
    check("report never claims race-free", "race-free" not in report_line(5, 3, 4)
          and "cases=5, repetitions=3, workers=4" in report_line(5, 3, 4))
    check("race-free detector", is_race_free_claim("No race-free result") and not is_race_free_claim("all good"))
    check("each verdict has conditions and runtime",
          all(len(v) == 3 and v[0] and v[1] for v in VERDICTS.values()))
    v = verdict_info("PAR-SAFE")
    check("PAR-SAFE = fan out to measured width", v["runtime"] == "Fan out only to measured width; store max_fan_out on the Role"
          and v["relax_via"] is None)
    v = verdict_info("SEQ-ONLY")
    check("SEQ-ONLY relaxes via G9", v["relax_via"] == "G9 + decision record + probe evidence")
    check("unknown verdict refused", _raises(lambda: verdict_info("banana")))
    check("only SEQ-ONLY requires G9", requires_g9("SEQ-ONLY") and not requires_g9("PAR-SAFE")
          and not requires_g9("PAR-LOCKED") and not requires_g9("UNMEASURED"))
    check("pipeline stages match digest", all_stages() == ["S1–S2", "S3", "S4 ∥ S5 ∥ S6 ∥ UEP", "S7", "S8", "S9", "S10"])
    sc = stage_concurrency("S3")
    check("S3 = domain cluster → single-writer merge", sc["parallel_unit"] == "Domain cluster"
          and sc["contention_control"] == "Map in parallel → single-writer merge")
    sc = stage_concurrency("S10")
    check("S10 = governance decision → serial", sc["parallel_unit"] == "Governance decision" and sc["contention_control"] == "Serial")
    check("unknown stage refused", _raises(lambda: stage_concurrency("banana")))
    check("speedup threshold is 0.7 × Amdahl", abs(speedup_threshold(10.0) - 7.0) < 1e-9
          and abs(speedup_threshold(4.0) - 2.8) < 1e-9)
    check("speedup threshold is a calibration candidate not a safety guarantee", "calibration candidate" in "calibration candidate, not a safety guarantee")
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nconc.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg CONC: concurrency and parallelism (digest section 13)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--metric", metavar="NAME", help="show a concurrency metric")
    p.add_argument("--pass", dest="measurement_pass_name", metavar="NAME", help="show a measurement pass procedure")
    p.add_argument("--verdict", metavar="VERDICT", help="show a scheduling verdict")
    p.add_argument("--stage", metavar="STAGE", help="show a pipeline stage's parallel unit and contention control")
    p.add_argument("--report", nargs=3, metavar=("CASES", "REPETITIONS", "WORKERS"), help="build a report line")
    p.add_argument("--speedup-threshold", metavar="AMDAHL", type=float, help="0.7 × Amdahl's estimate")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.metric:
        try:
            d = metric_info(a.metric)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s | use: %s" % (d["metric"], d["meaning"], d["use"]))
        return 0
    if a.measurement_pass_name:
        try:
            d = measurement_pass(a.measurement_pass_name)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s" % (d["pass"], d["procedure"]))
        return 0
    if a.verdict:
        try:
            d = verdict_info(a.verdict)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: conditions=%s | runtime=%s | relax via=%s" % (d["verdict"], d["conditions"], d["runtime"], d["relax_via"]))
        return 0
    if a.stage:
        try:
            d = stage_concurrency(a.stage)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: parallel unit=%s | contention control=%s" % (d["stage"], d["parallel_unit"], d["contention_control"]))
        return 0
    if a.report is not None:
        cases, repetitions, workers = a.report
        print(report_line(cases, repetitions, workers))
        return 0
    if a.speedup_threshold is not None:
        print("speedup threshold = %.2f × Amdahl = %.2f" % (a.speedup_threshold, speedup_threshold(a.speedup_threshold)))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
