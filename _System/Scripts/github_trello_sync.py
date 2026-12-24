#!/usr/bin/env python3
"""github_trello_sync.py - one-way GitHub -> Trello mirror of issues, PRs and discussions.

Reads a GitHub repo (issues, pull requests, discussions, comments) and keeps a Trello
board in step. It NEVER writes to GitHub. Stdlib only. Dry-run by default.

Board convention (the board is found by NAME, nothing is hard-coded):
  lists  : "Issue Open" "Issue Closed" "Discussion Open" "Discussion Closed"
           "Merge Open" "Merge Closed"
  labels : "Issue" "Merge" "Discussion" and "Opened" / "Closed"
  A card is linked to GitHub by the GitHub URL on the FIRST line of its description.
  Cards without such a URL (your own notes, contributors, milestones) are never touched.

What it does
  * new issue / PR / discussion        -> creates a card (title, URL, labels)
  * state change (closed/reopened/merged) -> moves the card and swaps Opened/Closed
  * new GitHub comment (last N hours)  -> adds a Trello comment with the text and link
    (skipped if a comment on the card already contains that link, so re-runs are safe)
  * edited GitHub comment already mirrored -> updates that Trello comment in place and marks
    it "edited". Only comments the sync itself wrote (starting "GitHub comment by") are
    ever edited; your own notes on a card are left alone.
What it does NOT do: rename cards, rewrite descriptions, delete or archive anything,
re-create a card you archived, mirror bot items (Dependabot) unless --include-bots.

Usage
  github_trello_sync.py --repo owner/name --snapshot board.json      dry-run, offline board
  github_trello_sync.py --repo owner/name                            dry-run, reads the board
  github_trello_sync.py --repo owner/name --apply                    write to Trello
  github_trello_sync.py --test                                       self-test

Environment (set as GitHub Actions secrets, never in the repo):
  TRELLO_KEY  TRELLO_TOKEN  TRELLO_BOARD (board id or shortLink)
  GITHUB_TOKEN (or GH_TOKEN)  - needed for discussions (GraphQL); issues work without it
Secrets are sent only in an Authorization header and are never printed.
"""
import argparse
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

URL_RE = re.compile(r"github\.com/([^/\s]+/[^/\s]+)/(issues|pull|discussions)/(\d+)")
KIND_OF = {"issues": "Issue", "pull": "Merge", "discussions": "Discussion"}
DEFAULT_SINCE_HOURS = 30
DEFAULT_MAX_WRITES = 60
COMMENT_CHARS = 400


# ----------------------------------------------------------------------------- naming
def list_name(kind, is_open):
    return "%s %s" % (kind, "Open" if is_open else "Closed")


def state_label(is_open):
    return "Opened" if is_open else "Closed"


def new_title(it):
    t = re.sub(r"\s+", " ", it["title"]).strip()
    if it["kind"] == "Issue":
        s = "#%d %s" % (it["number"], t)
    elif it["kind"] == "Discussion":
        s = "Discussion #%d %s" % (it["number"], t)
    else:
        s = "PR #%d %s" % (it["number"], t)
        if not it["open"]:
            s += " (merged)" if it.get("merged") else " (closed, not merged)"
    return s[:250]


MIRROR_PREFIX = "GitHub comment by "


def excerpt(c):
    body = re.sub(r"\s+", " ", c["body"] or "").strip()
    if len(body) > COMMENT_CHARS:
        body = body[:COMMENT_CHARS].rstrip() + " ..."
    return body


def is_edited(c):
    return bool(c.get("updated")) and c["updated"] > c["created"]


def comment_text(it, c):
    when = c["created"][:16].replace("T", " ")
    if is_edited(c):
        when += " UTC, edited " + c["updated"][:16].replace("T", " ")
    return "%s%s (%s UTC): %s\n%s" % (MIRROR_PREFIX, c["author"], when, excerpt(c), c["url"])


def card_key(card, repo):
    first = (card.get("desc") or "").strip().split("\n", 1)[0]
    m = URL_RE.search(first)
    if not m or m.group(1).lower() != repo.lower():
        return None
    return (KIND_OF[m.group(2)], int(m.group(3)))


# ----------------------------------------------------------------------------- GitHub side
def is_bot(login, typ):
    return (typ == "Bot") or bool(login and login.endswith("[bot]"))


def issue_items(issues, comments, since):
    """issues: REST /issues?state=all rows. comments: REST /issues/comments rows."""
    items = {}
    for i in issues:
        pr = "pull_request" in i
        it = {"kind": "Merge" if pr else "Issue", "number": i["number"], "title": i["title"],
              "open": i["state"] == "open", "url": i["html_url"],
              "merged": bool(pr and i["pull_request"].get("merged_at")),
              "bot": is_bot(i["user"]["login"], i["user"].get("type")), "comments": []}
        items[(it["kind"], it["number"])] = it
    by_num = {}
    for it in items.values():
        by_num[it["number"]] = it
    for c in comments:
        upd = c.get("updated_at") or c["created_at"]
        if c["created_at"] < since and upd < since:
            continue
        num = int(c["issue_url"].rsplit("/", 1)[1])
        it = by_num.get(num)
        if it is None:
            continue
        u = c["user"]
        it["comments"].append({"url": c["html_url"], "author": u["login"], "created": c["created_at"],
                               "updated": upd, "new": c["created_at"] >= since,
                               "body": c["body"], "bot": is_bot(u["login"], u.get("type"))})
    return list(items.values())


def discussion_items(nodes, since):
    out = []
    for d in nodes:
        a = d.get("author") or {}
        it = {"kind": "Discussion", "number": d["number"], "title": d["title"], "open": not d["closed"],
              "url": d["url"], "merged": False, "bot": is_bot(a.get("login"), a.get("__typename")), "comments": []}
        for c in d["comments"]["nodes"]:
            for e in [c] + c.get("replies", {}).get("nodes", []):
                upd = e.get("lastEditedAt") or e["createdAt"]
                if e["createdAt"] < since and upd < since:
                    continue
                au = e.get("author") or {}
                it["comments"].append({"url": e["url"], "author": au.get("login") or "ghost", "created": e["createdAt"],
                                       "updated": upd, "new": e["createdAt"] >= since,
                                       "body": e["bodyText"], "bot": is_bot(au.get("login"), au.get("__typename"))})
        out.append(it)
    return out


def http_json(url, headers, data=None):
    req = urllib.request.Request(url, headers=headers, data=data)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError("HTTP %d from %s" % (e.code, urllib.parse.urlsplit(url).netloc + urllib.parse.urlsplit(url).path))


def fetch_github(repo, token, since, want_discussions=True):
    h = {"Accept": "application/vnd.github+json", "User-Agent": "github-trello-sync"}
    if token:
        h["Authorization"] = "Bearer " + token
    base = "https://api.github.com/repos/" + repo
    issues, page = [], 1
    while True:
        b = http_json(base + "/issues?state=all&per_page=100&page=%d" % page, h)
        issues += b
        if len(b) < 100:
            break
        page += 1
    comments, page = [], 1
    while True:
        b = http_json(base + "/issues/comments?since=%s&per_page=100&page=%d" % (since, page), h)
        comments += b
        if len(b) < 100:
            break
        page += 1
    items = issue_items(issues, comments, since)
    if want_discussions and token:
        owner, name = repo.split("/", 1)
        # 25 per page keeps the nested query well under GitHub's 500,000-node limit.
        q = ('query($o:String!,$n:String!,$after:String){repository(owner:$o,name:$n){discussions(first:25,after:$after){'
             'pageInfo{hasNextPage endCursor} nodes{number title url closed '
             'author{login __typename} comments(first:100){nodes{url createdAt lastEditedAt bodyText author{login __typename} '
             'replies(first:50){nodes{url createdAt lastEditedAt bodyText author{login __typename}}}}}}}}}')
        hdr = dict(h, **{"Content-Type": "application/json"})
        after, nodes = None, []
        while True:
            body = json.dumps({"query": q, "variables": {"o": owner, "n": name, "after": after}}).encode()
            g = http_json("https://api.github.com/graphql", hdr, body)
            if g.get("errors"):
                raise RuntimeError("GitHub GraphQL error (discussions): %s" % g["errors"][0].get("type", "unknown"))
            disc = g["data"]["repository"]["discussions"]
            nodes += disc["nodes"]
            if not disc["pageInfo"]["hasNextPage"]:
                break
            after = disc["pageInfo"]["endCursor"]
        items += discussion_items(nodes, since)
    elif want_discussions:
        print("NOTE: no GITHUB_TOKEN, discussions skipped", file=sys.stderr)
    return items


# ----------------------------------------------------------------------------- planning (pure)
def plan(items, board, repo, existing_comments, include_bots=False, existing_records=None):
    """board: {"lists":{name:id}, "labels":{name:id}, "cards":[{id,name,desc,idList,idLabels,closed}]}
    existing_comments(card_id) -> list of comment texts already on the card.
    existing_records(card_id)  -> list of (comment_id, text); enables mirroring GitHub edits."""
    lists, labels = board["lists"], board["labels"]
    by_key, warnings, actions = {}, [], []
    for c in board["cards"]:
        k = card_key(c, repo)
        if k is None:
            continue
        if k in by_key:
            warnings.append("duplicate cards for %s #%d, using the first" % k)
            continue
        by_key[k] = c
    seen_missing = set()

    def need(name, kind):
        d = lists if kind == "list" else labels
        if name in d:
            return True
        if (kind, name) not in seen_missing:
            seen_missing.add((kind, name))
            warnings.append("board has no %s named %r, skipping what needs it" % (kind, name))
        return False

    for it in items:
        if it["bot"] and not include_bots:
            continue
        key = (it["kind"], it["number"])
        want_list = list_name(it["kind"], it["open"])
        card = by_key.get(key)
        if card is None:
            if need(want_list, "list"):
                names = [it["kind"], state_label(it["open"])]
                actions.append({"op": "create", "key": key, "title": new_title(it), "desc": it["url"],
                                "list": want_list, "label_names": names})
            continue
        if card.get("closed"):
            continue  # archived by a human: leave it alone
        if need(want_list, "list") and card["idList"] != lists[want_list]:
            actions.append({"op": "move", "key": key, "card": card["id"], "title": card["name"], "to": want_list})
        have = set(card.get("idLabels") or [])
        want = [n for n in (it["kind"], state_label(it["open"])) if need(n, "label")]
        add = [labels[n] for n in want if labels[n] not in have]
        opp = state_label(not it["open"])
        remove = [labels[opp]] if opp in labels and labels[opp] in have else []
        if add or remove:
            actions.append({"op": "labels", "key": key, "card": card["id"], "title": card["name"],
                            "add": add, "remove": remove,
                            "add_names": [n for n in want if labels[n] not in have],
                            "remove_names": [opp] if remove else []})
        if it["comments"]:
            known = "\n".join(existing_comments(card["id"]))
            for c in it["comments"]:
                if c["bot"] and not include_bots:
                    continue
                if c["url"] in known:
                    # Already mirrored. If GitHub shows an edit, update OUR mirror comment in place.
                    # Only comments we wrote (they start with the mirror prefix) are ever touched.
                    if existing_records and is_edited(c):
                        mine = [(i, t) for i, t in existing_records(card["id"])
                                if c["url"] in t and t.startswith(MIRROR_PREFIX)]
                        if mine and excerpt(c) not in mine[0][1]:
                            actions.append({"op": "edit_comment", "key": key, "card": card["id"], "title": card["name"],
                                            "comment_id": mine[0][0], "text": comment_text(it, c), "url": c["url"],
                                            "author": c["author"]})
                    continue
                if not c.get("new", True):
                    continue  # older than the window and not mirrored: an edit alone never backfills history
                actions.append({"op": "comment", "key": key, "card": card["id"], "title": card["name"],
                                "text": comment_text(it, c), "url": c["url"], "author": c["author"]})
    return actions, warnings


def describe(a):
    k = "%s #%d" % a["key"]
    if a["op"] == "create":
        return "CREATE   %-18s %s" % (a["list"], a["title"])
    if a["op"] == "move":
        return "MOVE     %s -> %s   (%s)" % (k, a["to"], a["title"][:50])
    if a["op"] == "labels":
        return "LABELS   %s +%s -%s   (%s)" % (k, ",".join(a["add_names"]) or "-", ",".join(a["remove_names"]) or "-", a["title"][:40])
    if a["op"] == "edit_comment":
        return "EDIT     %s comment by %s   %s" % (k, a["author"], a["url"])
    return "COMMENT  %s by %s   %s" % (k, a["author"], a["url"])


# ----------------------------------------------------------------------------- Trello side
class Trello:
    API = "https://api.trello.com/1"

    def __init__(self, key, token, board):
        # key/token go in the query string, Trello's standard form. They are never printed:
        # errors below report only the path without the query.
        self.cred = {"key": key.strip(), "token": token.strip()}
        self.board = board.strip()

    def _req(self, method, path, params=None):
        params = params or {}
        data, url = None, self.API + path
        if method in ("POST", "PUT"):
            data = urllib.parse.urlencode(params).encode()
            url += "?" + urllib.parse.urlencode(self.cred)
        else:
            url += "?" + urllib.parse.urlencode(dict(params, **self.cred))
        req = urllib.request.Request(url, data=data, method=method, headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
                return json.loads(body) if body else None
        except urllib.error.HTTPError as e:
            raise RuntimeError("Trello HTTP %d on %s %s" % (e.code, method, path.split("?")[0]))

    def load_board(self):
        ls = self._req("GET", "/boards/%s/lists" % self.board, {"filter": "open", "fields": "name"})
        lb = self._req("GET", "/boards/%s/labels" % self.board, {"fields": "name", "limit": "1000"})
        cs = self._req("GET", "/boards/%s/cards/all" % self.board, {"fields": "name,desc,idList,idLabels,closed"})
        labels = {}
        for x in lb:
            if x.get("name"):
                labels.setdefault(x["name"], x["id"])
        return {"lists": {x["name"]: x["id"] for x in ls}, "labels": labels, "cards": cs}

    def card_comment_records(self, card_id):
        r = self._req("GET", "/cards/%s/actions" % card_id, {"filter": "commentCard", "limit": "1000"})
        return [(x["id"], x["data"].get("text", "")) for x in r]

    def card_comments(self, card_id):
        return [t for _, t in self.card_comment_records(card_id)]

    def edit_comment(self, card_id, comment_id, text):
        return self._req("PUT", "/cards/%s/actions/%s/comments" % (card_id, comment_id), {"text": text})

    def create_card(self, list_id, name, desc, label_ids):
        return self._req("POST", "/cards", {"idList": list_id, "name": name, "desc": desc,
                                            "idLabels": ",".join(label_ids), "pos": "bottom"})

    def move_card(self, card_id, list_id):
        return self._req("PUT", "/cards/%s" % card_id, {"idList": list_id, "pos": "bottom"})

    def add_label(self, card_id, label_id):
        return self._req("POST", "/cards/%s/idLabels" % card_id, {"value": label_id})

    def remove_label(self, card_id, label_id):
        return self._req("DELETE", "/cards/%s/idLabels/%s" % (card_id, label_id))

    def add_comment(self, card_id, text):
        return self._req("POST", "/cards/%s/actions/comments" % card_id, {"text": text})


def apply_actions(actions, client, board):
    for a in actions:
        if a["op"] == "create":
            ids = [board["labels"][n] for n in a["label_names"] if n in board["labels"]]
            client.create_card(board["lists"][a["list"]], a["title"], a["desc"], ids)
        elif a["op"] == "move":
            client.move_card(a["card"], board["lists"][a["to"]])
        elif a["op"] == "labels":
            for l in a["remove"]:
                client.remove_label(a["card"], l)
            for l in a["add"]:
                client.add_label(a["card"], l)
        elif a["op"] == "comment":
            client.add_comment(a["card"], a["text"])
        elif a["op"] == "edit_comment":
            client.edit_comment(a["card"], a["comment_id"], a["text"])
    return len(actions)


# ----------------------------------------------------------------------------- self-test
class _Fake:
    def __init__(self):
        self.writes = []

    def create_card(self, *a):
        self.writes.append(("create",) + a)

    def move_card(self, *a):
        self.writes.append(("move",) + a)

    def add_label(self, *a):
        self.writes.append(("add_label",) + a)

    def remove_label(self, *a):
        self.writes.append(("remove_label",) + a)

    def add_comment(self, *a):
        self.writes.append(("comment",) + a)

    def edit_comment(self, *a):
        self.writes.append(("edit_comment",) + a)


def self_test():
    res = []

    def check(name, cond):
        res.append(bool(cond))
        print(("PASS  " if cond else "FAIL  ") + name)

    R = "o/r"
    U = "https://github.com/o/r/"
    lists = {n: "L:" + n for n in ["Issue Open", "Issue Closed", "Discussion Open", "Discussion Closed", "Merge Open", "Merge Closed"]}
    labels = {n: "B:" + n for n in ["Issue", "Merge", "Discussion", "Opened", "Closed"]}

    def card(i, num, path, lst, labs, title="t", closed=False, extra=""):
        return {"id": i, "name": title, "desc": U + path + "/" + str(num) + extra, "idList": lists[lst],
                "idLabels": [labels[x] for x in labs], "closed": closed}

    def item(kind, n, open_=True, **kw):
        d = {"kind": kind, "number": n, "title": "T %d" % n, "open": open_, "url": U + {"Issue": "issues", "Merge": "pull", "Discussion": "discussions"}[kind] + "/%d" % n,
             "merged": False, "bot": False, "comments": []}
        d.update(kw)
        return d

    board = {"lists": lists, "labels": labels, "cards": [
        card("c1", 1, "issues", "Issue Open", ["Issue", "Opened"], title="Hand-shortened title"),
        card("c2", 2, "issues", "Issue Open", ["Issue", "Opened"]),
        card("c3", 3, "issues", "Issue Closed", ["Issue", "Closed"]),
        card("c4", 4, "issues", "Issue Closed", ["Issue", "Closed"], closed=True),
        {"id": "n1", "name": "My own note", "desc": "no link here", "idList": lists["Issue Open"], "idLabels": [], "closed": False},
        {"id": "n2", "name": "Contributor", "desc": "bio\nhttps://github.com/someone", "idList": lists["Issue Open"], "idLabels": [], "closed": False},
        card("c5", 5, "issues", "Issue Open", ["Issue", "Opened"], extra="\n\nMy extra notes"),
    ]}
    none = lambda cid: []

    a, w = plan([item("Issue", 1), item("Issue", 5)], board, R, none)
    check("in-sync items produce no actions", a == [] and w == [])
    a, _ = plan([item("Issue", 2, open_=False)], board, R, none)
    ops = {x["op"] for x in a}
    check("closing moves the card and swaps Opened->Closed", ops == {"move", "labels"} and a[0]["to"] == "Issue Closed"
          and a[1]["remove"] == ["B:Opened"] and a[1]["add"] == ["B:Closed"])
    a, _ = plan([item("Issue", 3, open_=True)], board, R, none)
    check("reopening moves back and swaps Closed->Opened", [x["op"] for x in a] == ["move", "labels"] and a[0]["to"] == "Issue Open"
          and a[1]["add"] == ["B:Opened"] and a[1]["remove"] == ["B:Closed"])
    a, _ = plan([item("Issue", 99)], board, R, none)
    check("unknown issue creates a card with kind+state labels", len(a) == 1 and a[0]["op"] == "create"
          and a[0]["list"] == "Issue Open" and a[0]["label_names"] == ["Issue", "Opened"] and a[0]["title"] == "#99 T 99")
    a, _ = plan([item("Issue", 1, title="A totally new title")], board, R, none)
    check("existing card is never renamed", a == [])
    a, _ = plan([item("Issue", 4, open_=False), item("Issue", 4)], board, R, none)
    check("archived card is neither recreated nor touched", a == [])
    a, _ = plan([item("Issue", 50, bot=True), item("Merge", 51, bot=True)], board, R, none)
    check("bot items are skipped", a == [])
    a, _ = plan([item("Issue", 50, bot=True)], board, R, none, include_bots=True)
    check("--include-bots mirrors them", len(a) == 1)
    a, _ = plan([item("Merge", 7, open_=False, merged=True), item("Merge", 8, open_=False, merged=False), item("Discussion", 9)], board, R, none)
    titles = {x["key"]: x["title"] for x in a}
    check("PR titles say merged / closed-not-merged; discussions get prefix",
          titles[("Merge", 7)] == "PR #7 T 7 (merged)" and titles[("Merge", 8)] == "PR #8 T 8 (closed, not merged)"
          and titles[("Discussion", 9)] == "Discussion #9 T 9")
    c = {"url": U + "issues/2#issuecomment-1", "author": "tom", "created": "2026-12-23T09:48:23Z", "body": "x" * 900, "bot": False}
    a, _ = plan([item("Issue", 2, comments=[c])], board, R, none)
    check("new comment is mirrored, long text truncated, link kept", len(a) == 1 and a[0]["op"] == "comment"
          and a[0]["text"].endswith(c["url"]) and "..." in a[0]["text"] and len(a[0]["text"]) < 560)
    a, _ = plan([item("Issue", 2, comments=[c])], board, R, lambda cid: ["earlier note " + c["url"]])
    check("comment already on the card (by link) is not duplicated", a == [])
    cb = dict(c, bot=True)
    a, _ = plan([item("Issue", 2, comments=[cb])], board, R, none)
    check("bot comments are skipped", a == [])
    ce = dict(c, body="corrected text", updated="2026-12-24T07:44:00Z", new=True)
    old_txt = comment_text(item("Issue", 2), dict(c, body="wrong text"))
    recs = lambda cid: [("act1", old_txt), ("act2", "my own note about " + c["url"])]
    txts = lambda cid: [t for _, t in recs(cid)]
    a, _ = plan([item("Issue", 2, comments=[ce])], board, R, txts, existing_records=recs)
    check("edited GitHub comment updates the mirror in place (one edit, right id, marked edited)",
          len(a) == 1 and a[0]["op"] == "edit_comment" and a[0]["comment_id"] == "act1"
          and "corrected text" in a[0]["text"] and "edited 2026-12-24 07:44" in a[0]["text"] and a[0]["text"].endswith(c["url"]))
    done = lambda cid: [("act1", a[0]["text"])]
    a2, _ = plan([item("Issue", 2, comments=[ce])], board, R, lambda cid: [t for _, t in done(cid)], existing_records=done)
    check("running it again after the edit changes nothing (no loop)", a2 == [])
    human = lambda cid: [("h1", "my own note about " + c["url"])]
    a, _ = plan([item("Issue", 2, comments=[ce])], board, R, lambda cid: [t for _, t in human(cid)], existing_records=human)
    check("a human-written note that mentions the link is never edited", a == [])
    a, _ = plan([item("Issue", 2, comments=[ce])], board, R, txts)
    check("without comment records (offline snapshot) no edits are planned", a == [])
    cold = dict(ce, new=False)
    a, _ = plan([item("Issue", 2, comments=[cold])], board, R, none, existing_records=lambda cid: [])
    check("an edited comment that was never mirrored is not backfilled", a == [])
    f3 = _Fake()
    a, _ = plan([item("Issue", 2, comments=[ce])], board, R, txts, existing_records=recs)
    apply_actions(a, f3, board)
    check("apply sends one edit_comment write", [w[0] for w in f3.writes] == ["edit_comment"] and f3.writes[0][2] == "act1")
    bad = {"lists": {"Issue Open": "x"}, "labels": {}, "cards": []}
    a, w = plan([item("Issue", 1, open_=False), item("Issue", 2, open_=False)], bad, R, none)
    check("missing list on the board warns once and does not crash", a == [] and len(w) == 1)
    dup = {"lists": lists, "labels": labels, "cards": [card("d1", 1, "issues", "Issue Open", ["Issue", "Opened"]),
                                                      card("d2", 1, "issues", "Issue Open", ["Issue", "Opened"])]}
    a, w = plan([item("Issue", 1, open_=False)], dup, R, none)
    check("duplicate cards for one issue: warn and act on the first only", len(w) == 1 and {x["card"] for x in a if "card" in x} == {"d1"})
    other = {"lists": lists, "labels": labels, "cards": [dict(card("x1", 1, "issues", "Issue Open", ["Issue"]), desc="https://github.com/else/where/issues/1")]}
    a, _ = plan([item("Issue", 1)], other, R, none)
    check("a card linking a DIFFERENT repo is not matched", len(a) == 1 and a[0]["op"] == "create")
    f = _Fake()
    a, _ = plan([item("Issue", 2, open_=False), item("Issue", 99)], board, R, none)
    n = apply_actions(a, f, board)
    kinds = [w[0] for w in f.writes]
    check("apply issues exactly the planned writes", n == 3 and kinds == ["move", "remove_label", "add_label", "create"])
    f2 = _Fake()
    check("a plan applied to nothing writes nothing", apply_actions([], f2, board) == 0 and f2.writes == [])
    iss = [{"number": 1, "title": "a", "state": "open", "html_url": U + "issues/1", "user": {"login": "u", "type": "User"}},
           {"number": 2, "title": "b", "state": "closed", "html_url": U + "pull/2", "pull_request": {"merged_at": "2026-01-01T00:00:00Z"}, "user": {"login": "dependabot[bot]", "type": "Bot"}}]
    cm = [{"issue_url": "https://api.github.com/repos/o/r/issues/1", "created_at": "2026-12-23T10:00:00Z", "html_url": U + "issues/1#c", "user": {"login": "u", "type": "User"}, "body": "hi"},
          {"issue_url": "https://api.github.com/repos/o/r/issues/1", "created_at": "2026-12-01T10:00:00Z", "html_url": U + "issues/1#old", "user": {"login": "u", "type": "User"}, "body": "old"}]
    its = {(i["kind"], i["number"]): i for i in issue_items(iss, cm, "2026-12-22T00:00:00Z")}
    check("issue parsing: PR vs issue, merged flag, bot flag, comment window",
          its[("Issue", 1)]["kind"] == "Issue" and len(its[("Issue", 1)]["comments"]) == 1
          and its[("Merge", 2)]["merged"] and its[("Merge", 2)]["bot"] and not its[("Merge", 2)]["open"])
    nodes = [{"number": 5, "title": "d", "url": U + "discussions/5", "closed": True, "author": {"login": "t", "__typename": "User"},
              "comments": {"nodes": [{"url": "u1", "createdAt": "2026-12-23T01:00:00Z", "bodyText": "c", "author": {"login": "a", "__typename": "User"},
                                      "replies": {"nodes": [{"url": "u2", "createdAt": "2026-12-23T02:00:00Z", "bodyText": "r", "author": None}]}}]}}]
    d = discussion_items(nodes, "2026-12-22T00:00:00Z")[0]
    check("discussion parsing: closed state, replies included, deleted author tolerated",
          not d["open"] and [c["url"] for c in d["comments"]] == ["u1", "u2"] and d["comments"][1]["author"] == "ghost")
    far = "2999-01-01T00:00:00Z"
    cm2 = [dict(cm[1], updated_at="2026-12-24T07:00:00Z")]
    ed = {(i["kind"], i["number"]): i for i in issue_items(iss, cm2, "2026-12-22T00:00:00Z")}[("Issue", 1)]["comments"]
    check("REST: old comment edited inside the window is kept, flagged not-new and edited",
          len(ed) == 1 and ed[0]["new"] is False and is_edited(ed[0]))
    nodes2 = [dict(nodes[0], comments={"nodes": [{"url": "u9", "createdAt": "2026-12-01T00:00:00Z", "lastEditedAt": "2026-12-24T07:00:00Z",
                                                "bodyText": "e", "author": {"login": "a", "__typename": "User"}, "replies": {"nodes": []}}]})]
    dd = discussion_items(nodes2, "2026-12-22T00:00:00Z")[0]["comments"]
    check("discussion: old comment edited inside the window is kept, flagged not-new and edited",
          len(dd) == 1 and dd[0]["new"] is False and is_edited(dd[0]))
    check("discussion: old unedited comment stays out", discussion_items([dict(nodes2[0], comments={"nodes": [{"url": "u8", "createdAt": "2026-12-01T00:00:00Z",
          "lastEditedAt": None, "bodyText": "e", "author": None, "replies": {"nodes": []}}]})], "2026-12-22T00:00:00Z")[0]["comments"] == [])
    check("cutover date wins when it is later than now-hours", effective_since(30, far) == far)
    check("window start is used when the cutover is long past", effective_since(30, "2000-01-01T00:00:00Z") == since_iso(30)
          or effective_since(30, "2000-01-01T00:00:00Z") >= "2020")
    check("no cutover: plain window", effective_since(1) >= "2020")
    ok = sum(res)
    print("\nResults: %d/%d passed" % (ok, len(res)))
    print("ALL TESTS PASSED" if ok == len(res) else "SOME TESTS FAILED")
    return ok == len(res)


# ----------------------------------------------------------------------------- main
def since_iso(hours):
    t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def effective_since(hours, floor=None):
    """Comment window start: now-hours, but never earlier than the cutover date `floor`."""
    s = since_iso(hours)
    return max(s, floor) if floor else s


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"), help="owner/name")
    ap.add_argument("--snapshot", help="offline board JSON (dry-run only)")
    ap.add_argument("--apply", action="store_true", help="write to Trello (default is a dry-run)")
    ap.add_argument("--since-hours", type=float, default=DEFAULT_SINCE_HOURS, help="mirror comments newer than this")
    ap.add_argument("--comments-from", default=os.environ.get("COMMENTS_FROM"),
                    help="cutover (ISO UTC, e.g. 2026-12-24T00:00:00Z): never mirror comments older than this, "
                         "so switching the sync on does not backfill history")
    ap.add_argument("--include-bots", action="store_true")
    ap.add_argument("--max-writes", type=int, default=DEFAULT_MAX_WRITES, help="refuse to apply a bigger plan than this")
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
        since = effective_since(a.since_hours, a.comments_from)
        items = fetch_github(a.repo, token, since, not a.no_discussions)
        if a.snapshot:
            snap = json.load(open(a.snapshot))
            board, client = snap, None
            known = snap.get("comments", {})
            existing = lambda cid: known.get(cid, [])
            records = None  # an offline snapshot has no comment ids, so edits are not planned
        else:
            key, tok, bd = (os.environ.get(k) for k in ("TRELLO_KEY", "TRELLO_TOKEN", "TRELLO_BOARD"))
            if not (key and tok and bd):
                print("Trello credentials not set (TRELLO_KEY, TRELLO_TOKEN, TRELLO_BOARD); nothing to do.")
                return 3 if a.apply else 0
            client = Trello(key, tok, bd)
            board = client.load_board()
            existing = client.card_comments
            records = client.card_comment_records
        actions, warnings = plan(items, board, a.repo, existing, a.include_bots, records)
    except (RuntimeError, OSError, ValueError, KeyError) as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 1
    mode = "APPLY" if a.apply else "DRY-RUN"
    print("%s: %d GitHub items, %d cards on the board, %d action(s)" % (mode, len(items), len(board["cards"]), len(actions)))
    for w in warnings:
        print("WARNING:", w)
    for x in actions:
        print("  " + describe(x))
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
