#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Mark Seemann Skill.

Discussion #40, Seemann row (Tom's description: "quantitative cognitive-load and DI composition
guardrails"). Python `ast` analyser, read-only.

  cognitive   per function: cyclomatic complexity > 7, length > 24 lines, lines wider than 80 columns
              (the "80/24 card" and "hex nut" limits from Seemann's "Code That Fits in Your Head")
  di          dependency-injection smells from his "Dependency Injection" book:
                constructor-over-injection   __init__ takes more than 4 injected parameters
                service-locator              calls like locator.resolve(...), container.get(...),
                                             get_service(...), inside non-entry-point code
                control-freak                __init__ builds `self.x = ProjectClass(...)` itself
                                             instead of receiving it
  adr, stats

Findings are review CANDIDATES, never verdicts; the exit code is 0.

HONEST LIMITS
  * The numbers (7, 24, 80, 4 injected parameters) are Seemann's rules of thumb as I recall them, not
    laws and not verified against the books here; they are flags at the top of this file (--max-*).
  * Complexity is a McCabe-style count (1 + branches + boolean operands). Tools disagree by a few points.
  * Whether code is "readable" or a dependency is "volatile" is judgement. Control-freak only fires for
    classes DEFINED in the analysed tree, and cannot tell a volatile dependency from a plain value object.
  * Service-locator is a NAME heuristic: it will miss a locator called something else and may flag an
    unrelated `.get()` on a receiver named `container`. Entry points (main, __main__ blocks, files named
    main/cli/app/composition*) are exempt because composing there is the intended design.
  * Python has no constructor-injection convention enforced by a container; "injected" means a
    non-self, non-*args/**kwargs parameter without a primitive-typed annotation or literal default.
  * Not checkable: whether the Composition Root is really the only place composing, lifetime
    management, whether a decomposition is good, or whether the code is actually easy to understand.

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

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_seemann"
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "build", "dist", ".tox"}
PRIMITIVES = {"int", "str", "float", "bool", "bytes", "None", "Path"}
LOCATOR_RECEIVERS = {"locator", "container", "service_locator", "services", "registry", "injector", "provider", "kernel"}
LOCATOR_METHODS = {"resolve", "get_service", "get_instance", "locate", "get", "get_required_service", "create_instance"}
UNAMBIGUOUS_METHODS = {"resolve", "get_service", "get_instance", "locate", "get_required_service", "create_instance"}
ENTRY_FILES = ("main", "cli", "app", "__main__", "wsgi", "asgi", "manage", "conftest")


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


def parse(path: Path) -> tuple[ast.Module | None, str]:
    try:
        src = path.read_text(encoding="utf-8")
        return ast.parse(src), src
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
        return None, ""


def cyclomatic(fn: ast.AST) -> int:
    """McCabe-style, counting this function only (nested defs/classes excluded)."""
    n = 1
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.match_case)):
            n += 1
        elif isinstance(node, ast.BoolOp):
            n += len(node.values) - 1
        elif isinstance(node, ast.comprehension):
            n += 1 + len(node.ifs)
        stack.extend(ast.iter_child_nodes(node))
    return n


def functions(tree: ast.Module):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node


def body_lines(fn: ast.AST) -> int:
    """Lines from `def` to the last statement, excluding a leading docstring's extra lines? No: raw span."""
    return (getattr(fn, "end_lineno", fn.lineno) or fn.lineno) - fn.lineno + 1


def analyse_cognitive(files: list[Path], root: Path, max_cc: int, max_lines: int, max_width: int) -> list[dict[str, Any]]:
    out = []
    for f in files:
        tree, src = parse(f)
        if tree is None:
            continue
        lines = src.splitlines()
        rel = f.relative_to(root).as_posix() if root.is_dir() else f.name
        for fn in functions(tree):
            cc, n = cyclomatic(fn), body_lines(fn)
            wide = sum(1 for i in range(fn.lineno - 1, min(fn.end_lineno or fn.lineno, len(lines)))
                       if len(lines[i].expandtabs(4)) > max_width)
            reasons = []
            if cc > max_cc:
                reasons.append(f"cyclomatic complexity {cc} (limit {max_cc})")
            if n > max_lines:
                reasons.append(f"{n} lines (limit {max_lines})")
            if wide:
                reasons.append(f"{wide} line(s) wider than {max_width}")
            if reasons:
                out.append({"rule": "cognitive-load", "path": rel, "line": fn.lineno, "name": fn.name,
                            "complexity": cc, "lines": n, "wide_lines": wide, "reasons": reasons,
                            "over": max(cc - max_cc, 0) + max(n - max_lines, 0) + wide})
    return sorted(out, key=lambda r: (-r["over"], r["path"], r["line"]))


def project_classes(files: list[Path]) -> set[str]:
    names: set[str] = set()
    for f in files:
        tree, _ = parse(f)
        if tree:
            names |= {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
    return names


def _ann_name(ann: ast.AST | None) -> str:
    if ann is None:
        return ""
    if isinstance(ann, ast.Constant) and isinstance(ann.value, str):
        return ann.value.split("[")[0].split(".")[-1]
    if isinstance(ann, ast.Name):
        return ann.id
    if isinstance(ann, ast.Attribute):
        return ann.attr
    if isinstance(ann, ast.Subscript):
        return _ann_name(ann.value)
    return ""


def injected_params(init: ast.FunctionDef) -> list[str]:
    a = init.args
    pos = a.posonlyargs + a.args + a.kwonlyargs
    defaults = {id(x): d for x, d in zip(reversed(a.posonlyargs + a.args), reversed(a.defaults))}
    defaults.update({id(x): d for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None})
    out = []
    for p in pos:
        if p.arg in ("self", "cls"):
            continue
        d = defaults.get(id(p))
        if _ann_name(p.annotation) in PRIMITIVES or (isinstance(d, ast.Constant) and not isinstance(d.value, type(None))):
            continue
        out.append(p.arg)
    return out


def is_entry(rel: str) -> bool:
    stem = Path(rel).stem
    return stem in ENTRY_FILES or stem.startswith("composition") or stem.endswith("_cli")


def foreign_imports(tree: ast.Module, pkg: str) -> set[str]:
    """Names this file imports from outside the analysed package (stdlib / third party)."""
    out: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.level == 0 and n.module and n.module.split(".")[0] != pkg:
            out |= {(a.asname or a.name) for a in n.names}
    return out


def analyse_di(files: list[Path], root: Path, max_inject: int) -> list[dict[str, Any]]:
    classes = project_classes(files)
    pkg = root.name if root.is_dir() else ""
    out = []
    for f in files:
        tree, _ = parse(f)
        if tree is None:
            continue
        foreign = foreign_imports(tree, pkg)
        rel = f.relative_to(root).as_posix() if root.is_dir() else f.name
        entry = is_entry(rel)
        for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
            for init in (n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "__init__"):
                inj = injected_params(init)
                if len(inj) > max_inject:
                    out.append({"rule": "constructor-over-injection", "path": rel, "line": init.lineno,
                                "name": cls.name, "message": f"{len(inj)} injected parameters ({', '.join(inj)}); "
                                f"limit {max_inject}. Often a sign the class does too much (SRP)"})
                if entry:
                    continue
                for st in ast.walk(init):
                    if (isinstance(st, ast.Assign) and isinstance(st.value, ast.Call)
                            and isinstance(st.value.func, ast.Name) and st.value.func.id in classes
                            and st.value.func.id != cls.name and st.value.func.id not in foreign
                            and any(isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self"
                                    for t in st.targets)):
                        out.append({"rule": "control-freak", "path": rel, "line": st.lineno, "name": cls.name,
                                    "message": f"__init__ builds {st.value.func.id}(...) itself instead of receiving it; "
                                    "fine for a plain value, a smell for a volatile dependency"})
        if entry:
            continue
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
            fn = call.func
            if isinstance(fn, ast.Attribute) and fn.attr in LOCATOR_METHODS:
                recv = fn.value.id.lower() if isinstance(fn.value, ast.Name) else (
                    fn.value.attr.lower() if isinstance(fn.value, ast.Attribute) else "")
                if recv in LOCATOR_RECEIVERS and (fn.attr in UNAMBIGUOUS_METHODS or recv != "services"):
                    out.append({"rule": "service-locator", "path": rel, "line": call.lineno, "name": f"{recv}.{fn.attr}",
                                "message": "dependency pulled from a locator/container outside an entry point; "
                                "it hides the dependency from the constructor signature"})
            elif isinstance(fn, ast.Name) and fn.id in {"get_service", "resolve", "get_required_service"}:
                out.append({"rule": "service-locator", "path": rel, "line": call.lineno, "name": fn.id,
                            "message": "dependency resolved by a free function outside an entry point"})
    return sorted(out, key=lambda r: (r["rule"], r["path"], r["line"]))


def render(rows: list[dict[str, Any]], title: str, top: int) -> str:
    if not rows:
        return f"{title}: no review candidates found.\n"
    lines = [f"{title}: {len(rows)} review candidate(s) (guidelines, not failures)", ""]
    for r in rows[:top]:
        if r["rule"] == "cognitive-load":
            lines.append(f"[cognitive-load] {r['path']}:{r['line']} {r['name']} — " + "; ".join(r["reasons"]))
        else:
            lines.append(f"[{r['rule']}] {r['path']}:{r['line']} {r['name']} — {r['message']}")
    if len(rows) > top:
        lines.append(f"... {len(rows) - top} more (raise --top or use --json)")
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Seemann {kind} report ({stamp})\n\n```\n{body}```\n", encoding="utf-8")
    return out


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PM Best Practices: Mark Seemann (cognitive load + DI)")
    p.add_argument("--vault", default=None)
    p.add_argument("--dry-run", action="store_true", default=True)
    p.add_argument("--apply", action="store_true", help="Save a report in the vault")
    p.add_argument("--test", action="store_true")
    sub = p.add_subparsers(dest="command")
    for name in ("cognitive", "di"):
        s = sub.add_parser(name)
        s.add_argument("--path", required=True)
        s.add_argument("--include-tests", action="store_true")
        s.add_argument("--top", type=int, default=20)
        s.add_argument("--json", action="store_true")
        if name == "cognitive":
            s.add_argument("--max-complexity", type=int, default=7)
            s.add_argument("--max-lines", type=int, default=24)
            s.add_argument("--max-width", type=int, default=80)
        else:
            s.add_argument("--max-injected", type=int, default=4)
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
    print("PM Best Practices: seemann — Self-Test Suite")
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

    tmp = Path(tempfile.mkdtemp(prefix="seemann_test_"))

    def tree(files: dict[str, str]) -> Path:
        d = Path(tempfile.mkdtemp(dir=tmp))
        for n, s in files.items():
            (d / n).parent.mkdir(parents=True, exist_ok=True)
            (d / n).write_text(s)
        return d

    def cog(d: Path, **kw):
        return analyse_cognitive(collect(d, False), d, kw.get("cc", 7), kw.get("n", 24), kw.get("w", 80))

    def di(d: Path, m: int = 4):
        return analyse_di(collect(d, False), d, m)

    try:
        def t_cyclomatic():
            fn = ast.parse("def f(a,b):\n  if a and b:\n    for x in a: pass\n  return [y for y in b if y]\n").body[0]
            assert cyclomatic(fn) == 6, cyclomatic(fn)
            nested = ast.parse("def f():\n  def g():\n    if 1: pass\n  return g\n").body[0]
            assert cyclomatic(nested) == 1, "nested function's branches belong to the nested function"

        def t_cognitive():
            branchy = "def hard(x):\n" + "".join(f"    if x == {i}:\n        return {i}\n" for i in range(9)) + "    return 0\n"
            long = "def long():\n" + "    pass\n" * 30
            wide = "def wide():\n    x = '" + "a" * 90 + "'\n    return x\n"
            ok = "def ok():\n    return 1\n"
            d = tree({"m.py": "\n".join([branchy, long, wide, ok])})
            by = {r["name"]: r for r in cog(d)}
            assert set(by) == {"hard", "long", "wide"}, set(by)
            assert any("complexity 10" in x for x in by["hard"]["reasons"]), by["hard"]
            assert any("31 lines" in x for x in by["long"]["reasons"]), by["long"]
            assert by["wide"]["wide_lines"] == 1
            assert cog(d, cc=20, n=100, w=200) == [], "thresholds are configurable"

        def t_over_injection():
            d = tree({"svc.py": "class A:\n    def __init__(self, a, b, c, d, e): pass\n"
                                 "class B:\n    def __init__(self, a, b, c, d): pass\n"
                                 "class C:\n    def __init__(self, a, name: str, n=3, debug=False, c=0, d=1, e=2, f=3): pass\n"})
            names = {r["name"] for r in di(d) if r["rule"] == "constructor-over-injection"}
            assert names == {"A"}, f"B has exactly 4 (ok); C's primitives/literals are config, not injected: {names}"
            opt = tree({"o.py": "class D:\n    def __init__(self, a, b=None, c=None, d=None, e=None): pass\n"})
            assert {r["name"] for r in di(opt)} == {"D"}, "optional (=None) dependencies still count as injected"

        def t_control_freak():
            d = tree({"a.py": "class Repo: pass\nclass Money: pass\n"
                               "class Svc:\n    def __init__(self):\n        self.repo = Repo()\n        self.n = len([])\n"
                               "class Ok:\n    def __init__(self, repo):\n        self.repo = repo\n"})
            rows = [r for r in di(d) if r["rule"] == "control-freak"]
            assert len(rows) == 1 and rows[0]["name"] == "Svc" and "Repo" in rows[0]["message"], rows
            assert not [r for r in di(d) if "len" in r["message"]], "builtins are not project classes"
            clash = tree({"e.py": "from threading import Event\nclass Event2: pass\nclass Outer:\n    class Event: pass\n"
                                  "class Svc:\n    def __init__(self):\n        self.stop = Event()\n"})
            assert not [r for r in di(clash) if r["rule"] == "control-freak"], "imported stdlib Event is not the project's Event"

        def t_service_locator():
            d = tree({"svc.py": "def handle(container):\n    r = container.resolve(Repo)\n    x = container.get('k')\n    return get_service(Repo)\n"
                                 "def other(d):\n    return d.get('k')\n"})
            rows = [r for r in di(d) if r["rule"] == "service-locator"]
            assert {r["name"] for r in rows} == {"container.resolve", "container.get", "get_service"}, rows
            assert not any(r["line"] == 6 for r in rows), "plain dict.get is not flagged"

        def t_entry_exempt():
            body = "class Repo: pass\nclass S:\n    def __init__(self):\n        self.r = Repo()\ndef go(container):\n    return container.resolve(S)\n"
            d = tree({"main.py": body, "composition_root.py": body, "lib.py": body})
            paths = {r["path"] for r in di(d) if r["rule"] in {"control-freak", "service-locator"}}
            assert paths == {"lib.py"}, f"composition roots may compose: {paths}"

        def t_tests_skipped():
            d = tree({"tests/test_x.py": "def f():\n" + "    pass\n" * 40, "real.py": "def g(): pass\n"})
            assert cog(d) == []
            assert analyse_cognitive(collect(d, True), d, 7, 24, 80), "--include-tests opts back in"

        def t_syntax_error_tolerated():
            d = tree({"bad.py": "def (:\n", "ok.py": "def f(): pass\n"})
            assert cog(d) == [] and di(d) == []

        def t_cli_json_pure():
            import subprocess
            d = tree({"m.py": "def long():\n" + "    pass\n" * 30})
            v = tmp / "vault"
            v.mkdir(exist_ok=True)
            for sub in ("cognitive", "di"):
                r = subprocess.run([sys.executable, __file__, "--vault", str(v), sub, "--path", str(d), "--json"],
                                   capture_output=True, text=True)
                assert r.returncode == 0, r.stderr
                json.loads(r.stdout)
            r = subprocess.run([sys.executable, __file__, "--vault", str(v), "--apply", "cognitive", "--path", str(d)],
                               capture_output=True, text=True)
            assert r.returncode == 0 and list((_skill_dir(v) / "reports").glob("*.md")), r.stdout + r.stderr

        def t_self_analysis():
            rows = analyse_cognitive([Path(__file__)], Path(__file__).parent, 7, 24, 80)
            assert isinstance(rows, list)

        check("cyclomatic: counts decisions, excludes nested functions", t_cyclomatic)
        check("cognitive: complexity, length, width flagged; thresholds configurable", t_cognitive)
        check("DI: constructor over-injection (primitives/config not counted)", t_over_injection)
        check("DI: control freak flags project classes only", t_control_freak)
        check("DI: service locator by name, not plain dict.get", t_service_locator)
        check("DI: entry points and composition roots exempt", t_entry_exempt)
        check("tests skipped by default; --include-tests opts in", t_tests_skipped)
        check("syntax errors tolerated", t_syntax_error_tolerated)
        check("CLI: --json stdout pure; --apply writes report", t_cli_json_pure)
        check("analyses its own source", t_self_analysis)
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
        print("No command specified. Use: cognitive, di, adr, stats, or --test.")
        return 1
    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1
    if args.command in {"cognitive", "di"}:
        root = Path(args.path).expanduser()
        if not root.exists():
            print(f"Error: path not found: {root}")
            return 1
        files = collect(root, args.include_tests)
        if args.command == "cognitive":
            rows = analyse_cognitive(files, root, args.max_complexity, args.max_lines, args.max_width)
            title = f"Cognitive load ({len(files)} files)"
        else:
            rows = analyse_di(files, root, args.max_injected)
            title = f"DI composition ({len(files)} files)"
        body = json.dumps(rows, indent=2) + "\n" if args.json else render(rows, title, args.top)
        print(body, end="")
        note = sys.stderr if args.json else sys.stdout
        if args.apply:
            print(f"report written: {write_report(vault, args.command, render(rows, title, 10**6))}", file=note)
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
