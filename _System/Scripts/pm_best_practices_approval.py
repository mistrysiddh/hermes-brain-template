#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Emily Bache & Llewellyn Falco Skill.

Discussion #40, Bache & Falco row (Tom's description: "snapshot and golden-master output locking").
Approval testing: capture the output of something, have a HUMAN approve it once, then detect any
later change as a diff.

  capture    store a "received" snapshot from a file (--file) or a command (--cmd), after scrubbing
  combos     Combination Approvals: run a command over the cross product of argument values and
             store all results in one snapshot
  verify     compare received vs approved (exit 0 only on an exact match)
  approve    promote received -> approved (a deliberate human act; shows the diff first)
  list       snapshots and their status
  scrubbers  the available scrubbers

File naming follows the Approval Tests convention: <name>.approved.txt / <name>.received.txt.

HONEST LIMITS
  * A golden master locks what the code does NOW, not what it SHOULD do. Approving wrong output
    enshrines the bug. Approval is therefore never automatic.
  * Scrubbers are regex heuristics. Under-scrubbing gives flaky mismatches; over-scrubbing hides
    real differences. Check the received file before approving.
  * Commands are executed only with --apply (never in dry-run), without a shell, and are run
    --runs times (default 2): if the scrubbed outputs differ between runs the snapshot is refused
    as non-deterministic rather than stored.
  * Output is scanned for obvious credentials (GitHub tokens, AWS key ids, private keys, bearer
    tokens); capture refuses unless --allow-secrets, because snapshots are meant to be committed.
    That scan is a safety net, not a guarantee.
  * Text only (UTF-8, max 1 MB). No binary/image approvals, no diff-tool launching, no
    language-specific ApprovalTests integration.
  * verify exits 1 on a mismatch, a new (never approved) snapshot, or a missing received file,
    because it is meant to gate a pipeline. Review tools elsewhere in this repo always exit 0.

Multi-harness compliant: --vault, --dry-run default (nothing written, nothing executed),
--apply, stdlib-only, --test.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import itertools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_approval"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
MAX_BYTES = 1_000_000
MAX_COMBOS = 100

_TS = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?")
_UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_ADDR = re.compile(r"\b0x[0-9a-fA-F]{6,}\b")
SECRET_PATTERNS = {
    "GitHub token": re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b"),
    "AWS access key id": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "private key block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "bearer token": re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{20,}"),
}
SCRUBBERS = {
    "timestamps": "ISO-8601 date-times -> <TIMESTAMP>",
    "uuids": "UUIDs -> <UUID-1>, <UUID-2>... (same value keeps the same number, so relationships survive)",
    "addresses": "hex memory addresses (0x...) -> <ADDR>",
    "paths": "the current directory, home directory and temp directory -> <CWD>, <HOME>, <TMP>",
}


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


def _snap_dir(vault: Path) -> Path:
    return _skill_dir(vault) / "snapshots"


def _load_json(path: Path) -> Any:
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []


def _save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def check_name(name: str) -> str:
    if not name or not NAME_RE.match(name) or ".." in name:
        raise ValueError(f"invalid snapshot name {name!r}: use letters, digits, '.', '_', '-' (no slashes)")
    return name


def _paths(vault: Path, name: str) -> dict[str, Path]:
    d = _snap_dir(vault)
    return {"approved": d / f"{name}.approved.txt", "received": d / f"{name}.received.txt", "meta": d / f"{name}.meta.json"}


# ── scrubbing ────────────────────────────────────────────────────────────────

def normalize(text: str) -> str:
    """Always applied: LF line endings, no trailing whitespace, exactly one trailing newline."""
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(lines).rstrip("\n") + "\n"


def scrub(text: str, scrubbers: list[str]) -> str:
    unknown = [s for s in scrubbers if s not in SCRUBBERS]
    if unknown:
        raise ValueError(f"unknown scrubber(s): {', '.join(unknown)}; available: {', '.join(SCRUBBERS)}")
    out = text
    if "paths" in scrubbers:
        reps = [(str(Path.cwd()), "<CWD>"), (os.path.expanduser("~"), "<HOME>"), (tempfile.gettempdir(), "<TMP>")]
        for real, token in sorted(reps, key=lambda r: -len(r[0])):  # longest first: cwd inside home
            if real and real not in ("/", "."):
                out = out.replace(real, token)
    if "timestamps" in scrubbers:
        out = _TS.sub("<TIMESTAMP>", out)
    if "uuids" in scrubbers:
        seen: dict[str, str] = {}

        def number(m: re.Match[str]) -> str:
            key = m.group(0).lower()
            seen.setdefault(key, f"<UUID-{len(seen) + 1}>")
            return seen[key]

        out = _UUID.sub(number, out)
    if "addresses" in scrubbers:
        out = _ADDR.sub("<ADDR>", out)
    return normalize(out)


def find_secrets(text: str) -> list[str]:
    return sorted(label for label, rx in SECRET_PATTERNS.items() if rx.search(text))


def parse_scrubbers(value: str | None) -> list[str]:
    return [s.strip() for s in (value or "").split(",") if s.strip()]


# ── running commands ─────────────────────────────────────────────────────────

def run_once(argv: list[str], timeout: int, cwd: str | None) -> str:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, cwd=cwd, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"command timed out after {timeout}s: {shlex.join(argv)}") from None
    except OSError as exc:
        raise RuntimeError(f"cannot run {argv[0]!r}: {exc}") from None
    out = r.stdout
    if r.stderr.strip():
        out += ("" if out.endswith("\n") or not out else "\n") + "--- stderr ---\n" + r.stderr
    return out + ("" if out.endswith("\n") or not out else "\n") + f"--- exit code: {r.returncode} ---\n"


def run_stable(argv: list[str], scrubbers: list[str], runs: int, timeout: int, cwd: str | None) -> tuple[str, str]:
    """Run `runs` times. Returns (scrubbed_text, "") or ("", reason) if outputs differ between runs."""
    outputs = [scrub(run_once(argv, timeout, cwd), scrubbers) for _ in range(max(1, runs))]
    if len(set(outputs)) > 1:
        diff = "".join(list(difflib.unified_diff(outputs[0].splitlines(True), outputs[1].splitlines(True),
                                                 "run-1", "run-2"))[:30])
        return "", ("non-deterministic output (differs between runs); add a scrubber or fix the source of "
                    "variation:\n" + diff)
    return outputs[0], ""


# ── snapshots ────────────────────────────────────────────────────────────────

def _diff(a: str, b: str, la: str, lb: str) -> str:
    return "".join(difflib.unified_diff(a.splitlines(True), b.splitlines(True), la, lb))


def store_received(vault: Path, name: str, text: str, command: str, scrubbers: list[str],
                   allow_secrets: bool, apply: bool) -> dict[str, Any]:
    check_name(name)
    if len(text.encode("utf-8")) > MAX_BYTES:
        return {"status": "error", "error": f"snapshot larger than {MAX_BYTES} bytes"}
    secrets = find_secrets(text)
    if secrets and not allow_secrets:
        return {"status": "refused-secrets", "error": f"output looks like it contains: {', '.join(secrets)}. "
                "Snapshots are meant to be committed; scrub or remove it (or pass --allow-secrets if you are sure)."}
    p = _paths(vault, name)
    state = "new" if not p["approved"].exists() else ("unchanged" if p["approved"].read_text(encoding="utf-8") == text else "changed")
    res = {"status": "would-write" if not apply else "written", "name": name, "state": state, "chars": len(text)}
    if apply:
        p["received"].parent.mkdir(parents=True, exist_ok=True)
        p["received"].write_text(text, encoding="utf-8", newline="\n")
        meta = _load_json(p["meta"]) or {}
        meta = meta if isinstance(meta, dict) else {}
        meta["received"] = {"command": command, "scrubbers": scrubbers,
                            "captured_at": datetime.now(timezone.utc).isoformat()}
        _save_json(p["meta"], meta)
    return res


def read_text_file(path: Path) -> str:
    data = path.read_bytes()
    if len(data) > MAX_BYTES:
        raise ValueError(f"{path} is larger than {MAX_BYTES} bytes")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{path} is not UTF-8 text; binary approvals are not supported") from None


def verify(vault: Path, name: str) -> dict[str, Any]:
    check_name(name)
    p = _paths(vault, name)
    if not p["received"].exists():
        return {"name": name, "status": "missing-received", "message": "no received snapshot; run capture first"}
    received = p["received"].read_text(encoding="utf-8")
    if not p["approved"].exists():
        return {"name": name, "status": "new", "message": "never approved; review the received file, then approve"}
    approved = p["approved"].read_text(encoding="utf-8")
    meta = _load_json(p["meta"])
    meta = meta if isinstance(meta, dict) else {}
    s_app = (meta.get("approved") or {}).get("scrubbers")
    s_rec = (meta.get("received") or {}).get("scrubbers")
    note = ""
    if s_app is not None and s_rec is not None and s_app != s_rec:
        note = f"scrubbers differ: approved with {s_app or 'none'}, received with {s_rec or 'none'}"
    if approved == received:
        return {"name": name, "status": "match", "message": "received equals approved", **({"note": note} if note else {})}
    return {"name": name, "status": "mismatch", "diff": _diff(approved, received, "approved", "received"),
            **({"note": note} if note else {})}


def approve(vault: Path, name: str, apply: bool) -> dict[str, Any]:
    check_name(name)
    p = _paths(vault, name)
    if not p["received"].exists():
        return {"name": name, "status": "error", "error": "no received snapshot to approve"}
    received = p["received"].read_text(encoding="utf-8")
    old = p["approved"].read_text(encoding="utf-8") if p["approved"].exists() else ""
    res = {"name": name, "status": "approved" if apply else "would-approve", "was_new": not p["approved"].exists(),
           "diff": _diff(old, received, "approved (current)", "received (to approve)")}
    if apply:
        shutil.move(str(p["received"]), str(p["approved"]))
        meta = _load_json(p["meta"])
        meta = meta if isinstance(meta, dict) else {}
        meta["approved"] = meta.pop("received", {})
        _save_json(p["meta"], meta)
    return res


def list_snapshots(vault: Path) -> list[dict[str, Any]]:
    d = _snap_dir(vault)
    names = sorted({f.name.rsplit(".", 2)[0] for f in d.glob("*.txt")}) if d.exists() else []
    rows = []
    for n in names:
        p = _paths(vault, n)
        st = verify(vault, n)["status"] if p["received"].exists() else ("approved" if p["approved"].exists() else "empty")
        rows.append({"name": n, "status": st})
    return rows


# ── combination approvals ────────────────────────────────────────────────────

def parse_args_spec(specs: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for s in specs:
        if "=" not in s:
            raise ValueError(f"--arg must look like name=v1,v2 (got {s!r})")
        k, v = s.split("=", 1)
        if not re.fullmatch(r"[A-Za-z_]\w*", k):
            raise ValueError(f"bad argument name {k!r}")
        vals = [x for x in v.split(",")]
        if not vals or any(x == "" for x in vals):
            raise ValueError(f"--arg {k} has an empty value")
        out[k] = vals
    return out


def expand_template(template: str, params: dict[str, list[str]]) -> list[tuple[dict[str, str], list[str]]]:
    """Split the template into tokens FIRST, then substitute per token, so a value containing spaces or
    shell characters stays one argument. No shell is ever involved."""
    tokens = shlex.split(template)
    used = {m for t in tokens for m in re.findall(r"\{(\w+)\}", t)}
    missing = used - params.keys()
    if missing:
        raise ValueError(f"template uses {{{', '.join(sorted(missing))}}} but no --arg supplies it")
    unused = params.keys() - used
    if unused:
        raise ValueError(f"--arg {', '.join(sorted(unused))} is never used in the command template")
    keys = sorted(params)
    total = 1
    for k in keys:
        total *= len(params[k])
    if total > MAX_COMBOS:
        raise ValueError(f"{total} combinations exceeds the limit of {MAX_COMBOS}")
    combos = []
    for values in itertools.product(*(params[k] for k in keys)):
        combo = dict(zip(keys, values))
        combos.append((combo, [re.sub(r"\{(\w+)\}", lambda m: combo[m.group(1)], t) for t in tokens]))
    return combos


def run_combos(template: str, params: dict[str, list[str]], scrubbers: list[str], runs: int, timeout: int,
               cwd: str | None) -> tuple[str, str]:
    sections = []
    for combo, argv in expand_template(template, params):
        text, err = run_stable(argv, scrubbers, runs, timeout, cwd)
        if err:
            return "", f"combination {combo}: {err}"
        label = ", ".join(f"{k}={v}" for k, v in sorted(combo.items()))
        sections.append(f"=== [{label}] ===\n{text}")
    return normalize("\n".join(sections)), ""


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Approval {kind} report ({stamp})\n\n```\n{body}```\n", encoding="utf-8")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PM Best Practices: Bache & Falco (approval / golden-master testing)")
    p.add_argument("--vault", default=None, help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True, help="Print only; run/write nothing (default)")
    p.add_argument("--apply", action="store_true", help="Run commands and write/approve snapshots")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")

    def common(s: argparse.ArgumentParser) -> None:
        s.add_argument("--name", required=True)
        s.add_argument("--scrub", default="", help="comma list: " + ",".join(SCRUBBERS))
        s.add_argument("--runs", type=int, default=2, help="times to run a command to detect flakiness (default 2)")
        s.add_argument("--timeout", type=int, default=60, help="seconds per command run (default 60)")
        s.add_argument("--cwd", default=None, help="working directory for the command")
        s.add_argument("--allow-secrets", action="store_true", help="store even if a credential pattern matches")

    c = sub.add_parser("capture", help="Store a received snapshot from --file or --cmd")
    common(c)
    g = c.add_mutually_exclusive_group(required=True)
    g.add_argument("--file", help="read the text from this file")
    g.add_argument("--cmd", help="run this command (no shell; needs --apply)")
    m = sub.add_parser("combos", help="Combination approvals over argument values")
    common(m)
    m.add_argument("--cmd", required=True, help="command template, e.g. 'tool --mode {mode} {file}'")
    m.add_argument("--arg", action="append", default=[], help="name=v1,v2 (repeatable)")
    v = sub.add_parser("verify", help="Compare received with approved (exit 1 unless they match)")
    v.add_argument("--name", required=True)
    v.add_argument("--json", action="store_true")
    a = sub.add_parser("approve", help="Promote received to approved (needs --apply)")
    a.add_argument("--name", required=True)
    ls = sub.add_parser("list", help="List snapshots")
    ls.add_argument("--json", action="store_true")
    sub.add_parser("scrubbers", help="List available scrubbers")
    d = sub.add_parser("adr", help="Architecture Decision Record")
    d.add_argument("--list", action="store_true")
    d.add_argument("--add", action="store_true")
    d.add_argument("--title")
    d.add_argument("--status", default="proposed")
    d.add_argument("--context")
    d.add_argument("--decision")
    d.add_argument("--consequences")
    d.add_argument("--alternatives")
    sub.add_parser("stats", help="Counts of snapshots, reports, ADRs")
    return p.parse_args()


def cmd_test() -> int:
    print("PM Best Practices: approval — Self-Test Suite")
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

    tmp = Path(tempfile.mkdtemp(prefix="approval_test_"))
    n = [0]

    def vault() -> Path:
        n[0] += 1
        v = tmp / f"v{n[0]}"
        v.mkdir()
        return v

    def cli(v: Path, *argv: str, apply: bool = False) -> subprocess.CompletedProcess[str]:
        pre = [sys.executable, __file__, "--vault", str(v)] + (["--apply"] if apply else [])
        return subprocess.run(pre + list(argv), capture_output=True, text=True, timeout=120)

    py = [sys.executable, "-c"]

    try:
        def t_normalize():
            assert normalize("a  \r\nb\t\r\n\r\n\r\n") == "a\nb\n"
            assert normalize("") == "\n"

        def t_scrubbers():
            ts = scrub("at 2026-12-21T10:11:12.345Z and 2026-12-21 10:11:12+05:30", ["timestamps"])
            assert ts == "at <TIMESTAMP> and <TIMESTAMP>\n", ts
            u1, u2 = "123e4567-e89b-12d3-a456-426614174000", "123e4567-e89b-12d3-a456-426614174999"
            out = scrub(f"{u1} {u2} {u1.upper()} {u2}", ["uuids"])
            assert out == "<UUID-1> <UUID-2> <UUID-1> <UUID-2>\n", out  # same value -> same token, case-insensitive
            assert scrub("ptr 0x7ffd5e3c1a20 end 0x10", ["addresses"]) == "ptr <ADDR> end 0x10\n", "short hex untouched"
            here, home = str(Path.cwd()), os.path.expanduser("~")
            p = scrub(f"{here}/x and {home}/y", ["paths"])
            assert "<CWD>/x" in p and ("<HOME>/y" in p or home == here), p
            try:
                scrub("x", ["nope"])
            except ValueError as exc:
                assert "available" in str(exc)
            else:
                raise AssertionError("unknown scrubber accepted")

        def t_secrets():
            assert find_secrets("token " + "ghp_" + "a" * 36) == ["GitHub token"]
            assert find_secrets("github_pat_" + "A1b2" * 12) == ["GitHub token"]
            assert find_secrets("AKIA" + "ABCDEFGHIJKLMNOP") == ["AWS access key id"]
            assert find_secrets("-----BEGIN RSA PRIVATE KEY-----") == ["private key block"]
            assert find_secrets("Authorization: Bearer " + "x" * 30) == ["bearer token"]
            assert find_secrets("just ordinary text, ghp_short") == []
            v = vault()
            leaked = "out: " + "ghp_" + "a" * 36 + "\n"
            r = store_received(v, "s", leaked, "x", [], allow_secrets=False, apply=True)
            assert r["status"] == "refused-secrets" and not _paths(v, "s")["received"].exists()
            assert store_received(v, "s", leaked, "x", [], allow_secrets=True, apply=True)["status"] == "written"

        def t_name_validation():
            for bad in ("", "../x", "a/b", "a..b", ".hidden", "x" * 200, "sp ace"):
                try:
                    check_name(bad)
                except ValueError:
                    continue
                raise AssertionError(f"accepted {bad!r}")
            assert check_name("ok-1.2_x") == "ok-1.2_x"

        def t_file_flow():
            v = vault()
            src = tmp / "in.txt"
            src.write_text("hello\nworld\n")
            d = cli(v, "capture", "--name", "greet", "--file", str(src))
            assert d.returncode == 0 and "would-write" in d.stdout, d.stdout + d.stderr
            assert not _snap_dir(v).exists(), "dry-run must not write"
            assert cli(v, "capture", "--name", "greet", "--file", str(src), apply=True).returncode == 0
            r = cli(v, "verify", "--name", "greet")
            assert r.returncode == 1 and "new" in r.stdout, r.stdout
            a = cli(v, "approve", "--name", "greet")
            assert a.returncode == 0 and "would-approve" in a.stdout and not _paths(v, "greet")["approved"].exists()
            assert cli(v, "approve", "--name", "greet", apply=True).returncode == 0
            assert _paths(v, "greet")["approved"].read_text() == "hello\nworld\n"
            assert not _paths(v, "greet")["received"].exists(), "received is consumed by approve"
            cli(v, "capture", "--name", "greet", "--file", str(src), apply=True)
            ok = cli(v, "verify", "--name", "greet")
            assert ok.returncode == 0 and "match" in ok.stdout, ok.stdout
            src.write_text("hello\nWORLD\n")
            cli(v, "capture", "--name", "greet", "--file", str(src), apply=True)
            bad = cli(v, "verify", "--name", "greet")
            assert bad.returncode == 1 and "-world" in bad.stdout and "+WORLD" in bad.stdout, bad.stdout

        def t_cmd_dry_run_does_not_execute():
            v = vault()
            marker = tmp / "marker.txt"
            code = f"open({str(marker)!r}, 'w').write('ran')"
            r = cli(v, "capture", "--name", "c", "--cmd", shlex.join(py + [code]))
            assert r.returncode == 0 and "dry-run" in r.stdout.lower(), r.stdout
            assert not marker.exists(), "dry-run must not run the command"
            cli(v, "capture", "--name", "c", "--cmd", shlex.join(py + [code]), apply=True)
            assert marker.exists()

        def t_cmd_captures_stderr_and_exit():
            v = vault()
            code = "import sys; print('out'); sys.stderr.write('err\\n'); sys.exit(3)"
            cli(v, "capture", "--name", "e", "--cmd", shlex.join(py + [code]), apply=True)
            text = _paths(v, "e")["received"].read_text()
            assert text == "out\n--- stderr ---\nerr\n--- exit code: 3 ---\n", repr(text)

        def t_nondeterministic_refused():
            v = vault()
            code = "import time; print(time.time_ns())"
            r = cli(v, "capture", "--name", "flaky", "--cmd", shlex.join(py + [code]), apply=True)
            assert r.returncode == 1 and "non-deterministic" in r.stdout, r.stdout
            assert not _paths(v, "flaky")["received"].exists()
            code2 = "import datetime; print('now', datetime.datetime.now().isoformat())"
            ok = cli(v, "capture", "--name", "fixed", "--cmd", shlex.join(py + [code2]), "--scrub", "timestamps", apply=True)
            assert ok.returncode == 0, ok.stdout
            assert _paths(v, "fixed")["received"].read_text().startswith("now <TIMESTAMP>")

        def t_timeout():
            v = vault()
            r = cli(v, "capture", "--name", "slow", "--cmd", shlex.join(py + ["import time; time.sleep(5)"]),
                    "--timeout", "1", "--runs", "1", apply=True)
            assert r.returncode == 1 and "timed out" in r.stdout, r.stdout

        def t_combos():
            combos = expand_template("tool --mode {mode} {file}", {"mode": ["a", "b"], "file": ["x y", "z"]})
            assert len(combos) == 4
            assert all(len(argv) == 4 for _, argv in combos), "values with spaces stay ONE argument"
            assert ["tool", "--mode", "a", "x y"] in [argv for _, argv in combos]
            for bad_tpl, bad_params in (("t {a}", {"b": ["1"]}), ("t {a}", {"a": ["1"], "b": ["2"]})):
                try:
                    expand_template(bad_tpl, bad_params)
                except ValueError:
                    continue
                raise AssertionError("mismatched template/args accepted")
            try:
                expand_template("t {a} {b}", {"a": [str(i) for i in range(11)], "b": [str(i) for i in range(11)]})
            except ValueError as exc:
                assert "exceeds" in str(exc)
            else:
                raise AssertionError("combination cap not enforced")
            v = vault()
            code = "import sys; print(sys.argv[1] + ':' + sys.argv[2])"
            tpl = shlex.join(py + [code]) + " {p} {q}"
            r = cli(v, "combos", "--name", "grid", "--cmd", tpl, "--arg", "p=1,2", "--arg", "q=a,b", apply=True)
            assert r.returncode == 0, r.stdout + r.stderr
            text = _paths(v, "grid")["received"].read_text()
            assert text.index("[p=1, q=a]") < text.index("[p=1, q=b]") < text.index("[p=2, q=a]") < text.index("[p=2, q=b]"), text
            assert "2:b" in text

        def t_scrubber_mismatch_noted():
            v = vault()
            src = tmp / "t.txt"
            src.write_text("at 2026-01-01T00:00:00Z\n")
            cli(v, "capture", "--name", "t", "--file", str(src), "--scrub", "timestamps", apply=True)
            cli(v, "approve", "--name", "t", apply=True)
            cli(v, "capture", "--name", "t", "--file", str(src), apply=True)
            res = verify(v, "t")
            assert res["status"] == "mismatch" and "scrubbers differ" in res.get("note", ""), res

        def t_binary_and_missing():
            v = vault()
            b = tmp / "b.bin"
            b.write_bytes(b"\xff\xfe\x00\x80")
            r = cli(v, "capture", "--name", "bin", "--file", str(b), apply=True)
            assert r.returncode == 1 and "not UTF-8" in r.stdout, r.stdout
            assert cli(v, "verify", "--name", "nothing").returncode == 1
            assert verify(v, "nothing")["status"] == "missing-received"

        def t_list_and_json():
            v = vault()
            src = tmp / "j.txt"
            src.write_text("x\n")
            cli(v, "capture", "--name", "one", "--file", str(src), apply=True)
            cli(v, "approve", "--name", "one", apply=True)
            cli(v, "capture", "--name", "two", "--file", str(src), apply=True)
            rows = json.loads(cli(v, "list", "--json").stdout)
            assert {r["name"]: r["status"] for r in rows} == {"one": "approved", "two": "new"}, rows
            assert json.loads(cli(v, "verify", "--name", "two", "--json").stdout)["status"] == "new"
            cli(v, "capture", "--name", "v1.2-final", "--file", str(src), apply=True)
            assert "v1.2-final" in {r["name"] for r in json.loads(cli(v, "list", "--json").stdout)}, "dotted names list correctly"

        def t_report_and_adr():
            v = vault()
            assert "body" in write_report(v, "verify", "body\n").read_text()
            rec = ADRecord(id=_record_id("adr", "t"), title="Adopt approval testing", status="proposed")
            _save_json(_skill_dir(v) / "adrs.json", [rec.to_dict()])
            assert _load_json(_skill_dir(v) / "adrs.json")[0]["title"] == "Adopt approval testing"

        check("normalize: LF, no trailing whitespace, one trailing newline", t_normalize)
        check("scrubbers: timestamps, numbered UUIDs, addresses, paths; unknown rejected", t_scrubbers)
        check("secret guard refuses credentials unless --allow-secrets", t_secrets)
        check("snapshot names validated (no traversal)", t_name_validation)
        check("file flow: dry-run, capture, new->approve->match->mismatch diff", t_file_flow)
        check("--cmd: dry-run never executes; --apply does", t_cmd_dry_run_does_not_execute)
        check("--cmd: stdout, stderr and exit code captured", t_cmd_captures_stderr_and_exit)
        check("non-deterministic output refused; scrubber makes it stable", t_nondeterministic_refused)
        check("command timeout reported", t_timeout)
        check("combinations: tokens split first, cap, template/args mismatch, ordering", t_combos)
        check("verify notes when scrubbers differ between approved and received", t_scrubber_mismatch_noted)
        check("binary file rejected; verify without received exits 1", t_binary_and_missing)
        check("list + --json stdout pure", t_list_and_json)
        check("report writer and ADR round-trip", t_report_and_adr)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{'=' * 50}\nResults: {passed}/{passed + failed} passed, {failed} failed")
    print("✅ ALL TESTS PASSED" if failed == 0 else "❌ SOME TESTS FAILED")
    return 0 if failed == 0 else 1


def _emit_result(res: dict[str, Any], as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(res, indent=2))
        return
    print(f"{res.get('name', '')} {res['status']}".strip())
    for k in ("message", "error", "note"):
        if res.get(k):
            print(f"  {k}: {res[k]}")
    if res.get("diff"):
        lines = res["diff"].splitlines()
        print("\n".join(lines[:60]) + (f"\n... {len(lines) - 60} more diff lines (use --json)" if len(lines) > 60 else ""))


def main() -> int:
    args = parse_args()
    if args.test:
        return cmd_test()
    if not args.command:
        print("No command specified. Use: capture, combos, verify, approve, list, scrubbers, adr, stats, or --test.")
        return 1
    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1
    try:
        if args.command == "scrubbers":
            for k, v in SCRUBBERS.items():
                print(f"{k:<11} {v}")
            print("(always on: LF line endings, trailing whitespace stripped, single trailing newline)")
            return 0

        if args.command in {"capture", "combos"}:
            scrubbers = parse_scrubbers(args.scrub)
            scrub("", scrubbers)  # validate names early
            check_name(args.name)
            if args.command == "capture" and args.file:
                text, command = scrub(read_text_file(Path(args.file).expanduser()), scrubbers), f"file:{args.file}"
            else:
                if args.command == "combos":
                    params = parse_args_spec(args.arg)
                    plan = [shlex.join(a) for _, a in expand_template(args.cmd, params)]
                else:
                    plan = [shlex.join(shlex.split(args.cmd))]
                if not args.apply:
                    print(f"[DRY-RUN] would run {len(plan)} command(s), {args.runs}x each, then store snapshot '{args.name}':")
                    for line in plan[:10]:
                        print(f"  {line}")
                    if len(plan) > 10:
                        print(f"  ... {len(plan) - 10} more")
                    print("Nothing was executed. Add --apply to run.")
                    return 0
                if args.command == "combos":
                    text, err = run_combos(args.cmd, params, scrubbers, args.runs, args.timeout, args.cwd)
                else:
                    text, err = run_stable(shlex.split(args.cmd), scrubbers, args.runs, args.timeout, args.cwd)
                if err:
                    print(f"{args.name} refused\n  error: {err}")
                    return 1
                command = args.cmd
            res = store_received(vault, args.name, text, command, scrubbers, args.allow_secrets, args.apply)
            _emit_result(res)
            if not args.apply:
                print("(dry-run: nothing written; add --apply to store the received snapshot)")
            return 1 if res["status"] in {"error", "refused-secrets"} else 0

        if args.command == "verify":
            res = verify(vault, args.name)
            _emit_result(res, args.json)
            return 0 if res["status"] == "match" else 1

        if args.command == "approve":
            res = approve(vault, args.name, args.apply)
            _emit_result(res)
            if res["status"] == "would-approve":
                print("(dry-run: review the diff above; add --apply to approve)")
            return 1 if res["status"] == "error" else 0

        if args.command == "list":
            rows = list_snapshots(vault)
            if args.json:
                print(json.dumps(rows, indent=2))
            else:
                print(f"Snapshots ({len(rows)}):")
                for r in rows:
                    print(f"  {r['name']}: {r['status']}")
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
                rec = ADRecord(id=_record_id("adr", args.title), title=args.title, status=args.status,
                               context=args.context or "", decision=args.decision or "",
                               consequences=args.consequences or "", alternatives=args.alternatives or "")
                if args.apply:
                    _save_json(path, (_load_json(path) or []) + [rec.to_dict()])
                print(f"{'' if args.apply else '[DRY-RUN] '}ADR {rec.id}: {rec.title} — {rec.status}")
                return 0
            print("No action specified. Use --list or --add.")
            return 1

        if args.command == "stats":
            reports_dir = _skill_dir(vault) / "reports"
            print(json.dumps({"snapshots": len(list_snapshots(vault)),
                              "reports": len(list(reports_dir.glob("*.md"))) if reports_dir.exists() else 0,
                              "adrs": len(_load_json(_skill_dir(vault) / "adrs.json"))}, indent=2))
            return 0
    except (ValueError, RuntimeError) as exc:
        print(f"Error: {exc}")
        return 1

    print("Unknown command.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
