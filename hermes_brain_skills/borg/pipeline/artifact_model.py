"""Borg framework basket and artifact model (digest sections 2 and 3, Pass B).

Issue #32. Section 2 says which lens to use for which question. Section 3 defines the
three artifact families, the seven record kinds, the record schema, the typed
relations and the six evidence labels. This module holds them as data and adds the
checks that follow from them: one primary kind per record, every field in one of the
five states, a relation that is allowed to exist, and evidence that fits its claim.

Stdlib only, deterministic, no network. Builds on invariants.py (field states) and
vocabulary.py (layer codes).

Honest limits:
  - A record that passes check_record is well-formed. It is not true. The checks cannot
    see whether a procedure is correct or a source is real.
  - Which relation may join which kinds is only partly in the digest. The endpoint rules
    for equipped-by, fires-on, binds-tool and governed-by are my choice, from the names.
  - The framework basket is a lookup of the digest's table, not advice about your case.
    A keyword match picks candidate rows; it never picks the lens for you.

Usage:
    python -m hermes_brain_skills.borg.pipeline.artifact_model --test
    python -m hermes_brain_skills.borg.pipeline.artifact_model --lens "run in parallel"
    python -m hermes_brain_skills.borg.pipeline.artifact_model --blank Skill
"""
from __future__ import annotations

import argparse
import json
import re
import sys

try:
    from . import invariants as inv
    from . import vocabulary as voc
except ImportError:   # run as a plain script
    import invariants as inv
    import vocabulary as voc

# Section 2 -------------------------------------------------------------------
BASKET = (
    ("How should the catalog be partitioned?", ("MECE", "ontology", "SKOS"), "One primary kind per record; represent overlap with typed relations and facets", "Forcing distinct things into one kind"),
    ("When should a Skill fire?", ("JTBD",), "Describe situation, motivation and observable outcome", "Vague 'helps with X' descriptions"),
    ("What is the unit of work?", ("4C/ID", "HTN", "STRIPS", "Skill tuple"), "Separate task, supporting knowledge, steps, preconditions and effects", "Splitting with no gain in reuse or testability"),
    ("What depends on what?", ("DAG", "DSM"), "Record prerequisites, order and shared-resource edges", "Treating a missing edge as permission to parallelize"),
    ("What do experts leave unsaid?", ("SECI", "tacit-knowledge elicitation", "CTA", "ACTA", "CDM", "RPD"), "Probe cues, exceptions, incidents and what changes a decision", "Assuming one pass captures everything"),
    ("How compact should records be?", ("MDL", "closed-world audit"), "Keep the smallest representation that preserves tested behavior; account for every field", "Treating 'not found' as 'not checked'"),
    ("Is a claim true?", ("characterization tests", "metamorphic tests", "ablation", "controlled comparison"), "Baseline, vary a factor, include null, measure uncertainty", "Treating one run as proof"),
    ("Is old advice still good?", ("scoped Lindy", "Chesterton's fence", "steelman", "via negativa", "inversion", "Goodhart's law"), "Understand, test mechanism, inspect downside, keep, scope, replace or remove", "Equating age or popularity with validity"),
    ("Which option is preferable?", ("MCDA", "one-way/two-way doors", "second-order effects", "FMEA", "Cynefin"), "Use explicit criteria and a fixed tie-breaker (section 12.5)", "Hiding value judgments in one score"),
    ("What can run in parallel?", ("Work/Span", "Amdahl's law", "commutativity", "idempotency"), "Fan out only independent work with compatible effects", "Treating graph width as achieved speedup"),
    ("Can a small model do it?", ("direct-transfer test", "gap localization", "Pareto frontier"), "Test R0, diagnose the Gap, add the cheapest effective rung", "Blanket prompt expansion"),
    ("Does knowledge transfer across domains?", ("structural isomorphism", "analogy as hypothesis"), "Detect, map, bound, test, promote", "Assuming similar wording means similar behavior"),
    ("How should the system improve?", ("OODA", "PDCA", "AAR", "KCS"), "Observe, revise, re-measure, stop on criteria", "Loops without stop rules"),
    ("Does the agent need a state model?", ("BDI",), "Separate beliefs, goals and intentions for stateful Roles", "Applying it to stateless Skills"),
)
_STOP = {"the", "a", "an", "is", "are", "of", "to", "in", "do", "does", "can", "how", "what", "which", "should", "it", "and", "or", "for", "when", "with", "on"}


def _words(text):
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower().replace("'s", "").replace("'", "")) if w not in _STOP and len(w) > 2}


def lens_for(question):
    """Candidate rows for a question, best first, by shared words with the digest's
    question and its framework names. Returns [] when nothing matches. It narrows the
    table; choosing the lens is still your call."""
    q = _words(question)
    scored = []
    for i, (qq, fw, rule, misuse) in enumerate(BASKET):
        hay = _words(qq) | _words(" ".join(fw))
        n = len(q & hay)
        if n:
            scored.append((-n, i, {"question": qq, "frameworks": list(fw), "rule": rule, "misuse": misuse, "shared_words": n}))
    return [r for _, _, r in sorted(scored, key=lambda t: (t[0], t[1]))]


# Section 3.1 and 3.2 ---------------------------------------------------------
FAMILIES = {
    "F1": ("executable/event", ("Trigger", "Skill", "Tool-binding", "Policy")),
    "F2": ("knowledge/scaffold", ("Resource",)),
    "F3": ("agentic/orchestration", ("Skill", "Orchestration", "Role", "Policy")),
}
MEMBER_FAMILY = {
    "hook": "F1", "slash command": "F1", "script": "F1", "binary": "F1", "callable tool": "F1", "config": "F1", "permission": "F1",
    "reference": "F2", "document": "F2", "url": "F2", "template": "F2", "example": "F2", "test": "F2", "evaluation": "F2", "memory": "F2",
    "skill": "F3", "workflow": "F3", "playbook": "F3", "subagent": "F3", "rule file": "F3", "plugin": "F3", "bundle": "F3",
}
KIND_FIELDS = {
    "Role": ("tone", "decision_rules", "loadout", "isolation", "max_fan_out", "preferred_model"),
    "Skill": ("procedure", "io", "preconditions", "postconditions", "validation", "target_model"),
    "Orchestration": ("nodes", "edges", "branches", "joins", "barriers", "failure_containment"),
    "Trigger": ("event", "matcher", "action", "veto", "order", "timeout"),
    "Policy": ("allow_deny", "budgets", "escalation", "tie_breaker_override"),
    "Resource": ("media_type", "slots", "freshness", "intended_use", "executable"),
    "Tool-binding": ("signature", "permissions", "effects", "reversibility", "rate_limit", "idempotency_key", "sandbox"),
}
STATUSES = ("draft", "incubating", "active", "deprecated", "quarantined", "rejected")

# Section 3.3 -----------------------------------------------------------------
COMMON_FIELDS = {
    "Labels": ("preferred_label", "alternate_labels", "old_ids"),
    "Provenance": ("pack", "path", "commit_or_release", "checksum", "license", "owner", "dates", "copy_ancestry"),
    "Conditions": ("jtbd_description", "activation", "anti_conditions", "conditions_preconditions"),
    "Procedure": ("steps", "io_contract", "procedure_postconditions", "procedure_validation"),
    "Resources": ("references", "templates", "examples_positive", "examples_negative"),
    "Policy": ("skill_constraints", "governing_policies"),
    "Target": ("model_profile", "transfer_results", "applicability_envelope", "per_model_variants"),
    "Nuances": ("cues", "thresholds_and_sources", "exceptions", "when_not", "quality_criteria"),
    "Execution": ("side_effect_class", "reversibility_class", "blast_radius", "conc_verdict", "cost_and_latency"),
    "Evidence": ("tests", "traces", "source_spans", "evidence_label_per_field", "confidence", "tested_environment"),
    "Decision": ("decision_card",),
    "Governance": ("advice_audit", "rationales", "web_facts", "gaps", "analogies", "reception_score", "articulation_score", "sunset"),
}
IDENTITY = ("id", "version", "status", "kind", "family", "layer")


def all_fields(kind):
    if kind not in KIND_FIELDS:
        raise ValueError("kind must be one of: %s" % ", ".join(KIND_FIELDS))
    return [f for g in COMMON_FIELDS.values() for f in g] + list(KIND_FIELDS[kind])


def blank_record(kind, ident):
    """A starting record where every field says 'not checked', so nothing is silently
    blank. Resource gets executable=False as known, since the kind requires it."""
    rec = {"id": ident, "version": "0", "status": "draft", "kind": kind, "family": FAMILIES_FOR_KIND(kind)[0], "layer": "L1" if kind != "Role" else "L3"}
    for f in all_fields(kind):
        rec[f] = inv.make_field("not checked")
    if kind == "Resource":
        rec["executable"] = inv.make_field("known", False)
    return rec


def FAMILIES_FOR_KIND(kind):
    return [f for f, (_, ks) in FAMILIES.items() if kind in ks]


def family_of(member):
    """Which family a typical member belongs to, or None. Unknown members are not
    guessed."""
    return MEMBER_FAMILY.get((member or "").strip().lower())


def check_record(rec):
    """Section 3 as one check. Exactly one primary kind; a family that can yield that
    kind; a known status and layer; every field present in one of the five states; a
    Resource that is not executable; a test Resource linked to its Skill."""
    out = []
    kind = rec.get("kind")
    if not isinstance(kind, str) or kind not in KIND_FIELDS:
        out.append("kind must be exactly one of: %s (got %r)" % (", ".join(KIND_FIELDS), kind))
        return {"ok": False, "problems": out}
    for k in ("id", "version"):
        if not rec.get(k):
            out.append("identity: %s is missing" % k)
    if rec.get("status") not in STATUSES:
        out.append("status must be one of: %s" % ", ".join(STATUSES))
    if kind not in FAMILIES.get(rec.get("family"), (None, ()))[1]:
        out.append("family %r cannot yield a %s record" % (rec.get("family"), kind))
    if not voc.valid_code(rec.get("layer")) or not str(rec.get("layer")).startswith("L"):
        out.append("layer must be L0 to L3")
    out += inv.check_record(rec, all_fields(kind))["problems"]
    if kind == "Resource":
        ex = rec.get("executable")
        if not (isinstance(ex, dict) and ex.get("value") is False):
            out.append("a Resource must carry executable: false")
        if rec.get("subtype") == "test" and not rec.get("tests_skill"):
            out.append("a test Resource must link the Skill it tests")
    if rec.get("status") == "active" and any(isinstance(rec.get(f), dict) and rec[f].get("state") == "not checked" for f in ("license", "checksum")):
        out.append("an active record cannot leave license or checksum 'not checked'")
    return {"ok": not out, "problems": out}


# Section 3.4 -----------------------------------------------------------------
RELATIONS = {
    "requires": "Prerequisite; informs skid probes", "part-of": "Composition", "enables": "Composition", "conflicts-with": "Cannot safely or correctly co-occur; can veto",
    "analogous-to": "Bounded cross-domain mapping, with stated limits", "fires-on": "Event link", "binds-tool": "Callable link", "governed-by": "Policy link",
    "variant-of": "Both coexist under different conditions", "replaces": "Supersedes; old ID redirects", "alternative-to": "Runtime choice depends on conditions",
    "equipped-by": "Role loadout", "delegates-to": "Hand-off", "references": "Knowledge link", "templates": "Knowledge link", "has-nuance": "Knowledge link",
    "has-advice": "Rationale link", "decided-by": "Rationale link", "derived-from": "Provenance link",
}
# my choice, from the relation names: (source kinds, target kinds)
ENDPOINTS = {"fires-on": (("Skill", "Orchestration", "Trigger"), ("Trigger",)), "binds-tool": (("Skill", "Orchestration", "Trigger"), ("Tool-binding",)),
             "governed-by": (tuple(KIND_FIELDS), ("Policy",)), "equipped-by": (("Skill", "Tool-binding"), ("Role",))}


def check_relation(rel, kinds=None):
    """A relation is a known type. analogous-to needs stated limits and stays a
    hypothesis until tested; replaces needs a redirect from the old ID; variant-of and
    alternative-to need the conditions that choose between them. kinds maps ids to
    kinds and, when given, turns on the endpoint rules (my choice)."""
    t = rel.get("type")
    if t not in RELATIONS:
        return {"ok": False, "problems": ["unknown relation %r" % (t,)], "status": None}
    out = []
    if not rel.get("from") or not rel.get("to"):
        out.append("a relation needs both ends")
    if rel.get("from") and rel.get("from") == rel.get("to"):
        out.append("a record cannot relate to itself")
    status = None
    if t == "analogous-to":
        a = inv.check_analogy({"mapping": rel.get("mapping"), "bounds": rel.get("limits"), "target_test": rel.get("target_test")})
        out += a["problems"]
        status = a["status"]
    if t == "replaces" and not rel.get("redirect"):
        out.append("replaces needs a redirect from the old ID")
    if t in ("variant-of", "alternative-to") and not rel.get("conditions"):
        out.append("%s needs the conditions that choose between them" % t)
    if kinds and t in ENDPOINTS:
        src, dst = ENDPOINTS[t]
        if kinds.get(rel.get("from")) not in src:
            out.append("%s cannot start at a %s" % (t, kinds.get(rel.get("from"))))
        if kinds.get(rel.get("to")) not in dst:
            out.append("%s cannot end at a %s" % (t, kinds.get(rel.get("to"))))
    return {"ok": not out, "problems": out, "status": status}


def conflicts_veto(relations, ids):
    """Records that a conflicts-with edge can veto: any pair among ids joined by one."""
    s = set(ids)
    return sorted(tuple(sorted((r["from"], r["to"]))) for r in relations if r.get("type") == "conflicts-with" and r.get("from") in s and r.get("to") in s)


# Section 3.5 -----------------------------------------------------------------
EVIDENCE = {
    "behavior-verified": ("what a Skill, tool or hook does", "only within the tested envelope; repeated copies of one case are not independent probes"),
    "source-confirmed": ("external facts, standards and thresholds", "record source, version and date; copied sources count once"),
    "author-stated": ("intent, rationale and scope, including vendor documentation", "not proof of behavior"),
    "reconstructed": ("lost rationale", "should predict held-out behavior; add a sunset"),
    "inferred": ("analogies and model-generated hypotheses", "not production evidence by itself"),
    "repetition-only": ("folklore", "search clue only; never canonical"),
}
CLAIM_LABELS = {"behavior": {"behavior-verified"}, "external fact": {"source-confirmed"}, "intent": {"author-stated", "reconstructed"}, "rationale": {"author-stated", "reconstructed"}}


def check_evidence_item(item, claim_kind):
    """Does this evidence label fit the claim, and does it carry what its label
    demands. Evidence is claim-specific, so one label is never 'best'."""
    label = item.get("label")
    if label not in EVIDENCE:
        return {"ok": False, "problems": ["unknown evidence label %r" % (label,)]}
    out = []
    if claim_kind not in CLAIM_LABELS:
        out.append("claim kind must be one of: %s" % ", ".join(sorted(CLAIM_LABELS)))
    elif label not in CLAIM_LABELS[claim_kind]:
        out.append("%s does not support a %s claim" % (label, claim_kind))
    if label == "behavior-verified" and not item.get("envelope"):
        out.append("name the tested envelope")
    if label == "source-confirmed":
        out += ["record the %s" % k for k in ("source", "version", "date") if not item.get(k)]
    if label == "reconstructed" and not item.get("sunset"):
        out.append("a reconstructed rationale needs a sunset")
    if label == "reconstructed" and not item.get("held_out_prediction"):
        out.append("a reconstructed rationale should predict held-out behavior")
    if label == "inferred" and item.get("production"):
        out.append("inferred evidence is not production evidence by itself")
    if label == "repetition-only" and item.get("canonical"):
        out.append("repetition-only is a search clue and is never canonical")
    return {"ok": not out, "problems": out}


def independent_probes(probes):
    """Repeated copies of one case count once (invariant 5). Each probe has an id and
    optionally a case key; the same case key is one probe."""
    return len({p.get("case") or p.get("id") for p in probes})


def _raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def run_self_test():
    import os
    import tempfile
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))
    check("14 questions, each with frameworks, a rule and a misuse", len(BASKET) == 14 and all(len(r) == 4 and r[1] and r[2] and r[3] for r in BASKET) and len({r[0] for r in BASKET}) == 14)
    top = lens_for("what can run in parallel")
    check("a question finds its row first; an unrelated one finds none",
          top and top[0]["question"] == "What can run in parallel?" and "Amdahl's law" in top[0]["frameworks"] and lens_for("zzz qqq") == [] and lens_for("") == []
          and lens_for("old advice Lindy")[0]["question"] == "Is old advice still good?" and lens_for("BDI state")[0]["frameworks"] == ["BDI"]
          and lens_for("Can a small model transfer")[0]["question"] == "Can a small model do it?")
    check("words of two letters or fewer are not matched on", lens_for("id") == [] and lens_for("ok go") == [])
    check("the best match comes first, and framework names are searched too",
          lens_for("parallel work")[0]["question"] == "What can run in parallel?" and lens_for("parallel work")[0]["shared_words"] == 2 and len(lens_for("parallel work")) >= 2
          and lens_for("Amdahl")[0]["question"] == "What can run in parallel?" and lens_for("Chesterton")[0]["question"] == "Is old advice still good?")
    check("a stop word alone matches nothing", lens_for("the of is") == [] and lens_for("what")== [])
    check("3 families, 7 kinds, each kind reachable from a family", set(FAMILIES) == {"F1", "F2", "F3"} and len(KIND_FIELDS) == 7 and all(FAMILIES_FOR_KIND(k) for k in KIND_FIELDS)
          and FAMILIES_FOR_KIND("Resource") == ["F2"] and FAMILIES_FOR_KIND("Skill") == ["F1", "F3"] and FAMILIES_FOR_KIND("Role") == ["F3"] and FAMILIES_FOR_KIND("Trigger") == ["F1"])
    check("members map to a family; unknown ones are not guessed", family_of("Hook") == "F1" and family_of(" Plugin ") == "F3" and family_of("template") == "F2" and family_of("banana") is None and family_of(None) is None)
    check("each kind's distinctive fields are the digest's", KIND_FIELDS["Role"][0] == "tone" and len(KIND_FIELDS["Tool-binding"]) == 7 and "idempotency_key" in KIND_FIELDS["Tool-binding"] and "executable" in KIND_FIELDS["Resource"]
          and len(KIND_FIELDS["Policy"]) == 4 and len(KIND_FIELDS["Skill"]) == 6)
    check("6 statuses and 12 field groups", len(STATUSES) == 6 and len(COMMON_FIELDS) == 12 and "quarantined" in STATUSES and len(IDENTITY) == 6)
    check("all_fields lists common then kind fields, and refuses an unknown kind", all_fields("Skill")[-1] == "target_model" and "checksum" in all_fields("Skill") and _raises(lambda: all_fields("Gizmo")))
    r = blank_record("Skill", "skill:a")
    check("a blank record is well-formed because every field says 'not checked'", check_record(r)["ok"] and r["family"] == "F1" and r["procedure"] == {"state": "not checked"})
    check("every kind has a valid blank record", all(check_record(blank_record(k, "x:" + k))["ok"] for k in KIND_FIELDS) and blank_record("Role", "r")["layer"] == "L3")

    def bad(**kw):
        x = dict(blank_record("Skill", "s:1"))
        x.update(kw)
        return check_record(x)
    check("a kind that is missing, a list, or invented fails", not bad(kind=None)["ok"] and not bad(kind=["Skill", "Role"])["ok"] and not bad(kind="Gizmo")["ok"] and "exactly one" in bad(kind=["Skill", "Role"])["problems"][0])
    check("identity: id and version are required", "id is missing" in " ".join(bad(id="")["problems"]) and "version is missing" in " ".join(bad(version="")["problems"]))
    check("an unknown status fails; each real status passes", not bad(status="live")["ok"] and all(bad(status=s)["ok"] for s in STATUSES if s != "active"))
    check("Policy may come from F1 or F3", FAMILIES_FOR_KIND("Policy") == ["F1", "F3"] and check_record(dict(blank_record("Policy", "p:1"), family="F1"))["ok"] and check_record(dict(blank_record("Policy", "p:1"), family="F3"))["ok"])
    check("a family that cannot yield the kind fails", not bad(family="F2")["ok"] and not bad(family="F9")["ok"] and bad(family="F3")["ok"] and not bad(family=None)["ok"])
    check("the layer must be L0 to L3", not bad(layer="L4")["ok"] and not bad(layer="G3")["ok"] and not bad(layer=None)["ok"] and bad(layer="L0")["ok"] and bad(layer="L3")["ok"])
    check("a missing field and a bare value both fail, and are named", "procedure: missing" in " ".join(bad(procedure=None)["problems"]) and "io: no state" in " ".join(bad(io="text")["problems"]))
    check("a kind field of another kind does not satisfy this one", any("procedure" in p for p in check_record({k: v for k, v in blank_record("Skill", "s").items() if k != "procedure"})["problems"]))
    check("an active record cannot leave license or checksum unchecked", not bad(status="active")["ok"] and "license or checksum" in bad(status="active")["problems"][0]
          and bad(status="active", license=inv.make_field("known", "MIT"), checksum=inv.make_field("known", "ab12"))["ok"]
          and not bad(status="active", license=inv.make_field("known", "MIT"))["ok"] and not bad(status="active", checksum=inv.make_field("known", "ab"))["ok"])
    res = blank_record("Resource", "res:1")
    check("a Resource must carry executable: false", check_record(res)["ok"] and not check_record(dict(res, executable=inv.make_field("known", True)))["ok"]
          and not check_record(dict(res, executable=inv.make_field("unknown")))["ok"] and not check_record(dict(res, executable=False))["ok"]
          and not check_record(dict(res, executable={"state": "known", "value": 0}))["ok"] and not check_record(dict(res, executable={"state": "known", "value": ""}))["ok"]
          and not check_record(dict(res, executable={"state": "unknown", "value": False}))["ok"])
    check("a test Resource must link its Skill", not check_record(dict(res, subtype="test"))["ok"] and check_record(dict(res, subtype="test", tests_skill="skill:a"))["ok"] and check_record(dict(res, subtype="example"))["ok"])
    check("every relation type is known, 19 of them", len(RELATIONS) == 19 and check_relation({"type": "requires", "from": "a", "to": "b"})["ok"] and not check_relation({"type": "likes", "from": "a", "to": "b"})["ok"])
    check("a relation needs two different ends", not check_relation({"type": "requires", "from": "a"})["ok"] and not check_relation({"type": "requires", "to": "a"})["ok"] and not check_relation({"type": "requires", "from": "a", "to": "a"})["ok"])
    an = {"type": "analogous-to", "from": "a", "to": "b", "mapping": "m", "limits": "l"}
    check("analogous-to needs a mapping and limits and stays a hypothesis until tested",
          check_relation(an)["status"] == "hypothesis" and not check_relation(an)["ok"] and check_relation(dict(an, target_test="t")) == {"ok": True, "problems": [], "status": "tested"}
          and not check_relation(dict(an, limits=""))["ok"] and not check_relation(dict(an, mapping=""))["ok"])
    check("replaces needs a redirect", not check_relation({"type": "replaces", "from": "a", "to": "b"})["ok"] and check_relation({"type": "replaces", "from": "a", "to": "b", "redirect": "a->b"})["ok"])
    check("variant-of and alternative-to need conditions", not check_relation({"type": "variant-of", "from": "a", "to": "b"})["ok"] and not check_relation({"type": "alternative-to", "from": "a", "to": "b"})["ok"]
          and check_relation({"type": "variant-of", "from": "a", "to": "b", "conditions": "small model"})["ok"] and check_relation({"type": "alternative-to", "from": "a", "to": "b", "conditions": "c"})["ok"])
    ks = {"sk": "Skill", "sk2": "Skill", "tr": "Trigger", "tb": "Tool-binding", "po": "Policy", "ro": "Role", "rs": "Resource"}
    check("endpoint rules (my choice) apply only when kinds are given",
          check_relation({"type": "fires-on", "from": "sk", "to": "tr"}, ks)["ok"] and not check_relation({"type": "fires-on", "from": "sk", "to": "sk2"}, ks)["ok"] and check_relation({"type": "fires-on", "from": "sk", "to": "sk2"})["ok"]
          and check_relation({"type": "binds-tool", "from": "sk", "to": "tb"}, ks)["ok"] and not check_relation({"type": "binds-tool", "from": "rs", "to": "tb"}, ks)["ok"]
          and check_relation({"type": "governed-by", "from": "rs", "to": "po"}, ks)["ok"] and not check_relation({"type": "governed-by", "from": "sk", "to": "ro"}, ks)["ok"]
          and check_relation({"type": "equipped-by", "from": "sk", "to": "ro"}, ks)["ok"] and not check_relation({"type": "equipped-by", "from": "ro", "to": "sk"}, ks)["ok"])
    rels = [{"type": "conflicts-with", "from": "a", "to": "b"}, {"type": "requires", "from": "a", "to": "c"}, {"type": "conflicts-with", "from": "d", "to": "c"}]
    check("conflicts-with can veto a pair that is both present, in either order", conflicts_veto(rels, ["b", "a"]) == [("a", "b")] and conflicts_veto(rels, ["a", "c"]) == [] and conflicts_veto(rels, ["d", "c", "a", "b"]) == [("a", "b"), ("c", "d")])
    check("6 evidence labels with a use and a limit", len(EVIDENCE) == 6 and all(len(v) == 2 and v[0] and v[1] for v in EVIDENCE.values()) and "not proof of behavior" in EVIDENCE["author-stated"][1])
    check("a label fits only its own claims",
          check_evidence_item({"label": "behavior-verified", "envelope": "m1"}, "behavior")["ok"] and not check_evidence_item({"label": "author-stated"}, "behavior")["ok"]
          and not check_evidence_item({"label": "behavior-verified", "envelope": "x"}, "external fact")["ok"] and check_evidence_item({"label": "author-stated"}, "intent")["ok"]
          and not check_evidence_item({"label": "source-confirmed", "source": "s", "version": "1", "date": "d"}, "intent")["ok"] and not check_evidence_item({"label": "inferred"}, "behavior")["ok"]
          and not check_evidence_item({"label": "repetition-only"}, "behavior")["ok"] and not check_evidence_item({"label": "behavior-verified", "envelope": "x"}, "vibes")["ok"] and check_evidence_item({"label": "nope"}, "behavior")["problems"] == ["unknown evidence label 'nope'"])
    check("behavior-verified names its envelope", not check_evidence_item({"label": "behavior-verified"}, "behavior")["ok"] and "envelope" in check_evidence_item({"label": "behavior-verified"}, "behavior")["problems"][0])
    sc = {"label": "source-confirmed", "source": "RFC", "version": "2", "date": "2026-01-01"}
    check("source-confirmed needs source, version and date, each", check_evidence_item(sc, "external fact")["ok"] and all(not check_evidence_item(dict(sc, **{k: ""}), "external fact")["ok"] and k in check_evidence_item(dict(sc, **{k: ""}), "external fact")["problems"][0] for k in ("source", "version", "date")))
    rc = {"label": "reconstructed", "sunset": "2027-01-01", "held_out_prediction": "p"}
    check("reconstructed needs a sunset and a held-out prediction", check_evidence_item(rc, "rationale")["ok"] and not check_evidence_item(dict(rc, sunset=None), "rationale")["ok"] and not check_evidence_item(dict(rc, held_out_prediction=None), "rationale")["ok"])
    check("inferred is never production evidence and repetition-only is never canonical", check_evidence_item({"label": "inferred"}, "intent") == {"ok": False, "problems": ["inferred does not support a intent claim"]}
          and any("not production evidence" in x for x in check_evidence_item({"label": "inferred", "production": True}, "intent")["problems"])
          and any("never canonical" in x for x in check_evidence_item({"label": "repetition-only", "canonical": True}, "intent")["problems"])
          and not any("canonical" in x for x in check_evidence_item({"label": "repetition-only"}, "intent")["problems"])
          and not any("production" in x for x in check_evidence_item({"label": "inferred"}, "intent")["problems"]))
    check("copies of one case are one probe", independent_probes([{"id": 1, "case": "x"}, {"id": 2, "case": "x"}, {"id": 3}]) == 2 and independent_probes([]) == 0)
    check("no literal em-dash in this module", "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nartifact_model.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg framework basket and artifact model (digest sections 2 and 3)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--lens", metavar="QUESTION", help="candidate frameworks for a question")
    p.add_argument("--blank", metavar="KIND", help="print a blank record of this kind as JSON")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.lens:
        hits = lens_for(a.lens)
        print(json.dumps(hits[:3], indent=2) if hits else "no row matches; pick the lens yourself")
        return 0
    if a.blank:
        print(json.dumps(blank_record(a.blank, "new:1"), indent=2))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
