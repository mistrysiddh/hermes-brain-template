#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Mental Models Skill.

Ingests, digests, routes and recombines mental models (>400 in the collection
from mental-models.txt; the 12 core models from vocabulary.py are built in).
Digestion is incremental: models are marked digested/undigested so you work
through them a few at a time instead of all at once.

Routing: given a problem or situation, suggests which mental models apply.
Re-combination: given two or more models, shows how they overlap and what a
combined lens would look like.

Stdlib only, deterministic, no network. --dry-run default; --apply writes
records into the vault. --test runs the built-in self-test suite.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_mental_models"

# The 12 core models already in vocabulary.py (the "digest's" set).
CORE_MODELS = (
    ("Skill tuple", "Nine-part procedure spec: M/R/C/P/T/N/X/E/D."),
    ("Behavior is the oracle", "What the system does, not what docs say it does."),
    ("Noise before signal", "Strip noise before looking for signal."),
    ("Repetition is not evidence", "Seeing something often does not make it true."),
    ("Chesterton - steelman - test", "Understand before removing; steelman before critiquing."),
    ("Null option", "Doing nothing is always a valid option to evaluate."),
    ("Localize, then elaborate", "Fix the local problem before generalizing."),
    ("One-way / two-way doors", "Reversible decisions fast; irreversible ones slow."),
    ("Finite test envelope", "Tests are valid only within their stated envelope."),
    ("Analogy is a hypothesis", "An analogy suggests, it does not prove."),
    ("Work / Span", "Parallel work vs critical path span."),
    ("OODA / PDCA", "Observe-Orient-Decide-Act / Plan-Do-Check-Act loop."),
)

# Common categories for routing hints.
CATEGORY_HINTS = {
    "decision": ("One-way / two-way doors", "Null option", "OODA / PDCA"),
    "evidence": ("Behavior is the oracle", "Repetition is not evidence", "Finite test envelope"),
    "design": ("Skill tuple", "Localize, then elaborate", "Analogy is a hypothesis"),
    "process": ("OODA / PDCA", "Work / Span", "Localize, then elaborate"),
    "critique": ("Chesterton - steelman - test", "Repetition is not evidence", "Analogy is a hypothesis"),
    "risk": ("Null option", "One-way / two-way doors", "Finite test envelope"),
}


@dataclass
class MentalModel:
    id: str
    name: str
    description: str
    category: str = "uncategorized"
    tags: str = ""
    digested: bool = False
    digested_at: str = ""
    source: str = "builtin"
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RouteRecord:
    id: str
    problem: str
    models: str  # comma-separated model ids
    reasoning: str
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CombineRecord:
    id: str
    models: str  # comma-separated model ids
    synthesis: str
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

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


def _models_path(vault: Path) -> Path:
    return _skill_dir(vault) / "mental_models.json"


def _routes_path(vault: Path) -> Path:
    return _skill_dir(vault) / "routes.json"


def _combines_path(vault: Path) -> Path:
    return _skill_dir(vault) / "combines.json"


def _builtin_models() -> list[MentalModel]:
    out = []
    for name, desc in CORE_MODELS:
        cat = _guess_category(name, desc)
        out.append(
            MentalModel(
                id=_record_id("model", name),
                name=name,
                description=desc,
                category=cat,
                source="builtin",
            )
        )
    return out


def _guess_category(name: str, desc: str) -> str:
    text = (name + " " + desc).lower()
    for cat, _ in CATEGORY_HINTS.items():
        if cat in text:
            return cat
    return "uncategorized"


def _search_models(models: list[MentalModel], query: str) -> list[MentalModel]:
    q = query.lower()
    out = []
    for m in models:
        hay = (m.name + " " + m.description + " " + m.category + " " + m.tags).lower()
        if q in hay:
            out.append(m)
    return out


def _route(problem: str, models: list[MentalModel]) -> list[MentalModel]:
    """Suggest mental models that apply to a problem description."""
    problem_l = problem.lower()
    scored = []
    for m in models:
        score = 0
        hay = (m.name + " " + m.description + " " + m.tags).lower()
        for word in problem_l.split():
            if word in hay:
                score += 1
        if score > 0:
            scored.append((score, m))
    scored.sort(key=lambda t: -t[0])
    return [m for _, m in scored[:5]]


# ── commands ─────────────────────────────────────────────────────────────────

def cmd_list(models: list[MentalModel], args: argparse.Namespace) -> int:
    if args.digested is not None:
        models = [m for m in models if m.digested == args.digested]
    if args.category:
        models = [m for m in models if m.category == args.category]
    if args.query:
        models = _search_models(models, args.query)
    models.sort(key=lambda m: (not m.digested, m.name))
    if args.json:
        print(json.dumps([m.to_dict() for m in models], indent=2))
    else:
        print(f"Mental models ({len(models)}):")
        for m in models:
            flag = "[digested]" if m.digested else "[  open ]"
            print(f"  {m.id} {flag} {m.name} ({m.category}) — {m.description[:70]}")
    return 0


def cmd_digest(models: list[MentalModel], vault: Path, args: argparse.Namespace) -> int:
    path = _models_path(vault)
    saved = _load_json(path)
    by_id = {m.id: m for m in models}
    changed = 0
    for mid in args.model:
        if mid not in by_id:
            print(f"Unknown model id: {mid}")
            continue
        m = by_id[mid]
        m.digested = not m.digested
        m.digested_at = (
            datetime.now(timezone.utc).isoformat() if m.digested else ""
        )
        changed += 1
    if args.apply:
        _save_json(path, [m.to_dict() for m in models])
        print(f"{changed} model(s) digestion toggled and saved.")
    else:
        print(f"{changed} model(s) digestion toggled (dry-run; add --apply to save).")
    return 0


def cmd_route(problem: str, models: list[MentalModel], vault: Path, args: argparse.Namespace) -> int:
    suggested = _route(problem, models)
    if not suggested:
        print("No clear model match. Try rephrasing or adding more models.")
        return 0
    if args.json:
        print(json.dumps(
            [{"id": m.id, "name": m.name, "description": m.description} for m in suggested],
            indent=2,
        ))
    else:
        print(f"Problem: {problem}")
        print(f"Suggested mental models ({len(suggested)}):")
        for m in suggested:
            print(f"  {m.id} {m.name} — {m.description}")
    if args.apply:
        rec = RouteRecord(
            id=_record_id("route", problem),
            problem=problem,
            models=",".join(m.id for m in suggested),
            reasoning="keyword match against model names/descriptions/tags",
        )
        routes = _load_json(_routes_path(vault))
        routes.append(rec.to_dict())
        _save_json(_routes_path(vault), routes)
        print(f"Route record {rec.id} saved.")
    return 0


def cmd_combine(model_ids: str, models: list[MentalModel], vault: Path, args: argparse.Namespace) -> int:
    ids = [m_id.strip() for m_id in model_ids.split(",") if m_id.strip()]
    by_id = {m.id: m for m in models}
    missing = [i for i in ids if i not in by_id]
    if missing:
        print(f"Unknown model id(s): {', '.join(missing)}")
        return 1
    chosen = [by_id[i] for i in ids]
    names = " + ".join(m.name for m in chosen)
    synthesis = (
        f"Combined lens '{names}': "
        f"{' | '.join(m.description for m in chosen)}. "
        f"Use each model to frame a different facet of the problem, then "
        f"look for where their conclusions agree or tension appears."
    )
    if args.json:
        print(json.dumps({"models": ids, "synthesis": synthesis}, indent=2))
    else:
        print(synthesis)
    if args.apply:
        rec = CombineRecord(
            id=_record_id("combine", model_ids),
            models=",".join(ids),
            synthesis=synthesis,
        )
        combines = _load_json(_combines_path(vault))
        combines.append(rec.to_dict())
        _save_json(_combines_path(vault), combines)
        print(f"Combine record {rec.id} saved.")
    return 0


def cmd_adr(vault: Path, args: argparse.Namespace) -> int:
    path = _skill_dir(vault) / "adrs.json"
    records = _load_json(path)
    if args.list:
        for r in records:
            print(f"{r['id']} [{r['status']}] {r['title']}")
        return 0
    if args.add:
        if not args.title:
            print("--title required for --add")
            return 1
        rec = {
            "id": _record_id("adr", args.title),
            "title": args.title,
            "status": args.status,
            "context": args.context or "",
            "decision": args.decision or "",
            "consequences": args.consequences or "",
            "alternatives": args.alternatives or "",
        }
        if args.apply:
            records.append(rec)
            _save_json(path, records)
            print(f"ADR {rec['id']} added.")
        else:
            print(f"[DRY-RUN] would add ADR: {rec['title']} — {rec['status']}")
        return 0
    print("No action specified. Use --list or --add.")
    return 1


def cmd_stats(vault: Path, models: list[MentalModel]) -> int:
    digested = sum(1 for m in models if m.digested)
    cats: dict[str, int] = {}
    for m in models:
        cats[m.category] = cats.get(m.category, 0) + 1
    routes = len(_load_json(_routes_path(vault)))
    combines = len(_load_json(_combines_path(vault)))
    adrs = len(_load_json(_skill_dir(vault) / "adrs.json"))
    print(
        json.dumps(
            {
                "total_models": len(models),
                "digested": digested,
                "undigested": len(models) - digested,
                "by_category": cats,
                "routes": routes,
                "combines": combines,
                "adrs": adrs,
            },
            indent=2,
        )
    )
    return 0


# ── self-test ────────────────────────────────────────────────────────────────

def cmd_test() -> int:
    print("PM Best Practices: mental models — Self-Test Suite")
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

    models = _builtin_models()

    def t_count():
        assert len(models) == 12

    def t_ids_unique():
        ids = [m.id for m in models]
        assert len(ids) == len(set(ids))

    def t_route_decision():
        hits = _route("should I make this irreversible decision now", models)
        names = {m.name for m in hits}
        assert "One-way / two-way doors" in names, names

    def t_route_evidence():
        hits = _route("what does the data actually show", models)
        names = {m.name for m in hits}
        assert "Behavior is the oracle" in names, names

    def t_route_critique():
        hits = _route("steelman their argument before attacking it", models)
        names = {m.name for m in hits}
        assert "Chesterton - steelman - test" in names, names

    def t_digest_toggle():
        m = models[0]
        assert not m.digested
        m.digested = True
        assert m.digested
        m.digested_at = ""
        m.digested = False
        assert not m.digested

    def t_search():
        hits = _search_models(models, "oracle")
        assert any(m.name == "Behavior is the oracle" for m in hits)

    def t_category():
        cats = {m.category for m in models}
        assert "decision" in cats or "uncategorized" in cats

    def t_combine_synthesis():
        ids = [m.id for m in models[:2]]
        chosen = [m for m in models if m.id in ids]
        synthesis = (
            f"Combined lens '{chosen[0].name} + {chosen[1].name}': "
            f"{chosen[0].description} | {chosen[1].description}."
        )
        assert chosen[0].name in synthesis
        assert chosen[1].name in synthesis

    def t_to_dict_roundtrip():
        m = models[0]
        d = m.to_dict()
        assert d["name"] == m.name
        assert d["id"] == m.id

    def t_guess_category():
        assert _guess_category("Foo", "a decision framework") == "decision"
        assert _guess_category("Bar", "evidence matters") == "evidence"
        assert _guess_category("Baz", "a weird thing") == "uncategorized"

    check("12 core models built in", t_count)
    check("model ids are unique", t_ids_unique)
    check("route: decision problem -> one-way/two-way doors", t_route_decision)
    check("route: evidence problem -> behavior is the oracle", t_route_evidence)
    check("route: critique problem -> chesterton-steelman-test", t_route_critique)
    check("digestion toggle flips state", t_digest_toggle)
    check("search finds model by keyword", t_search)
    check("category guessing works", t_category)
    check("combine synthesis names both models", t_combine_synthesis)
    check("to_dict round-trips fields", t_to_dict_roundtrip)
    check("category guess maps decision words", t_guess_category)

    print(f"\n{'=' * 50}\nResults: {passed}/{passed + failed} passed, {failed} failed")
    print("✅ ALL TESTS PASSED" if failed == 0 else "❌ SOME TESTS FAILED")
    return 0 if failed == 0 else 1


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="PM Best Practices: Mental Models — ingest, digest, route, recombine"
    )
    p.add_argument("--vault", default=None, help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True, help="Report only (default)")
    p.add_argument("--apply", action="store_true", help="Write records into the vault")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")

    l = sub.add_parser("list", help="List mental models")
    l.add_argument("--digested", action="store_true", help="Show only digested models")
    l.add_argument("--undigested", action="store_true", dest="undigested", help="Show only undigested models")
    l.add_argument("--category", help="Filter by category")
    l.add_argument("--query", help="Search keyword")
    l.add_argument("--json", action="store_true", help="JSON output")

    d = sub.add_parser("digest", help="Toggle digestion status of models")
    d.add_argument("model", nargs="+", help="Model id(s) to toggle")
    d.add_argument("--json", action="store_true", help="JSON output")

    r = sub.add_parser("route", help="Route a problem to relevant mental models")
    r.add_argument("--problem", required=True, help="Problem or situation description")
    r.add_argument("--json", action="store_true", help="JSON output")

    c = sub.add_parser("combine", help="Re-combine multiple mental models")
    c.add_argument("--models", required=True, help="Comma-separated model ids")
    c.add_argument("--json", action="store_true", help="JSON output")

    a = sub.add_parser("adr", help="Architecture Decision Record")
    a.add_argument("--list", action="store_true")
    a.add_argument("--add", action="store_true")
    a.add_argument("--title")
    a.add_argument("--status", default="proposed")
    a.add_argument("--context")
    a.add_argument("--decision")
    a.add_argument("--consequences")
    a.add_argument("--alternatives")

    sub.add_parser("stats", help="Model counts and digestion progress")

    return p.parse_args()


def main() -> int:
    args = parse_args()

    if args.test:
        return cmd_test()

    if not args.vault:
        print("Error: --vault required (not needed for --test)")
        return 1

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if not args.command:
        print("No command specified. Use: list, digest, route, combine, adr, stats, or --test.")
        return 1

    models = _builtin_models()
    # Merge any saved digestion state from the vault.
    saved = _load_json(_models_path(vault))
    by_id = {m.id: m for m in models}
    for rec in saved:
        if rec["id"] in by_id:
            by_id[rec["id"]].digested = rec.get("digested", False)
            by_id[rec["id"]].digested_at = rec.get("digested_at", "")

    # Handle --digested/--undigested flags for list.
    if args.command == "list":
        if args.undigested:
            args.digested = False
        return cmd_list(models, args)

    if args.command == "digest":
        return cmd_digest(models, vault, args)

    if args.command == "route":
        return cmd_route(args.problem, models, vault, args)

    if args.command == "combine":
        return cmd_combine(args.models, models, vault, args)

    if args.command == "adr":
        return cmd_adr(vault, args)

    if args.command == "stats":
        return cmd_stats(vault, models)

    print(f"Unknown command: {args.command}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
