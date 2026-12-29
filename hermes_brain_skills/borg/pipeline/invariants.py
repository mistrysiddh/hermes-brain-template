"""Borg operating invariants and requirement map (digest section 0, Pass B).

Issue #32. The digest's section 0 holds 12 invariants and a map of 17 requirements to
their primary home. This module turns each invariant into a check you can call, and
turns the map into a report of where each requirement lives in this package.

Stdlib only, deterministic, no network. Nothing here runs a tool, writes a file or
changes a catalog: every function takes data and returns a verdict plus reasons.

Honest limits:
  - An invariant check is a finite rule over the fields you give it. Passing means
    "no violation found in what was shown", never "the pack is safe or correct"
    (invariant 8 applied to this module itself).
  - The home report only tests whether a module FILE exists. It does not say the
    module covers its whole section. Statuses marked "stub" come from the CLI, where
    the command is still a placeholder.
  - Where the digest gives a number it calls it a pilot starting point. The only
    numbers here are mine and marked "my choice".

Usage:
    python -m hermes_brain_skills.borg.pipeline.invariants --test
    python -m hermes_brain_skills.borg.pipeline.invariants --homes [--json]
    python -m hermes_brain_skills.borg.pipeline.invariants --list
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys

INVARIANTS = (
    (1, "One job per stage", "Stages have distinct primary responsibilities. Overlays cross-cut stages; they are not stages."),
    (2, "Trust before execution", "Scan and sandbox before running any hook, script, tool or command."),
    (3, "Preserve before transforming", "Keep the original, provenance and redirects. Never silently overwrite or merge."),
    (4, "Match evidence to claim", "Tests show behavior; authoritative sources show external facts; pack text and documentation show intent. Probe claimed behavior."),
    (5, "Repetition is not evidence", "Copies count as one source. Popularity raises investigation priority, not trust."),
    (6, "Null option everywhere", "Every comparison and decision card includes \"do nothing / remove / simplify.\""),
    (7, "Make uncertainty explicit", "Mark every field known, unknown, not checked, not found after named check or not applicable."),
    (8, "Scope claims to tests", "Name models, versions, harnesses, tools, inputs and budgets tested. Finite tests do not prove universal claims."),
    (9, "Keep loops finite", "Every loop has a stop rule and an \"accept as-is, with a sunset date\" exit."),
    (10, "Treat analogies as hypotheses", "Map, bound and test cross-domain transfer in the target domain."),
    (11, "Use conservative defaults", "Unmeasured work runs sequentially; untrusted code runs sandboxed; irreversible actions are gated."),
    (12, "Honor binding requirements", "Law, regulation, security policy and organizational controls may require review beyond these gates."),
)

# (requirement, code, primary home section, module file in this package or None, status)
REQUIREMENTS = (
    ("Absorb executable, knowledge and agentic artifacts", "ART", "3, 5", "../../_System/Scripts/borg/art_adapters.py", "stub"),
    ("Block unsafe, unlicensed or injected material", "TRUST", "5", "pipeline/trust_scan.py", "present"),
    ("Organize Roles, Skills, loadouts and permissions", "DIR", "6", "pipeline/s3_directory.py", "present"),
    ("Discover and organize fundamental primitives", "FUND", "6", "pipeline/s4_skids.py", "present"),
    ("Decompose explicit and implicit sub-skills", "DSC", "7", "pipeline/s5_decompose.py", "present"),
    ("Capture tacit and nuanced knowledge", "TACIT", "8", "pipeline/s6_tacit.py", "present"),
    ("De-duplicate while retaining variations and discrepancies", "DED/VAR", "9", "pipeline/s7_dedup.py", "present"),
    ("Audit harmful or deceptively Lindy advice", "ADV", "10", None, "none"),
    ("Measure small-model transfer and needed elaboration", "SLM", "11", "pipeline/s8_measure.py", "present"),
    ("Decide applicability, trade-offs and autonomy", "DEC", "12", None, "none"),
    ("Measure concurrency and parallelism", "CONC", "13", None, "none"),
    ("Structure semantic search and routing", "SEM", "14", "pipeline/s9_search.py", "present"),
    ("Support lateral, cross-domain knowledge", "LAT", "15", None, "none"),
    ("Investigate well-received, under-explained packs", "UEP", "16.1", None, "none"),
    ("Trigger further internet research", "WEB", "16.2", None, "none"),
    ("Capture Skill and process rationales", "RAT", "17", None, "none"),
    ("Keep human review focused and feedback loops finite", "HITL, LOOP", "4, 18", None, "none"),
)

STATES = ("known", "unknown", "not checked", "not found after named check", "not applicable")
OPTION_NULL = re.compile(r"\b(do nothing|do-nothing|remove|simplify|null option)\b", re.I)
UNIVERSAL = re.compile(r"\b(always|never|all models?|every model|any model|in general|universally|guaranteed?|proves?|proven)\b", re.I)
SCOPE_KEYS = ("models", "versions", "harnesses", "tools", "inputs", "budgets")
BINDING_WORDS = re.compile(r"\b(law|laws|legal|regulation|regulatory|gdpr|hipaa|pci|sox|license|licence|security policy|compliance|contract|organi[sz]ational control)\b", re.I)


def _problems(*pairs):
    return [msg for bad, msg in pairs if bad]


def _verdict(problems):
    return {"ok": not problems, "problems": list(problems)}


# 1 ---------------------------------------------------------------------------
def check_stages(stages):
    """Invariant 1. Each stage has one primary job, and no two stages share it. A job
    that lists an overlay name is flagged, since overlays cross-cut and are not stages."""
    seen, out = {}, []
    for s in stages:
        job = (s.get("job") or "").strip().lower()
        if not job:
            out.append("%s: no primary job" % s.get("name"))
        elif job in seen:
            out.append("%s and %s share the job %r" % (seen[job], s.get("name"), job))
        else:
            seen[job] = s.get("name")
        if s.get("is_overlay"):
            out.append("%s is an overlay, not a stage" % s.get("name"))
    return _verdict(out)


# 2 ---------------------------------------------------------------------------
def may_execute(item):
    """Invariant 2 and 11. Untrusted code runs only after a scan and in a sandbox.
    Scanned means a scan found nothing; a scan that was never run is not a pass."""
    scanned, sandboxed = item.get("scanned"), item.get("sandboxed")
    return _verdict(_problems((scanned is not True, "not scanned yet (scan before running)"),
                              (item.get("findings"), "scan findings are open: quarantine and review"),
                              (sandboxed is not True, "not sandboxed")))


# 3 ---------------------------------------------------------------------------
def check_change(change):
    """Invariant 3. A transform that overwrites or merges needs the original kept,
    provenance, and a redirect from the old name, or it is a silent overwrite."""
    if change.get("op") not in ("overwrite", "merge", "rename", "delete", "transform"):
        return _verdict(["unknown operation %r" % change.get("op")])
    return _verdict(_problems((not change.get("original_kept"), "the original is not kept"),
                              (not change.get("provenance"), "no provenance recorded"),
                              (change["op"] in ("merge", "rename", "delete", "overwrite") and not change.get("redirect"), "no redirect from the old name")))


# 4 ---------------------------------------------------------------------------
EVIDENCE_FOR = {"behavior": {"test", "probe"}, "external fact": {"authoritative source"}, "intent": {"pack text", "documentation"}}


def check_evidence(claim_kind, evidence_kinds):
    """Invariant 4. Which evidence supports which claim. Pack text states intent only:
    it never supports a claim about behavior."""
    if claim_kind not in EVIDENCE_FOR:
        return _verdict(["claim kind must be one of: %s" % ", ".join(sorted(EVIDENCE_FOR))])
    kinds = set(evidence_kinds or ())
    if not kinds & EVIDENCE_FOR[claim_kind]:
        return _verdict(["a %s claim needs %s; got %s" % (claim_kind, " or ".join(sorted(EVIDENCE_FOR[claim_kind])), ", ".join(sorted(kinds)) or "nothing")])
    return _verdict([])


# 5 ---------------------------------------------------------------------------
def count_sources(sources):
    """Invariant 5. Copies count once: sources with the same content hash, or the
    same declared ancestor, are one. Returns the distinct count and the clusters."""
    clusters = {}
    for s in sources:
        key = s.get("ancestor") or hashlib.sha256((s.get("text") or s.get("id") or "").strip().encode()).hexdigest()
        clusters.setdefault(key, []).append(s.get("id"))
    return {"distinct": len(clusters), "clusters": sorted(sorted(v) for v in clusters.values())}


def investigation_priority(stars, forks):
    """Invariant 5. Popularity raises how soon to look, never how much to trust, so
    this returns a priority and a fixed trust of 0. The scale is my choice."""
    pop = max(0, int(stars)) + 2 * max(0, int(forks))
    return {"priority": "high" if pop >= 1000 else "medium" if pop >= 100 else "low", "trust_from_popularity": 0}


# 6 ---------------------------------------------------------------------------
def check_options(options):
    """Invariant 6. A comparison or decision card lists the null option."""
    names = [str(o) for o in options]
    return _verdict(_problems((len(names) < 2, "a comparison needs at least two options"),
                              (not any(OPTION_NULL.search(n) for n in names), "no null option (do nothing / remove / simplify)")))


# 7 ---------------------------------------------------------------------------
def make_field(state, value=None, check=None):
    """Invariant 7. One field carrying its state. Known needs a value; a field that
    was searched for and not found must name the check that searched."""
    if state not in STATES:
        raise ValueError("state must be one of: %s" % "; ".join(STATES))
    if state == "known" and value in (None, ""):
        raise ValueError("a known field needs a value")
    if state != "known" and value not in (None, ""):
        raise ValueError("only a known field carries a value")
    if state == "not found after named check" and not check:
        raise ValueError("name the check that did not find it")
    f = {"state": state}
    if state == "known":
        f["value"] = value
    if check:
        f["check"] = check
    return f


def check_record(record, required):
    """Invariant 7. Every required field is present and in one of the five states. A
    bare value, or a missing field, is the violation: silence reads as 'known'."""
    out = []
    for name in required:
        f = record.get(name)
        if f is None:
            out.append("%s: missing (say unknown or not checked, do not leave it out)" % name)
        elif not isinstance(f, dict) or f.get("state") not in STATES:
            out.append("%s: no state; a bare value does not say how it is known" % name)
        else:
            try:
                make_field(f["state"], f.get("value"), f.get("check"))
            except ValueError as e:
                out.append("%s: %s" % (name, e))
    return _verdict(out)


# 8 ---------------------------------------------------------------------------
def check_claim(claim):
    """Invariant 8. An empirical claim names what was tested. A universal word with
    no scope fails; a scoped claim may still use one, because the scope bounds it."""
    scope = claim.get("scope") or {}
    missing = [k for k in SCOPE_KEYS if not scope.get(k)]
    out = []
    if missing:
        out.append("scope is missing: %s" % ", ".join(missing))
    if UNIVERSAL.search(claim.get("text", "")) and missing:
        out.append("universal wording (%r) without a named test envelope" % UNIVERSAL.search(claim["text"]).group(0))
    return _verdict(out)


# 9 ---------------------------------------------------------------------------
def check_loop(loop):
    """Invariant 9. A loop has a stop rule and an accept-as-is exit with a sunset
    date. A stop rule that is only 'until done' is not a rule."""
    stop = (loop.get("stop_rule") or "").strip().lower()
    return _verdict(_problems((not stop or stop in ("until done", "when done", "forever", "none"), "no real stop rule"),
                              (not (loop.get("accept_as_is") or {}).get("sunset_date"), "no accept-as-is exit with a sunset date")))


# 10 --------------------------------------------------------------------------
def check_analogy(analogy):
    """Invariant 10. An analogy is a hypothesis until it is mapped, bounded and tested
    in the target domain. Returns its status, and passes only when all three exist."""
    out = _problems((not analogy.get("mapping"), "no mapping between the two domains"),
                    (not analogy.get("bounds"), "no statement of where it stops holding"),
                    (not analogy.get("target_test"), "not tested in the target domain"))
    return dict(_verdict(out), status="hypothesis" if out else "tested")


# 11 --------------------------------------------------------------------------
def default_mode(measured=False, trusted=False, reversible=False):
    """Invariant 11. The conservative defaults, as the mode to use when nothing says
    otherwise."""
    return {"scheduling": "parallel only within tested bounds" if measured else "sequential",
            "execution": "normal" if trusted else "sandboxed",
            "irreversible_gate": "none needed" if reversible else "human gate before acting"}


# 12 --------------------------------------------------------------------------
def flag_binding(text):
    """Invariant 12. Wording that suggests law, regulation, policy or a contract. A
    hit means 'review beyond the pipeline gates may be required'. It never means the
    pipeline has handled the requirement, and no hit does not mean none applies."""
    hits = sorted({m.group(0).lower() for m in BINDING_WORDS.finditer(text or "")})
    return {"binding_review_may_be_needed": bool(hits), "words": hits,
            "note": "the gates do not replace that review" if hits else "no wording found; this is not a finding that nothing applies"}


# Requirement map -------------------------------------------------------------
def home_report(package_dir=None):
    """Where each requirement lives. A module counts as present only if its file
    exists. Also checks the digest's own rule that every requirement has exactly one
    primary home."""
    base = package_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__ if "__file__" in globals() else ".")))
    rows, problems = [], []
    codes = [r[1] for r in REQUIREMENTS]
    for req, code, sect, mod, status in REQUIREMENTS:
        exists = bool(mod) and os.path.isfile(os.path.normpath(os.path.join(base, mod)))
        if mod and not exists and status == "present":
            problems.append("%s: module %s is listed as present but the file is missing" % (code, mod))
        rows.append({"code": code, "requirement": req, "section": sect, "module": mod, "file_exists": exists,
                     "status": ("present" if exists and status == "present" else "stub" if exists else "none")})
    if len(codes) != len(set(codes)):
        problems.append("a requirement code is listed twice")
    return {"rows": rows, "problems": problems,
            "built": [r["code"] for r in rows if r["status"] == "present"],
            "stub": [r["code"] for r in rows if r["status"] == "stub"],
            "not_built": [r["code"] for r in rows if r["status"] == "none"],
            "note": "a file's existence is not evidence that it covers its whole section"}


def _raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def run_self_test():
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))
    check("12 invariants numbered 1 to 12, each with a name and a rule", [i[0] for i in INVARIANTS] == list(range(1, 13)) and all(i[1] and i[2] for i in INVARIANTS))
    check("17 requirements, each with a unique code", len(REQUIREMENTS) == 17 and len({r[1] for r in REQUIREMENTS}) == 17)
    check("1 two stages with different jobs pass; the same job twice, no job, or an overlay as a stage fails",
          check_stages([{"name": "S1", "job": "ingest"}, {"name": "S2", "job": "profile"}])["ok"]
          and "S2 and S3 share" in check_stages([{"name": "S2", "job": "Profile"}, {"name": "S3", "job": " profile "}])["problems"][0]
          and "no primary job" in check_stages([{"name": "S4", "job": ""}])["problems"][0]
          and "overlay" in check_stages([{"name": "TRUST", "job": "scan", "is_overlay": True}])["problems"][0])
    ok = {"scanned": True, "sandboxed": True}
    check("2 execution needs a clean scan and a sandbox, each on its own",
          may_execute(ok)["ok"] and not may_execute({"sandboxed": True})["ok"] and not may_execute({"scanned": True})["ok"]
          and not may_execute(dict(ok, scanned="yes"))["ok"] and not may_execute(dict(ok, findings=["secret"]))["ok"]
          and "not scanned yet" in may_execute({})["problems"][0] and len(may_execute({})["problems"]) == 2)
    full = {"op": "merge", "original_kept": True, "provenance": "pack-a", "redirect": "old -> new"}
    check("3 a change that keeps the original, records provenance and leaves a redirect passes; each missing piece fails",
          check_change(full)["ok"] and not check_change(dict(full, original_kept=False))["ok"] and not check_change(dict(full, provenance=""))["ok"]
          and not check_change(dict(full, redirect=None))["ok"] and check_change(dict(full, op="transform", redirect=None))["ok"]
          and not check_change(dict(full, op="delete", redirect=None))["ok"] and check_change(dict(full, op="bogus"))["problems"][0].startswith("unknown operation"))
    check("4 pack text cannot support a behavior claim; a test can",
          not check_evidence("behavior", ["pack text", "documentation"])["ok"] and check_evidence("behavior", ["probe"])["ok"] and check_evidence("behavior", ["test", "pack text"])["ok"]
          and check_evidence("intent", ["documentation"])["ok"] and not check_evidence("intent", ["test"])["ok"]
          and check_evidence("external fact", ["authoritative source"])["ok"] and not check_evidence("external fact", ["test", "pack text"])["ok"]
          and not check_evidence("vibes", ["test"])["ok"] and "nothing" in check_evidence("behavior", [])["problems"][0])
    src = [{"id": "a", "text": "same words"}, {"id": "b", "text": " same words "}, {"id": "c", "text": "other"}, {"id": "d", "text": "x", "ancestor": "root"}, {"id": "e", "text": "y", "ancestor": "root"}]
    check("5 copies and shared ancestry count once", count_sources(src) == {"distinct": 3, "clusters": [["a", "b"], ["c"], ["d", "e"]]} and count_sources([])["distinct"] == 0)
    check("5 popularity moves priority and never trust",
          investigation_priority(5000, 0) == {"priority": "high", "trust_from_popularity": 0} and investigation_priority(50, 25)["priority"] == "medium"
          and investigation_priority(99, 0)["priority"] == "low" and investigation_priority(100, 0)["priority"] == "medium" and investigation_priority(0, 500)["priority"] == "high"
          and investigation_priority(-5, -5)["priority"] == "low" and investigation_priority(999, 0)["priority"] == "medium" and investigation_priority(-2000, 600)["priority"] == "high" and investigation_priority(1000, 0)["priority"] == "high")
    check("6 a comparison needs the null option and at least two options",
          check_options(["keep as is", "rewrite", "do nothing"])["ok"] and check_options(["A", "B", "Remove it"])["ok"] and check_options(["A", "B", "Simplify to one step"])["ok"]
          and not check_options(["A", "B"])["ok"] and not check_options(["do nothing"])["ok"] and not check_options([])["ok"])
    check("7 the five states build; a bad state, a valueless known, a valued unknown and an unnamed check all refuse",
          make_field("known", 5) == {"state": "known", "value": 5} and make_field("unknown") == {"state": "unknown"}
          and make_field("not found after named check", check="grep license") == {"state": "not found after named check", "check": "grep license"}
          and _raises(lambda: make_field("maybe")) and _raises(lambda: make_field("known")) and _raises(lambda: make_field("unknown", 3))
          and _raises(lambda: make_field("not found after named check")) and make_field("not applicable") and make_field("not checked"))
    rec = {"license": make_field("known", "MIT"), "owner": make_field("unknown"), "size": 5, "bad": {"state": "known"}}
    r7 = check_record(rec, ["license", "owner", "size", "bad", "gone"])
    check("7 a missing field, a bare value and an invalid state are each named",
          not r7["ok"] and len(r7["problems"]) == 3 and any(p.startswith("gone: missing") for p in r7["problems"]) and any(p.startswith("size: no state") for p in r7["problems"])
          and any(p.startswith("bad:") and "value" in p for p in r7["problems"]) and check_record(rec, ["license", "owner"])["ok"])
    scope = {k: ["x"] for k in SCOPE_KEYS}
    check("8 a claim names models, versions, harnesses, tools, inputs and budgets; universal wording without them fails",
          check_claim({"text": "Transfers well", "scope": scope})["ok"] and check_claim({"text": "Always works", "scope": scope})["ok"]
          and "universal wording" in check_claim({"text": "This always works"})["problems"][1] and len(check_claim({"text": "ok", "scope": dict(scope, models=[])})["problems"]) == 1
          and "models" in check_claim({"text": "ok", "scope": dict(scope, models=[])})["problems"][0] and not check_claim({"text": "ok"})["ok"]
          and "universal" not in " ".join(check_claim({"text": "tested on one model"})["problems"])
          and all(not check_claim({"text": "ok", "scope": {k: ["x"] for k in SCOPE_KEYS if k != gone}})["ok"] and gone in check_claim({"text": "ok", "scope": {k: ["x"] for k in SCOPE_KEYS if k != gone}})["problems"][0]
                  for gone in ("models", "versions", "harnesses", "tools", "inputs", "budgets")) and len(SCOPE_KEYS) == 6)
    check("9 a loop needs a real stop rule and a dated accept-as-is exit",
          check_loop({"stop_rule": "no new gaps in 2 passes", "accept_as_is": {"sunset_date": "2027-03-01"}})["ok"]
          and not check_loop({"stop_rule": "until done", "accept_as_is": {"sunset_date": "2027-03-01"}})["ok"] and not check_loop({"stop_rule": "when done"})["ok"]
          and not check_loop({"stop_rule": "2 passes"})["ok"] and not check_loop({"stop_rule": "", "accept_as_is": {"sunset_date": "2027-03-01"}})["ok"]
          and not check_loop({"stop_rule": "forever", "accept_as_is": {"sunset_date": "2027-03-01"}})["ok"] and not check_loop({"stop_rule": "none", "accept_as_is": {"sunset_date": "2027-03-01"}})["ok"]
          and not check_loop({"stop_rule": "2 passes", "accept_as_is": {}})["ok"])
    a = {"mapping": "m", "bounds": "b", "target_test": "t"}
    check("10 an analogy stays a hypothesis until mapped, bounded and tested",
          check_analogy(a) == {"ok": True, "problems": [], "status": "tested"} and all(check_analogy(dict(a, **{k: ""}))["status"] == "hypothesis" for k in a)
          and len(check_analogy({})["problems"]) == 3)
    check("11 the conservative defaults are sequential, sandboxed and gated; each lifts only on its own evidence",
          default_mode() == {"scheduling": "sequential", "execution": "sandboxed", "irreversible_gate": "human gate before acting"}
          and default_mode(measured=True)["scheduling"] == "parallel only within tested bounds" and default_mode(trusted=True)["execution"] == "normal"
          and default_mode(reversible=True)["irreversible_gate"] == "none needed" and default_mode(measured=True)["execution"] == "sandboxed")
    b = flag_binding("Handles GDPR data under a contract and our security policy")
    check("12 binding wording is flagged and says the gates do not replace review; no hit is not a clean bill",
          b["binding_review_may_be_needed"] and b["words"] == ["contract", "gdpr", "security policy"] and "do not replace" in b["note"]
          and not flag_binding("a nice poem")["binding_review_may_be_needed"] and "not a finding" in flag_binding("a nice poem")["note"] and flag_binding(None)["words"] == [])
    h = home_report()
    check("the report finds the real modules", {"TRUST", "DIR", "FUND", "DSC", "TACIT", "DED/VAR", "SLM", "SEM"} <= set(h["built"]) and h["problems"] == [])
    check("the report names what is a stub and what is not built, and does not call that complete",
          h["stub"] == ["ART"] and h["not_built"] == ["ADV", "DEC", "CONC", "LAT", "UEP", "WEB", "RAT", "HITL, LOOP"] and "not evidence" in h["note"]
          and len(h["built"]) + len(h["stub"]) + len(h["not_built"]) == 17)
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "pipeline"))
        open(os.path.join(td, "pipeline", "trust_scan.py"), "w").write("x")
        hh = home_report(td)
        check("a missing module file is reported, not assumed", hh["built"] == ["TRUST"] and any("s3_directory.py is listed as present but the file is missing" in p for p in hh["problems"]))
    g = globals()
    saved = g["REQUIREMENTS"]
    g["REQUIREMENTS"] = saved + (saved[0],)
    try:
        dup = home_report()
    finally:
        g["REQUIREMENTS"] = saved
    check("a requirement code listed twice is reported", any("listed twice" in p for p in dup["problems"]) and home_report()["problems"] == [])
    check("every requirement code the digest names has one section", all(r[2] for r in REQUIREMENTS) and dict((r[1], r[2]) for r in REQUIREMENTS)["UEP"] == "16.1" and dict((r[1], r[2]) for r in REQUIREMENTS)["WEB"] == "16.2")
    check("no literal em-dash in this module", "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\ninvariants.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg invariants and requirement map (digest section 0)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--list", action="store_true", help="print the 12 invariants")
    p.add_argument("--homes", action="store_true", help="where each requirement lives in this package")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.list:
        for n, name, rule in INVARIANTS:
            print("%2d %-30s %s" % (n, name, rule))
        return 0
    if a.homes:
        r = home_report()
        if a.json:
            print(json.dumps(r, indent=2))
        else:
            for x in r["rows"]:
                print("%-10s §%-5s %-8s %s" % (x["code"], x["section"], x["status"], x["requirement"]))
            print("\n%d built, %d stub, %d not built. %s" % (len(r["built"]), len(r["stub"]), len(r["not_built"]), r["note"]))
            for pr in r["problems"]:
                print("PROBLEM", pr)
        return 1 if r["problems"] else 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
