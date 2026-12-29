"""Borg ART + TRUST: absorbing artifacts safely (digest section 5, Pass B).

Issue #32. Section 5 covers source adapters (what each artifact source maps to),
harness conventions (formats to recognize, not guarantees), absorption rules, and
TRUST checks (fail → quarantine + G2 review). This module holds those tables and
adds the checks that follow: what records a source creates, how a kind is probed in
a sandbox, what a TRUST check result means, how to build a risk profile, and what
to do when documented and observed behavior disagree.

Stdlib only, deterministic, no network. It describes; it does not absorb anything
or run any probe.

Honest limits:
  - The mapping rules are taken from the digest. How well a real adapter follows
    them is outside this module.
  - Which RV applies to an observed effect is left to the caller; this module only
    records the profile.
  - TRUST check names are the digest's eight checks. Whether a real scan covers
    each one is the scanner's job, not this module's.
  - A probe is sandboxed by convention here. The module cannot enforce that.

Usage:
    python -m hermes_brain_skills.borg.pipeline.art_trust --test
    python -m hermes_brain_skills.borg.pipeline.art_trust --adapter "MCP / function / API tool"
    python -m hermes_brain_skills.borg.pipeline.art_trust --trust license fail
"""
from __future__ import annotations

import argparse
import sys
import hashlib

# 5.1 -------------------------------------------------------------------------
ADAPTERS = {
    "Hook / event configuration": {
        "creates": ("Trigger", "Policy if it can block"),
        "rule": "Preserve event, matcher, action, order and timeout; probe whether it blocks.",
    },
    "Slash command": {
        "creates": ("Skill entrypoint", "Orchestration entry"),
        "rule": "Thin wrapper → alias; placeholders → inputs.",
    },
    "Script / binary": {
        "creates": ("Resource for source", "Tool-binding if callable"),
        "rule": "Static scan + sandbox probe → observed effects and reversibility.",
    },
    "MCP / function / API tool": {
        "creates": ("Tool-binding",),
        "rule": "Preserve signature, authorization, rate limits, permissions and effects.",
    },
    "Permission / configuration file": {
        "creates": ("Policy",),
        "rule": "Split allow, deny, budget and escalation.",
    },
    "Reference / document / URL": {
        "creates": ("Resource",),
        "rule": "Record source, freshness and intended use.",
    },
    "Template / example": {
        "creates": ("Resource",),
        "rule": "Record input slots; tag positive and negative examples.",
    },
    "Test / evaluation": {
        "creates": ("Resource subtype linked to its Skill",),
        "rule": "Record oracle, cases, scope and known limits.",
    },
    "Memory": {
        "creates": ("Resource",),
        "rule": "Record scope, freshness and retention.",
    },
    "Skill folder": {
        "creates": ("Skill", "Resources", "Tool-bindings"),
        "rule": "Split by kind; description → activation.",
    },
    "Workflow / playbook": {
        "creates": ("Orchestration graph",),
        "rule": "Make branches, joins, barriers and failure paths explicit.",
    },
    "Subagent": {
        "creates": ("Role", "Loadout"),
        "rule": "Split reusable inline procedures into Skills.",
    },
    "Rule file": {
        "creates": ("Policy", "Role default"),
        "rule": "One rule per record; absolute rules → TACIT + ADV scan.",
    },
    "Plugin / bundle": {
        "creates": ("Temporary container",),
        "rule": "Unpack recursively; members derived-from the bundle.",
    },
}

# 5.2 -------------------------------------------------------------------------
CONVENTIONS = {
    "Lifecycle hook": {
        "marker": "Event, matcher, command; possibly a blocking exit status",
        "maps_to": "Trigger; blocking → Policy",
        "verify": "Probe each event and each tool type the hook claims to guard.",
    },
    "Skill folder": {
        "marker": "SKILL.md with metadata and bundled resources",
        "maps_to": "Skill + linked records",
        "verify": "Check current metadata format and invocation behavior.",
    },
    "Slash command": {
        "marker": "Prompt or command file with arguments",
        "maps_to": "Skill entrypoint or alias",
        "verify": "Check argument handling, defaults and errors.",
    },
    "Subagent definition": {
        "marker": "Metadata such as name, description, tools or model",
        "maps_to": "Role + Loadout",
        "verify": "Verify actual permissions and model selection.",
    },
    "Rule / instruction file": {
        "marker": "Project- or editor-scoped instructions, possibly with globs",
        "maps_to": "Policy / Role defaults",
        "verify": "Test scope matching and precedence.",
    },
    "MCP server configuration": {
        "marker": "Server command, arguments and environment",
        "maps_to": "Tool-binding",
        "verify": "Check authorization, network, side effects and secrets.",
    },
    "Plugin manifest": {
        "marker": "Bundle of commands, agents, hooks or Skills",
        "maps_to": "Container",
        "verify": "Unpack, classify and test each member.",
    },
}

PROBE_BY_KIND = {
    "Trigger": "Hook fires and blocks as intended",
    "Skill entrypoint": "Command invokes",
    "Resource": "Template renders / loads",
    "Orchestration": "Workflow dry-runs",
    "Role": "Loadout resolves",
    "Tool-binding": "Tool schema works",
}

# 5.3 -------------------------------------------------------------------------
ABSORPTION_RULES = (
    "One record has one primary kind; split and link composite sources.",
    "Distinguish a procedure, alias, event trigger and orchestration entry.",
    "Keep the verbatim original as the golden variant and R0 baseline.",
    "Test each kind in a sandbox: hook fires and blocks as intended; command invokes; template renders; workflow dry-runs; loadout resolves; tool schema works.",
    "De-duplicate within a kind before across kinds.",
    "Propagate a risk profile, not a vague single score: conservatively union tool effects; record the highest reversibility class and all affected resources.",
    "Resources never execute. Every merge retains redirects.",
    "Record exact tool and harness versions in the applicability envelope.",
)


def risk_profile(tool_effects):
    """Conservatively union tool effects from a list of {tool, effects, reversibility,
    resources}. Returns the union of effects, the highest reversibility class, and the
    union of affected resources. Reversibility classes are L1 (reversible), L2
    (partially reversible), L3 (irreversible); higher numbers dominate."""
    order = {"L1": 1, "L2": 2, "L3": 3}
    effects = set()
    resources = set()
    worst = "L1"
    for e in tool_effects:
        effects.update(e.get("effects", ()))
        resources.update(e.get("resources", ()))
        rv = e.get("reversibility")
        if rv in order and order[rv] > order[worst]:
            worst = rv
    return {
        "effects": sorted(effects),
        "resources": sorted(resources),
        "reversibility": worst,
    }


def resolve_disagreement(documented, observed, source, version, tool_path):
    """Documented = author-stated claim; observed = sandbox probe result. If they
    disagree, use the safer behavior and record a tacit scar. Returns (behavior,
    scar) where scar is None when they agree."""
    if documented == observed:
        return documented, None
    return ("safer behavior: %s over %s (source %s, version %s, tool %s)"
            % (observed, documented, source, version, tool_path),
            "tacit scar: documented and observed behavior disagree for %s at %s"
            % (source, tool_path))


def _checksum(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def record_envelope(tool, harness, version):
    """The digest's envelope field: exact tool and harness versions pinned."""
    return {"tool": tool, "harness": harness, "version": version,
            "checksum_of": None}


# 5.4 -------------------------------------------------------------------------
TRUST_CHECKS = {
    "license": ("Missing or incompatible license", "Metadata only until cleared"),
    "secrets": ("Keys, tokens, private data (incl. MCP env)", "Block; redact safely; notify owner"),
    "prompt_injection": ("Override instructions, exfiltration attempts, hidden or directional characters",
                         "Treat as data and isolate; don't rely on stripping alone"),
    "dangerous_commands": ("Destructive shell, remote script piped to shell, unrestricted network",
                           "Sandbox; deny by default; SEQ-ONLY"),
    "supply_chain": ("Unpinned fetches, checksum mismatch", "Pin and verify; vendor; or reject"),
    "permission_creep": ("Tools beyond the stated purpose", "Narrow allow-list"),
    "runtime_probe": ("Hidden writes or network calls", "Diff sandbox state; record observed effects"),
    "guardrail_reality": ("Safety hook fails to block some tool path",
                          "Probe per tool type; never count an unverified hook as a control"),
}
EXECUTION_RULE = "All probes are sandboxed; no production credentials; network off unless the test requires controlled access."


def trust_verdict(check_name, passed, details=""):
    """Result of one TRUST check. Any fail means quarantine and G2 review. Returns
    (verdict, action, quarantined). Unknown check names are refused."""
    if check_name not in TRUST_CHECKS:
        raise ValueError("unknown TRUST check %r" % (check_name,))
    if passed:
        return {"verdict": "pass", "action": "none", "quarantined": False}
    detects, action = TRUST_CHECKS[check_name]
    return {"verdict": "fail", "action": action,
            "quarantined": True,
            "details": ("quarantine + G2 review: %s detected (%s)" % (detects, details)) if details
            else "quarantine + G2 review: %s detected" % detects}


def golden_record(text):
    """Keep the verbatim original as the golden variant, with its checksum as R0."""
    return {"golden": text, "checksum": _checksum(text)}


def _raises(fn):
    try:
        fn()
    except (ValueError, KeyError):
        return True
    return False


def run_self_test():
    import os
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))
    check("14 adapters, 7 conventions, 8 absorption rules, 8 TRUST checks",
          len(ADAPTERS) == 14 and len(CONVENTIONS) == 7 and len(ABSORPTION_RULES) == 8
          and len(TRUST_CHECKS) == 8)
    check("each adapter names what it creates and a mapping rule",
          all(len(v["creates"]) >= 1 and v["rule"] for v in ADAPTERS.values()))
    check("each convention has a marker, mapping and verification",
          all(len(v["marker"]) and v["maps_to"] and v["verify"] for v in CONVENTIONS.values()))
    def all_non_empty(rules):
        return all(r.strip() for r in rules)

    check("every absorption rule is non-empty", all_non_empty(ABSORPTION_RULES)
          and not all_non_empty(list(ABSORPTION_RULES) + [""])
          and "one primary kind" in ABSORPTION_RULES[0].lower()
          and "resources never execute" in ABSORPTION_RULES[6].lower())
    def all_checks_have_detects_and_action(checks):
        return all(len(d[0]) and d[1] for d in checks.values())

    check("each TRUST check names what it detects and its action",
          all_checks_have_detects_and_action(TRUST_CHECKS)
          and not all_checks_have_detects_and_action(dict(TRUST_CHECKS, bad=("", "x"))))
    check("adapters cover the digest's sources", "Hook / event configuration" in ADAPTERS
          and "MCP / function / API tool" in ADAPTERS and "Plugin / bundle" in ADAPTERS)
    check("conventions cover the digest's formats", "Lifecycle hook" in CONVENTIONS
          and "MCP server configuration" in CONVENTIONS and "Plugin manifest" in CONVENTIONS)
    check("probes exist for each probed kind",
          "Hook fires and blocks as intended" == PROBE_BY_KIND["Trigger"]
          and "Command invokes" == PROBE_BY_KIND["Skill entrypoint"]
          and "Tool schema works" == PROBE_BY_KIND["Tool-binding"])
    ad = adapt("Hook / event configuration")
    check("adapter lookup returns creates + rule",
          ad["creates"] == ("Trigger", "Policy if it can block")
          and "probe whether it blocks" in ad["rule"])
    ad = adapt("MCP / function / API tool")
    check("MCP adapter creates Tool-binding", ad["creates"] == ("Tool-binding",))
    try:
        adapt("banana")
        check("unknown adapter raises ValueError", False)
    except ValueError:
        check("unknown adapter raises ValueError", True)
    except Exception:
        check("unknown adapter raises ValueError", False)
    cn = convention("Lifecycle hook")
    check("convention lookup", cn["maps_to"] == "Trigger; blocking → Policy"
          and "Probe each event" in cn["verify"])
    try:
        convention("banana")
        check("unknown convention raises ValueError", False)
    except ValueError:
        check("unknown convention raises ValueError", True)
    except Exception:
        check("unknown convention raises ValueError", False)
    rp = risk_profile([{"tool": "a", "effects": ("write",), "reversibility": "L2", "resources": ("x",)},
                       {"tool": "b", "effects": ("network",), "reversibility": "L1", "resources": ("y",)}])
    check("risk profile unions effects/resources and takes the worst RV",
          rp["effects"] == ["network", "write"] and rp["resources"] == ["x", "y"] and rp["reversibility"] == "L2")
    check("all L1 stays L1", risk_profile([{"tool": "a", "effects": (), "reversibility": "L1", "resources": ()}])["reversibility"] == "L1")
    check("unknown RV is ignored, not crashed", risk_profile([{"tool": "a", "effects": (), "reversibility": "L9", "resources": ()}])["reversibility"] == "L1")
    v = trust_verdict("license", True)
    check("a pass is never quarantined", v == {"verdict": "pass", "action": "none", "quarantined": False})
    v = trust_verdict("secrets", False)
    check("a fail is quarantined with G2", v["verdict"] == "fail" and v["quarantined"] is True
          and "G2" in v["details"] and "Block" in v["action"] and "detected" in v["details"])
    v = trust_verdict("guardrail_reality", False, "hook misses slash commands")
    check("fail includes details when given", "hook misses slash commands" in v["details"])
    check("all 8 checks fail to quarantine + G2",
          all(trust_verdict(c, False)["verdict"] == "fail" and trust_verdict(c, False)["quarantined"] is True
              and "G2" in trust_verdict(c, False)["details"] for c in TRUST_CHECKS))
    try:
        trust_verdict("vibes", False)
        check("unknown trust check raises ValueError", False)
    except ValueError:
        check("unknown trust check raises ValueError", True)
    except Exception:
        check("unknown trust check raises ValueError", False)
    gr = golden_record("original text here")
    check("golden record keeps the verbatim text and a checksum",
          gr["golden"] == "original text here" and len(gr["checksum"]) == 16 and gr["checksum"] == _checksum("original text here"))
    env = record_envelope("claude", "mcp", "0.4.2")
    check("envelope pins tool, harness and version",
          env["tool"] == "claude" and env["harness"] == "mcp" and env["version"] == "0.4.2")
    beh, scar = resolve_disagreement("blocks X", "blocks X", "s", "v", "t")
    check("agreement means no scar", beh == "blocks X" and scar is None)
    beh, scar = resolve_disagreement("blocks X", "does not block", "s", "v", "t")
    check("disagreement uses safer behavior and records a scar",
          "safer behavior" in beh and "does not block" in beh and scar is not None and "tacit scar" in scar)
    check("execution rule is present", "no production credentials" in EXECUTION_RULE and "sandboxed" in EXECUTION_RULE)
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nart_trust.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def adapt(source_type):
    if source_type not in ADAPTERS:
        raise ValueError("unknown adapter %r" % (source_type,))
    return {"source": source_type, "creates": ADAPTERS[source_type]["creates"], "rule": ADAPTERS[source_type]["rule"]}


def convention(name):
    if name not in CONVENTIONS:
        raise ValueError("unknown convention %r" % (name,))
    c = CONVENTIONS[name]
    return {"name": name, "marker": c["marker"], "maps_to": c["maps_to"], "verify": c["verify"]}


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg ART + TRUST: absorbing artifacts safely (digest section 5)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--adapter", metavar="SOURCE", help="show the adapter for a source type")
    p.add_argument("--convention", metavar="NAME", help="show a harness convention")
    p.add_argument("--trust", nargs=2, metavar=("CHECK", "PASS_OR_FAIL"), help="run one TRUST check; pass or fail")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.adapter:
        try:
            d = adapt(a.adapter)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s → %s" % (d["source"], ", ".join(d["creates"])))
        print("  rule: %s" % d["rule"])
        return 0
    if a.convention:
        try:
            d = convention(a.convention)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s → %s" % (d["name"], d["marker"], d["maps_to"]))
        print("  verify: %s" % d["verify"])
        return 0
    if a.trust:
        check_name, pf = a.trust
        if pf not in ("pass", "fail"):
            print("error: second argument must be pass or fail")
            return 2
        try:
            v = trust_verdict(check_name, pf == "pass")
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s → %s%s" % (check_name, pf.upper(), v["action"],
                                  ("  %s" % v["details"]) if v.get("details") else ""))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
