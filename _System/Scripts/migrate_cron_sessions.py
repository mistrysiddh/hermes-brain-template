#!/usr/bin/env python3
"""
Hermes Brain — one-off migration for issue #10.

v1.23.0 ("separate cron metadata from session content") only moved cron
LOCK/LOG files into 04-Archives/Cron/. The cron-run SESSION NOTES themselves
(cron_<jobid>_<timestamp>-<slug>.md) kept landing in 04-Archives/Daily/,
mixed in with real chat sessions.

This script finds existing cron_*.md files already sitting under Daily/ and
relocates them to 04-Archives/Cron/sessions/, preserving the YYYY/MM/DD
structure, and updates manifest.jsonl so the path stays correct.

Safe to re-run: files already in Cron/sessions/ are skipped, and the going-
forward fix in hermes_session_sync.py routes new cron sessions there
directly, so this only ever needs to run once per vault.

Usage:
    python migrate_cron_sessions.py --vault "<vault-path>" [--dry-run] [--verbose]
"""
import argparse
import json
import os
import re
import shutil
import sys

CRON_PREFIX_RE = re.compile(r"^cron_")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hermes_session_sync import is_cron_session  # noqa: E402  (same folder; header-based detection)


def get_vault(explicit=None):
    if explicit and os.path.isdir(explicit):
        return os.path.abspath(explicit)
    env_vault = os.environ.get("HERMES_VAULT_PATH")
    if env_vault and os.path.isdir(env_vault):
        return os.path.abspath(env_vault)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    for cand in [
        os.path.abspath(os.path.join(script_dir, "..", "..")),
        os.path.abspath(os.path.join(script_dir, "..")),
    ]:
        if os.path.isdir(os.path.join(cand, ".obsidian")) or os.path.isdir(
            os.path.join(cand, "01-Projects")
        ):
            return cand
    return os.path.abspath(os.path.join(script_dir, "..", ".."))


def find_cron_notes(daily_dir):
    """Yield (full_path, rel_to_daily) for every cron-run session under Daily/.

    A note counts as a cron run when its export header says `source: "cron"`
    (the real marker) or, as a fallback, its name starts with `cron_`.
    """
    for root, dirs, files in os.walk(daily_dir):
        # Don't descend into an already-migrated Cron/ folder if it's
        # somehow nested, and skip hidden dirs.
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for fname in files:
            if not fname.endswith(".md"):
                continue
            full = os.path.join(root, fname)
            head = ""
            if not CRON_PREFIX_RE.match(fname):
                try:
                    with open(full, encoding="utf-8", errors="replace") as f:
                        head = f.read(4000)
                except OSError:
                    continue
            sid_m = re.search(r'^session_id:\s*"([^"]+)"', head, re.M)
            if CRON_PREFIX_RE.match(fname) or is_cron_session(fname, sid_m.group(1) if sid_m else None, head):
                yield full, os.path.relpath(full, daily_dir)


_WIN_DRIVE = re.compile(r"^([A-Za-z]):[\\/](.*)$", re.S)


def _path_key(p):
    """Comparable form of a path: Windows (C:\\x) and WSL (/mnt/c/x) spellings
    of the same file give the same key, case-insensitively."""
    p = (p or "").replace("\\", "/")
    m = _WIN_DRIVE.match(p)
    if m:
        p = "/mnt/%s/%s" % (m.group(1).lower(), m.group(2))
    return os.path.normpath(p).lower()


def _restyle(old_path, new_path):
    """Write new_path in the same style the manifest already used for old_path."""
    if _WIN_DRIVE.match(old_path or ""):
        m = re.match(r"^/mnt/([a-z])/(.*)$", new_path.replace("\\", "/"))
        if m:
            return "%s:\\%s" % (m.group(1).upper(), m.group(2).replace("/", "\\"))
    return new_path


def rewrite_manifest_paths(records, path_rewrites):
    """Update `path` in manifest records for moved files. Returns the count."""
    keyed = {_path_key(old): new for old, new in path_rewrites.items()}
    updated = 0
    for rec in records:
        p = rec.get("path")
        if p and _path_key(p) in keyed:
            rec["path"] = _restyle(p, keyed[_path_key(p)])
            updated += 1
    return updated


def run_self_test():
    """Real self-tests for detection, path matching and the end-to-end move."""
    import tempfile
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))

    check("windows and WSL spellings of a path share a key",
          _path_key("C:\\Users\\Me\\Vault\\a.md") == _path_key("/mnt/c/Users/Me/Vault/a.md"))
    check("different files have different keys", _path_key("/mnt/c/a/x.md") != _path_key("/mnt/c/a/y.md"))
    check("restyle keeps the Windows style",
          _restyle("C:\\V\\Daily\\a.md", "/mnt/c/V/Cron/sessions/a.md") == "C:\\V\\Cron\\sessions\\a.md")
    check("restyle keeps the WSL style", _restyle("/mnt/c/V/a.md", "/mnt/c/V/b.md") == "/mnt/c/V/b.md")
    recs = [{"session_id": "s1", "path": "C:\\V\\Daily\\2026\\12\\25\\a.md"}, {"session_id": "s2", "path": "/mnt/c/V/Daily/b.md"}]
    n = rewrite_manifest_paths(recs, {"/mnt/c/V/Daily/2026/12/25/a.md": "/mnt/c/V/Cron/sessions/2026/12/25/a.md"})
    check("manifest rewrite matches a Windows-style path and keeps its style",
          n == 1 and recs[0]["path"] == "C:\\V\\Cron\\sessions\\2026\\12\\25\\a.md" and recs[1]["path"] == "/mnt/c/V/Daily/b.md")
    tmp = tempfile.mkdtemp(prefix="hb-cronmig-")
    try:
        d = os.path.join(tmp, "Daily", "2026", "12", "25")
        os.makedirs(d)
        cron = 'session_id: "local-%s"\nsource: "cron"\ncreated_at: "2026-12-25T05:00:00Z"\n---\n\n# job\n' % ("ab" * 32)
        chat = 'session_id: "20261225_050000_abc123"\nsource: "cli"\ncreated_at: "2026-12-25T05:00:00Z"\n---\n\nsource: "cron"\n'
        for name, body in (("local-" + "ab" * 32 + "-job.md", cron), ("20261225_050000_abc123-chat.md", chat),
                           ("cron_x_2026-12-25-old.md", chat)):
            open(os.path.join(d, name), "w", encoding="utf-8").write(body)
        found = sorted(os.path.basename(f) for f, _ in find_cron_notes(os.path.join(tmp, "Daily")))
        check("finds the local- job run by its header", any(n.startswith("local-") for n in found))
        check("finds the old cron_ name too", "cron_x_2026-12-25-old.md" in found)
        check("never picks a real chat, even if its body says source: cron", "20261225_050000_abc123-chat.md" not in found)
        check("exactly 2 found", len(found) == 2)
        # end to end through main(): dry run by default, then --apply, then a re-run
        import subprocess
        me = os.path.abspath(__file__)
        daily = os.path.join(tmp, "04-Archives", "Daily")
        os.makedirs(os.path.dirname(daily))
        shutil.move(os.path.join(tmp, "Daily"), daily)
        job = os.path.join(daily, "2026", "12", "25", "local-" + "ab" * 32 + "-job.md")
        chat_path = os.path.join(daily, "2026", "12", "25", "20261225_050000_abc123-chat.md")
        with open(os.path.join(daily, "manifest.jsonl"), "w") as mf:
            mf.write(json.dumps({"session_id": "local-x", "path": job}) + "\n")
            mf.write(json.dumps({"session_id": "20261225_050000_abc123", "path": chat_path}) + "\n")
        run = lambda *a: subprocess.run([sys.executable, me, "--vault", tmp] + list(a), capture_output=True, text=True).stdout
        out = run()
        check("default run is a dry run: nothing moves", os.path.exists(job) and "Would move" in out)
        out = run("--apply")
        moved_job = os.path.join(tmp, "04-Archives", "Cron", "sessions", "2026", "12", "25", os.path.basename(job))
        check("--apply moves the job run into Cron/sessions, keeping the date folders", os.path.exists(moved_job) and not os.path.exists(job))
        check("--apply leaves the real chat where it was", os.path.exists(chat_path))
        recs = [json.loads(l) for l in open(os.path.join(daily, "manifest.jsonl"))]
        check("manifest points at the new location, chat record untouched",
              recs[0]["path"] == moved_job and recs[1]["path"] == chat_path)
        check("a backup of the manifest was kept", os.path.exists(os.path.join(daily, "manifest.jsonl.bak-cron-migrate")))
        check("re-running moves nothing more", "Moved 0" in run("--apply"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("migrate_cron_sessions.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main():
    parser = argparse.ArgumentParser(description="Migrate existing cron session notes out of Daily/ (issue #10)")
    parser.add_argument("--vault", help="Vault root directory path")

    parser.add_argument("--apply", action="store_true",
                        help="Apply safe auto-fixes (overrides --dry-run)")
    parser.add_argument("--test", action="store_true",
                        help="Run built-in self-test suite")
    parser.add_argument("--dry-run", action="store_true", help="Show what would move without moving anything")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    if args.test:
        return 0 if run_self_test() else 1

    # Safe by default: nothing moves unless --apply is given.
    args.dry_run = args.dry_run or not args.apply

    vault = get_vault(args.vault)
    daily_cand = os.path.join(vault, "04-Archives", "Daily")
    daily = daily_cand if os.path.isdir(daily_cand) else os.path.join(vault, "Daily")
    cron_sessions_dir = os.path.join(vault, "04-Archives", "Cron", "sessions")

    if not os.path.isdir(daily):
        print(f"No Daily/ folder found at {daily} — nothing to migrate.")
        return 0

    os.makedirs(cron_sessions_dir, exist_ok=True)

    manifest_path = os.path.join(daily, "manifest.jsonl")
    manifest_records = []
    if os.path.exists(manifest_path):
        with open(manifest_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    manifest_records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    path_rewrites = {}  # old_abspath -> new_abspath
    moved = 0
    skipped = 0

    for full_path, rel_path in find_cron_notes(daily):
        new_path = os.path.join(cron_sessions_dir, rel_path)
        if os.path.abspath(full_path) == os.path.abspath(new_path):
            skipped += 1
            continue

        if args.verbose or args.dry_run:
            print(f"{'[DRY RUN] ' if args.dry_run else ''}MOVE: {rel_path}")

        if not args.dry_run:
            os.makedirs(os.path.dirname(new_path), exist_ok=True)
            if os.path.exists(new_path):
                os.remove(new_path)  # shouldn't normally happen, but don't crash on re-run
            shutil.move(full_path, new_path)

        path_rewrites[os.path.abspath(full_path)] = os.path.abspath(new_path)
        moved += 1

    # Clean up now-empty YYYY/MM/DD directories left behind in Daily/
    if not args.dry_run:
        for root, dirs, files in os.walk(daily, topdown=False):
            if root == daily:
                continue
            try:
                if not os.listdir(root):
                    os.rmdir(root)
            except OSError:
                pass

    # Rewrite manifest.jsonl paths for the records we moved (Windows- and WSL-style
    # paths both match). The old manifest is kept as a .bak before anything changes.
    if path_rewrites and manifest_records:
        updated = rewrite_manifest_paths(manifest_records, path_rewrites)
        if updated and not args.dry_run:
            shutil.copy2(manifest_path, manifest_path + ".bak-cron-migrate")
            tmp_manifest = manifest_path + ".tmp"
            with open(tmp_manifest, "w", encoding="utf-8") as f:
                for rec in manifest_records:
                    f.write(json.dumps(rec) + "\n")
            os.replace(tmp_manifest, manifest_path)
        verb2 = "Would update" if args.dry_run else "Updated"
        print(f"{verb2} {updated} manifest.jsonl path(s) of {len(path_rewrites)} moved note(s).")

    verb = "Would move" if args.dry_run else "Moved"
    print(f"{verb} {moved} cron session note(s) to 04-Archives/Cron/sessions/ "
          f"({skipped} already in place).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
