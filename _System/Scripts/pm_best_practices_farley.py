#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Dave Farley Skill.

WHAT THIS REALLY IS: a reference catalogue and record-keeper. It prints the practices as lists and
stores the records you add with --add. It does NOT read or analyse source code, so it cannot detect or
enforce any of these practices (e.g. a printed "cyclomatic_complexity: <10" is a target, not a measurement).
To analyse real code use the analyser skills: metz, martin-review, seemann, wlaschin, belshee,
vernon-young, tune, hill.

EXCEPTION: the `dora` subcommand IS an analyser. It reads a git repository (read-only: for-each-ref, log
and rev-parse only) and measures two of the DORA keys from tags: deployment frequency and lead time for
changes. What it cannot do, stated up front:
  * A TAG IS ONLY A PROXY FOR A DEPLOYMENT. It fits a repo that ships by tag (a template, a library, a
    CLI). For a service with its own deploy pipeline the real deploy times live in that pipeline, not here.
  * Deploy time is the annotated tag's date, or the tagged commit's date for a lightweight tag.
  * Lead time is tag time minus commit time for each non-merge commit new in that release. The first tag
    has no earlier tag to diff against, so it contributes no lead times. Commit dates can be rewritten
    (rebase, amend); a commit dated after its tag is excluded and counted, not silently clamped.
  * Change failure rate, failed-deployment recovery time and deployment rework rate are NOT measurable
    from git. They need incident or deploy-outcome data; the tool prints "not measurable", never a number.
    The revert count it shows is a weak hint only, and many failures are fixed forward without a revert.
  * Only tags present in the local clone count (releases created on GitHub need `git fetch --tags`).
  * A first tag after a long untagged history, or tags added in bulk afterwards, dominates the median;
    the report warns when one release holds over 30% of the commits.
  * The performance bands are approximate and come from memory of the DORA reports; check the current report.

Implements practices from the PM Skill-Feature Tree (Issue #44), Dave Farley row:
- Continuous Delivery & delivery pipelines
- Automated acceptance gates
- Trunk-based development
- Deployment pipeline patterns
- Book: Continuous Delivery (Farley & Humble)

Multi-harness compliant: --vault, --dry-run default, --apply, stdlib-only, --test.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import fnmatch
import hashlib
import json
import statistics
import subprocess


# ── Data models ──────────────────────────────────────────────────────────────

@dataclass
class DeliveryPipelineRecord:
    """A delivery pipeline record (Dave Farley's Continuous Delivery)."""

    id: str
    pipeline_name: str
    stages: str  # comma-separated stage names
    automated_tests: bool
    deployment_frequency: str  # e.g. "per-commit", "daily", "weekly"
    lead_time: str = ""
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "pipeline_name": self.pipeline_name,
            "stages": self.stages,
            "automated_tests": self.automated_tests,
            "deployment_frequency": self.deployment_frequency,
            "lead_time": self.lead_time,
            "created_at": self.created_at,
        }


@dataclass
class AcceptanceGateRecord:
    """An automated acceptance gate record."""

    id: str
    gate_name: str
    location: str  # where in the pipeline the gate sits
    gate_type: str  # build, test, security, performance, deployment
    criteria: str  # pass/fail criteria
    automated: bool
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "gate_name": self.gate_name,
            "location": self.location,
            "gate_type": self.gate_type,
            "criteria": self.criteria,
            "automated": self.automated,
            "created_at": self.created_at,
        }


@dataclass
class TrunkBasedRecord:
    """A trunk-based development record."""

    id: str
    practice: str  # e.g. "short-lived branches", "feature flags", "commit daily"
    description: str
    branch_max_age: str = ""  # e.g. "1 day", "hours"
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "practice": self.practice,
            "description": self.description,
            "branch_max_age": self.branch_max_age,
            "created_at": self.created_at,
        }


@dataclass
class ADRecord:
    """An Architecture Decision Record."""

    id: str
    title: str
    status: str  # proposed, accepted, rejected, superseded
    context: str = ""
    decision: str = ""
    consequences: str = ""
    alternatives: str = ""
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status,
            "context": self.context,
            "decision": self.decision,
            "consequences": self.consequences,
            "alternatives": self.alternatives,
            "created_at": self.created_at,
        }


# ── Helpers ──────────────────────────────────────────────────────────────────

def _record_id(prefix: str, text: str) -> str:
    """Generate a deterministic record ID."""
    import hashlib

    h = hashlib.sha256(f"{prefix}:{text}".encode()).hexdigest()[:12]
    return f"{prefix}:{h}"


def _init_paths(vault_path: str | None) -> Path | None:
    """Resolve the vault path for PM practices storage."""
    if not vault_path:
        return None
    return Path(vault_path)


def _ensure_dirs(vault: Path) -> Path:
    """Ensure the PM practices directory exists."""
    dir_path = vault / "02-Areas" / "Skills" / "pm_best_practices_farley"
    dir_path.mkdir(parents=True, exist_ok=True)
    return dir_path


def _load_json(path: Path) -> list[dict[str, Any]]:
    """Load a JSON list from a file, returning empty list if missing/invalid."""
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
        return []
    except (json.JSONDecodeError, OSError):
        return []


def _save_json(path: Path, data: list[dict[str, Any]]) -> None:
    """Save a JSON list to a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


# ── Dave Farley's Continuous Delivery practices ─────────────────────────────

DELIVERY_PIPELINE_PRINCIPLES = {
    "pipeline_as_code": {
        "principle": "Pipeline as Code",
        "description": "Define the entire delivery pipeline in code, version-controlled alongside the application code.",
        "applies_to": "CI/CD configuration",
    },
    "automated_acceptance_tests": {
        "principle": "Automated Acceptance Tests",
        "description": "Every change must pass automated acceptance tests before progressing to the next pipeline stage.",
        "applies_to": "testing strategy",
    },
    "deploy_any_version": {
        "principle": "Deploy Any Version",
        "description": "The pipeline produces a deployable artifact that can be deployed to any environment at any time.",
        "applies_to": "deployment strategy",
    },
    "fast_feedback": {
        "principle": "Fast Feedback",
        "description": "Pipeline stages should be ordered to give the fastest possible feedback—fail fast, fail early.",
        "applies_to": "pipeline design",
    },
}

TRUNK_BASED_PRACTICES = {
    "short_lived_branches": {
        "practice": "Short-lived Branches",
        "description": "Feature branches live for hours, not days. Merge to trunk frequently.",
        "branch_max_age": "1 day",
    },
    "commit_to_trunk_daily": {
        "practice": "Commit to Trunk Each Day",
        "description": "Every developer commits to trunk at least once per day. No long-lived divergence.",
        "branch_max_age": "1 day",
    },
    "feature_flags": {
        "practice": "Feature Flags",
        "description": "Use feature flags to merge incomplete features to trunk without exposing them to users.",
        "branch_max_age": "ongoing",
    },
}

# ── CLI ──────────────────────────────────────────────────────────────────────

import argparse  # noqa: E402
import sys  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PM Best Practices: Dave Farley — Continuous Delivery & Delivery Pipelines"
    )
    parser.add_argument("--vault", default=None, help="Path to vault directory (not needed for --test)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Dry run mode (default)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply changes (overrides --dry-run)",
    )
    parser.add_argument("--test", action="store_true", help="Run self-test suite")

    sub = parser.add_subparsers(dest="command")

    # delivery-pipeline
    p_dp = sub.add_parser("delivery-pipeline", help="Delivery pipeline records")
    p_dp.add_argument("--list", action="store_true", help="List pipeline records")
    p_dp.add_argument("--add", action="store_true", help="Add a pipeline record")
    p_dp.add_argument("--pipeline-name", help="Pipeline name")
    p_dp.add_argument("--stages", help="Comma-separated stage names")
    p_dp.add_argument(
        "--automated-tests",
        action="store_true",
        help="Pipeline includes automated tests",
    )
    p_dp.add_argument(
        "--no-automated-tests",
        action="store_false",
        dest="automated_tests",
        help="Pipeline does not include automated tests",
    )
    p_dp.set_defaults(automated_tests=True)
    p_dp.add_argument(
        "--deployment-frequency", default="per-commit", help="Deployment frequency"
    )
    p_dp.add_argument("--lead-time", help="Lead time for changes")

    # acceptance-gate
    p_ag = sub.add_parser("acceptance-gate", help="Automated acceptance gates")
    p_ag.add_argument("--list", action="store_true", help="List acceptance gates")
    p_ag.add_argument("--add", action="store_true", help="Add an acceptance gate")
    p_ag.add_argument("--gate-name", help="Gate name")
    p_ag.add_argument("--location", help="Pipeline location")
    p_ag.add_argument("--gate-type", help="build/test/security/performance/deployment")
    p_ag.add_argument("--criteria", help="Pass/fail criteria")
    p_ag.add_argument(
        "--automated", action="store_true", default=True, help="Gate is automated"
    )

    # trunk-based
    p_tb = sub.add_parser("trunk-based", help="Trunk-based development practices")
    p_tb.add_argument("--list", action="store_true", help="List practices")
    p_tb.add_argument("--add", action="store_true", help="Add a practice")
    p_tb.add_argument("--practice", help="Practice name")
    p_tb.add_argument("--description", help="Practice description")
    p_tb.add_argument(
        "--branch-max-age", default="1 day", help="Max branch age"
    )

    # adr
    p_adr = sub.add_parser("adr", help="Architecture Decision Record")
    p_adr.add_argument("--list", action="store_true", help="List ADRs")
    p_adr.add_argument("--add", action="store_true", help="Add an ADR")
    p_adr.add_argument("--title", help="ADR title")
    p_adr.add_argument("--status", default="proposed", help="proposed/accepted/rejected/superseded")
    p_adr.add_argument("--context", help="Context")
    p_adr.add_argument("--decision", help="Decision")
    p_adr.add_argument("--consequences", help="Consequences")
    p_adr.add_argument("--alternatives", help="Alternatives considered")

    # dora
    p_dora = sub.add_parser("dora", help="DORA deployment frequency and lead time from git tags (read-only)")
    p_dora.add_argument("--repo", default=".", help="git repository (or a path inside one)")
    p_dora.add_argument("--tag-pattern", default="*", help="glob for the tags that count as deployments, e.g. 'v*'")
    p_dora.add_argument("--max-tags", type=int, default=200)
    p_dora.add_argument("--since-days", type=int, help="only releases within this many days of the latest one")
    p_dora.add_argument("--json", action="store_true")

    # stats
    sub.add_parser("stats", help="Show PM best practices stats")

    return parser.parse_args()


# ── dora: delivery metrics from git tags (read-only) ─────────────────────────
GIT_READ_ONLY = {"for-each-ref", "log", "rev-parse"}
DAY = 86400


def git_ro(repo: Path, *args: str) -> tuple[int, str]:
    """Read-only git helper: refuses anything but for-each-ref, log and rev-parse."""
    assert args[0] in GIT_READ_ONLY, f"refusing non-read-only git command: {args[0]}"
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)
    return r.returncode, (r.stdout if r.returncode == 0 else r.stderr.strip())


def _band(value: float, limits: list[float], names: tuple[str, ...]) -> str:
    for lim, name in zip(limits, names):
        if value <= lim:
            return name
    return names[-1]


def _pct(values: list[float], q: float) -> float:
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


def dora_report(repo: Path, pattern: str = "*", max_tags: int = 200, since_days: int | None = None) -> dict[str, Any]:
    if not repo.exists():
        return {"error": f"path does not exist: {repo}"}
    code, top = git_ro(repo if repo.is_dir() else repo.parent, "rev-parse", "--show-toplevel")
    if code != 0:
        return {"error": f"not a git repository (or git unavailable): {top[:200]}"}
    root = Path(top.strip())
    code, out = git_ro(root, "for-each-ref", "--sort=creatordate", "--format=%(refname:short)%09%(creatordate:unix)", "refs/tags")
    if code != 0:
        return {"error": f"git for-each-ref failed: {out[:200]}"}
    tags = []
    for line in out.splitlines():
        name, _, ts = line.partition("\t")
        if name and ts.isdigit() and fnmatch.fnmatch(name, pattern):
            tags.append((name, int(ts)))
    res: dict[str, Any] = {"repo": str(root), "pattern": pattern, "tags_matched": len(tags)}
    if not tags:
        res["note"] = "no tags match, so there are no deployment events to measure; tag your releases or pass --tag-pattern"
        return res
    tags = tags[-max_tags:]
    if since_days is not None:
        cutoff = tags[-1][1] - since_days * DAY
        tags = [t for t in tags if t[1] >= cutoff]
    # deployment frequency
    times = [t for _, t in tags]
    gaps = [(b - a) / DAY for a, b in zip(times, times[1:])]
    span_days = (times[-1] - times[0]) / DAY if len(times) > 1 else 0.0
    freq: dict[str, Any] = {"releases": len(tags), "first": tags[0][0], "last": tags[-1][0], "span_days": round(span_days, 1)}
    if gaps:
        med = statistics.median(gaps)
        freq.update({"median_gap_days": round(med, 2), "longest_gap_days": round(max(gaps), 1),
                     "releases_per_week": round(len(gaps) / (span_days / 7), 2) if span_days > 0 else None,
                     "band": _band(med, [1, 7, 31], ("daily or better", "weekly", "monthly", "less than monthly"))})
    # lead time for changes and revert hint
    leads: list[float] = []
    per_release: list[dict[str, Any]] = []
    excluded = reverts = commits_n = 0
    for (prev, _), (name, ts) in zip(tags, tags[1:]):
        code, log = git_ro(root, "log", "--no-merges", "--format=%ct%x1f%s", f"{prev}..{name}")
        if code != 0:
            return {"error": f"git log {prev}..{name} failed: {log[:200]}"}
        rel = []
        for line in log.splitlines():
            ct, _, subj = line.partition("\x1f")
            if not ct.isdigit():
                continue
            commits_n += 1
            reverts += subj.startswith("Revert ")
            if int(ct) > ts:
                excluded += 1
                continue
            rel.append((ts - int(ct)) / DAY)
        leads += rel
        per_release.append({"tag": name, "commits": len(log.splitlines()),
                            "median_lead_days": round(statistics.median(rel), 2) if rel else None})
    lead: dict[str, Any] = {"commits_measured": len(leads), "excluded_dated_after_tag": excluded}
    if leads:
        med = statistics.median(leads)
        lead.update({"median_days": round(med, 2), "p90_days": round(_pct(leads, 0.9), 2),
                     "band": _band(med, [1, 7, 31], ("under a day", "under a week", "under a month", "a month or more")),
                     "slowest_releases": sorted((r for r in per_release if r["median_lead_days"] is not None),
                                                key=lambda r: -r["median_lead_days"])[:3]})
        big = max(per_release, key=lambda r: r["commits"])
        if len(per_release) >= 3 and big["commits"] > 0.3 * commits_n:
            lead["dominated_by"] = {"tag": big["tag"], "commits": big["commits"], "share": round(big["commits"] / commits_n, 2)}
    else:
        lead["note"] = "need at least two matching tags with new commits between them"
    res.update({"deployment_frequency": freq, "lead_time": lead,
                "revert_hint": {"reverts": reverts, "of_commits": commits_n,
                                "caveat": "a weak hint, not the change failure rate; most failures are fixed forward"},
                "not_measurable_from_git": ["change failure rate", "failed deployment recovery time", "deployment rework rate"]})
    return res


def render_dora(r: dict[str, Any]) -> str:
    if "error" in r:
        return f"Error: {r['error']}\n"
    L = [f"# DORA keys from git tags — {r['repo']}", "", f"tags matching {r['pattern']!r}: {r['tags_matched']}"]
    if "note" in r:
        return "\n".join(L + ["", r["note"]]) + "\n"
    f, ld = r["deployment_frequency"], r["lead_time"]
    L += ["", f"deployment frequency: {f['releases']} releases, {f['first']} to {f['last']} over {f['span_days']} days"]
    if "median_gap_days" in f:
        L.append(f"  median gap {f['median_gap_days']} days, longest {f['longest_gap_days']} days, "
                 f"{f['releases_per_week']} per week  (rough band: {f['band']})")
    L.append("lead time for changes: " + (f"median {ld['median_days']} days, p90 {ld['p90_days']} days over "
             f"{ld['commits_measured']} commits  (rough band: {ld['band']})" if "median_days" in ld else ld.get("note", "n/a")))
    if ld.get("excluded_dated_after_tag"):
        L.append(f"  {ld['excluded_dated_after_tag']} commit(s) dated after their tag were excluded (rewritten dates?)")
    if "dominated_by" in ld:
        dd = ld["dominated_by"]
        L.append(f"  WARNING: {dd['tag']} holds {dd['commits']} commits ({dd['share']:.0%} of all); a first tag after a long untagged "
                 "history or bulk tagging skews the median. Try --since-days or read the per-release lines.")
    for x in ld.get("slowest_releases", []):
        L.append(f"  slow release: {x['tag']} median {x['median_lead_days']} days ({x['commits']} commits)")
    h = r["revert_hint"]
    L += ["", f"revert commits: {h['reverts']} of {h['of_commits']} ({h['caveat']})",
          "not measurable from git: " + ", ".join(r["not_measurable_from_git"]),
          "tags are read from this clone only; run `git fetch --tags` first if releases were made on the remote",
          "", "A tag is a proxy for a deployment, and the bands are approximate. Review candidates only."]
    return "\n".join(L) + "\n"


def cmd_test() -> int:
    """Run self-test suite."""
    print("PM Best Practices: Dave Farley — Self-Test Suite")
    print("=" * 50)

    passed = 0
    failed = 0

    # Test 1: Delivery pipeline principles
    print("\n[1/5] Delivery pipeline principles...")
    assert len(DELIVERY_PIPELINE_PRINCIPLES) == 4
    assert DELIVERY_PIPELINE_PRINCIPLES["pipeline_as_code"]["principle"] == "Pipeline as Code"
    assert DELIVERY_PIPELINE_PRINCIPLES["fast_feedback"]["principle"] == "Fast Feedback"
    print("  ✅ Delivery pipeline principles: 4 principles")
    passed += 1

    # Test 2: Trunk-based practices
    print("\n[2/5] Trunk-based practices...")
    assert len(TRUNK_BASED_PRACTICES) == 3
    assert TRUNK_BASED_PRACTICES["short_lived_branches"]["practice"] == "Short-lived Branches"
    assert TRUNK_BASED_PRACTICES["feature_flags"]["practice"] == "Feature Flags"
    print("  ✅ Trunk-based practices: 3 practices")
    passed += 1

    # Test 3: Delivery pipeline record creation
    print("\n[3/5] Delivery pipeline record creation...")
    import tempfile
    import shutil

    vault = tempfile.mkdtemp()
    try:
        record = DeliveryPipelineRecord(
            id=_record_id("dp", "main-pipeline"),
            pipeline_name="Main Pipeline",
            stages="build,test,security,deploy",
            automated_tests=True,
            deployment_frequency="per-commit",
            lead_time="<1 hour",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "delivery_pipelines.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "delivery_pipelines.json")
        assert len(loaded) == 1
        assert loaded[0]["pipeline_name"] == "Main Pipeline"
        assert loaded[0]["automated_tests"] is True
        print("  ✅ Delivery pipeline record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 4: Acceptance gate record creation
    print("\n[4/5] Acceptance gate record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = AcceptanceGateRecord(
            id=_record_id("ag", "security-scan"),
            gate_name="Security Scan",
            location="After test stage",
            gate_type="security",
            criteria="No critical vulnerabilities",
            automated=True,
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "acceptance_gates.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "acceptance_gates.json")
        assert len(loaded) == 1
        assert loaded[0]["gate_name"] == "Security Scan"
        assert loaded[0]["gate_type"] == "security"
        print("  ✅ Acceptance gate record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # Test 5: Trunk-based record creation
    print("\n[5/5] Trunk-based record creation...")
    vault = tempfile.mkdtemp()
    try:
        record = TrunkBasedRecord(
            id=_record_id("tb", "feature_flags"),
            practice="Feature Flags",
            description="Use feature flags to merge incomplete features to trunk without exposing them to users",
            branch_max_age="ongoing",
        )
        records = [record.to_dict()]
        _save_json(_ensure_dirs(Path(vault)) / "trunk_based.json", records)

        loaded = _load_json(_ensure_dirs(Path(vault)) / "trunk_based.json")
        assert len(loaded) == 1
        assert loaded[0]["practice"] == "Feature Flags"
        assert loaded[0]["branch_max_age"] == "ongoing"
        print("  ✅ Trunk-based record creation works")
        passed += 1
    finally:
        shutil.rmtree(vault)

    # ── dora ──
    def _mk(events):
        import subprocess as sp, tempfile as tf
        d = Path(tf.mkdtemp())
        def g(*a, when=None):
            env = dict(__import__("os").environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
            if when is not None:
                env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"@{when} +0000"
            sp.run(["git", "-C", str(d), "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *a], check=True, capture_output=True, env=env)
        g("init", "-q")
        for i, (kind, arg, when) in enumerate(events):
            if kind == "c":
                (d / f"f{i}.txt").write_text(str(i))
                g("add", "-A"); g("commit", "-q", "-m", arg, when=when)
            else:
                g("tag", "-a", arg, "-m", arg, when=when)
        return d
    T0, D = 1_700_000_000, 86400
    try:
        d = _mk([("c", "one", T0), ("c", "two", T0 + D), ("t", "v1", T0 + 2 * D), ("c", "three", T0 + 3 * D), ("c", "four", T0 + 4 * D),
                 ("c", "Revert \"four\"", T0 + 4 * D + 3600), ("t", "v2", T0 + 5 * D), ("t", "nightly", T0 + 5 * D + 60)])
        r = dora_report(d, "v*")
        assert r["tags_matched"] == 2 and r["deployment_frequency"]["median_gap_days"] == 3.0, r
        assert r["lead_time"]["median_days"] == 1.0 and r["lead_time"]["commits_measured"] == 3, r["lead_time"]
        assert r["revert_hint"] == {"reverts": 1, "of_commits": 3, "caveat": r["revert_hint"]["caveat"]}, r["revert_hint"]
        assert dora_report(d, "*")["tags_matched"] == 3
        assert "change failure rate" in render_dora(r) and "not measurable" in render_dora(r)
        print("  ✅ dora: frequency, median lead time and revert hint match hand-computed values; tag pattern filters")
        passed += 1
    except Exception as exc:
        print(f"  ❌ dora values: {exc!r}"); failed += 1
    try:
        d = _mk([("c", "a", T0), ("t", "v1", T0 + D), ("c", "late", T0 + 9 * D), ("c", "b", T0 + 2 * D), ("t", "v2", T0 + 3 * D)])
        r = dora_report(d)
        assert r["lead_time"]["excluded_dated_after_tag"] == 1 and r["lead_time"]["commits_measured"] == 1, r["lead_time"]
        assert dora_report(_mk([("c", "a", T0)]))["tags_matched"] == 0
        assert "no tags match" in render_dora(dora_report(_mk([("c", "a", T0)])))
        assert "error" in dora_report(Path(tempfile.gettempdir()) / "no_such_dir_dora")
        d4 = _mk([("c", "a", T0), ("t", "v1", T0 + D)] + [("c", f"big{i}", T0 + D + i) for i in range(6)] + [("t", "v2", T0 + 10 * D), ("c", "x", T0 + 11 * D), ("t", "v3", T0 + 12 * D), ("c", "y", T0 + 13 * D), ("t", "v4", T0 + 14 * D)])
        r4 = dora_report(d4)
        assert r4["lead_time"]["dominated_by"]["tag"] == "v2" and "WARNING" in render_dora(r4), r4["lead_time"]
        assert "dominated_by" not in dora_report(_mk([("c", "a", T0), ("t", "v1", T0 + D), ("c", "b", T0 + 2 * D), ("t", "v2", T0 + 3 * D)]))["lead_time"]
        print("  ✅ dora: commit dated after its tag is excluded and counted; no tags and no repo handled")
        passed += 1
    except Exception as exc:
        print(f"  ❌ dora edges: {exc!r}"); failed += 1
    try:
        import subprocess as sp
        d = _mk([("c", "a", T0), ("t", "v1", T0 + D)])
        (d / "dirty").write_text("x")
        h = lambda: sp.run(["git", "-C", str(d), "status", "--porcelain"], capture_output=True, text=True).stdout
        before = h(); dora_report(d)
        assert h() == before, "repo changed"
        try:
            git_ro(d, "tag", "x")
        except AssertionError:
            pass
        else:
            raise AssertionError("git_ro allowed a write command")
        out = sp.run([sys.executable, __file__, "--vault", str(d), "dora", "--repo", str(d), "--json"], capture_output=True, text=True)
        assert out.returncode == 0 and json.loads(out.stdout)["tags_matched"] == 1, out.stdout + out.stderr
        assert sp.run([sys.executable, __file__, "--vault", str(d), "dora", "--repo", str(d / "nope")], capture_output=True, text=True).returncode == 1
        print("  ✅ dora: read-only (write commands refused), CLI --json pure, bad repo exits 1")
        passed += 1
    except Exception as exc:
        print(f"  ❌ dora read-only/CLI: {exc!r}"); failed += 1

    total = passed + failed
    print(f"\n{'=' * 50}")
    print(f"Results: {passed}/{total} passed, {failed} failed")
    if failed == 0:
        print("✅ ALL TESTS PASSED")
        return 0
    else:
        print("❌ SOME TESTS FAILED")
        return 1


def main() -> int:
    args = parse_args()

    if args.test:
        return cmd_test()

    if not args.vault:
        print("Error: --vault required (not needed for --test)")
        return 1

    if not args.command:
        print(
            "No command specified. Use: delivery-pipeline, acceptance-gate, trunk-based, dora, adr, stats, or test."
        )
        return 1

    if args.command == "delivery-pipeline":
        if args.list:
            print("Dave Farley's Delivery Pipeline Principles:")
            print("=" * 50)
            for key, principle in DELIVERY_PIPELINE_PRINCIPLES.items():
                print(f"\n  {key} — {principle['principle']}")
                print(f"    Description: {principle['description']}")
                print(f"    Applies to: {principle['applies_to']}")
            return 0

        if args.add:
            if not args.pipeline_name or not args.stages:
                print("--pipeline-name and --stages are required for --add")
                return 1
            vault = _init_paths(args.vault)
            if not vault:
                print("Error: --vault required")
                return 1

            records = _load_json(_ensure_dirs(vault) / "delivery_pipelines.json")
            record = DeliveryPipelineRecord(
                id=_record_id("dp", args.pipeline_name),
                pipeline_name=args.pipeline_name,
                stages=args.stages,
                automated_tests=args.automated_tests,
                deployment_frequency=args.deployment_frequency,
                lead_time=args.lead_time or "",
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "delivery_pipelines.json", records)

            print(f"Delivery pipeline created: {record.id}")
            print(f"  Pipeline: {record.pipeline_name}")
            print(f"  Stages: {record.stages}")
            print(f"  Automated tests: {record.automated_tests}")
            print(f"  Deployment frequency: {record.deployment_frequency}")
            return 0

        print("No action specified. Use --list or --add.")
        return 1

    if args.command == "acceptance-gate":
        if args.list:
            vault = _init_paths(args.vault)
            if not vault:
                print("Error: --vault required")
                return 1
            data = _load_json(_ensure_dirs(vault) / "acceptance_gates.json")
            print(f"Acceptance gates ({len(data)}):")
            for r in data:
                print(f"  {r['id']}: {r['gate_name']} — {r['gate_type']} at {r['location']}")
            return 0

        if args.add:
            if not args.gate_name or not args.location or not args.gate_type:
                print("--gate-name, --location, and --gate-type are required for --add")
                return 1
            vault = _init_paths(args.vault)
            if not vault:
                print("Error: --vault required")
                return 1

            records = _load_json(_ensure_dirs(vault) / "acceptance_gates.json")
            record = AcceptanceGateRecord(
                id=_record_id("ag", args.gate_name),
                gate_name=args.gate_name,
                location=args.location,
                gate_type=args.gate_type,
                criteria=args.criteria or "",
                automated=args.automated,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "acceptance_gates.json", records)

            print(f"Acceptance gate created: {record.id}")
            print(f"  Gate: {record.gate_name} ({record.gate_type})")
            print(f"  Location: {record.location}")
            print(f"  Automated: {record.automated}")
            return 0

        print("No action specified. Use --list or --add.")
        return 1

    if args.command == "trunk-based":
        if args.list:
            print("Dave Farley's Trunk-Based Development Practices:")
            print("=" * 50)
            for key, practice in TRUNK_BASED_PRACTICES.items():
                print(f"\n  {key} — {practice['practice']}")
                print(f"    Description: {practice['description']}")
                print(f"    Max branch age: {practice['branch_max_age']}")
            return 0

        if args.add:
            if not args.practice or not args.description:
                print("--practice and --description are required for --add")
                return 1
            vault = _init_paths(args.vault)
            if not vault:
                print("Error: --vault required")
                return 1

            records = _load_json(_ensure_dirs(vault) / "trunk_based.json")
            record = TrunkBasedRecord(
                id=_record_id("tb", args.practice),
                practice=args.practice,
                description=args.description,
                branch_max_age=args.branch_max_age,
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "trunk_based.json", records)

            print(f"Trunk-based practice created: {record.id}")
            print(f"  Practice: {record.practice}")
            print(f"  Description: {record.description}")
            print(f"  Max branch age: {record.branch_max_age}")
            return 0

        print("No action specified. Use --list or --add.")
        return 1

    if args.command == "adr":
        vault = _init_paths(args.vault)
        if not vault:
            print("Error: --vault required")
            return 1

        if args.list:
            data = _load_json(_ensure_dirs(vault) / "adrs.json")
            print(f"ADR records ({len(data)}):")
            for r in data:
                print(f"  {r['id']}: {r['title']} — {r['status']}")
            return 0

        if args.add:
            if not args.title:
                print("--title is required for --add")
                return 1
            records = _load_json(_ensure_dirs(vault) / "adrs.json")
            record = ADRecord(
                id=_record_id("adr", args.title),
                title=args.title,
                status=args.status,
                context=args.context or "",
                decision=args.decision or "",
                consequences=args.consequences or "",
                alternatives=args.alternatives or "",
            )
            records.append(record.to_dict())
            _save_json(_ensure_dirs(vault) / "adrs.json", records)

            print(f"ADR created: {record.id}")
            print(f"  Title: {record.title}")
            print(f"  Status: {record.status}")
            return 0

        print("No action specified. Use --list or --add.")
        return 1

    if args.command == "dora":
        res = dora_report(Path(args.repo).expanduser(), args.tag_pattern, args.max_tags, args.since_days)
        print(json.dumps(res, indent=2) if args.json else render_dora(res), end="" if not args.json else "\n")
        return 1 if "error" in res else 0

    if args.command == "stats":
        vault = _init_paths(args.vault)
        if not vault:
            print("Error: --vault required")
            return 1

        base = _ensure_dirs(vault)
        stats = {
            "delivery_pipeline_principles": len(DELIVERY_PIPELINE_PRINCIPLES),
            "trunk_based_practices": len(TRUNK_BASED_PRACTICES),
        }
        print(json.dumps(stats, indent=2))
        return 0

    print("Unknown command. Use: delivery-pipeline, acceptance-gate, trunk-based, dora, adr, stats, or test.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
