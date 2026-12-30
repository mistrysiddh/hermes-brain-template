"""Borg Execution Audit: execution checklist and MECE self-audit (digest section 20, Pass B).

Issue #32. Section 20 covers the execution checklist (9 stages: Ingest, Profile,
Map, Parallel lanes, Canonicalize, Measure, Index, Govern, Pilot→G16→scale) and
12 MECE self-audit checks each with a pass condition. This module holds them as
data and adds the checks that follow: describing an execution stage, describing an
audit check, and verifying an audit result.

Stdlib only, deterministic, no network. It classifies and looks up; it does not run
any stage, perform any audit, or certify anything.

Honest limits:
  - The execution checklist lists stages; running each stage is the caller's
    responsibility.
  - Audit checks are pass conditions, not measurements; evaluating one requires
    real evidence, which this module does not collect.
  - A stage that matches its primary job is not proof the stage was done well.

Usage:
    python -m hermes_brain_skills.borg.pipeline.execution_audit --test
    python -m hermes_brain_skills.borg.pipeline.execution_audit --stage "Ingest"
    python -m hermes_brain_skills.borg.pipeline.execution_audit --audit-check "Stage separation"
    python -m hermes_brain_skills.borg.pipeline.execution_audit --verify "Stage separation" pass
"""
from __future__ import annotations

import argparse
import sys

# Execution ---------------------------------------------------------------------
EXECUTION_STAGES = (
    ("Ingest", "unpack -> classify families and kinds -> trust-scan -> preserve originals -> record harness version"),
    ("Profile", "score articulation, risk, transfer prior, advice hits and reception"),
    ("Map", "Roles x Skills, loadouts, permissions, fundamentals and lateral links"),
    ("Parallel lanes", "skid discovery · decomposition + implicit sub-skills + static concurrency · tacit capture + advice audit · triggered UEP investigation"),
    ("Canonicalize", "deduplicate within then across kinds; collapse copy cascades; retain variants, discrepancies and redirects"),
    ("Measure", "guardrail probes · skid probes -> R0 -> Gap map -> minimal elaboration · concurrency probes · original/null/alternative comparison · decision cards"),
    ("Index", "hybrid and graph search; evaluate retrieval, routing, safety, transfer and lateral quality separately"),
    ("Govern", "write decision records; run LP1-LP20; re-audit after relevant model, tool, harness or evidence changes"),
    ("Pilot -> G16 -> scale", "pilot before scale, passing G16 pilot sign-off"),
)


def execution_stage(name):
    """The digest's description for an execution stage."""
    mapping = dict(EXECUTION_STAGES)
    if name not in mapping:
        raise ValueError("unknown execution stage %r" % (name,))
    return {"stage": name, "description": mapping[name]}


def all_execution_stages():
    return [name for name, _ in EXECUTION_STAGES]


# Execution Audit ---------------------------------------------------------------
AUDIT_CHECKS = {
    "Stage separation": "Each stage has one primary job; overlays never become stages",
    "Artifact coverage": "Three families map to seven kinds; bundles are unpacked",
    "Evidence": "Matches the claim; repetition and documentation alone do not prove behavior",
    "Variations": "`variant-of`, `replaces`, `alternative-to` and `analogous-to` stay distinct",
    "Tacit vs advice vs transfer vs lateral": "Extract · judge · measure · bridge",
    "Concurrency vs consequences": "Scheduling class is separate from the full side-effect ledger",
    "Severity vs disposition": "Separate axes; every SV1 reaches G14",
    "Null": "Present in every comparison and every decision card",
    "Transfer": "R0 first -> localized Gap -> smallest effective rung",
    "Human review": "Gates and sample audits tracked; gate volume never reduced by skipping controls",
    "Loops": "LP1-LP20 and the meta-loop all have stop rules",
}


def audit_check(name):
    """The digest's pass condition for an audit check."""
    if name not in AUDIT_CHECKS:
        raise ValueError("unknown audit check %r" % (name,))
    return {"check": name, "pass_condition": AUDIT_CHECKS[name]}


def all_audit_checks():
    return list(AUDIT_CHECKS)


def verify_audit(check_name, passed, notes=""):
    """Result of one audit check. A failed check names the check and its pass
    condition; unknown checks are refused."""
    if check_name not in AUDIT_CHECKS:
        raise ValueError("unknown audit check %r" % (check_name,))
    if passed:
        return {"check": check_name, "result": "pass",
                "pass_condition": AUDIT_CHECKS[check_name], "notes": notes}
    return {"check": check_name, "result": "fail",
            "pass_condition": AUDIT_CHECKS[check_name],
            "notes": "failed: %s" % notes if notes else "failed: does not meet pass condition"}


def audit_all(results):
    """Verify many audit checks at once. results: list of (check_name, passed,
    notes). Returns (passed_count, failed_count, failures)."""
    passed = 0
    failed = 0
    failures = []
    for check_name, ok, notes in results:
        r = verify_audit(check_name, ok, notes)
        if r["result"] == "pass":
            passed += 1
        else:
            failed += 1
            failures.append(r)
    return passed, failed, failures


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
    check("9 execution stages, 11 audit checks",
          len(EXECUTION_STAGES) == 9 and len(AUDIT_CHECKS) == 11)
    check("each execution stage has a description", all(isinstance(v, tuple) and len(v) == 2 and v[1].strip() for v in EXECUTION_STAGES))
    es = execution_stage("Ingest")
    check("Ingest = unpack/classify/trust-scan/preserve/record harness version",
          "unpack" in es["description"] and "trust-scan" in es["description"])
    check("unknown execution stage refused", _raises(lambda: execution_stage("banana")))
    check("execution stages in order",
          all_execution_stages() == ["Ingest", "Profile", "Map", "Parallel lanes",
                                     "Canonicalize", "Measure", "Index", "Govern",
                                     "Pilot -> G16 -> scale"])
    check("each audit check has a pass condition",
          all(isinstance(v, str) and v.strip() for v in AUDIT_CHECKS.values()))
    ac = audit_check("Severity vs disposition")
    check("Severity vs disposition = separate axes; every SV1 reaches G14",
          "Separate axes" in ac["pass_condition"] and "SV1" in ac["pass_condition"]
          and "G14" in ac["pass_condition"])
    check("unknown audit check refused", _raises(lambda: audit_check("banana")))
    check("11 audit checks match digest",
          all_audit_checks() == ["Stage separation", "Artifact coverage", "Evidence",
                                 "Variations", "Tacit vs advice vs transfer vs lateral",
                                 "Concurrency vs consequences", "Severity vs disposition",
                                 "Null", "Transfer", "Human review", "Loops"])
    vr = verify_audit("Null", True)
    check("verify pass", vr == {"check": "Null", "result": "pass",
                                "pass_condition": AUDIT_CHECKS["Null"], "notes": ""})
    vr = verify_audit("Evidence", False, "pack text used as behavior claim")
    check("verify fail names condition and notes",
          vr["result"] == "fail" and "repetition and documentation" in vr["pass_condition"]
          and "pack text used as behavior claim" in vr["notes"])
    check("verify unknown check refused", _raises(lambda: verify_audit("banana", True)))
    pr = audit_all([("Null", True, ""), ("Evidence", False, "weak"), ("Loops", True, "")])
    check("audit_all: 2 passed, 1 failed, 1 failure",
          pr == (2, 1, [{"check": "Evidence", "result": "fail",
                         "pass_condition": AUDIT_CHECKS["Evidence"],
                         "notes": "failed: weak"}]))
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nexecution_audit.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg Execution Audit: execution checklist and MECE self-audit (digest section 20)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--stage", metavar="NAME", help="show an execution stage description")
    p.add_argument("--audit-check", metavar="NAME", help="show an audit check pass condition")
    p.add_argument("--verify", nargs=2, metavar=("CHECK", "PASS_OR_FAIL"),
                   help="verify one audit check; pass or fail")
    p.add_argument("--verify-all", metavar="PAIRS", help="verify many checks: 'check:pass,check:fail,...'")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.stage:
        try:
            d = execution_stage(a.stage)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s" % (d["stage"], d["description"]))
        return 0
    if a.audit_check:
        try:
            d = audit_check(a.audit_check)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s" % (d["check"], d["pass_condition"]))
        return 0
    if a.verify:
        check_name, pf = a.verify
        if pf not in ("pass", "fail"):
            print("error: second argument must be pass or fail")
            return 2
        try:
            r = verify_audit(check_name, pf == "pass")
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s | %s%s" % (r["check"], r["result"].upper(), r["pass_condition"],
                                  ("  notes: %s" % r["notes"]) if r["notes"] and r["notes"] != "" else ""))
        return 0
    if a.verify_all is not None:
        pairs = []
        for item in a.verify_all.split(","):
            parts = item.split(":")
            if len(parts) != 2:
                print("error: each verify-all item must be check:pass or check:fail")
                return 2
            pairs.append((parts[0], parts[1] == "pass", ""))
        passed, failed, failures = audit_all(pairs)
        print("audit_all: %d passed, %d failed" % (passed, failed))
        for f in failures:
            print("  FAIL %s: %s" % (f["check"], f["notes"]))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
