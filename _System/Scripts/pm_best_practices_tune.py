#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Nick Tune Skill.

Discussion #40 (refactoring frameworks), Nick Tune row (Tom's description:
"strategic modernization and core domain prioritization").

  chart        a register of subdomains rated by a HUMAN on business differentiation (1-5) and
               model complexity (1-5). The script classifies each one and computes a priority.
  hotspots     git churn x code complexity per file (or per top-level directory): where change
               is frequent AND the code is hard. Evidence, read from git + `ast`.
  prioritize   joins the two: for each rated subdomain with a code path, shows the hotspot
               evidence and flags places where the evidence disagrees with the rating.

HONEST LIMITS
  * The ratings are human judgement; no script can decide what is strategically differentiating.
    This skill stores them, applies a fixed rule, and challenges them with evidence. That is all.
  * The classification is MY simplification of a differentiation x complexity 2x2 (documented
    below), not a reproduction of Nick Tune's published Core Domain Charts. Check the original
    before relying on the quadrant names or thresholds.
  * Priority = differentiation x complexity (1..25). That is an arbitrary but transparent rule.
  * churn x complexity as a hotspot signal is the technique popularised by Adam Tornhill, not
    Tune's own; it is used here as supporting evidence only.
  * Complexity is a McCabe-style count (1 + branches + boolean operands), Python only.
    Churn counts every non-merge commit that touches a path (renames are not followed). This can
    be HIGHER than a plain `git log -- <file>`, which applies history simplification and may
    hide side-branch commits around merges; `git log --full-history -- <file>` matches this count.
  * NOT checkable by a script: whether a subdomain is really core, team topology and
    socio-technical alignment (the heart of "architecture modernization"), migration sequencing
    that depends on people and budget. Findings are candidates for a conversation, not verdicts.

Classification (differentiation D, complexity C, both 1-5):
    D>=4 and C>=4  -> core                      (invest, model deeply, keep in-house)
    D>=4 and C<4   -> differentiating-simple    (strategic but small; protect, don't over-engineer)
    D<4  and C>=4  -> supporting-complex        (hard but not differentiating; simplify or buy)
    otherwise      -> generic                   (buy / use off the shelf)

Multi-harness compliant: --vault, --dry-run default (nothing written), --apply, stdlib-only, --test.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_tune"
HIGH = 4  # rating at or above this counts as "high"


@dataclass
class Subdomain:
    id: str
    name: str
    differentiation: int
    complexity: int
    path: str = ""
    notes: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ADRecord:
    id: str
    title: str
    status: str
    context: str = ""
    decision: str = ""
    consequences: str = ""
    alternatives: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ── helpers ──────────────────────────────────────────────────────────────────

def _record_id(*parts: str) -> str:
    return hashlib.sha256(":".join(parts).encode()).hexdigest()[:12]


def _skill_dir(vault: Path) -> Path:
    return vault / SKILL_DIR


def _load_json(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _save_json(path: Path, data: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


# ── chart ────────────────────────────────────────────────────────────────────

def classify(differentiation: int, complexity: int) -> str:
    hi_d, hi_c = differentiation >= HIGH, complexity >= HIGH
    if hi_d and hi_c:
        return "core"
    if hi_d:
        return "differentiating-simple"
    if hi_c:
        return "supporting-complex"
    return "generic"


def priority(differentiation: int, complexity: int) -> int:
    return differentiation * complexity


def validate_rating(label: str, value: Any) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be an integer 1-5, got {value!r}") from None
    if not 1 <= n <= 5:
        raise ValueError(f"{label} must be between 1 and 5, got {n}")
    return n


def make_subdomain(name: str, differentiation: Any, complexity: Any, path: str = "", notes: str = "") -> Subdomain:
    if not name or not name.strip():
        raise ValueError("--name is required")
    return Subdomain(id=_record_id("subdomain", name.strip().lower()), name=name.strip(),
                     differentiation=validate_rating("differentiation", differentiation),
                     complexity=validate_rating("complexity", complexity), path=path.strip("/ "), notes=notes)


def upsert(records: list[dict[str, Any]], rec: Subdomain) -> list[dict[str, Any]]:
    """Same name (case-insensitive) replaces the old record, so re-rating is not duplication."""
    return [r for r in records if r.get("id") != rec.id] + [rec.to_dict()]


def chart_rows(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for r in records:
        d, c = int(r["differentiation"]), int(r["complexity"])
        rows.append({**r, "class": classify(d, c), "priority": priority(d, c)})
    return sorted(rows, key=lambda r: (-r["priority"], -r["differentiation"], r["name"].lower()))


# ── hotspots ─────────────────────────────────────────────────────────────────

def complexity_of(source: str) -> int:
    """McCabe-style: 1 + decision points. Returns 0 if the source does not parse."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return 0
    n = 1
    for node in ast.walk(tree):
        if isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp)):
            n += 1
        elif isinstance(node, ast.BoolOp):
            n += len(node.values) - 1
        elif isinstance(node, ast.comprehension):
            n += 1 + len(node.ifs)
        elif isinstance(node, ast.match_case):
            n += 1
    return n


def _git(root: Path, *args: str) -> tuple[int, str]:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)
    return r.returncode, (r.stdout if r.returncode == 0 else r.stderr.strip())


def compute_hotspots(target: Path, since: str = "12 months ago", by: str = "file") -> dict[str, Any]:
    target = target.resolve()
    code, top = _git(target if target.is_dir() else target.parent, "rev-parse", "--show-toplevel")
    if code != 0:
        return {"error": f"not a git repository (or git unavailable): {top[:200]}"}
    root = Path(top.strip())
    try:
        prefix = target.relative_to(root).as_posix()
    except ValueError:
        return {"error": f"{target} is outside the repository root {root}"}
    prefix = "" if prefix == "." else prefix + "/"
    code, log = _git(root, "log", "--no-merges", f"--since={since}", "--name-only", "--pretty=format:")
    if code != 0:
        return {"error": f"git log failed: {log[:200]}"}
    churn: dict[str, int] = {}
    for line in log.splitlines():
        line = line.strip()
        if line.endswith(".py") and line.startswith(prefix):
            churn[line] = churn.get(line, 0) + 1
    rows = []
    for rel, n in churn.items():
        f = root / rel
        if not f.is_file():
            continue  # deleted or renamed away since
        try:
            cx = complexity_of(f.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        shown = rel[len(prefix):]
        rows.append({"path": shown, "churn": n, "complexity": cx, "score": n * cx})
    if by == "dir":
        agg: dict[str, dict[str, Any]] = {}
        for r in rows:
            key = r["path"].split("/", 1)[0] if "/" in r["path"] else "."
            a = agg.setdefault(key, {"path": key, "churn": 0, "complexity": 0, "score": 0, "files": 0})
            a["churn"] += r["churn"]
            a["complexity"] += r["complexity"]
            a["score"] += r["score"]
            a["files"] += 1
        rows = list(agg.values())
    rows.sort(key=lambda r: (-r["score"], r["path"]))
    return {"root": str(root), "since": since, "by": by, "rows": rows}


def render_hotspots(rep: dict[str, Any], top: int) -> str:
    if "error" in rep:
        return f"Error: {rep['error']}\n"
    rows = rep["rows"]
    if not rows:
        return f"No Python files changed since {rep['since']!r} under this path.\n"
    lines = [f"Hotspots by {rep['by']} (since {rep['since']!r}): score = churn x complexity", ""]
    lines += [f"{r['score']:>6}  churn={r['churn']:<4} complexity={r['complexity']:<5} {r['path']}" for r in rows[:top]]
    if len(rows) > top:
        lines.append(f"... {len(rows) - top} more (raise --top or use --json)")
    return "\n".join(lines) + "\n"


# ── prioritize ───────────────────────────────────────────────────────────────

def prioritize(records: list[dict[str, Any]], hot: dict[str, Any]) -> dict[str, Any]:
    if "error" in hot:
        return {"error": hot["error"]}
    files = hot["rows"] if hot["by"] == "file" else []
    if hot["by"] != "file":
        return {"error": "internal: prioritize needs per-file hotspots"}
    rows = []
    for r in chart_rows(records):
        p = r.get("path", "")
        under = [f for f in files if p and (f["path"] == p or f["path"].startswith(p + "/"))]
        r["hotspot_score"] = sum(f["score"] for f in under)
        r["files_changed"] = len(under)
        rows.append(r)
    with_path = [r for r in rows if r.get("path")]
    ranked = sorted(with_path, key=lambda r: -r["hotspot_score"])
    third = max(1, (len(ranked) + 2) // 3)
    hot_names = {r["name"] for r in ranked[:third] if r["hotspot_score"] > 0}
    findings = []
    for r in with_path:
        if r["class"] == "generic" and r["name"] in hot_names:
            findings.append({"subdomain": r["name"], "rule": "generic-but-hot",
                             "message": "rated generic, yet among the most actively changing and complex code; "
                                        "worth re-checking whether it is really commodity"})
        if r["class"] == "core" and r["hotspot_score"] == 0:
            findings.append({"subdomain": r["name"], "rule": "core-but-quiet",
                             "message": f"rated core, but no Python changes under '{r['path']}' in the window; "
                                        "either it is stable, or the path is wrong, or it is not where the work is"})
    no_path = [r["name"] for r in rows if not r.get("path")]
    return {"since": hot["since"], "rows": rows, "findings": findings, "without_path": no_path}


def render_chart(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "No subdomains rated yet. Add one with: chart --add --name N --differentiation 1-5 --complexity 1-5 --apply\n"
    lines = ["Subdomains by priority (differentiation x complexity):", ""]
    lines += [f"{r['priority']:>3}  {r['class']:<24} D={r['differentiation']} C={r['complexity']}  {r['name']}"
              + (f"  [{r['path']}]" if r.get("path") else "") for r in rows]
    return "\n".join(lines) + "\n"


def render_prioritize(rep: dict[str, Any]) -> str:
    if "error" in rep:
        return f"Error: {rep['error']}\n"
    if not rep["rows"]:
        return "No subdomains rated yet.\n"
    lines = [f"Priority with hotspot evidence (since {rep['since']!r}):", ""]
    for r in rep["rows"]:
        ev = f"hotspot={r['hotspot_score']} files={r['files_changed']}" if r.get("path") else "no path set"
        lines.append(f"{r['priority']:>3}  {r['class']:<24} {r['name']}  ({ev})")
    lines.append("")
    if rep["findings"]:
        lines.append("Evidence disagrees with the rating (candidates for discussion):")
        lines += [f"  [{f['rule']}] {f['subdomain']}: {f['message']}" for f in rep["findings"]]
    else:
        lines.append("No disagreements between ratings and evidence.")
    if rep["without_path"]:
        lines.append(f"Not cross-checked (no --path): {', '.join(rep['without_path'])}")
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Tune {kind} report ({stamp})\n\n```\n{body}```\n", encoding="utf-8")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PM Best Practices: Nick Tune (core domain prioritization + evidence)")
    p.add_argument("--vault", default=None, help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True, help="Print only (default)")
    p.add_argument("--apply", action="store_true", help="Write records/reports into the vault")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")
    c = sub.add_parser("chart", help="Rate and list subdomains")
    c.add_argument("--add", action="store_true")
    c.add_argument("--list", action="store_true")
    c.add_argument("--name")
    c.add_argument("--differentiation", help="1-5: how much this sets the business apart")
    c.add_argument("--complexity", help="1-5: how hard the domain model is")
    c.add_argument("--path", default="", help="Code path of this subdomain, relative to the analysed root")
    c.add_argument("--notes", default="")
    c.add_argument("--json", action="store_true")
    for name, helptext in (("hotspots", "Git churn x complexity"), ("prioritize", "Ratings joined with hotspot evidence")):
        s = sub.add_parser(name, help=helptext)
        s.add_argument("--path", required=True, help="Directory inside a git repository")
        s.add_argument("--since", default="12 months ago", help="git --since window (default '12 months ago')")
        s.add_argument("--json", action="store_true")
        if name == "hotspots":
            s.add_argument("--by", choices=["file", "dir"], default="file")
            s.add_argument("--top", type=int, default=15)
    a = sub.add_parser("adr", help="Architecture Decision Record")
    a.add_argument("--list", action="store_true")
    a.add_argument("--add", action="store_true")
    a.add_argument("--title")
    a.add_argument("--status", default="proposed")
    a.add_argument("--context")
    a.add_argument("--decision")
    a.add_argument("--consequences")
    a.add_argument("--alternatives")
    sub.add_parser("stats", help="Counts of rated subdomains, reports, ADRs")
    return p.parse_args()


def cmd_test() -> int:
    print("PM Best Practices: tune — Self-Test Suite")
    print("=" * 50)
    passed = failed = 0

    def check(name: str, fn) -> None:
        nonlocal passed, failed
        try:
            fn()
            print(f"  ✅ {name}")
            passed += 1
        except Exception as exc:  # noqa: BLE001
            print(f"  ❌ {name}: {type(exc).__name__}: {exc}")
            failed += 1

    tmp = Path(tempfile.mkdtemp(prefix="tune_test_"))

    def git(repo: Path, *a: str) -> None:
        r = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr

    def make_repo() -> Path:
        repo = tmp / "repo"
        shutil.rmtree(repo, ignore_errors=True)
        (repo / "pricing").mkdir(parents=True)
        (repo / "billing").mkdir()
        git(repo, "init", "-q")
        busy = ("def f(a, b):\n    if a and b:\n        for x in a:\n            if x:\n                pass\n"
                "    return [y for y in b if y]\n")
        calm = "def g():\n    return 1\n"
        (repo / "pricing" / "engine.py").write_text(busy)
        (repo / "billing" / "plain.py").write_text(calm)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "init")
        for i in range(3):  # pricing/engine.py changes 3 more times
            (repo / "pricing" / "engine.py").write_text(busy + f"# edit {i}\n")
            git(repo, "commit", "-qam", f"edit {i}")
        return repo

    try:
        def t_classify():
            assert classify(5, 5) == "core" and classify(4, 4) == "core"
            assert classify(4, 3) == "differentiating-simple" and classify(5, 1) == "differentiating-simple"
            assert classify(3, 5) == "supporting-complex" and classify(1, 4) == "supporting-complex"
            assert classify(3, 3) == "generic" and classify(1, 1) == "generic"
            assert priority(5, 4) == 20 and priority(1, 1) == 1

        def t_validation():
            for bad in (0, 6, "x", None, "3.5"):
                try:
                    validate_rating("d", bad)
                except ValueError:
                    continue
                raise AssertionError(f"accepted {bad!r}")
            assert validate_rating("d", "3") == 3
            try:
                make_subdomain("  ", 3, 3)
            except ValueError:
                pass
            else:
                raise AssertionError("empty name accepted")

        def t_upsert_and_order():
            recs: list[dict[str, Any]] = []
            for n, d, c in (("Pricing", 5, 5), ("Billing", 2, 4), ("Auth", 1, 1)):
                recs = upsert(recs, make_subdomain(n, d, c))
            recs = upsert(recs, make_subdomain("pricing", 4, 4))  # same name, different case: replaces
            assert len(recs) == 3, recs
            rows = chart_rows(recs)
            assert [r["name"] for r in rows] == ["pricing", "Billing", "Auth"], rows
            assert rows[0]["class"] == "core" and rows[0]["priority"] == 16
            assert rows[1]["class"] == "supporting-complex" and rows[2]["class"] == "generic"

        def t_complexity():
            assert complexity_of("def f(a, b):\n    if a and b:\n        for x in a: pass\n") == 4
            assert complexity_of("x = 1\n") == 1
            assert complexity_of("def (:\n") == 0, "unparseable counts as 0, no crash"
            assert complexity_of("y = [a for a in b if a]\n") == 3  # 1 + comprehension(1 + 1 if)

        def t_hotspots_file():
            repo = make_repo()
            rep = compute_hotspots(repo)
            assert "error" not in rep, rep
            rows = {r["path"]: r for r in rep["rows"]}
            assert rows["pricing/engine.py"]["churn"] == 4 and rows["billing/plain.py"]["churn"] == 1, rows
            assert rows["pricing/engine.py"]["complexity"] > rows["billing/plain.py"]["complexity"]
            assert rep["rows"][0]["path"] == "pricing/engine.py", "busiest+hardest file ranks first"
            assert rows["pricing/engine.py"]["score"] == 4 * rows["pricing/engine.py"]["complexity"]

        def t_hotspots_dir_and_subpath():
            repo = make_repo()
            by_dir = compute_hotspots(repo, by="dir")
            assert [r["path"] for r in by_dir["rows"]] == ["pricing", "billing"], by_dir["rows"]
            sub = compute_hotspots(repo / "pricing")
            assert [r["path"] for r in sub["rows"]] == ["engine.py"], "paths are relative to --path"

        def t_hotspots_errors():
            plain = tmp / "plain"
            plain.mkdir(exist_ok=True)
            rep = compute_hotspots(plain)
            assert "error" in rep and "not a git repository" in rep["error"], rep
            assert render_hotspots(rep, 5).startswith("Error:")
            repo = make_repo()
            empty = compute_hotspots(repo, since="2099-01-01")
            assert empty.get("rows") == [], empty
            assert "No Python files changed" in render_hotspots(empty, 5)

        def t_prioritize_findings():
            repo = make_repo()
            recs: list[dict[str, Any]] = []
            recs = upsert(recs, make_subdomain("Pricing", 1, 2, path="pricing"))   # rated generic but is the hotspot
            recs = upsert(recs, make_subdomain("Billing", 5, 5, path="billing"))   # rated core; 1 trivial commit
            recs = upsert(recs, make_subdomain("Ledger", 5, 5, path="ledger"))     # rated core, no such code
            recs = upsert(recs, make_subdomain("Notes", 3, 3))                     # no path
            rep = prioritize(recs, compute_hotspots(repo))
            got = {(f["subdomain"], f["rule"]) for f in rep["findings"]}
            assert ("Pricing", "generic-but-hot") in got, got
            assert ("Ledger", "core-but-quiet") in got, got
            assert not any(s == "Billing" for s, _ in got), "Billing has some churn so it is not 'quiet'"
            assert rep["without_path"] == ["Notes"]
            assert "Evidence disagrees" in render_prioritize(rep)

        def t_cli_add_dry_run_and_apply():
            vault = tmp / "vault"
            vault.mkdir(exist_ok=True)
            base = [sys.executable, __file__, "--vault", str(vault)]
            args = ["chart", "--add", "--name", "Pricing", "--differentiation", "5", "--complexity", "4"]
            r = subprocess.run(base + args, capture_output=True, text=True)
            assert r.returncode == 0 and "[DRY-RUN]" in r.stdout, r.stdout + r.stderr
            assert not (_skill_dir(vault) / "subdomains.json").exists(), "dry-run must not write"
            r = subprocess.run(base[:5] + ["--apply"] + args, capture_output=True, text=True)
            assert r.returncode == 0, r.stdout + r.stderr
            assert _load_json(_skill_dir(vault) / "subdomains.json")[0]["name"] == "Pricing"
            bad = subprocess.run(base + ["chart", "--add", "--name", "X", "--differentiation", "9", "--complexity", "1"],
                                 capture_output=True, text=True)
            assert bad.returncode == 1 and "between 1 and 5" in bad.stdout, bad.stdout

        def t_json_stdout_is_pure():
            repo = make_repo()
            vault = tmp / "vault2"
            vault.mkdir(exist_ok=True)
            _save_json(_skill_dir(vault) / "subdomains.json", [make_subdomain("P", 5, 5, path="pricing").to_dict()])
            for argv in (["chart", "--list"], ["hotspots", "--path", str(repo)], ["prioritize", "--path", str(repo)]):
                r = subprocess.run([sys.executable, __file__, "--vault", str(vault), *argv, "--json"],
                                   capture_output=True, text=True)
                assert r.returncode == 0, r.stderr
                json.loads(r.stdout)  # raises if a human note leaked into stdout

        def t_self_complexity():
            assert complexity_of(Path(__file__).read_text(encoding="utf-8")) > 50

        def t_report_writer():
            v = tmp / "vault3"
            v.mkdir(exist_ok=True)
            assert "body" in write_report(v, "hotspots", "body\n").read_text()

        def t_adr():
            rec = ADRecord(id=_record_id("adr", "t"), title="Adopt core-domain ratings", status="proposed")
            _save_json(_skill_dir(tmp / "v4") / "adrs.json", [rec.to_dict()])
            assert _load_json(_skill_dir(tmp / "v4") / "adrs.json")[0]["title"] == "Adopt core-domain ratings"

        check("classify: boundaries of the four classes; priority = D x C", t_classify)
        check("ratings validated 1-5 (rejects 0, 6, text, decimals, empty name)", t_validation)
        check("upsert replaces same name (case-insensitive); ordered by priority", t_upsert_and_order)
        check("complexity: McCabe-style counts; unparseable -> 0", t_complexity)
        check("hotspots (real git repo): churn, complexity, score, ranking", t_hotspots_file)
        check("hotspots: --by dir aggregation; sub-path is relative", t_hotspots_dir_and_subpath)
        check("hotspots: not a git repo -> clear error, no crash", t_hotspots_errors)
        check("prioritize: generic-but-hot and core-but-quiet flagged; no-path listed", t_prioritize_findings)
        check("CLI: --add is dry-run by default, --apply writes, bad rating rejected", t_cli_add_dry_run_and_apply)
        check("--json stdout is pure JSON (chart, hotspots, prioritize)", t_json_stdout_is_pure)
        check("analysing this script itself works", t_self_complexity)
        check("--apply report writer creates a markdown file", t_report_writer)
        check("ADR record round-trip", t_adr)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{'=' * 50}\nResults: {passed}/{passed + failed} passed, {failed} failed")
    print("✅ ALL TESTS PASSED" if failed == 0 else "❌ SOME TESTS FAILED")
    return 0 if failed == 0 else 1


def main() -> int:
    args = parse_args()
    if args.test:
        return cmd_test()

    if not args.vault:
        print("Error: --vault required (not needed for --test)")
        return 1

    if not args.command:
        print("No command specified. Use: chart, hotspots, prioritize, adr, stats, or --test.")
        return 1
    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1
    reg = _skill_dir(vault) / "subdomains.json"

    def emit(body: str, kind: str, as_json: bool) -> None:
        print(body, end="")
        note_to = sys.stderr if as_json else sys.stdout  # keep --json stdout machine-parseable
        if args.apply and kind:
            print(f"report written: {write_report(vault, kind, body)}", file=note_to)
        elif kind:
            print("(dry-run: nothing written; add --apply to save a report in the vault)", file=note_to)

    if args.command == "chart":
        if args.add:
            try:
                rec = make_subdomain(args.name or "", args.differentiation, args.complexity, args.path, args.notes)
            except ValueError as exc:
                print(f"Error: {exc}")
                return 1
            if args.apply:
                _save_json(reg, upsert(_load_json(reg), rec))
            print(f"{'' if args.apply else '[DRY-RUN] '}{rec.name}: D={rec.differentiation} C={rec.complexity} -> "
                  f"{classify(rec.differentiation, rec.complexity)} (priority {priority(rec.differentiation, rec.complexity)})")
            return 0
        rows = chart_rows(_load_json(reg))
        print(json.dumps(rows, indent=2) if args.json else render_chart(rows), end="")
        return 0

    if args.command in {"hotspots", "prioritize"}:
        target = Path(args.path).expanduser()
        if not target.exists():
            print(f"Error: path not found: {target}")
            return 1
        if args.command == "hotspots":
            rep = compute_hotspots(target, args.since, args.by)
            body = json.dumps(rep, indent=2) + "\n" if args.json else render_hotspots(rep, args.top)
        else:
            rep = prioritize(_load_json(reg), compute_hotspots(target, args.since, "file"))
            body = json.dumps(rep, indent=2) + "\n" if args.json else render_prioritize(rep)
        emit(body, args.command, args.json)
        return 1 if "error" in rep else 0

    if args.command == "adr":
        path = _skill_dir(vault) / "adrs.json"
        if args.list:
            data = _load_json(path)
            print(f"ADR records ({len(data)}):")
            for r in data:
                print(f"  {r['id']}: {r['title']} — {r['status']}")
            return 0
        if args.add:
            if not args.title:
                print("--title is required for --add")
                return 1
            rec = ADRecord(id=_record_id("adr", args.title), title=args.title, status=args.status,
                           context=args.context or "", decision=args.decision or "",
                           consequences=args.consequences or "", alternatives=args.alternatives or "")
            if args.apply:
                _save_json(path, _load_json(path) + [rec.to_dict()])
            print(f"{'' if args.apply else '[DRY-RUN] '}ADR {rec.id}: {rec.title} — {rec.status}")
            return 0
        print("No action specified. Use --list or --add.")
        return 1

    if args.command == "stats":
        reports_dir = _skill_dir(vault) / "reports"
        print(json.dumps({"subdomains": len(_load_json(reg)),
                          "reports": len(list(reports_dir.glob("*.md"))) if reports_dir.exists() else 0,
                          "adrs": len(_load_json(_skill_dir(vault) / "adrs.json"))}, indent=2))
        return 0

    print("Unknown command.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
