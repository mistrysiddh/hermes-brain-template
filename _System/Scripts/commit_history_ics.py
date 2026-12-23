#!/usr/bin/env python3
"""commit_history_ics.py - turn a git repo's history into an iCalendar (.ics) feed.

One event per commit, one per published GitHub release, optional extra events
from a JSON file. Stdlib only. Read-only: it never writes to the repo or to
GitHub, it only reads `git log` and the public releases API.

Event IDs are derived from commit SHAs / release tags, so re-importing or
re-subscribing updates events instead of duplicating them.

usage:
  commit_history_ics.py --repo . --out feed.ics --fetch-releases
  commit_history_ics.py --repo . --out feed.ics --releases releases.json
  commit_history_ics.py --repo . --out feed.ics --sessions sessions.json
  commit_history_ics.py --test

releases.json : [{"tag","name","published","url","body"}, ...]
sessions.json : [{"key","start","end","title","description"}, ...]  (UTC, e.g. 20261225T043000Z)
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

PRODID = "-//hermes-brain//commit-history//EN"
COMMIT_MIN = 10        # minutes each commit event lasts
RELEASE_MIN = 30
BODY_CAP = 1200        # chars of commit body / release notes kept per event


# ---------------------------------------------------------------- iCalendar text
def esc(s):
    return (s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
             .replace("\r", "").replace("\n", "\\n"))


def fold(line):
    """RFC 5545: lines are at most 75 octets; fold with CRLF + space, never
    inside a multi-byte UTF-8 character."""
    out, cur, n = [], "", 0
    for ch in line:
        b = len(ch.encode("utf-8"))
        if n + b > 75:
            out.append(cur)
            cur, n = " " + ch, 1 + b
        else:
            cur += ch
            n += b
    out.append(cur)
    return "\r\n".join(out)


def uid(key):
    return hashlib.sha1(key.encode()).hexdigest()[:20] + "@hermes-brain"


def cap(s):
    s = s.strip()
    return s if len(s) <= BODY_CAP else s[:BODY_CAP].rstrip() + " ...[truncated]"


def utc(iso):
    d = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return d.astimezone(datetime.timezone.utc)


def z(d):
    return d.strftime("%Y%m%dT%H%M%SZ")


# ---------------------------------------------------------------- data sources
def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True,
                          text=True, check=True).stdout


def read_commits(repo):
    fmt = "%H%x1f%aI%x1f%an%x1f%s%x1f%b%x1e"
    raw = git(repo, "log", "--reverse", "--format=" + fmt)
    out = []
    for rec in raw.split("\x1e"):
        rec = rec.strip("\n")
        if not rec.strip():
            continue
        sha, when, author, subj, body = rec.split("\x1f", 4)
        out.append((sha.strip(), utc(when), author, subj, body))
    return out


def repo_slug(repo, explicit=None):
    """owner/name from --repo-slug, GITHUB_REPOSITORY, or the origin remote."""
    if explicit:
        return explicit
    if os.environ.get("GITHUB_REPOSITORY"):
        return os.environ["GITHUB_REPOSITORY"]
    try:
        url = git(repo, "remote", "get-url", "origin").strip()
    except subprocess.CalledProcessError:
        return None
    m = re.search(r"github\.com[:/]+([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return m.group(1) if m else None


def fetch_releases(slug):
    """Published (non-draft) releases from the public GitHub API."""
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    out, page = [], 1
    while True:
        req = urllib.request.Request(
            "https://api.github.com/repos/%s/releases?per_page=100&page=%d" % (slug, page),
            headers={"Accept": "application/vnd.github+json", "User-Agent": "commit-history-ics"})
        if token:
            req.add_header("Authorization", "Bearer " + token)
        with urllib.request.urlopen(req, timeout=30) as r:
            batch = json.load(r)
        out += [{"tag": x["tag_name"], "name": x.get("name") or "",
                 "published": x.get("published_at") or x["created_at"],
                 "url": x["html_url"], "body": x.get("body") or ""}
                for x in batch if not x.get("draft")]
        if len(batch) < 100:
            return out
        page += 1


# ---------------------------------------------------------------- build
def vevent(key, start, end, title, desc, cat, stamp, url=None, transparent=True):
    lines = ["BEGIN:VEVENT", "UID:" + uid(key), "DTSTAMP:" + stamp,
             "DTSTART:" + z(start), "DTEND:" + z(end), "SUMMARY:" + esc(title),
             "DESCRIPTION:" + esc(desc), "CATEGORIES:" + cat]
    if transparent:
        lines.append("TRANSP:TRANSPARENT")
    if url:
        lines.append("URL:" + url)
    lines.append("END:VEVENT")
    return lines


def build(commits, releases, sessions, base_url, calname, stamp):
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:" + PRODID, "CALSCALE:GREGORIAN",
           "X-WR-CALNAME:" + esc(calname)]
    for sha, when, author, subj, body in commits:
        curl = (base_url + "/commit/" + sha) if base_url else None
        desc = "%s\n%s" % (sha[:7], author) + ("\n" + curl if curl else "")
        if body.strip():
            desc += "\n\n" + cap(body)
        out += vevent("commit-" + sha, when, when + datetime.timedelta(minutes=COMMIT_MIN),
                      "commit %s: %s" % (sha[:7], subj), desc, "Commit", stamp, curl)
    for r in releases:
        when = utc(r["published"])
        title = "Release %s" % r["tag"]
        name = (r.get("name") or "").strip()
        if name and name != r["tag"]:
            title += ": " + name
        desc = r["url"] + ("\n\n" + cap(r["body"]) if (r.get("body") or "").strip() else "")
        out += vevent("release-" + r["tag"], when, when + datetime.timedelta(minutes=RELEASE_MIN),
                      title, desc, "Release", stamp, r["url"])
    for s in sessions:
        out += ["BEGIN:VEVENT", "UID:" + uid(s["key"]), "DTSTAMP:" + stamp,
                "DTSTART:" + s["start"], "DTEND:" + s["end"], "SUMMARY:" + esc(s["title"]),
                "DESCRIPTION:" + esc(s.get("description", "")), "CATEGORIES:Planned",
                "END:VEVENT"]
    out.append("END:VCALENDAR")
    return "\r\n".join(fold(l) for l in out) + "\r\n"


# ---------------------------------------------------------------- self-test
def _unescape(s):
    return re.sub(r"\\(.)", lambda m: "\n" if m.group(1) in "nN" else m.group(1), s)


def _parse(text):
    """Minimal parser used only by the self-test: list of {prop: value} per VEVENT."""
    text = text.replace("\r\n ", "")
    events = []
    for blk in re.findall(r"BEGIN:VEVENT\r\n(.*?)\r\nEND:VEVENT", text, re.S):
        ev = {}
        for line in blk.split("\r\n"):
            k, _, v = line.partition(":")
            ev[k.split(";")[0]] = _unescape(v)
        events.append(ev)
    return events


def self_test():
    results = []

    def check(name, cond):
        results.append(bool(cond))
        print(("PASS  " if cond else "FAIL  ") + name)

    tmp = tempfile.mkdtemp()
    base = dict(os.environ, GIT_AUTHOR_NAME="T", GIT_AUTHOR_EMAIL="t@example.com",
                GIT_COMMITTER_NAME="T", GIT_COMMITTER_EMAIL="t@example.com")

    def run(*a, date=None):
        e = dict(base)
        if date:
            e["GIT_AUTHOR_DATE"] = e["GIT_COMMITTER_DATE"] = date
        subprocess.run(["git", "-C", tmp, "-c", "commit.gpgsign=false", *a],
                       check=True, capture_output=True, env=e)

    run("init", "-q")
    run("commit", "-q", "--allow-empty", "-m", "first, with; punctuation",
        date="2026-01-02T10:00:00+05:30")
    run("commit", "-q", "--allow-empty", "-m",
        "unicode \u2014 dash \u00e9 " + "x" * 120 + "\n\nbody line one, two; three \\ end\nsecond line",
        date="2026-01-02T10:00:00+05:30")
    run("commit", "-q", "--allow-empty", "-m", "late pacific\n\n" + "B" * 3000,
        date="2026-01-03T23:30:00-08:00")
    commits = read_commits(tmp)
    check("reads all 3 commits oldest first", len(commits) == 3 and commits[0][3].startswith("first"))
    rel = [{"tag": "v1.0.0", "name": "v1.0.0", "published": "2026-01-05T00:00:00Z",
            "url": "https://example.com/r/v1.0.0", "body": "line1\nline2, x; y"},
           {"tag": "v1.1.0", "name": "Second", "published": "2026-01-06T12:00:00Z",
            "url": "https://example.com/r/v1.1.0", "body": ""}]
    ses = [{"key": "s1", "start": "20260110T040000Z", "end": "20260110T050000Z",
            "title": "Planned, one", "description": "d"}]
    stamp = "20260101T000000Z"
    txt = build(commits, rel, ses, "https://example.com/o/r", "Cal, name", stamp)
    ev = _parse(txt)
    check("1 event per commit + release + session = 6", len(ev) == 6)
    check("CRLF line endings only", txt.count("\r\n") == txt.count("\n"))
    check("no physical line over 75 octets", max(len(l.encode()) for l in txt.split("\r\n")) <= 75)
    check("UIDs unique", len({e["UID"] for e in ev}) == len(ev))
    c1 = [e for e in ev if e["SUMMARY"].startswith("commit ") and "first," in e["SUMMARY"]][0]
    check("+05:30 commit converted to UTC (04:30Z)", c1["DTSTART"] == "20260102T043000Z")
    check("comma/semicolon survive escaping round-trip", c1["SUMMARY"].endswith("first, with; punctuation"))
    c3 = [e for e in ev if "late pacific" in e["SUMMARY"]][0]
    check("-08:00 commit rolls to next UTC day (07:30Z)", c3["DTSTART"] == "20260104T073000Z")
    check("long commit body is truncated", "[truncated]" in c3["DESCRIPTION"] and len(c3["DESCRIPTION"]) < BODY_CAP + 200)
    c2 = [e for e in ev if "unicode" in e["SUMMARY"]][0]
    check("unicode + backslash + newline round-trip",
          "\u2014" in c2["SUMMARY"] and "three \\ end\nsecond line" in c2["DESCRIPTION"])
    r1 = [e for e in ev if e["SUMMARY"] == "Release v1.0.0"]
    r2 = [e for e in ev if e["SUMMARY"] == "Release v1.1.0: Second"]
    check("release titles (name == tag omitted, otherwise appended)", len(r1) == 1 and len(r2) == 1)
    check("release notes newline round-trip", "line1\nline2, x; y" in r1[0]["DESCRIPTION"])
    check("session event present with Planned category", any(e.get("CATEGORIES") == "Planned" for e in ev))
    txt2 = build(read_commits(tmp), rel, ses, "https://example.com/o/r", "Cal, name", "20260202T000000Z")
    check("UIDs stable across runs", [e["UID"] for e in _parse(txt2)] == [e["UID"] for e in ev])
    check("no sessions => no Planned events",
          not any(e.get("CATEGORIES") == "Planned" for e in _parse(build(commits, rel, [], None, "x", stamp))))
    check("slug parsing https and ssh remotes", all(
        re.search(r"github\.com[:/]+([^/]+/[^/]+?)(?:\.git)?/?$", u).group(1) == "o/r"
        for u in ("https://github.com/o/r.git", "git@github.com:o/r.git", "https://github.com/o/r")))
    ok = sum(results)
    print("\nResults: %d/%d passed" % (ok, len(results)))
    print("ALL TESTS PASSED" if ok == len(results) else "SOME TESTS FAILED")
    return ok == len(results)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--out")
    ap.add_argument("--repo-slug", help="owner/name; default from GITHUB_REPOSITORY or the origin remote")
    ap.add_argument("--fetch-releases", action="store_true", help="read published releases from the GitHub API")
    ap.add_argument("--releases", help="releases JSON file instead of --fetch-releases")
    ap.add_argument("--sessions", help="JSON file of extra timed events (kept out of the repo)")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        sys.exit(0 if self_test() else 1)
    if not a.out:
        ap.error("--out is required")
    if not os.path.isdir(a.repo):
        sys.exit("repo path not found: " + a.repo)
    commits = read_commits(a.repo)
    if not commits:
        sys.exit("no commits found in " + a.repo)
    slug = repo_slug(a.repo, a.repo_slug)
    base_url = "https://github.com/" + slug if slug else None
    releases = []
    if a.releases:
        releases = json.load(open(a.releases))
    elif a.fetch_releases:
        if not slug:
            sys.exit("--fetch-releases needs --repo-slug, GITHUB_REPOSITORY or a github.com origin")
        try:
            releases = fetch_releases(slug)
        except Exception as e:  # network blip: keep the feed valid with commits only
            print("WARNING: could not fetch releases (%s); writing commits only" % e, file=sys.stderr)
    sessions = json.load(open(a.sessions)) if a.sessions else []
    stamp = z(datetime.datetime.now(datetime.timezone.utc))
    calname = "%s commit history" % (slug.split("/")[1] if slug else "repo")
    text = build(commits, releases, sessions, base_url, calname, stamp)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    print("wrote %s: %d commits, %d releases, %d extra events" % (
        a.out, len(commits), len(releases), len(sessions)))


if __name__ == "__main__":
    main()
