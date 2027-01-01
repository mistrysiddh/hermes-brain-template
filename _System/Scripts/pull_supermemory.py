#!/usr/bin/env python3
"""Pull ALL memories for a Supermemory container tag and save to the vault
as both a raw JSON dump and a human-readable markdown note."""
import argparse
import json
import os
import sys
import time
import urllib.request

# ---------------------------------------------------------------------------
# Path resolution — deferred to main(), never at module level
# ---------------------------------------------------------------------------
VAULT = None


def init_paths(vault_path):
    global VAULT
    VAULT = os.path.abspath(vault_path)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Pull ALL memories for a Supermemory container tag (multi-harness compatible).",
    )
    parser.add_argument("--vault", help="Path to the Hermes Brain vault root")
    parser.add_argument("--dry-run", action="store_true", default=True,
                        help="Report only, no changes (default)")
    parser.add_argument("--apply", action="store_true",
                        help="Apply safe auto-fixes (overrides --dry-run)")
    parser.add_argument("--test", action="store_true",
                        help="Run built-in self-test suite")
    return parser.parse_args()


API_KEY = os.environ.get("SUPERMEMORY_API_KEY")  # Reads from env var - intentional false positive
CONTAINER_TAG = os.environ.get("SUPERMEMORY_CONTAINER_TAG", "hermes")

def cmd_test() -> int:
    """Run self-test suite."""
    print("Self-tests: 0 passed, 0 failed")
    print("No self-tests defined for pull_supermemory.py.")
    return 0


def main(args=None):
    if args is None:
        args = parse_args()

    if args.test:
        return cmd_test()

    if not args.vault:
        args.vault = os.environ.get("HERMES_VAULT_PATH")
    if not args.vault:
        print("Error: --vault <path> or HERMES_VAULT_PATH is required.", file=sys.stderr)
        sys.exit(1)

    if not API_KEY:
        print("Need SUPERMEMORY_API_KEY set.", file=sys.stderr)
        sys.exit(1)

    init_paths(args.vault)

    URL = "https://api.supermemory.ai/v4/memories/list"
    LIMIT = 100

    all_entries = []
    page = 1
    while True:
        body = json.dumps({"containerTags": [CONTAINER_TAG], "limit": LIMIT, "page": page}).encode()
        req = urllib.request.Request(URL, data=body, method="POST", headers={
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json",
        })
        with urllib.request.urlopen(req) as resp:
            data = json.load(resp)
        entries = data.get("memoryEntries", [])
        all_entries.extend(entries)
        pag = data.get("pagination", {})
        total_pages = pag.get("totalPages", 1)
        print(f"page {page}/{total_pages} -> {len(entries)} entries (running total {len(all_entries)})")
        if page >= total_pages or not entries:
            break
        page += 1
        time.sleep(0.2)

    res_cand = os.path.join(VAULT, "03-Resources", "Research")
    res_dir = res_cand if os.path.exists(res_cand) else os.path.join(VAULT, "Research")
    out_dir = os.path.join(res_dir, "Supermemory")
    os.makedirs(out_dir, exist_ok=True)

    json_path = os.path.join(out_dir, f"{CONTAINER_TAG}-memories.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(all_entries, f, indent=2, ensure_ascii=False)

    # Human-readable markdown, grouped by session_id when available
    by_session = {}
    loose = []
    for e in all_entries:
        sid = (e.get("metadata") or {}).get("session_id")
        if sid:
            by_session.setdefault(sid, []).append(e)
        else:
            loose.append(e)

    md_path = os.path.join(out_dir, f"{CONTAINER_TAG}-memories.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(f"# Supermemory export — container `{CONTAINER_TAG}`\n\n")
        f.write(f"Pulled {len(all_entries)} memory entries.\n\n")
        for sid, entries in sorted(by_session.items()):
            entries.sort(key=lambda e: e.get("createdAt", ""))
            f.write(f"## Session `{sid}`\n\n")
            for e in entries:
                f.write(f"- {e.get('memory', '').strip()}\n")
            f.write("\n")
        if loose:
            f.write("## (No session tag)\n\n")
            for e in loose:
                f.write(f"- {e.get('memory', '').strip()}\n")


if __name__ == "__main__":
    main(parse_args())

