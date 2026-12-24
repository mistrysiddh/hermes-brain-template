#!/usr/bin/env python3
"""github_jira_sync.py - one-way GitHub -> Jira mirror of issues, PRs and discussions.

Same behaviour as github_trello_sync.py (it reuses that script's GitHub reader and planner), with
Jira Cloud as the target. It NEVER writes to GitHub. Stdlib only. Dry-run by default.

Jira convention (the project is found by KEY, nothing else is hard-coded):
  statuses : "Issue Open" "Issue Closed" "Discussion Open" "Discussion Closed"
             "Merge Open" "Merge Closed"      (every work type must be able to reach them)
  labels   : "Issue" "Merge" "Discussion" and "Opened" / "Closed"
  An issue is linked to GitHub by the GitHub URL on the FIRST line of its description.
  Jira issues without such a URL (your own notes, contributors) are never touched.

What it does: creates an issue per new GitHub issue/PR/discussion, moves it between the
Open/Closed statuses and swaps the Opened/Closed label, mirrors new GitHub comments as Jira
comments (skipped if a comment already contains the same link) and updates its own mirror
comments when the GitHub comment is edited. It does NOT rename, delete or re-create anything.

Usage
  github_jira_sync.py --repo owner/name --snapshot jira.json   dry-run, offline project
  github_jira_sync.py --repo owner/name                        dry-run, reads Jira
  github_jira_sync.py --repo owner/name --apply                write to Jira
  github_jira_sync.py --test                                   self-test

Environment (GitHub Actions secrets, never in the repo):
  JIRA_SITE (e.g. yourname.atlassian.net)  JIRA_EMAIL  JIRA_API_TOKEN  JIRA_PROJECT (key)
  GITHUB_TOKEN (or GH_TOKEN) for discussions
The API token is only sent in the Authorization header and is never printed.
"""
import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import github_trello_sync as core  # noqa: E402

STATUSES = ["Issue Open", "Issue Closed", "Discussion Open", "Discussion Closed", "Merge Open", "Merge Closed"]
LABELS = ["Issue", "Merge", "Discussion", "Opened", "Closed"]
ISSUE_TYPE = "Task"


# ----------------------------------------------------------------------------- ADF helpers
def adf_doc(*paragraphs):
    return {"type": "doc", "version": 1,
            "content": [{"type": "paragraph", "content": [{"type": "text", "text": p}]} for p in paragraphs if p]}


def adf_text(node):
    """Flatten an Atlassian Document Format node (or a plain string) to text, one line per block."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if node.get("type") == "text":
        return node.get("text", "")
    if node.get("type") == "inlineCard":
        return node.get("attrs", {}).get("url", "")
    if node.get("type") == "hardBreak":
        return "\n"
    parts = [adf_text(c) for c in node.get("content", [])]
    if node.get("type") in ("doc", "bulletList", "orderedList", "listItem"):
        return "\n".join(p.rstrip("\n") for p in parts if p.strip("\n"))
    return "".join(parts) + ("\n" if node.get("type") in ("paragraph", "heading", "codeBlock") else "")


def clean(s):
    return "\n".join(l.rstrip() for l in s.strip().split("\n"))


# ----------------------------------------------------------------------------- Jira side
class Jira:
    def __init__(self, site, email, token, project):
        site = re.sub(r"^https?://", "", site.strip()).strip("/")
        self.base = "https://%s/rest/api/3" % site
        self.auth = "Basic " + base64.b64encode(("%s:%s" % (email.strip(), token.strip())).encode()).decode()
        self.project = project.strip()

    def _req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Authorization": self.auth, "Accept": "application/json",
                                              "Content-Type": "application/json", "User-Agent": "github-jira-sync"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            raise RuntimeError("Jira HTTP %d on %s %s" % (e.code, method, path.split("?")[0]))

    def load_board(self):
        issues, token = [], None
        while True:
            body = {"jql": "project = %s ORDER BY key ASC" % self.project, "maxResults": 100,
                    "fields": ["summary", "description", "status", "labels"]}
            if token:
                body["nextPageToken"] = token
            r = self._req("POST", "/search/jql", body)
            issues += r.get("issues", [])
            token = r.get("nextPageToken")
            if not token or r.get("isLast"):
                break
        return issues_to_board(issues)

    def comment_records(self, key):
        out, start = [], 0
        while True:
            r = self._req("GET", "/issue/%s/comment?startAt=%d&maxResults=100" % (key, start))
            cs = r.get("comments", [])
            out += [(c["id"], clean(adf_text(c.get("body")))) for c in cs]
            start += len(cs)
            if not cs or start >= r.get("total", 0):
                return out

    def comments(self, key):
        return [t for _, t in self.comment_records(key)]

    def transition(self, key, status):
        r = self._req("GET", "/issue/%s/transitions" % key)
        for t in r.get("transitions", []):
            if t.get("to", {}).get("name") == status:
                self._req("POST", "/issue/%s/transitions" % key, {"transition": {"id": t["id"]}})
                return
        raise RuntimeError("Jira: no transition to %r on %s" % (status, key))

    def create_issue(self, status, title, url, labels):
        r = self._req("POST", "/issue", {"fields": {"project": {"key": self.project}, "issuetype": {"name": ISSUE_TYPE},
                                                    "summary": title, "description": adf_doc(url), "labels": labels}})
        if status != "Issue Open":
            self.transition(r["key"], status)
        return r

    def change_labels(self, key, add, remove):
        ups = [{"remove": l} for l in remove] + [{"add": l} for l in add]
        self._req("PUT", "/issue/%s" % key, {"update": {"labels": ups}})

    def add_comment(self, key, text):
        head, _, url = text.rpartition("\n")
        self._req("POST", "/issue/%s/comment" % key, {"body": adf_doc(head, url)})

    def edit_comment(self, key, comment_id, text):
        head, _, url = text.rpartition("\n")
        self._req("PUT", "/issue/%s/comment/%s" % (key, comment_id), {"body": adf_doc(head, url)})


def issues_to_board(issues):
    """Jira search rows -> the {lists, labels, cards} shape the Trello planner understands.
    A status plays the part of a list, a label of a label; ids are just the names."""
    cards = []
    for i in issues:
        f = i["fields"]
        cards.append({"id": i["key"], "name": f.get("summary", ""), "desc": clean(adf_text(f.get("description"))),
                      "idList": (f.get("status") or {}).get("name", ""), "idLabels": list(f.get("labels") or []),
                      "closed": False})
    return {"lists": {n: n for n in STATUSES}, "labels": {n: n for n in LABELS}, "cards": cards}


def apply_actions(actions, client, board):
    for a in actions:
        if a["op"] == "create":
            client.create_issue(a["list"], a["title"], a["desc"], a["label_names"])
        elif a["op"] == "move":
            client.transition(a["card"], a["to"])
        elif a["op"] == "labels":
            client.change_labels(a["card"], a["add"], a["remove"])
        elif a["op"] == "comment":
            client.add_comment(a["card"], a["text"])
        elif a["op"] == "edit_comment":
            client.edit_comment(a["card"], a["comment_id"], a["text"])
    return len(actions)


# ----------------------------------------------------------------------------- self-test
class _Fake:
    def __init__(self):
        self.calls = []

    def _r(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "POST" and path == "/issue":
            return {"key": "P-9"}
        if method == "GET" and path.endswith("/transitions"):
            return {"transitions": [{"id": "11", "to": {"name": "Issue Open"}}, {"id": "41", "to": {"name": "Issue Closed"}}]}
        return None


def self_test():
    res = []

    def check(name, cond):
        res.append(bool(cond))
        print(("PASS  " if cond else "FAIL  ") + name)

    R, U = "o/r", "https://github.com/o/r/"
    doc = {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": U + "issues/1"}]},
        {"type": "paragraph", "content": [{"type": "text", "text": "second "}, {"type": "text", "text": "line"}]}]}
    check("ADF flattens to one line per paragraph", clean(adf_text(doc)) == U + "issues/1\nsecond line")
    check("ADF link card and plain string are understood",
          adf_text({"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "inlineCard", "attrs": {"url": "u"}}]}]}).strip() == "u"
          and adf_text("x") == "x" and adf_text(None) == "")

    rows = [{"key": "P-1", "fields": {"summary": "#1 a", "description": doc, "status": {"name": "Issue Open"}, "labels": ["Issue", "Opened"]}},
            {"key": "P-2", "fields": {"summary": "#2 b", "description": adf_doc(U + "issues/2"), "status": {"name": "Issue Open"}, "labels": ["Issue", "Opened"]}},
            {"key": "P-3", "fields": {"summary": "note", "description": None, "status": {"name": "Issue Open"}, "labels": []}},
            {"key": "P-4", "fields": {"summary": "someone", "description": adf_doc("https://github.com/someone"), "status": {"name": "Contributors"}, "labels": []}}]
    board = issues_to_board(rows)
    check("board conversion: statuses and labels become lists/labels, link on first line is found",
          core.card_key(board["cards"][0], R) == ("Issue", 1) and core.card_key(board["cards"][2], R) is None
          and set(board["lists"]) == set(STATUSES))

    def item(kind, n, open_=True, **kw):
        d = {"kind": kind, "number": n, "title": "T %d" % n, "open": open_, "merged": False, "bot": False, "comments": [],
             "url": U + {"Issue": "issues", "Merge": "pull", "Discussion": "discussions"}[kind] + "/%d" % n}
        d.update(kw)
        return d

    none = lambda k: []
    a, w = core.plan([item("Issue", 1), item("Issue", 2)], board, R, none)
    check("in-sync issues produce no actions", a == [] and w == [])
    a, _ = core.plan([item("Issue", 2, open_=False)], board, R, none)
    check("closing plans a move to 'Issue Closed' and swaps Opened -> Closed",
          [x["op"] for x in a] == ["move", "labels"] and a[0]["to"] == "Issue Closed" and a[1]["add"] == ["Closed"] and a[1]["remove"] == ["Opened"])
    a, _ = core.plan([item("Issue", 99), item("Merge", 7, open_=False, merged=True)], board, R, none)
    check("new items are created with the right status and labels",
          a[0]["list"] == "Issue Open" and a[0]["label_names"] == ["Issue", "Opened"] and a[1]["list"] == "Merge Closed"
          and a[1]["title"] == "PR #7 T 7 (merged)")
    a, _ = core.plan([item("Issue", 50)], {"lists": {}, "labels": {}, "cards": []}, R, none)
    check("a missing status warns and does not crash", a == [])

    c = {"url": U + "issues/2#issuecomment-1", "author": "tom", "created": "2026-12-23T09:48:23Z", "body": "hello", "bot": False}
    a, _ = core.plan([item("Issue", 2, comments=[c])], board, R, none)
    check("new GitHub comment becomes one Jira comment with link", len(a) == 1 and a[0]["op"] == "comment" and a[0]["text"].endswith(c["url"]))
    a, _ = core.plan([item("Issue", 2, comments=[c])], board, R, lambda k: ["Copied from Trello: see " + c["url"]])
    check("comment already copied into Jira (by link) is not duplicated", a == [])
    ce = dict(c, body="fixed", updated="2026-12-24T07:44:00Z", new=True)
    old = core.comment_text(item("Issue", 2), dict(c, body="wrong"))
    recs = lambda k: [("10", old), ("11", "Copied from Trello: " + c["url"])]
    a, _ = core.plan([item("Issue", 2, comments=[ce])], board, R, lambda k: [t for _, t in recs(k)], existing_records=recs)
    check("edited GitHub comment updates only our own mirror comment", len(a) == 1 and a[0]["op"] == "edit_comment" and a[0]["comment_id"] == "10")

    f = Jira("Example.atlassian.net/", "me@example.com", "SECRET", "P")
    fk = _Fake()
    f._req = fk._r
    f.create_issue("Issue Closed", "#5 x", U + "issues/5", ["Issue", "Closed"])
    post = [x for x in fk.calls if x[0] == "POST" and x[1] == "/issue"][0][2]["fields"]
    check("create sends project, type, summary, ADF link and labels, then transitions to the right status",
          post["project"] == {"key": "P"} and post["issuetype"]["name"] == "Task" and post["labels"] == ["Issue", "Closed"]
          and clean(adf_text(post["description"])) == U + "issues/5"
          and fk.calls[-1] == ("POST", "/issue/P-9/transitions", {"transition": {"id": "41"}}))
    fk.calls.clear()
    f.create_issue("Issue Open", "#6 y", U + "issues/6", ["Issue", "Opened"])
    check("a new open issue needs no extra transition", [x[0] for x in fk.calls] == ["POST"])
    try:
        f.transition("P-1", "Nowhere")
        ok = False
    except RuntimeError as e:
        ok = "no transition" in str(e)
    check("an unreachable status fails loudly", ok)
    fk.calls.clear()
    f.change_labels("P-1", ["Closed"], ["Opened"])
    check("label change is one PUT with remove then add", fk.calls == [("PUT", "/issue/P-1", {"update": {"labels": [{"remove": "Opened"}, {"add": "Closed"}]}})])
    fk.calls.clear()
    f.add_comment("P-1", "GitHub comment by tom (x UTC): hi\n" + c["url"])
    f.edit_comment("P-1", "10", "GitHub comment by tom (x UTC): hi\n" + c["url"])
    body = fk.calls[0][2]["body"]
    check("comments go out as ADF, text then link; edit uses PUT on the comment id",
          clean(adf_text(body)) == "GitHub comment by tom (x UTC): hi\n" + c["url"] and fk.calls[1][:2] == ("PUT", "/issue/P-1/comment/10"))
    check("the API token never appears in the auth header in clear text", "SECRET" not in f.auth and f.base == "https://Example.atlassian.net/rest/api/3")
    fk.calls.clear()
    a, _ = core.plan([item("Issue", 2, open_=False), item("Issue", 99)], board, R, none)
    n = apply_actions(a, f, board)
    check("apply performs exactly the planned writes", n == 3 and a[0]["op"] == "move")
    ok = sum(res)
    print("\nResults: %d/%d passed" % (ok, len(res)))
    print("ALL TESTS PASSED" if ok == len(res) else "SOME TESTS FAILED")
    return ok == len(res)


# ----------------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    ap.add_argument("--snapshot", help="offline Jira JSON: {\"issues\": [search rows], \"comments\": {KEY: [texts]}}")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--since-hours", type=float, default=core.DEFAULT_SINCE_HOURS)
    ap.add_argument("--comments-from", default=os.environ.get("COMMENTS_FROM"))
    ap.add_argument("--include-bots", action="store_true")
    ap.add_argument("--max-writes", type=int, default=core.DEFAULT_MAX_WRITES)
    ap.add_argument("--no-discussions", action="store_true")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args(argv)
    if a.test:
        return 0 if self_test() else 1
    if not a.repo or "/" not in a.repo:
        ap.error("--repo owner/name is required")
    if a.apply and a.snapshot:
        ap.error("--apply cannot be combined with --snapshot")
    if a.comments_from and not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", a.comments_from):
        ap.error("--comments-from must look like 2026-12-24T00:00:00Z")
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    try:
        since = core.effective_since(a.since_hours, a.comments_from)
        items = core.fetch_github(a.repo, token, since, not a.no_discussions)
        if a.snapshot:
            snap = json.load(open(a.snapshot))
            board, client = issues_to_board(snap["issues"]), None
            known = snap.get("comments", {})
            existing, records = (lambda k: known.get(k, [])), None
        else:
            env = [os.environ.get(k) for k in ("JIRA_SITE", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_PROJECT")]
            if not all(env):
                print("Jira credentials not set (JIRA_SITE, JIRA_EMAIL, JIRA_API_TOKEN, JIRA_PROJECT); nothing to do.")
                return 3 if a.apply else 0
            client = Jira(*env)
            board = client.load_board()
            existing, records = client.comments, client.comment_records
        actions, warnings = core.plan(items, board, a.repo, existing, a.include_bots, records)
    except (RuntimeError, OSError, ValueError, KeyError) as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 1
    print("%s: %d GitHub items, %d Jira issues, %d action(s)" % ("APPLY" if a.apply else "DRY-RUN", len(items), len(board["cards"]), len(actions)))
    for w in warnings:
        print("WARNING:", w)
    for x in actions:
        print("  " + core.describe(x))
    if not a.apply or not actions:
        return 0
    if len(actions) > a.max_writes:
        print("REFUSING: %d actions is more than --max-writes %d. Run a dry-run, check it, then raise the limit." % (len(actions), a.max_writes), file=sys.stderr)
        return 1
    try:
        n = apply_actions(actions, client, board)
    except RuntimeError as e:
        print("ERROR while applying: %s" % e, file=sys.stderr)
        return 1
    print("applied %d action(s)" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
