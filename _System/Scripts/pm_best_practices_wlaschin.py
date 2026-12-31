#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Scott Wlaschin Skill.

Discussion #40, Wlaschin row (Tom's description: "compile-time algebraic type and error pipelines").
Python `ast` analyser, read-only.

  errors   error-handling shape ("railway" smells):
             bare-except            `except:` catches everything, including KeyboardInterrupt
             swallowed-exception    broad handler (bare / Exception / BaseException) is only pass / ...
             swallowed-specific     a SPECIFIC exception is ignored (often fine: EAFP), listed separately
             error-as-none          handler returns None while the signature does not allow None
             mixed-return           explicit value returns AND explicit None returns, with no
                                    Optional / None in the return annotation (hidden partial function)
             generic-raise          raise Exception(...) / BaseException(...) instead of a specific type
  types    annotation coverage of PUBLIC functions (untyped-public), `Any` in annotations (any-type),
           3+ same-primitive parameters (primitive-obsession: candidates for named domain types)
  states   "make illegal states unrepresentable": classes with 3+ boolean flags or 3+ Optional fields
  adr, stats

Findings are review CANDIDATES, never verdicts; the exit code is 0.

HONEST LIMITS
  * THE CORE OF WLASCHIN'S WORK IS NOT CHECKABLE HERE. Python has no compile-time algebraic type
    checking; this tool does not run mypy/pyright and cannot prove a pipeline composes. Treat the
    output as a lint of conventions, not as type safety.
  * It cannot tell whether code actually uses Result/Either-style pipelines, or whether exceptions
    are being used for control flow, which is the main thing his "railway-oriented" talks address.
  * mixed-return only sees EXPLICIT returns; a function that silently falls off the end is not seen.
  * Boolean/Optional counts are a rough proxy for "illegal states representable". Three flags can be
    perfectly legitimate; four independent flags usually are not. The limit is --max-flags / --max-optional.
  * Whether `str` should be a named type (Email, UserId) is domain judgement; primitive-obsession is
    only a prompt to ask the question.

Multi-harness compliant: --vault, --dry-run default, --apply, stdlib-only, --test.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import shutil
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_wlaschin"
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "build", "dist", ".tox"}
PRIMS = {"str", "int", "float", "bool", "bytes"}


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


def collect(root: Path, include_tests: bool) -> list[Path]:
    files = [root] if root.is_file() else sorted(root.rglob("*.py"))
    out = []
    for f in files:
        parts = set(f.relative_to(root).parts) if root.is_dir() else set()
        if parts & SKIP_DIRS:
            continue
        if not include_tests and (("tests" in parts) or ("test" in parts) or f.name.startswith("test_") or f.name.endswith("_test.py")):
            continue
        out.append(f)
    return out


def parse(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
        return None


def rel(f: Path, root: Path) -> str:
    return f.relative_to(root).as_posix() if root.is_dir() else f.name


def ann(node: ast.AST | None) -> str:
    return "" if node is None else ast.unparse(node)


def _own_nodes(fn: ast.AST):
    """Nodes of this function only (nested defs/classes/lambdas excluded)."""
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        yield n
        stack.extend(ast.iter_child_nodes(n))


def is_generator(fn: ast.AST) -> bool:
    return any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in _own_nodes(fn))


def declares_partial(returns: ast.AST | None) -> bool:
    s = ann(returns)
    return "Optional" in s or "None" in s


def analyse_errors(files: list[Path], root: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in files:
        tree = parse(f)
        if tree is None:
            continue
        r = rel(f, root)

        def add(rule: str, node: ast.AST, name: str, msg: str) -> None:
            out.append({"rule": rule, "path": r, "line": node.lineno, "name": name, "message": msg})

        enclosing: dict[int, ast.AST] = {}
        for fn_ in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            for x in _own_nodes(fn_):
                if isinstance(x, ast.ExceptHandler):
                    enclosing[id(x)] = fn_

        for h in (n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)):
            if h.type is None:
                add("bare-except", h, "except:", "catches everything, including KeyboardInterrupt and SystemExit")
            body = [s for s in h.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)
                                              and isinstance(s.value.value, str))]
            if body and all(isinstance(s, ast.Pass) or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)
                                                        and s.value.value is Ellipsis) for s in body):
                broad = h.type is None or ann(h.type) in {"Exception", "BaseException"}
                add("swallowed-exception" if broad else "swallowed-specific", h, ann(h.type) or "except:",
                    "broad handler does nothing; failures of any kind disappear" if broad else
                    "specific exception ignored; often fine (EAFP), worth a glance")
            fn_of = enclosing.get(id(h))
            for s in h.body:
                if isinstance(s, ast.Return) and (s.value is None or (isinstance(s.value, ast.Constant) and s.value.value is None)):
                    if fn_of is not None and declares_partial(fn_of.returns):
                        continue  # the signature says it may return None: that is the honest Option pattern
                    add("error-as-none", s, ann(h.type) or "except:",
                        "failure is turned into None, but the signature does not say None is possible")
        for n in ast.walk(tree):
            if isinstance(n, ast.Raise) and n.exc is not None:
                e = n.exc.func if isinstance(n.exc, ast.Call) else n.exc
                if isinstance(e, ast.Name) and e.id in {"Exception", "BaseException"}:
                    add("generic-raise", n, e.id, "raise a specific exception type so callers can tell failures apart")
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not is_generator(n) and not declares_partial(n.returns):
                rets = [x for x in _own_nodes(n) if isinstance(x, ast.Return)]
                is_none = [x.value is None or (isinstance(x.value, ast.Constant) and x.value.value is None) for x in rets]
                if any(is_none) and not all(is_none):
                    add("mixed-return", n, n.name,
                        "returns a value on some paths and None on others, but the signature does not say so")
    return sorted(out, key=lambda x: (x["rule"], x["path"], x["line"]))


def public(name: str) -> bool:
    return not name.startswith("_")


def analyse_types(files: list[Path], root: Path) -> tuple[list[dict[str, Any]], dict[str, int]]:
    out: list[dict[str, Any]] = []
    total = typed = 0
    for f in files:
        tree = parse(f)
        if tree is None:
            continue
        r = rel(f, root)
        owners: dict[int, str] = {}
        for c in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
            for item in c.body:
                owners[id(item)] = c.name
        for n in ast.walk(tree):
            if isinstance(n, ast.ClassDef) and not public(n.name):
                for item in n.body:
                    owners[id(item)] = "_" + n.name
        for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            owner = owners.get(id(fn), "")
            if not public(fn.name) or owner.startswith("_"):
                continue
            a = fn.args
            params = [p for p in a.posonlyargs + a.args + a.kwonlyargs if p.arg not in ("self", "cls")]
            params += [p for p in (a.vararg, a.kwarg) if p is not None]
            total += 1
            missing = [p.arg for p in params if p.annotation is None]
            no_ret = fn.returns is None and fn.name != "__init__"
            if not missing and not no_ret:
                typed += 1
            else:
                bits = ([f"unannotated: {', '.join(missing)}"] if missing else []) + (["no return annotation"] if no_ret else [])
                out.append({"rule": "untyped-public", "path": r, "line": fn.lineno, "name": (owner + "." if owner else "") + fn.name,
                            "message": "; ".join(bits)})
            for p in params + [None]:
                node = p.annotation if p is not None else fn.returns
                if node is not None and any(isinstance(x, ast.Name) and x.id == "Any" or isinstance(x, ast.Attribute) and x.attr == "Any"
                                            for x in ast.walk(node)):
                    out.append({"rule": "any-type", "path": r, "line": fn.lineno, "name": fn.name,
                                "message": f"`Any` in {'parameter ' + p.arg if p is not None else 'return type'} switches checking off"})
            prims = [p.arg for p in params if ann(p.annotation) in PRIMS]
            if len(prims) >= 3 and len({ann(p.annotation) for p in params if p.arg in prims}) == 1:
                out.append({"rule": "primitive-obsession", "path": r, "line": fn.lineno, "name": fn.name,
                            "message": f"{len(prims)} parameters of the same primitive ({', '.join(prims)}); "
                                       "easy to swap by mistake. Would named types help?"})
    cov = {"public_functions": total, "fully_annotated": typed}
    return sorted(out, key=lambda x: (x["rule"], x["path"], x["line"])), cov


def analyse_states(files: list[Path], root: Path, max_flags: int, max_optional: int) -> list[dict[str, Any]]:
    out = []
    for f in files:
        tree = parse(f)
        if tree is None:
            continue
        for c in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
            fields = [s for s in c.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)]
            flags = [s.target.id for s in fields if ann(s.annotation) == "bool"]
            opts = [s.target.id for s in fields if "Optional" in ann(s.annotation) or "| None" in ann(s.annotation)
                    or "None |" in ann(s.annotation)]
            if len(flags) >= max_flags:
                out.append({"rule": "boolean-flags", "path": rel(f, root), "line": c.lineno, "name": c.name,
                            "message": f"{len(flags)} boolean fields ({', '.join(flags)}) allow {2 ** len(flags)} combinations; "
                                       "are all of them valid? A union of states may fit better"})
            if len(opts) >= max_optional:
                out.append({"rule": "optional-cluster", "path": rel(f, root), "line": c.lineno, "name": c.name,
                            "message": f"{len(opts)} Optional fields ({', '.join(opts)}); which combinations of None are legal? "
                                       "Distinct types per state can rule out the rest"})
    return sorted(out, key=lambda x: (x["rule"], x["path"], x["line"]))


def render(rows: list[dict[str, Any]], title: str, top: int, extra: str = "") -> str:
    head = f"{title}: {len(rows)} review candidate(s) (guidelines, not failures)" if rows else f"{title}: no review candidates found."
    lines = [head] + ([extra] if extra else [])
    if rows:
        lines.append("")
        lines += [f"[{r['rule']}] {r['path']}:{r['line']} {r['name']} — {r['message']}" for r in rows[:top]]
        if len(rows) > top:
            lines.append(f"... {len(rows) - top} more (raise --top or use --json)")
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Wlaschin {kind} report ({stamp})\n\n```\n{body}```\n", encoding="utf-8")
    return out


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PM Best Practices: Scott Wlaschin (error handling, types, states)")
    p.add_argument("--vault", default=None)
    p.add_argument("--dry-run", action="store_true", default=True)
    p.add_argument("--apply", action="store_true", help="Save a report in the vault")
    p.add_argument("--test", action="store_true")
    sub = p.add_subparsers(dest="command")
    for name in ("errors", "types", "states"):
        s = sub.add_parser(name)
        s.add_argument("--path", required=True)
        s.add_argument("--include-tests", action="store_true")
        s.add_argument("--top", type=int, default=20)
        s.add_argument("--json", action="store_true")
        if name == "states":
            s.add_argument("--max-flags", type=int, default=3)
            s.add_argument("--max-optional", type=int, default=3)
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
    print("PM Best Practices: wlaschin — Self-Test Suite")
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

    tmp = Path(tempfile.mkdtemp(prefix="wlaschin_test_"))

    def tree(files: dict[str, str]) -> Path:
        d = Path(tempfile.mkdtemp(dir=tmp))
        for n, s in files.items():
            (d / n).parent.mkdir(parents=True, exist_ok=True)
            (d / n).write_text(s)
        return d

    def err(src: str):
        d = tree({"m.py": src})
        return {(r["rule"], r["name"]) for r in analyse_errors(collect(d, False), d)}

    try:
        def t_bare_swallowed_none():
            got = err("def f():\n    try:\n        x()\n    except:\n        pass\n"
                      "def g():\n    try:\n        x()\n    except ValueError:\n        return None\n"
                      "def h():\n    try:\n        x()\n    except KeyError:\n        log()\n"
                      "def k() -> int | None:\n    try:\n        return x()\n    except StopIteration:\n        return None\n"
                      "def m():\n    try:\n        x()\n    except KeyError:\n        pass\n"
                      "def n():\n    try:\n        x()\n    except Exception:\n        pass\n")
            assert ("bare-except", "except:") in got and ("swallowed-exception", "except:") in got, got
            assert ("error-as-none", "ValueError") in got, got
            assert not any(n == "KeyError" and r != "swallowed-specific" for r, n in got), "a handler that logs is not flagged"
            assert ("swallowed-specific", "KeyError") in got and ("swallowed-exception", "Exception") in got, got
            assert ("error-as-none", "StopIteration") not in got, "declared `| None` return is the honest Option pattern"

        def t_docstring_only_handler_still_swallowed():
            assert ("swallowed-specific", "OSError") in err('def f():\n    try:\n        x()\n    except OSError:\n        """ignored"""\n        pass\n')

        def t_mixed_return():
            got = err("def a(x):\n    if x:\n        return 1\n    return None\n"
                      "def b(x) -> int | None:\n    if x:\n        return 1\n    return None\n"
                      "def c(x) -> Optional[int]:\n    if x:\n        return 1\n    return\n"
                      "def d(x):\n    if x:\n        return 1\n    return 2\n"
                      "def e(x):\n    return\n"
                      "def g(x):\n    def inner():\n        return None\n    return 1\n"
                      "def gen(x):\n    yield 1\n    return None\n")
            assert {n for r, n in got if r == "mixed-return"} == {"a"}, got

        def t_generic_raise():
            got = err("def f():\n    raise Exception('x')\ndef g():\n    raise ValueError('x')\ndef h():\n    raise BaseException\n")
            assert {n for r, n in got if r == "generic-raise"} == {"Exception", "BaseException"}, got

        def t_types():
            d = tree({"m.py": "def a(x, y): pass\n"
                              "def b(x: int) -> int: return x\n"
                              "def _private(x): pass\n"
                              "class K:\n    def m(self, v): pass\n    def ok(self, v: int) -> int: return v\n"
                              "class _Hidden:\n    def m(self, v): pass\n"
                              "def c(x: Any) -> Any: pass\n"
                              "def e(a: str, b: str, c: str) -> None: pass\n"
                              "def f(a: str, b: int, c: str) -> None: pass\n"})
            rows, cov = analyse_types(collect(d, False), d)
            names = {(r["rule"], r["name"]) for r in rows}
            assert ("untyped-public", "a") in names and ("untyped-public", "K.m") in names, names
            assert not any(n in {"_private", "_Hidden.m", "b", "K.ok"} for _, n in names), names
            assert ("any-type", "c") in names and ("primitive-obsession", "e") in names, names
            assert ("primitive-obsession", "f") not in names, "mixed primitives are not flagged"
            assert cov == {"public_functions": 7, "fully_annotated": 5}, cov  # a and K.m are the two untyped

        def t_states():
            d = tree({"m.py": "from dataclasses import dataclass\n@dataclass\nclass Order:\n    paid: bool\n    shipped: bool\n"
                              "    cancelled: bool\n    note: str\n"
                              "@dataclass\nclass Contact:\n    email: str | None\n    phone: Optional[str]\n    post: Optional[str]\n"
                              "class Fine:\n    a: bool\n    b: bool\n    c: int | None\n"})
            rows = analyse_states(collect(d, False), d, 3, 3)
            assert {(r["rule"], r["name"]) for r in rows} == {("boolean-flags", "Order"), ("optional-cluster", "Contact")}, rows
            assert "8 combinations" in [r for r in rows if r["name"] == "Order"][0]["message"]
            assert "Fine" in {r["name"] for r in analyse_states(collect(d, False), d, 2, 3)}, "threshold is configurable"
            assert "Fine" not in {r["name"] for r in rows}

        def t_tests_and_syntax():
            d = tree({"tests/test_x.py": "def f():\n    except_:\n", "bad.py": "def (:\n",
                      "ok.py": "def f():\n    try:\n        x()\n    except:\n        pass\n"})
            rows = analyse_errors(collect(d, False), d)
            assert {r["path"] for r in rows} == {"ok.py"}, rows

        def t_cli():
            import subprocess
            d = tree({"m.py": "def f(x):\n    try:\n        y()\n    except:\n        pass\n"})
            v = tmp / "vault"
            v.mkdir(exist_ok=True)
            for sub in ("errors", "types", "states"):
                r = subprocess.run([sys.executable, __file__, "--vault", str(v), sub, "--path", str(d), "--json"],
                                   capture_output=True, text=True)
                assert r.returncode == 0, r.stderr
                json.loads(r.stdout)
            r = subprocess.run([sys.executable, __file__, "--vault", str(v), "--apply", "errors", "--path", str(d)],
                               capture_output=True, text=True)
            assert r.returncode == 0 and list((_skill_dir(v) / "reports").glob("*.md")), r.stdout + r.stderr

        def t_self():
            assert isinstance(analyse_errors([Path(__file__)], Path(__file__).parent), list)

        check("errors: bare except, swallowed, error-as-None (logging handler not flagged)", t_bare_swallowed_none)
        check("errors: docstring-only handler still counts as swallowed", t_docstring_only_handler_still_swallowed)
        check("errors: mixed-return honours Optional/None annotations, nested defs, generators", t_mixed_return)
        check("errors: generic raise", t_generic_raise)
        check("types: public-only, privates skipped, Any, primitive obsession, coverage counts", t_types)
        check("states: boolean-flag and Optional clusters", t_states)
        check("tests skipped, syntax errors tolerated", t_tests_and_syntax)
        check("CLI: --json pure for all three; --apply writes report", t_cli)
        check("analyses its own source", t_self)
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
        print("No command specified. Use: errors, types, states, adr, stats, or --test.")
        return 1
    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1
    if args.command in {"errors", "types", "states"}:
        root = Path(args.path).expanduser()
        if not root.exists():
            print(f"Error: path not found: {root}")
            return 1
        files = collect(root, args.include_tests)
        extra = ""
        if args.command == "errors":
            rows = analyse_errors(files, root)
        elif args.command == "types":
            rows, cov = analyse_types(files, root)
            pct = 100 * cov["fully_annotated"] // cov["public_functions"] if cov["public_functions"] else 0
            extra = f"Public functions fully annotated: {cov['fully_annotated']}/{cov['public_functions']} ({pct}%)"
        else:
            rows = analyse_states(files, root, args.max_flags, args.max_optional)
        title = f"{args.command} ({len(files)} files)"
        if args.json:
            print(json.dumps(rows, indent=2))
        else:
            print(render(rows, title, args.top, extra), end="")
        note = sys.stderr if args.json else sys.stdout
        if args.apply:
            print(f"report written: {write_report(vault, args.command, render(rows, title, 10**6, extra))}", file=note)
        else:
            print("(dry-run: nothing written; add --apply to save a report in the vault)", file=note)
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
