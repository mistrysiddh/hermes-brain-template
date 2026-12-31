#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Vaughn Vernon & Greg Young Skill.

Discussion #40 (refactoring frameworks), Vernon & Young row: Domain-Driven Design tactical
patterns (Vernon, "Implementing DDD") and event sourcing / CQRS (Young).

Read-only analyses built on the stdlib `ast` module:

  events       domain-event classes: past-tense naming, immutability.
               command classes: imperative naming (not past tense).
  aggregates   (a) in event-sourced aggregates, state changed outside an event handler;
               (b) aggregates holding a direct object reference to another aggregate
                   (Vernon: reference other aggregates by identity).
  contexts     imports between bounded contexts (top-level directories under --path),
               split into "published" modules and reaching into internals.

HONEST LIMITS
  * Everything is heuristic and every finding is a review CANDIDATE. Exit code is always 0.
  * Event/command/aggregate detection is by NAME and BASE CLASS (suffix/base "Event", "Command",
    "Aggregate", "AggregateRoot") or, for aggregates, by having apply-style handler methods.
    Code that follows other conventions is simply not seen. `stats`-style output lists what was
    detected so a human can see what was assumed.
  * Past tense is judged from the last word of the event name: a "-ed" ending or a short list of
    irregular verbs counts as past. A name is flagged "not past tense" ONLY when its first or last
    word is a common present-tense verb (PlaceOrder, ShipOrder). Plain nouns (Snapshot,
    Notification) are never flagged, because they carry no tense. Ambiguous verbs (Set, Put,
    Cut, Read) are not flagged either way. Classes that other classes inherit from are skipped.
  * Immutability: frozen dataclass, NamedTuple, attrs frozen are accepted. A plain class that
    never reassigns attributes after __init__ is reported as "not enforced", a weaker finding.
  * "State changed outside an event handler" is only checked for aggregates that HAVE apply-style
    handlers (i.e. look event-sourced). State-stored aggregates changing their own fields are fine.
  * Bounded contexts are assumed to be the immediate sub-directories of --path. That only fits
    repositories organised that way.
  * NOT checkable by a script, and deliberately not pretended: choosing the right bounded
    contexts, the ubiquitous language, context-map relationships (anti-corruption layer,
    shared kernel, ...), and whether event sourcing/CQRS is worth its cost at all.

Multi-harness compliant: --vault, --dry-run default (prints only), --apply (also writes a
markdown report into the vault), stdlib-only, --test.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_vernon_young"

IRREGULAR_PAST = {"sent", "built", "made", "paid", "left", "begun", "done", "lost", "won", "kept",
                  "held", "taken", "given", "chosen", "bought", "sold", "found", "shown", "written",
                  "run", "gone", "seen", "drawn", "broken", "spoken", "stolen", "told", "became", "began"}
AMBIGUOUS_VERBS = {"set", "put", "cut", "read", "hit", "let", "shut", "cast", "split"}
COMMON_VERBS = {"place", "create", "add", "update", "delete", "remove", "ship", "cancel", "submit", "register",
                "approve", "reject", "confirm", "close", "open", "start", "stop", "send", "change", "rename",
                "assign", "complete", "activate", "deactivate", "publish", "archive", "schedule", "reserve",
                "release", "pay", "refund", "charge", "invoice", "deliver", "accept", "decline", "issue",
                "revoke", "grant", "enable", "disable", "move", "merge", "import", "export", "finish", "begin"}
APPLY_PREFIXES = ("apply", "_apply", "on_", "_on_", "when", "_when", "mutate", "_mutate")
SAFE_METHODS = {"__init__", "__post_init__", "from_events", "load_from_history", "rehydrate",
                "_replay", "replay", "reconstitute"}
PUBLISHED_SEGMENTS = {"api", "events", "contracts", "published", "public", "interface", "interfaces", "acl"}
AGG_BASES = {"Aggregate", "AggregateRoot", "EventSourcedAggregate", "AggregateBase"}


@dataclass
class Finding:
    rule: str
    file: str
    line: int
    symbol: str
    message: str
    strength: str = "candidate"  # candidate | weak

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


def _is_test_path(p: Path) -> bool:
    return any(part in ("tests", "test") for part in p.parts) or p.name.startswith("test_") or p.name.endswith("_test.py")


def _py_files(path: Path, include_tests: bool = False) -> list[Path]:
    if path.is_file():
        return [path] if path.suffix == ".py" else []
    files = sorted(p for p in path.rglob("*.py") if "__pycache__" not in p.parts)
    return files if include_tests else [p for p in files if not _is_test_path(p.relative_to(path))]


def _read_sources(path: Path, include_tests: bool = False) -> dict[str, str]:
    out: dict[str, str] = {}
    for f in _py_files(path, include_tests):
        try:
            out[str(f)] = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
    return out


def _words(name: str) -> list[str]:
    return re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", name)


def _base_names(cls: ast.ClassDef) -> list[str]:
    out = []
    for b in cls.bases:
        if isinstance(b, ast.Name):
            out.append(b.id)
        elif isinstance(b, ast.Attribute):
            out.append(b.attr)
        elif isinstance(b, ast.Subscript):  # Generic[T] style
            v = b.value
            out.append(v.id if isinstance(v, ast.Name) else getattr(v, "attr", ""))
    return out


def _is_event(cls: ast.ClassDef) -> bool:
    return cls.name.endswith("Event") or any(b.endswith("Event") for b in _base_names(cls))


def _is_command(cls: ast.ClassDef) -> bool:
    return cls.name.endswith(("Command", "Cmd")) or any(b.endswith("Command") for b in _base_names(cls))


def _is_apply_name(name: str) -> bool:
    return name.startswith(APPLY_PREFIXES)


def _methods(cls: ast.ClassDef) -> list[Any]:
    return [n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _is_aggregate(cls: ast.ClassDef) -> bool:
    if _is_event(cls) or _is_command(cls):
        return False
    if cls.name.endswith("Aggregate") or any(b in AGG_BASES or b.endswith("Aggregate") for b in _base_names(cls)):
        return True
    return any(_is_apply_name(m.name) and m.name not in SAFE_METHODS for m in _methods(cls)
               if m.name.startswith(("apply", "_apply")))


def _event_sourced(cls: ast.ClassDef) -> bool:
    return any(_is_apply_name(m.name) for m in _methods(cls))


# ── events / commands ────────────────────────────────────────────────────────

def _past_tense_state(name: str) -> str:
    """Return 'past', 'not-past' or 'unknown' from the last meaningful word of an event name."""
    words = [w for w in _words(name) if w.lower() != "event"]
    if not words:
        return "unknown"
    last = words[-1].lower()
    if last in AMBIGUOUS_VERBS:
        return "unknown"
    if last.endswith("ed") or last in IRREGULAR_PAST:
        return "past"
    # Only call it "not past" when the name visibly contains a present-tense verb (PlaceOrder, ShipOrder).
    # Plain nouns (Snapshot, Notification, LogEvent) have no tense to judge, so they stay "unknown".
    ends = {words[0].lower(), last}
    return "not-past" if ends & COMMON_VERBS else "unknown"


def _decorator_frozen(cls: ast.ClassDef) -> bool | None:
    """True if a frozen dataclass/attrs; False if a plain dataclass; None if no such decorator."""
    for d in cls.decorator_list:
        name = d.func if isinstance(d, ast.Call) else d
        ident = name.id if isinstance(name, ast.Name) else getattr(name, "attr", "")
        if ident in {"dataclass", "define", "frozen", "attrs", "s"}:
            if ident == "frozen":
                return True
            if isinstance(d, ast.Call):
                for kw in d.keywords:
                    if kw.arg == "frozen" and isinstance(kw.value, ast.Constant):
                        return bool(kw.value.value)
            return False
    return None


def _self_assignments(fn: Any) -> list[ast.AST]:
    out: list[ast.AST] = []
    for n in ast.walk(fn):
        targets: list[Any] = []
        if isinstance(n, ast.Assign):
            targets = n.targets
        elif isinstance(n, (ast.AugAssign, ast.AnnAssign)):
            targets = [n.target]
        for t in targets:
            if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                out.append(n)
    return out


def check_events(path: str, tree: ast.AST, abstract: frozenset[str] = frozenset()) -> tuple[list[Finding], dict[str, int]]:
    """`abstract` = names that other classes inherit from; those are framework/base types, not domain events."""
    out: list[Finding] = []
    seen = {"events": 0, "commands": 0}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        if _is_event(node):
            if node.name in abstract:
                continue  # an event BASE class has no verb to judge and no payload to freeze
            seen["events"] += 1
            if _past_tense_state(node.name) == "not-past":
                out.append(Finding("event-not-past-tense", path, node.lineno, node.name,
                                   "events record something that already happened; name is not past tense"))
            if "NamedTuple" in _base_names(node):
                continue
            frozen = _decorator_frozen(node)
            mutated = [m for m in _methods(node) if m.name not in ("__init__", "__post_init__")
                       and _self_assignments(m)]
            if mutated:
                out.append(Finding("event-mutable", path, node.lineno, node.name,
                                   f"method(s) {', '.join(m.name for m in mutated)} reassign attributes; "
                                   "events are facts and should not change"))
            elif frozen is False:
                out.append(Finding("event-not-frozen", path, node.lineno, node.name,
                                   "dataclass is not frozen, so immutability is not enforced", "weak"))
            elif frozen is None:
                out.append(Finding("event-immutability-not-enforced", path, node.lineno, node.name,
                                   "no frozen dataclass/NamedTuple; immutability is by convention only", "weak"))
        elif _is_command(node):
            seen["commands"] += 1
            words = [w.lower() for w in _words(node.name) if w.lower() not in ("command", "cmd")]
            ends = {words[0], words[-1]} if words else set()  # imperative verb leads: PlaceOrder; OrderPlaced is an event name
            if any((w.endswith("ed") and w not in AMBIGUOUS_VERBS) or w in IRREGULAR_PAST for w in ends):
                out.append(Finding("command-past-tense", path, node.lineno, node.name,
                                   "commands are requests (imperative, e.g. PlaceOrder); name reads as a past event"))
    return out, seen


# ── aggregates ───────────────────────────────────────────────────────────────

def _annotation_names(ann: ast.AST | None) -> set[str]:
    names: set[str] = set()
    if ann is None:
        return names
    for n in ast.walk(ann):
        if isinstance(n, ast.Name):
            names.add(n.id)
        elif isinstance(n, ast.Attribute):
            names.add(n.attr)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            names.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", n.value))
    return names


def collect_aggregates(trees: dict[str, ast.AST]) -> dict[str, tuple[str, ast.ClassDef]]:
    found: dict[str, tuple[str, ast.ClassDef]] = {}
    for path, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and _is_aggregate(node):
                found[node.name] = (path, node)
    return found


def check_aggregates(trees: dict[str, ast.AST]) -> tuple[list[Finding], dict[str, Any]]:
    aggs = collect_aggregates(trees)
    out: list[Finding] = []
    for name, (path, cls) in sorted(aggs.items()):
        if _event_sourced(cls):
            for m in _methods(cls):
                if m.name in SAFE_METHODS or _is_apply_name(m.name):
                    continue
                writes = _self_assignments(m)
                if writes:
                    out.append(Finding("state-change-outside-handler", path, m.lineno, f"{name}.{m.name}",
                                       f"assigns self.* directly ({len(writes)}x); in an event-sourced aggregate "
                                       "state should change only inside apply/on_ handlers"))
        refs: set[str] = set()
        for n in cls.body:
            if isinstance(n, ast.AnnAssign):
                refs |= _annotation_names(n.annotation)
        for m in _methods(cls):
            if m.name == "__init__":
                for a in m.args.args + m.args.kwonlyargs:
                    refs |= _annotation_names(a.annotation)
                for s in ast.walk(m):
                    if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Attribute):
                        refs |= _annotation_names(s.annotation)
        for other in sorted((refs & aggs.keys()) - {name}):
            out.append(Finding("aggregate-object-reference", path, cls.lineno, name,
                               f"holds a direct reference to aggregate {other}; reference other aggregates by "
                               "identity (e.g. an id value object)"))
    info = {"aggregates": sorted(aggs), "event_sourced": sorted(n for n, (_, c) in aggs.items() if _event_sourced(c))}
    return out, info


# ── bounded contexts ─────────────────────────────────────────────────────────

def _imported_modules(tree: ast.AST) -> list[tuple[int, str]]:
    mods: list[tuple[int, str]] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods += [(n.lineno, a.name) for a in n.names]
        elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
            mods.append((n.lineno, n.module))
    return mods


def analyze_contexts(root: Path) -> dict[str, Any]:
    root = root.resolve()
    contexts = sorted(d.name for d in root.iterdir() if d.is_dir() and not d.name.startswith((".", "_"))
                      and any(d.rglob("*.py"))) if root.is_dir() else []
    edges: list[dict[str, Any]] = []
    for f in _py_files(root):
        rel = f.resolve().relative_to(root)
        if len(rel.parts) < 2 or rel.parts[0] not in contexts:
            continue
        src_ctx = rel.parts[0]
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except (SyntaxError, OSError, UnicodeDecodeError):
            continue
        for line, mod in _imported_modules(tree):
            parts = mod.split(".")
            hit = next((i for i, p in enumerate(parts) if p in contexts), None)
            if hit is None or parts[hit] == src_ctx:
                continue
            tail = set(parts[hit + 1:])
            edges.append({"from": src_ctx, "to": parts[hit], "file": str(f), "line": line, "module": mod,
                          "kind": "published" if tail & PUBLISHED_SEGMENTS else "internals"})
    return {"contexts": contexts, "edges": edges,
            "internals": sum(1 for e in edges if e["kind"] == "internals"),
            "published": sum(1 for e in edges if e["kind"] == "published")}


# ── drivers & reporting ──────────────────────────────────────────────────────

def _parse_all(sources: dict[str, str]) -> tuple[dict[str, ast.AST], list[Finding]]:
    trees: dict[str, ast.AST] = {}
    errs: list[Finding] = []
    for p, text in sources.items():
        try:
            trees[p] = ast.parse(text)
        except SyntaxError as exc:
            errs.append(Finding("parse", p, exc.lineno or 0, "<module>", f"could not parse: {exc.msg}"))
    return trees, errs


def analyze_events(path: Path, include_tests: bool = False) -> dict[str, Any]:
    trees, findings = _parse_all(_read_sources(path, include_tests))
    abstract = frozenset(b for t in trees.values() for c in ast.walk(t) if isinstance(c, ast.ClassDef)
                         for b in _base_names(c))
    counts = {"events": 0, "commands": 0}
    for p, t in trees.items():
        f, c = check_events(p, t, abstract)
        findings += f
        counts["events"] += c["events"]
        counts["commands"] += c["commands"]
    return {"detected": counts, "findings": [f.to_dict() for f in sorted(findings, key=lambda x: (x.file, x.line))]}


def analyze_aggregates(path: Path, include_tests: bool = False) -> dict[str, Any]:
    trees, findings = _parse_all(_read_sources(path, include_tests))
    f, info = check_aggregates(trees)
    findings += f
    return {"detected": info, "findings": [x.to_dict() for x in sorted(findings, key=lambda x: (x.file, x.line))]}


def render_findings(rep: dict[str, Any], what: str, limit: int) -> str:
    lines = [f"Detected: {json.dumps(rep['detected'])}"]
    fs = rep["findings"]
    if not fs:
        lines.append(f"No {what} review candidates found." + (
            "" if any(rep["detected"].values()) else "  (Nothing of this kind was detected at all; "
            "the code may use other naming conventions.)"))
        return "\n".join(lines) + "\n"
    by: dict[str, int] = {}
    for f in fs:
        by[f["rule"]] = by.get(f["rule"], 0) + 1
    lines.append("Summary: " + ", ".join(f"{k}={v}" for k, v in sorted(by.items())) + "  (candidates, not verdicts)")
    lines.append("")
    for f in fs[:limit]:
        tag = "" if f["strength"] == "candidate" else " (weak)"
        lines.append(f"[{f['rule']}]{tag} {f['file']}:{f['line']} {f['symbol']} — {f['message']}")
    if len(fs) > limit:
        lines.append(f"... {len(fs) - limit} more (raise --limit or use --json)")
    return "\n".join(lines) + "\n"


def render_contexts(rep: dict[str, Any], limit: int) -> str:
    if not rep["contexts"]:
        return "No bounded contexts detected (expected sub-directories containing .py files).\n"
    lines = [f"Contexts (top-level directories): {', '.join(rep['contexts'])}",
             f"Cross-context imports: {len(rep['edges'])} "
             f"(published modules: {rep['published']}, reaching into internals: {rep['internals']})", ""]
    shown = sorted(rep["edges"], key=lambda e: (e["kind"] != "internals", e["from"], e["file"], e["line"]))[:limit]
    for e in shown:
        lines.append(f"[{e['kind']}] {e['from']} -> {e['to']}: {e['file']}:{e['line']} imports {e['module']}")
    if len(rep["edges"]) > limit:
        lines.append(f"... {len(rep['edges']) - limit} more (raise --limit or use --json)")
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Vernon & Young {kind} report ({stamp})\n\n```\n{body}```\n", encoding="utf-8")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PM Best Practices: Vernon & Young (DDD + event sourcing)")
    p.add_argument("--vault", default=None, help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True, help="Print only (default)")
    p.add_argument("--apply", action="store_true", help="Also write a markdown report into the vault")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")
    for name, helptext in (("events", "Check event/command naming and event immutability"),
                           ("aggregates", "Check event-sourced state changes and cross-aggregate references"),
                           ("contexts", "Check imports between bounded contexts (top-level directories)")):
        s = sub.add_parser(name, help=helptext)
        s.add_argument("--path", required=True, help="Python file or directory")
        s.add_argument("--json", action="store_true", help="JSON output")
        s.add_argument("--limit", type=int, default=20, help="Max rows to print (default 20)")
        s.add_argument("--include-tests", action="store_true", help="Also analyse tests/ and test_*.py (skipped by default)")
    a = sub.add_parser("adr", help="Architecture Decision Record")
    a.add_argument("--list", action="store_true")
    a.add_argument("--add", action="store_true")
    a.add_argument("--title")
    a.add_argument("--status", default="proposed")
    a.add_argument("--context")
    a.add_argument("--decision")
    a.add_argument("--consequences")
    a.add_argument("--alternatives")
    sub.add_parser("stats", help="Saved report/ADR counts")
    return p.parse_args()


def cmd_test() -> int:
    print("PM Best Practices: vernon_young — Self-Test Suite")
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

    def ev(src: str) -> set[tuple[str, str]]:
        f, _ = check_events("t.py", ast.parse(src))
        return {(x.rule, x.symbol) for x in f}

    def ag(src: str) -> tuple[set[tuple[str, str]], dict[str, Any]]:
        f, info = check_aggregates({"t.py": ast.parse(src)})
        return {(x.rule, x.symbol) for x in f}, info

    tmp = Path(tempfile.mkdtemp(prefix="vy_test_"))
    try:
        def t_past_tense():
            src = ("class OrderPlacedEvent: pass\nclass PlaceOrderEvent: pass\nclass PaymentSentEvent: pass\n"
                   "class CartSetEvent: pass\nclass OrderShipped(DomainEvent): pass\nclass ShipOrder(DomainEvent): pass\n")
            r = {s for rule, s in ev(src) if rule == "event-not-past-tense"}
            assert r == {"PlaceOrderEvent", "ShipOrder"}, r  # Sent irregular ok; Set ambiguous skipped
            nouns = ev("class SnapshotEvent: pass\nclass NotificationEvent: pass\nclass LogEvent: pass\n")
            assert not {s for rule, s in nouns if rule == "event-not-past-tense"}, "nouns have no tense to judge"

        def t_event_immutability():
            src = ("from dataclasses import dataclass\n"
                   "@dataclass(frozen=True)\nclass AFrozenEvent: x: int\n"
                   "@dataclass\nclass BPlainEvent: x: int\n"
                   "class CMutatedEvent:\n    def __init__(self): self.x = 1\n    def bump(self): self.x += 1\n"
                   "class DConventionEvent:\n    def __init__(self): self.x = 1\n"
                   "class ETupleEvent(NamedTuple): x: int\n")
            r = ev(src)
            assert ("event-not-frozen", "BPlainEvent") in r
            assert ("event-mutable", "CMutatedEvent") in r
            assert ("event-immutability-not-enforced", "DConventionEvent") in r
            assert not {s for rule, s in r if s in ("AFrozenEvent", "ETupleEvent") and rule.startswith("event-") and rule != "event-not-past-tense"}

        def t_command_naming():
            r = ev("class PlaceOrderCommand: pass\nclass OrderPlacedCommand: pass\nclass ShipCmd: pass\n")
            assert {s for rule, s in r if rule == "command-past-tense"} == {"OrderPlacedCommand"}

        def t_state_outside_handler():
            src = ("class Order(AggregateRoot):\n"
                   "    def __init__(self): self.status = 'new'\n"
                   "    def apply_placed(self, e): self.status = 'placed'\n"
                   "    def on_shipped(self, e): self.status = 'shipped'\n"
                   "    def cancel(self):\n        self.status = 'cancelled'\n"
                   "        self.record(Cancelled())\n"
                   "    def from_events(self, evs): self.status = 'x'\n")
            r, info = ag(src)
            assert r == {("state-change-outside-handler", "Order.cancel")}, r
            assert info["event_sourced"] == ["Order"]

        def t_state_stored_not_flagged():
            src = ("class Cart(Aggregate):\n    def __init__(self): self.items = []\n"
                   "    def add(self, i): self.items = self.items + [i]\n")
            r, info = ag(src)
            assert r == set(), "state-stored aggregates may change their own fields"
            assert info["aggregates"] == ["Cart"] and info["event_sourced"] == []

        def t_cross_aggregate_reference():
            src = ("class Customer(AggregateRoot):\n    def __init__(self, id: str): self.id = id\n"
                   "class Order(AggregateRoot):\n"
                   "    customer: Customer\n"
                   "    def __init__(self, customer_id: str, buddy: 'Customer', items: list[int]): pass\n"
                   "class Invoice(AggregateRoot):\n"
                   "    def __init__(self, order_id: str): self.order_id = order_id\n")
            r, _ = ag(src)
            assert r == {("aggregate-object-reference", "Order")}, r

        def t_not_aggregate():
            r, info = ag("class Helper:\n    def run(self): self.x = 1\nclass E(DomainEvent): pass\n")
            assert info["aggregates"] == [] and r == set()

        def t_contexts():
            root = tmp / "proj"
            (root / "orders" / "api").mkdir(parents=True)
            (root / "billing").mkdir(parents=True)
            (root / "shipping").mkdir(parents=True)
            (root / "orders" / "model.py").write_text("from billing.invoice import Invoice\nimport json\n")
            (root / "orders" / "api" / "x.py").write_text("x = 1\n")
            (root / "billing" / "invoice.py").write_text("from orders.api.x import x\nfrom orders import model\n")
            (root / "shipping" / "s.py").write_text("from shipping import t\nimport os\n")
            rep = analyze_contexts(root)
            assert rep["contexts"] == ["billing", "orders", "shipping"], rep["contexts"]
            kinds = {(e["from"], e["to"], e["kind"]) for e in rep["edges"]}
            assert ("orders", "billing", "internals") in kinds
            assert ("billing", "orders", "published") in kinds
            assert ("billing", "orders", "internals") in kinds
            assert not any(e["from"] == "shipping" for e in rep["edges"]), "same-context and stdlib imports ignored"
            assert rep["internals"] == 2 and rep["published"] == 1

        def t_parse_error():
            f = tmp / "bad"
            f.mkdir()
            (f / "b.py").write_text("def (:\n")
            rep = analyze_events(f)
            assert rep["findings"] and rep["findings"][0]["rule"] == "parse"

        def t_self_analysis_runs():
            assert isinstance(analyze_events(Path(__file__))["findings"], list)
            assert isinstance(analyze_aggregates(Path(__file__))["findings"], list)

        def t_report_writer():
            v = tmp / "vault"
            v.mkdir()
            assert "body" in write_report(v, "events", "body\n").read_text()

        def t_json_stdout_is_pure():
            proj = tmp / "jp"
            (proj / "a").mkdir(parents=True)
            (proj / "a" / "m.py").write_text("class PlaceEvent: pass\n")
            for cmd in ("events", "aggregates", "contexts"):
                r = subprocess.run([sys.executable, __file__, "--vault", str(tmp), cmd, "--path", str(proj), "--json"],
                                   capture_output=True, text=True)
                assert r.returncode == 0, r.stderr
                json.loads(r.stdout)

        def t_abstract_base_skipped():
            src = ("class DomainEvent: pass\nclass OrderPlaced(DomainEvent): pass\nclass ShipOrder(DomainEvent): pass\n")
            tree = ast.parse(src)
            abstract = frozenset(b for c in ast.walk(tree) if isinstance(c, ast.ClassDef) for b in _base_names(c))
            f, seen = check_events("t.py", tree, abstract)
            assert {x.symbol for x in f if x.rule == "event-not-past-tense"} == {"ShipOrder"}, f
            assert seen["events"] == 2, "the base class is not counted as a domain event"

        def t_tests_skipped_by_default():
            d = tmp / "tp"
            (d / "tests").mkdir(parents=True)
            (d / "m.py").write_text("class OrderPlacedEvent: pass\n")
            (d / "tests" / "t.py").write_text("class BadEvent: pass\n")
            (d / "test_x.py").write_text("class WorseEvent: pass\n")
            assert analyze_events(d)["detected"]["events"] == 1
            assert analyze_events(d, include_tests=True)["detected"]["events"] == 3

        def t_adr():
            rec = ADRecord(id=_record_id("adr", "t"), title="Adopt event naming check", status="proposed")
            _save_json(_skill_dir(tmp / "v2") / "adrs.json", [rec.to_dict()])
            assert _load_json(_skill_dir(tmp / "v2") / "adrs.json")[0]["title"] == "Adopt event naming check"

        check("events: past-tense judgement (irregular ok, ambiguous skipped)", t_past_tense)
        check("events: frozen / mutated / plain dataclass / convention / NamedTuple", t_event_immutability)
        check("commands: past-tense name flagged, imperative accepted", t_command_naming)
        check("aggregates: event-sourced state change outside handler flagged", t_state_outside_handler)
        check("aggregates: state-stored aggregate may change own fields", t_state_stored_not_flagged)
        check("aggregates: direct reference to another aggregate flagged, id reference ok", t_cross_aggregate_reference)
        check("aggregates: non-aggregate classes and events are ignored", t_not_aggregate)
        check("contexts: published vs internals, same-context and stdlib ignored", t_contexts)
        check("unparseable file -> parse finding, no crash", t_parse_error)
        check("analysing this script itself does not crash", t_self_analysis_runs)
        check("--apply report writer creates a markdown file", t_report_writer)
        check("--json stdout is pure JSON for all three commands", t_json_stdout_is_pure)
        check("events: abstract base classes are skipped, subclasses still checked", t_abstract_base_skipped)
        check("tests/ and test_*.py skipped unless --include-tests", t_tests_skipped_by_default)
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
        print("No command specified. Use: events, aggregates, contexts, adr, stats, or --test.")
        return 1
    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command in {"events", "aggregates", "contexts"}:
        target = Path(args.path).expanduser()
        if not target.exists():
            print(f"Error: path not found: {target}")
            return 1
        if args.command == "contexts":
            rep = analyze_contexts(target)
            body = json.dumps(rep, indent=2) + "\n" if args.json else render_contexts(rep, args.limit)
        else:
            rep = analyze_events(target, args.include_tests) if args.command == "events" else analyze_aggregates(target, args.include_tests)
            body = json.dumps(rep, indent=2) + "\n" if args.json else render_findings(rep, args.command, args.limit)
        print(body, end="")
        note_to = sys.stderr if args.json else sys.stdout  # keep --json stdout machine-parseable
        if args.apply:
            print(f"report written: {write_report(vault, args.command, body)}", file=note_to)
        else:
            print("(dry-run: nothing written; add --apply to save a report in the vault)", file=note_to)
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
                _save_json(path, _load_json(path) + [rec.to_dict()])
            print(f"{'' if args.apply else '[DRY-RUN] '}ADR {rec.id}: {rec.title} — {rec.status}")
            return 0
        print("No action specified. Use --list or --add.")
        return 1

    if args.command == "stats":
        reports_dir = _skill_dir(vault) / "reports"
        reports = list(reports_dir.glob("*.md")) if reports_dir.exists() else []
        print(json.dumps({"reports": len(reports), "adrs": len(_load_json(_skill_dir(vault) / "adrs.json"))}, indent=2))
        return 0

    print("Unknown command.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
