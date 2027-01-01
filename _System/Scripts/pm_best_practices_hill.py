#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: GeePaw Hill Skill.

Discussion #40, GeePaw Hill row (Tom's description: "micro-commit execution and diff slicing").
READ-ONLY git analyser. It NEVER stages, commits, resets, stashes or otherwise changes a repository.

  commits   size of recent commits (lines changed, files touched) against micro-commit limits;
            flags large-commit / many-files, and reports the median and p90
  slice     for the CURRENT uncommitted work (tracked changes vs HEAD, plus untracked files):
            propose how to split it into small commits, grouping each source file with its test,
            smallest first, and say which groups are still too large to be a micro-commit
  cadence   gaps between consecutive commits on the same calendar day (UTC) longer than --gap-hours
  adr, stats

Findings and proposals are review CANDIDATES, never verdicts; the exit code is 0 (bad arguments or a
non-repository exit 1).

HONEST LIMITS
  * Size is a proxy. Hill's point is a commit that is one small, safe, understandable step with the
    tests green. This tool CANNOT run your tests, cannot tell whether a commit is semantically atomic,
    and cannot judge "make the change easy, then make the easy change" ordering.
  * The limits (--max-lines default 100, --max-files default 5) are MY defaults, not Hill's numbers.
  * Lines changed counts additions plus deletions. Lock files and *.min.js are ignored by default
    (--no-ignore to include them); other generated or vendored files will inflate sizes.
  * Merge commits are excluded. Squash-merged history looks like big commits by construction.
  * slice groups by FILE (a test next to its source by name), never by hunk. Splitting inside a file
    needs `git add -p`, which only a human can do; the output says so. It does not detect renames or
    pure-formatting changes, which are the safest things to commit separately.
  * cadence uses author timestamps in UTC; it cannot distinguish a break from a bad habit.

Multi-harness compliant: --vault, --dry-run default (it never writes outside --apply reports),
--apply saves a report in the vault, stdlib-only, --test.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import shutil
import statistics
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_hill"
IGNORE_GLOBS = ["*.lock", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock",
                "Pipfile.lock", "go.sum", "Cargo.lock", "*.min.js", "*.min.css"]
MAX_UNTRACKED_BYTES = 1_000_000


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


def _skill_dir(vault: Path) -> Path:
    return vault / SKILL_DIR


def _load_json(path: Path) -> list[dict[str, Any]]:
    try:
        d = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        return d if isinstance(d, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def git(repo: Path, *args: str) -> tuple[int, str]:
    """Read-only helper: callers only ever pass log/diff/ls-files/rev-parse."""
    assert args[0] in {"log", "diff", "ls-files", "rev-parse"}, f"refusing non-read-only git command: {args[0]}"
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)
    return r.returncode, (r.stdout if r.returncode == 0 else r.stderr.strip())


def repo_root(path: Path) -> tuple[Path | None, str]:
    code, out = git(path if path.is_dir() else path.parent, "rev-parse", "--show-toplevel")
    return (Path(out.strip()), "") if code == 0 else (None, f"not a git repository (or git unavailable): {out[:200]}")


def ignored(path: str, patterns: list[str]) -> bool:
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch(path, p) for p in patterns)


def parse_numstat(text: str, patterns: list[str]) -> list[dict[str, Any]]:
    rows = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) != 3 or ignored(parts[2], patterns):
            continue
        a, d, p = parts
        rows.append({"path": p, "lines": 0 if a == "-" else int(a) + int(d), "binary": a == "-"})
    return rows


def commit_sizes(root: Path, since: str, author: str | None, patterns: list[str]) -> tuple[list[dict[str, Any]], str]:
    args = ["log", "--no-merges", "--no-renames", f"--since={since}", "--numstat", "--pretty=format:@%h\t%at\t%s"]
    if author:
        args.append(f"--author={author}")
    code, out = git(root, *args)
    if code != 0:
        return [], f"git log failed: {out[:200]}"
    commits: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    body: list[str] = []

    def close() -> None:
        if cur is not None:
            rows = parse_numstat("\n".join(body), patterns)
            cur["lines"] = sum(r["lines"] for r in rows)
            cur["files"] = len(rows)
            commits.append(cur)

    for line in out.splitlines():
        if line.startswith("@"):
            close()
            h, ts, subj = (line[1:].split("\t", 2) + ["", ""])[:3]
            cur, body = {"commit": h, "time": int(ts), "subject": subj}, []
        elif line.strip():
            body.append(line)
    close()
    return commits, ""


def analyse_commits(commits: list[dict[str, Any]], max_lines: int, max_files: int) -> dict[str, Any]:
    findings = []
    for c in commits:
        reasons = []
        if c["lines"] > max_lines:
            reasons.append(f"{c['lines']} lines changed (limit {max_lines})")
        if c["files"] > max_files:
            reasons.append(f"{c['files']} files (limit {max_files})")
        if reasons:
            findings.append({"rule": "large-commit", "commit": c["commit"], "subject": c["subject"][:70],
                             "lines": c["lines"], "files": c["files"], "reasons": reasons})
    sizes = sorted(c["lines"] for c in commits)
    stats: dict[str, Any] = {"commits": len(commits)}
    if sizes:
        stats.update({"median_lines": statistics.median(sizes), "p90_lines": sizes[min(len(sizes) - 1, int(0.9 * len(sizes)))],
                      "max_lines": sizes[-1], "within_limits": len(commits) - len(findings)})
    return {"stats": stats, "findings": sorted(findings, key=lambda f: -f["lines"])}


def test_key(path: str) -> str:
    """Group a test with its source: tests/test_foo.py, foo_test.py and foo.py share the key 'foo'."""
    p = Path(path)
    stem = p.stem
    if stem.startswith("test_"):
        stem = stem[5:]
    elif stem.endswith("_test"):
        stem = stem[:-5]
    elif stem.endswith(".test") or stem.endswith(".spec"):
        stem = stem.rsplit(".", 1)[0]
    return stem


def working_changes(root: Path, patterns: list[str]) -> tuple[list[dict[str, Any]], str]:
    code, out = git(root, "diff", "HEAD", "--numstat", "--no-renames")
    if code != 0:
        return [], "git diff HEAD failed (does the repository have a commit yet?): " + out[:150]
    rows = parse_numstat(out, patterns)
    code, un = git(root, "ls-files", "--others", "--exclude-standard")
    if code == 0:
        for p in un.splitlines():
            if not p or ignored(p, patterns):
                continue
            f = root / p
            try:
                if f.stat().st_size > MAX_UNTRACKED_BYTES:
                    rows.append({"path": p, "lines": 0, "binary": True, "untracked": True})
                    continue
                n = len(f.read_text(encoding="utf-8").splitlines())
                rows.append({"path": p, "lines": n, "binary": False, "untracked": True})
            except (OSError, UnicodeDecodeError):
                rows.append({"path": p, "lines": 0, "binary": True, "untracked": True})
    return rows, ""


def propose_slices(rows: list[dict[str, Any]], max_lines: int, max_files: int) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        key = f"{Path(r['path']).parent.as_posix()}::{test_key(r['path'])}"
        groups.setdefault(key, []).append(r)
    out = []
    for key, items in groups.items():
        lines = sum(i["lines"] for i in items)
        out.append({"group": key.split("::", 1)[1] or key, "files": [i["path"] for i in items],
                    "untracked": [i["path"] for i in items if i.get("untracked")], "lines": lines,
                    "too_large": lines > max_lines or len(items) > max_files,
                    "binary_files": [i["path"] for i in items if i.get("binary")]})
    out.sort(key=lambda g: (g["lines"], g["group"]))
    for n, g in enumerate(out, 1):
        g["order"] = n
    total = sum(g["lines"] for g in out)
    return {"total_lines": total, "total_files": len(rows), "groups": out,
            "large_groups": sum(g["too_large"] for g in out)}


def analyse_cadence(commits: list[dict[str, Any]], gap_hours: float) -> dict[str, Any]:
    ts = sorted(c["time"] for c in commits)
    gaps = []
    for a, b in zip(ts, ts[1:]):
        da, db = datetime.fromtimestamp(a, timezone.utc), datetime.fromtimestamp(b, timezone.utc)
        if da.date() == db.date() and (b - a) / 3600 > gap_hours:
            gaps.append({"date": da.date().isoformat(), "from": da.strftime("%H:%M"), "to": db.strftime("%H:%M"),
                         "hours": round((b - a) / 3600, 1)})
    per_day: dict[str, int] = {}
    for t in ts:
        d = datetime.fromtimestamp(t, timezone.utc).date().isoformat()
        per_day[d] = per_day.get(d, 0) + 1
    counts = sorted(per_day.values())
    return {"commit_days": len(per_day), "median_commits_per_day": statistics.median(counts) if counts else 0,
            "gaps_over_threshold": sorted(gaps, key=lambda g: -g["hours"])}


def render_commits(res: dict[str, Any], top: int) -> str:
    s = res["stats"]
    if not s["commits"]:
        return ("No commits in the window. (Check --since: git silently matches nothing for dates before 1970, "
                "e.g. '100 years ago'; and --author is a regex on name/email.)\n")
    lines = [f"Commits: {s['commits']}  median {s['median_lines']} lines, p90 {s['p90_lines']}, max {s['max_lines']}; "
             f"{s['within_limits']} within limits", ""]
    for f in res["findings"][:top]:
        lines.append(f"[large-commit] {f['commit']} {f['subject']} — " + "; ".join(f["reasons"]))
    if len(res["findings"]) > top:
        lines.append(f"... {len(res['findings']) - top} more (raise --top or use --json)")
    if not res["findings"]:
        lines.append("Every commit is within the limits.")
    return "\n".join(lines) + "\n"


def render_slice(p: dict[str, Any], top: int) -> str:
    if not p["groups"]:
        return "No uncommitted changes.\n"
    lines = [f"Uncommitted work: {p['total_files']} files, {p['total_lines']} lines -> proposed {len(p['groups'])} commit(s), "
             "smallest first. NOTHING IS STAGED OR COMMITTED.", ""]
    for g in p["groups"][:top]:
        if g["too_large"]:
            new_only = g["untracked"] and len(g["untracked"]) == len(g["files"])
            flag = ("  <-- large and entirely new: commit a first slice of it, then grow it in further small commits"
                    if new_only else "  <-- still large: split inside files with `git add -p`")
        else:
            flag = ""
        lines.append(f"{g['order']:>2}. {g['group']} ({g['lines']} lines){flag}")
        lines += [f"      {f}{' (untracked)' if f in g['untracked'] else ''}" for f in g["files"]]
    if len(p["groups"]) > top:
        lines.append(f"... {len(p['groups']) - top} more groups (raise --top or use --json)")
    return "\n".join(lines) + "\n"


def render_cadence(c: dict[str, Any], top: int) -> str:
    lines = [f"Commit days: {c['commit_days']}, median {c['median_commits_per_day']} commits per day", ""]
    g = c["gaps_over_threshold"]
    lines.append(f"{len(g)} same-day gap(s) over the threshold:" if g else "No same-day gaps over the threshold.")
    lines += [f"  {x['date']} {x['from']}-{x['to']} UTC ({x['hours']} h)" for x in g[:top]]
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Hill {kind} report ({stamp})\n\n```\n{body}```\n", encoding="utf-8")
    return out


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PM Best Practices: GeePaw Hill (micro-commits; read-only git analysis)")
    p.add_argument("--vault", default=None, help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True)
    p.add_argument("--apply", action="store_true", help="Save a report in the vault (never changes the repository)")
    p.add_argument("--test", action="store_true")
    sub = p.add_subparsers(dest="command")
    for name in ("commits", "slice", "cadence"):
        s = sub.add_parser(name)
        s.add_argument("--repo", required=True, help="a directory inside a git repository")
        s.add_argument("--json", action="store_true")
        s.add_argument("--top", type=int, default=15)
        s.add_argument("--no-ignore", action="store_true", help="count lock files and minified assets too")
        if name != "slice":
            s.add_argument("--since", default="3 months ago")
            s.add_argument("--author", default=None)
        if name in {"commits", "slice"}:
            s.add_argument("--max-lines", type=int, default=100)
            s.add_argument("--max-files", type=int, default=5)
        if name == "cadence":
            s.add_argument("--gap-hours", type=float, default=3.0)
    a = sub.add_parser("adr")
    a.add_argument("--list", action="store_true")
    a.add_argument("--add", action="store_true")
    a.add_argument("--title")
    a.add_argument("--status", default="proposed")
    a.add_argument("--context")
    a.add_argument("--decision")
    a.add_argument("--consequences")
    a.add_argument("--alternatives")
    sub.add_parser("stats")
    return p.parse_args()


def cmd_test() -> int:
    print("PM Best Practices: hill — Self-Test Suite")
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

    tmp = Path(tempfile.mkdtemp(prefix="hill_test_"))

    def run(repo: Path, *a: str, env: dict[str, str] | None = None) -> None:
        import os
        e = {**os.environ, **(env or {})}
        r = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                           capture_output=True, text=True, env=e)
        assert r.returncode == 0, r.stderr

    def make_repo() -> Path:
        repo = tmp / "repo"
        shutil.rmtree(repo, ignore_errors=True)
        repo.mkdir()
        run(repo, "init", "-q")
        (repo / "a.py").write_text("x = 1\n")
        run(repo, "add", "-A")
        run(repo, "commit", "-qm", "tiny", env={"GIT_AUTHOR_DATE": "2026-03-02T09:00:00Z", "GIT_COMMITTER_DATE": "2026-03-02T09:00:00Z"})
        (repo / "big.py").write_text("".join(f"line {i}\n" for i in range(250)))
        (repo / "package-lock.json").write_text("".join(f"{i}\n" for i in range(900)))
        run(repo, "add", "-A")
        run(repo, "commit", "-qm", "big one", env={"GIT_AUTHOR_DATE": "2026-03-02T09:30:00Z", "GIT_COMMITTER_DATE": "2026-03-02T09:30:00Z"})
        for i in range(6):
            (repo / f"f{i}.py").write_text("y = 2\n")
        run(repo, "add", "-A")
        run(repo, "commit", "-qm", "many files", env={"GIT_AUTHOR_DATE": "2026-03-02T15:00:00Z", "GIT_COMMITTER_DATE": "2026-03-02T15:00:00Z"})
        return repo

    def snapshot(repo: Path) -> tuple[str, str, str]:
        import os
        out = []
        for a in (["status", "--porcelain=v1", "-uall"], ["rev-parse", "HEAD"], ["stash", "list"]):
            r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, env=os.environ)
            out.append(r.stdout)
        return tuple(out)  # type: ignore[return-value]

    try:
        def t_commit_sizes():
            repo = make_repo()
            commits, err = commit_sizes(repo, "10 years ago", None, IGNORE_GLOBS)
            assert not err and len(commits) == 3, (err, commits)
            by = {c["subject"]: c for c in commits}
            assert by["tiny"]["lines"] == 1 and by["tiny"]["files"] == 1, by["tiny"]
            assert by["big one"]["lines"] == 250 and by["big one"]["files"] == 1, "lock file ignored by default"
            assert by["many files"]["files"] == 6
            all_ = {c["subject"]: c for c in commit_sizes(repo, "10 years ago", None, [])[0]}
            assert all_["big one"]["lines"] == 1150, "--no-ignore counts the lock file"

        def t_commit_findings():
            repo = make_repo()
            commits, _ = commit_sizes(repo, "10 years ago", None, IGNORE_GLOBS)
            res = analyse_commits(commits, 100, 5)
            assert {f["subject"] for f in res["findings"]} == {"big one", "many files"}, res["findings"]
            assert res["stats"]["commits"] == 3 and res["stats"]["within_limits"] == 1 and res["stats"]["max_lines"] == 250
            assert analyse_commits(commits, 1000, 50)["findings"] == []

        def t_test_key():
            assert {test_key(p) for p in ("src/foo.py", "tests/test_foo.py", "src/foo_test.py", "web/foo.spec.ts", "web/foo.test.js")} == {"foo"}
            assert test_key("a/bar.py") == "bar"

        def t_slice():
            repo = make_repo()
            (repo / "a.py").write_text("x = 1\ny = 2\n")
            (repo / "test_a.py").write_text("def test():\n    pass\n")
            (repo / "big.py").write_text("".join(f"changed {i}\n" for i in range(250)))
            (repo / "package-lock.json").write_text("changed\n")
            rows, err = working_changes(repo, IGNORE_GLOBS)
            assert not err
            res = propose_slices(rows, 100, 5)
            names = [g["group"] for g in res["groups"]]
            assert names[0] == "a" and set(res["groups"][0]["files"]) == {"a.py", "test_a.py"}, res["groups"]
            assert res["groups"][0]["untracked"] == ["test_a.py"]
            big = [g for g in res["groups"] if g["group"] == "big"][0]
            assert big["too_large"] and res["large_groups"] == 1, res
            assert not any("package-lock" in f for g in res["groups"] for f in g["files"]), "lock file ignored"
            assert [g["order"] for g in res["groups"]] == list(range(1, len(res["groups"]) + 1))

        def t_cadence():
            repo = make_repo()
            commits, _ = commit_sizes(repo, "10 years ago", None, IGNORE_GLOBS)
            c = analyse_cadence(commits, 3.0)
            assert c["commit_days"] == 1 and c["median_commits_per_day"] == 3, c
            assert len(c["gaps_over_threshold"]) == 1 and c["gaps_over_threshold"][0]["hours"] == 5.5, c
            assert analyse_cadence(commits, 6.0)["gaps_over_threshold"] == []

        def t_read_only():
            repo = make_repo()
            (repo / "a.py").write_text("changed\n")
            (repo / "new.py").write_text("n = 1\n")
            before = snapshot(repo)
            vault = tmp / "vault"
            vault.mkdir(exist_ok=True)
            for argv in (["commits"], ["slice"], ["cadence"]):
                r = subprocess.run([sys.executable, __file__, "--vault", str(vault), "--apply", argv[0], "--repo", str(repo)],
                                   capture_output=True, text=True)
                assert r.returncode == 0, r.stderr
            assert snapshot(repo) == before, "repository state changed"
            try:
                git(repo, "commit", "-m", "x")
            except AssertionError as exc:
                assert "read-only" in str(exc)
            else:
                raise AssertionError("git() accepted a mutating command")

        def t_errors():
            plain = tmp / "plain"
            plain.mkdir(exist_ok=True)
            assert repo_root(plain)[0] is None
            repo = make_repo()
            (repo / "newbig.py").write_text("".join(f"n{i}\n" for i in range(300)))
            (repo / "a.py").write_text("".join(f"c{i}\n" for i in range(300)))
            rows, _ = working_changes(repo, IGNORE_GLOBS)
            txt = render_slice(propose_slices(rows, 100, 5), 10)
            assert "entirely new" in txt and "git add -p" in txt, txt
            assert txt.count("git add -p") == 1, "advice differs for new vs modified files"
            r = subprocess.run([sys.executable, __file__, "--vault", str(tmp), "commits", "--repo", str(plain)],
                               capture_output=True, text=True)
            assert r.returncode == 1 and "not a git repository" in r.stdout, r.stdout
            empty = tmp / "empty"
            empty.mkdir(exist_ok=True)
            run(empty, "init", "-q")
            rows, err = working_changes(empty, IGNORE_GLOBS)
            assert err and "commit yet" in err, err

        def t_json_pure():
            repo = make_repo()
            vault = tmp / "vault2"
            vault.mkdir(exist_ok=True)
            for sub in ("commits", "slice", "cadence"):
                r = subprocess.run([sys.executable, __file__, "--vault", str(vault), sub, "--repo", str(repo), "--json"],
                                   capture_output=True, text=True)
                assert r.returncode == 0, r.stderr
                json.loads(r.stdout)

        check("commit sizes: lines, files, lock files ignored (and counted with --no-ignore)", t_commit_sizes)
        check("commit findings against limits; configurable", t_commit_findings)
        check("test/source grouping key (py, _test, .spec, .test)", t_test_key)
        check("slice: groups test with source, untracked included, smallest first, large flagged", t_slice)
        check("cadence: same-day gaps and per-day counts", t_cadence)
        check("READ-ONLY: repo state identical after every command; mutating git refused", t_read_only)
        check("non-repo exits 1; repo without commits reported", t_errors)
        check("--json stdout pure for all three commands", t_json_pure)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'=' * 50}\nResults: {passed}/{passed + failed} passed, {failed} failed")
    print("✅ ALL TESTS PASSED" if failed == 0 else "❌ SOME TESTS FAILED")
    return 0 if failed == 0 else 1


def main() -> int:
    args = parse_args()
    if args.test:
        return cmd_test()
    if not args.command:
        print("No command specified. Use: commits, slice, cadence, adr, stats, or --test.")
        return 1
    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1
    if args.command in {"commits", "slice", "cadence"}:
        target = Path(args.repo).expanduser()
        if not target.exists():
            print(f"Error: path not found: {target}")
            return 1
        root, err = repo_root(target)
        if root is None:
            print(f"Error: {err}")
            return 1
        patterns = [] if args.no_ignore else IGNORE_GLOBS
        if args.command == "slice":
            rows, err = working_changes(root, patterns)
            if err:
                print(f"Error: {err}")
                return 1
            res: Any = propose_slices(rows, args.max_lines, args.max_files)
            text = render_slice(res, args.top)
        else:
            commits, err = commit_sizes(root, args.since, args.author, patterns)
            if err:
                print(f"Error: {err}")
                return 1
            if args.command == "commits":
                res = analyse_commits(commits, args.max_lines, args.max_files)
                text = render_commits(res, args.top)
            else:
                res = analyse_cadence(commits, args.gap_hours)
                text = render_cadence(res, args.top)
        print(json.dumps(res, indent=2) if args.json else text, end="\n" if args.json else "")
        note = sys.stderr if args.json else sys.stdout
        if args.apply:
            print(f"report written: {write_report(vault, args.command, text)}", file=note)
        else:
            print("(dry-run: nothing written; add --apply to save a report in the vault. The repository is never modified.)", file=note)
        return 0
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
            rec = ADRecord(id=hashlib.sha256(f"adr:{args.title}".encode()).hexdigest()[:12], title=args.title,
                           status=args.status, context=args.context or "", decision=args.decision or "",
                           consequences=args.consequences or "", alternatives=args.alternatives or "")
            if args.apply:
                _save_json(path, _load_json(path) + [rec.to_dict()])
            print(f"{'' if args.apply else '[DRY-RUN] '}ADR {rec.id}: {rec.title} — {rec.status}")
            return 0
        print("No action specified. Use --list or --add.")
        return 1
    rd = _skill_dir(vault) / "reports"
    print(json.dumps({"reports": len(list(rd.glob("*.md"))) if rd.exists() else 0,
                      "adrs": len(_load_json(_skill_dir(vault) / "adrs.json"))}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
