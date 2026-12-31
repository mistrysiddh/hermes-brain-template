#!/usr/bin/env python3
"""
Hermes Brain — PM Best Practices: Arlo Belshee Skill.

Discussion #40, Belshee row (Tom's description: "zero-test AST micro-refactoring and progressive naming").
Python `ast` analyser. DETECT AND PROPOSE ONLY: this tool NEVER modifies source files.

  names        naming-quality candidates (his "Naming as a Process" starts from "missing / nonsense"
               and climbs toward honest, complete, intention-revealing names):
                 placeholder-name   data, info, tmp, foo, obj, ...
                 generic-name       Manager / Helper / Util / Utils / Misc / Common / Processor in a class
                                    or function name; utils/helpers/common/misc module names
                 short-name         single lowercase letter for a parameter or local (loop/comprehension/
                                    lambda targets and `_` are exempt)
                 numbered-name      foo2 when foo also exists in the same file
                 misleading-name    is_/has_ that returns no value or is annotated non-bool;
                                    get_ that never returns a value
                 compound-name      `_and_` / `_or_` in a function name (maybe two jobs)
  proposals    micro-refactoring CANDIDATES, never applied:
                 extract-method     long function with several explanatory comments (each is a name
                                    waiting to be extracted)
                 inline-variable    `x = expr` immediately followed by `return x`, x used nowhere else
  rename-plan  for --old NAME --new NAME: every AST site a rename would touch, text-only mentions an AST
               rename would miss (strings, comments, docs), and name collisions. Lists, never edits.
  commits      lint a git history against Arlo's Commit Notation (risk symbol + intention letter, e.g.
               `^ r Extract method`): adoption, risk and intention mix, per-author adoption, and
               commits that break the format or two mechanical rules. READ-ONLY git (log, rev-parse).
  adr, stats

Findings are review CANDIDATES, never verdicts; the exit code is 0 (invalid arguments exit 1).

HONEST LIMITS
  * "Zero-test" refactoring means making changes safe without a test suite. THIS TOOL DOES NOT PROVE
    ANY CHANGE SAFE and therefore never makes one. rename-plan is a checklist, not a refactoring engine.
  * Attribute names cannot be resolved to a class without type inference: `x.get` may be a different
    `get`. rename-plan reports attribute sites separately for exactly that reason.
  * Whether a name is GOOD is judgement. The word lists are English and my choice; a domain may
    legitimately have a `Manager`. Belshee's seven-step naming ladder itself is not mechanically checkable.
  * Dynamic access (getattr, strings, serialisation keys, reflection) is invisible to rename-plan except
    as text-only mentions.
  * Python only; no cross-file import resolution.
  * `commits` checks FORMAT and two mechanical rules. It cannot check the RISK CLAIM ITSELF: whether
    the tests were actually run, whether a refactoring was tool-driven, or whether a commit holds
    only one behaviour change. A `.` or `^` is the author's attestation; this tool does not audit it.
  * The notation has house variants. Supported: `core` (. ^ ! @ with F B R D), `approvals` (. - ! @
    with t and e added) and `samman` (. - ! @ with e added). The Quatico encoding (r / R: / R!! / R**)
    is NOT supported. `--variant auto` guesses from the history and, because real repos mix variants, then accepts both
    `^` and `-` as validated and both letter sets; pass --variant for a strict check.
  * Rules checked: a validated (`^`, or `-` in samman) Feature/Bugfix should change at most --max-lines
    lines (default 8, tests included; counted per file as max(added, deleted), because a modified
    line is one changed line); `.` on a Feature/Bugfix is only valid for developer-only behaviour, so it
    is listed for a human to confirm; a documentation commit that touches source files is listed (it
    may be docstring-only). UPPER vs lower case is team-defined and is not checked.
  * Merge commits are skipped; Revert / fixup! / squash! / amend! subjects are exempt.

Multi-harness compliant: --vault, --dry-run default, --apply, stdlib-only, --test.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import keyword
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_belshee"
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "build", "dist", ".tox"}
PLACEHOLDERS = {"data", "info", "tmp", "temp", "foo", "bar", "baz", "stuff", "thing", "things", "obj", "var",
                "ret", "retval", "blah", "dummy", "misc"}
GENERIC_PARTS = {"manager", "helper", "helpers", "util", "utils", "utility", "misc", "common", "processor"}
GENERIC_MODULES = {"utils", "util", "helpers", "helper", "common", "misc", "stuff"}
IGNORED_COMMENT = re.compile(r"#\s*(noqa|type:|pragma|pylint|fmt:|todo|fixme|mypy|ruff|isort|!|-\*-)", re.I)
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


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
        if not include_tests and (("tests" in parts) or ("test" in parts) or f.stem in {"tests", "test", "conftest"}
                                  or f.name.startswith("test_") or f.name.endswith("_test.py")):
            continue
        out.append(f)
    return out


def parse(path: Path) -> tuple[ast.Module | None, str]:
    try:
        src = path.read_text(encoding="utf-8")
        return ast.parse(src), src
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
        return None, ""


def rel(f: Path, root: Path) -> str:
    return f.relative_to(root).as_posix() if root.is_dir() else f.name


def words(name: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return [w.lower() for w in spaced.split("_") if w]


def _own(fn: ast.AST):
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        yield n
        stack.extend(ast.iter_child_nodes(n))


def _is_stub(fn: ast.AST) -> bool:
    body = [s for s in fn.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    return not body or all(isinstance(s, (ast.Pass, ast.Raise)) or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
                           for s in body)


def returns_value(fn: ast.AST) -> bool:
    return any(isinstance(n, ast.Return) and n.value is not None and not (isinstance(n.value, ast.Constant) and n.value.value is None)
               for n in _own(fn)) or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in _own(fn))


def analyse_names(files: list[Path], root: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in files:
        tree, _ = parse(f)
        if tree is None:
            continue
        r = rel(f, root)

        def add(rule: str, line: int, name: str, msg: str) -> None:
            out.append({"rule": rule, "path": r, "line": line, "name": name, "message": msg})

        if f.stem in GENERIC_MODULES:
            add("generic-name", 1, f.stem, "module name says nothing about what it contains; what is it really for?")
        all_names: set[str] = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                all_names.add(n.name)
            elif isinstance(n, ast.Name):
                all_names.add(n.id)
            elif isinstance(n, ast.arg):
                all_names.add(n.arg)
        reported_numbered: set[tuple[str, int]] = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if GENERIC_PARTS & set(words(n.name)):
                    add("generic-name", n.lineno, n.name, "generic word in the name; what does it actually do, in domain terms?")
                if isinstance(n, ast.ClassDef):
                    continue
                if "and" in words(n.name)[1:-1] or "or" in words(n.name)[1:-1]:
                    add("compound-name", n.lineno, n.name, "name joins two actions; two responsibilities, or an honest complete name?")
                first = words(n.name)[0] if words(n.name) else ""
                ann = ast.unparse(n.returns) if n.returns is not None else ""
                if first in {"is", "has"} and not n.name.startswith("__"):
                    if (ann and "bool" not in ann) or (not ann and not returns_value(n) and not _is_stub(n)):
                        add("misleading-name", n.lineno, n.name, f"`{first}_` suggests a yes/no answer but "
                            + ("the return type is " + ann if ann and "bool" not in ann else "it returns no value"))
                elif first == "get" and not _is_stub(n) and not returns_value(n):
                    add("misleading-name", n.lineno, n.name, "`get_` suggests it returns something, but it never returns a value")
                params = [p for p in n.args.posonlyargs + n.args.args + n.args.kwonlyargs]
                for p in params:
                    if p.arg not in ("self", "cls", "_"):
                        _check_var(p.arg, p.lineno, add)
                for st in _own(n):
                    if isinstance(st, ast.Name) and isinstance(st.ctx, ast.Store):
                        if _in_loop_target(n, st):
                            continue
                        _check_var(st.id, st.lineno, add)
            if isinstance(n, (ast.Name, ast.arg, ast.FunctionDef, ast.AsyncFunctionDef)):
                nm = n.id if isinstance(n, ast.Name) else (n.arg if isinstance(n, ast.arg) else n.name)
                m = re.fullmatch(r"([A-Za-z_][A-Za-z_]*[A-Za-z])(\d{1,2})", nm)
                if m and m.group(1) in all_names and len(m.group(1)) >= 3 and (nm, n.lineno) not in reported_numbered:
                    reported_numbered.add((nm, n.lineno))
                    add("numbered-name", n.lineno, nm, f"`{m.group(1)}` also exists in this file; what distinguishes `{nm}` from it?")
    seen: dict[tuple, dict[str, Any]] = {}
    for x in out:
        once = x["rule"] in {"placeholder-name", "short-name", "numbered-name"}
        k = (x["rule"], x["path"], x["name"]) if once else (x["rule"], x["path"], x["line"], x["name"])
        if k in seen:
            seen[k]["uses"] = seen[k].get("uses", 1) + 1
        else:
            seen[k] = dict(x)
    uniq = []
    for x in seen.values():
        if x.get("uses", 1) > 1:
            x["message"] += f" (used on {x['uses']} lines; first shown)"
        uniq.append(x)
    return sorted(uniq, key=lambda x: (x["rule"], x["path"], x["line"]))


def _check_var(name: str, line: int, add) -> None:
    if name in PLACEHOLDERS:
        add("placeholder-name", line, name, "placeholder; what is it, specifically?")
    elif len(name) == 1 and name.islower():
        add("short-name", line, name, "single-letter name outside a loop/comprehension/lambda")


def _in_loop_target(fn: ast.AST, name_node: ast.Name) -> bool:
    for n in _own(fn):
        if isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)):
            if any(x is name_node for x in ast.walk(n.target)):
                return True
        if isinstance(n, (ast.With, ast.AsyncWith)):
            for item in n.items:
                if item.optional_vars is not None and any(x is name_node for x in ast.walk(item.optional_vars)):
                    return True
        if isinstance(n, ast.ExceptHandler) and n.name == name_node.id:
            return True
    return False


def analyse_proposals(files: list[Path], root: Path, min_lines: int, min_comments: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in files:
        tree, src = parse(f)
        if tree is None:
            continue
        lines = src.splitlines()
        r = rel(f, root)
        for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            end = fn.end_lineno or fn.lineno
            size = end - fn.lineno + 1
            if size >= min_lines:
                body_start = fn.body[0].lineno if fn.body else fn.lineno
                cm = [(i + 1, lines[i].strip()) for i in range(body_start - 1, min(end, len(lines)))
                      if lines[i].strip().startswith("#") and not IGNORED_COMMENT.match(lines[i].strip())]
                cm = [c for c in cm if len(c[1].lstrip("# ")) >= 8]
                if len(cm) >= min_comments:
                    out.append({"rule": "extract-method", "path": r, "line": fn.lineno, "name": fn.name,
                                "message": f"{len(cm)} explanatory comments in a {size}-line function; each block may want to be a "
                                           f"named function. First: line {cm[0][0]} “{cm[0][1][:60]}”"})
            body = fn.body
            for a, b in zip(body, body[1:]):
                if (isinstance(a, ast.Assign) and len(a.targets) == 1 and isinstance(a.targets[0], ast.Name)
                        and isinstance(b, ast.Return) and isinstance(b.value, ast.Name) and b.value.id == a.targets[0].id):
                    nm = a.targets[0].id
                    uses = sum(1 for n in _own(fn) if isinstance(n, ast.Name) and n.id == nm)
                    if uses == 2:  # one store + the return
                        out.append({"rule": "inline-variable", "path": r, "line": a.lineno, "name": nm,
                                    "message": f"`{nm} = ...` immediately returned; return the expression directly, "
                                               "unless the name explains something"})
    return sorted(out, key=lambda x: (x["rule"], x["path"], x["line"]))


def rename_plan(files: list[Path], root: Path, old: str, new: str) -> dict[str, Any]:
    if not IDENT.match(old) or not IDENT.match(new) or keyword.iskeyword(new):
        return {"error": f"--old/--new must be valid identifiers and --new must not be a keyword (got {old!r} -> {new!r})"}
    if old == new:
        return {"error": "--old and --new are identical"}
    wb = re.compile(rf"\b{re.escape(old)}\b")
    sites: list[dict[str, Any]] = []
    attrs: list[dict[str, Any]] = []
    text_only: list[dict[str, Any]] = []
    collisions: list[dict[str, Any]] = []
    for f in files:
        tree, src = parse(f)
        if tree is None:
            continue
        r = rel(f, root)
        site_lines: set[int] = set()
        for n in ast.walk(tree):
            kind = None
            if isinstance(n, ast.Name) and n.id == old:
                kind = "name"
            elif isinstance(n, ast.arg) and n.arg == old:
                kind = "parameter"
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == old:
                kind = "function"
            elif isinstance(n, ast.ClassDef) and n.name == old:
                kind = "class"
            elif isinstance(n, ast.keyword) and n.arg == old:
                kind = "keyword-argument"
            elif isinstance(n, ast.alias) and (n.name == old or n.asname == old):
                kind = "import"
            elif isinstance(n, (ast.Global, ast.Nonlocal)) and old in n.names:
                kind = "global/nonlocal"
            elif isinstance(n, ast.Attribute) and n.attr == old:
                attrs.append({"path": r, "line": n.lineno, "kind": "attribute"})
                site_lines.add(n.lineno)
                continue
            if kind:
                ln = getattr(n, "lineno", 0)
                sites.append({"path": r, "line": ln, "kind": kind})
                site_lines.add(ln)
        for i, line in enumerate(src.splitlines(), 1):
            if i not in site_lines and wb.search(line):
                text_only.append({"path": r, "line": i, "text": line.strip()[:90]})
        ids = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)} \
            | {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))} \
            | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        if new in ids:
            collisions.append({"path": r, "message": f"`{new}` already exists in this file"})
    return {"old": old, "new": new, "sites": sites, "attribute_sites": attrs, "text_only_mentions": text_only,
            "collisions": collisions, "files_scanned": len(files)}


# ── commits: Arlo's Commit Notation linter (read-only git) ───────────────────
NOTATION = re.compile(r"^([.^!@-])\s?([A-Za-z@])(?=\s|$)\s*(.*)$")
VARIANTS = {  # name -> (risk symbols, intention letters)
    "core": (".^!@", "FBRDfbrd"),
    "approvals": (".-!@", "FBRDfbrdte"),
    "samman": (".-!@", "FBRDfbrdeE"),
}
EXEMPT_PREFIXES = ("Merge ", "Revert ", "fixup!", "squash!", "amend!")
DOC_EXT = {".md", ".rst", ".txt", ".adoc"}
CODE_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".c", ".h", ".cpp", ".cs", ".rb", ".sh",
            ".kt", ".swift", ".php", ".ps1"}
GIT_READ_ONLY = {"log", "rev-parse"}
COMMIT_FMT = "%x1e%H%x1f%an%x1f%s"


def git_ro(repo: Path, *args: str) -> tuple[int, str]:
    """Read-only git helper: refuses anything but log and rev-parse."""
    assert args[0] in GIT_READ_ONLY, f"refusing non-read-only git command: {args[0]}"
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)
    return r.returncode, (r.stdout if r.returncode == 0 else r.stderr.strip())


def parse_log(text: str) -> list[dict[str, Any]]:
    commits = []
    for block in text.split("\x1e"):
        block = block.strip("\n")
        if not block:
            continue
        head, _, rest = block.partition("\n")
        sha, author, subject = (head.split("\x1f") + ["", ""])[:3]
        files = []
        for line in rest.splitlines():
            parts = line.split("\t")
            if len(parts) == 3:  # binary files show "-" for both counts: counted as 0
                files.append((parts[2], int(parts[0]) if parts[0].isdigit() else 0, int(parts[1]) if parts[1].isdigit() else 0))
        commits.append({"sha": sha[:8], "author": author, "subject": subject, "files": files,
                        "lines": sum(max(a, d) for _, a, d in files)})
    return commits


def parse_subject(subject: str) -> tuple[str, str, str] | None:
    m = NOTATION.match(subject)
    return (m.group(1), m.group(2), m.group(3)) if m else None


def detect_variant(commits: list[dict[str, Any]]) -> tuple[str, str]:
    pairs = [p[:2] for c in commits if (p := parse_subject(c["subject"]))]
    if not pairs:
        return "core", "no commit uses the notation; assuming the core spec"
    risks, letters = {r for r, _ in pairs}, {x for _, x in pairs}
    if letters & {"t", "T"}:
        return "approvals", "a test-only letter (t) is in use, which only the approvals variant has"
    if "-" in risks or letters & {"e", "E"}:
        return "samman", ("'-' for validated and/or an environment letter (e) are in use; this could also be the "
                          "approvals variant, so pass --variant if it matters")
    return "core", "only . ^ ! @ with F B R D are in use"


def lint_commits(commits: list[dict[str, Any]], variant: str, max_lines: int, lenient: bool = False) -> dict[str, Any]:
    risks, letters = VARIANTS[variant]
    if lenient:  # real repos often mix the house variants: accept the union and report the mix instead
        risks, letters = ".^-!@", "FBRDfbrdteE"
    findings: list[dict[str, Any]] = []
    by_risk: dict[str, int] = {}
    by_letter: dict[str, int] = {}
    authors: dict[str, list[int]] = {}
    exempt = conforming = uncategorised = 0
    for c in commits:
        subj, add_to = c["subject"], None

        def add(rule: str, msg: str) -> None:
            findings.append({"rule": rule, "sha": c["sha"], "author": c["author"], "subject": subj[:80], "message": msg})

        if subj.startswith(EXEMPT_PREFIXES):
            exempt += 1
            continue
        a = authors.setdefault(c["author"], [0, 0])
        a[0] += 1
        p = parse_subject(subj)
        if not p:
            add("no-notation", "subject does not start with '<risk> <intention>' (for example '^ r Extract method')")
            continue
        risk, letter, phrase = p
        ok = True
        if risk not in risks:
            add("risk-not-in-variant", f"risk '{risk}' is not used by the {variant} variant (expects one of {risks})")
            ok = False
        if letter == "@":
            if risk != "@":
                add("letter-not-in-variant", "'@' as the intention letter only goes with '@ @' (uncategorised)")
                ok = False
        elif letter not in letters:
            add("letter-not-in-variant", f"intention '{letter}' is not used by the {variant} variant (expects one of {letters})")
            ok = False
        if not ok:
            continue
        conforming += 1
        a[1] += 1
        by_risk[risk] = by_risk.get(risk, 0) + 1
        by_letter[letter] = by_letter.get(letter, 0) + 1
        if letter == "@":
            uncategorised += 1
        if not phrase.strip():
            add("no-description", "no short imperative phrase after the notation")
        validated = risk == "^" or (risk == "-" and variant == "samman")
        if validated and variant != "approvals" and letter in "FBfb" and c["lines"] > max_lines:
            add("validated-too-large", f"validated Feature/Bugfix changes {c['lines']} lines (limit {max_lines}); "
                                       "the notation reserves '^' for small, test-backed changes")
        if risk == "." and letter in "FBfb":
            add("safe-feature-claim", "'.' on a Feature/Bugfix is only valid for developer-only behaviour; confirm the claim")
        if letter in "Dd":
            code = [f for f, _, _ in c["files"] if Path(f).suffix.lower() in CODE_EXT]
            if code:
                add("doc-touches-code", f"documentation commit touches {len(code)} source file(s), e.g. {code[0]} "
                                        "(may be docstring-only)")
    total = len(commits) - exempt
    return {"variant": variant, "commits": len(commits), "exempt": exempt, "conforming": conforming,
            "uncategorised": uncategorised, "adoption": round(conforming / total, 3) if total else 0.0,
            "lenient": lenient,
            "by_risk": dict(sorted(by_risk.items())), "by_letter": dict(sorted(by_letter.items())),
            "by_author": sorted(({"author": k, "commits": v[0], "conforming": v[1]} for k, v in authors.items()),
                                key=lambda x: -x["commits"])[:10],
            "findings": findings}


def commits_report(repo: Path, variant: str, max_lines: int, max_count: int, since: str | None,
                   ref: str, numstat: bool = True) -> dict[str, Any]:
    if not repo.exists():
        return {"error": f"path does not exist: {repo}"}
    code, top = git_ro(repo if repo.is_dir() else repo.parent, "rev-parse", "--show-toplevel")
    if code != 0:
        return {"error": f"not a git repository (or git unavailable): {top[:200]}"}
    root = Path(top.strip())
    args = ["log", "--no-merges", *(["--numstat"] if numstat else []), f"--format={COMMIT_FMT}", f"-n{max_count}"]
    if since:
        args.append(f"--since={since}")
    code, out = git_ro(root, *args, ref)
    if code != 0:
        hint = " (--numstat reads every changed file; on a partial or blobless clone that can be very slow. " \
               "Retry with --no-numstat, or use a full clone.)" if "timed out" in out else ""
        return {"error": f"git log failed: {out[:200]}{hint}"}
    commits = parse_log(out)
    note, lenient = "chosen with --variant", False
    if variant == "auto":
        variant, note = detect_variant(commits)
        lenient = variant != "core"
        if lenient:
            note += "; auto mode accepts both '^' and '-' as validated and the intention letters of both variants"
    elif variant not in VARIANTS:
        return {"error": f"unknown --variant {variant!r}; use auto, core, approvals or samman"}
    res = lint_commits(commits, variant, max_lines, lenient)
    res.update({"repo": str(root), "variant_note": note, "max_lines": max_lines, "ref": ref, "numstat": numstat})
    return res


def render_commits(r: dict[str, Any], top: int) -> str:
    if "error" in r:
        return f"Error: {r['error']}\n"
    n = r["commits"] - r["exempt"]
    L = [f"# Arlo's Commit Notation — {r['repo']} ({r['ref']})", "",
         f"variant: {r['variant']} ({r['variant_note']})",
         f"commits read: {r['commits']} (exempt: {r['exempt']}); using the notation correctly: {r['conforming']} "
         f"of {n} = {r['adoption']:.0%}; uncategorised '@ @': {r['uncategorised']}",
         f"risk mix: {r['by_risk'] or 'none'}", f"intention mix: {r['by_letter'] or 'none'}", ""]
    br = r["by_risk"]
    if br.get("^") and br.get("-"):
        L.insert(len(L) - 1, f"note: 'validated' is written two ways: ^ x{br['^']} and - x{br['-']}")
    if not r.get("numstat", True):
        L.insert(2, "NOTE: --no-numstat: the size rule and the documentation-touches-code check were NOT run.")
    if r["by_author"]:
        L.append("by author: " + "; ".join(f"{a['author']} {a['conforming']}/{a['commits']}" for a in r["by_author"][:5]))
        L.append("")
    counts: dict[str, int] = {}
    for f in r["findings"]:
        counts[f["rule"]] = counts.get(f["rule"], 0) + 1
    L.append("findings by rule: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none"))
    order = ["risk-not-in-variant", "letter-not-in-variant", "validated-too-large", "doc-touches-code", "no-description",
             "safe-feature-claim", "no-notation"]
    shown = sorted(r["findings"], key=lambda f: order.index(f["rule"]) if f["rule"] in order else 99)
    for f in shown[:top]:
        L.append(f"  {f['sha']} [{f['rule']}] {f['subject']!r}: {f['message']}")
    if len(shown) > top:
        L.append(f"  ... {len(shown) - top} more (use --top)")
    L.append("\nReview candidates only; this does not audit whether a risk claim is true.")
    return "\n".join(L) + "\n"


def render_rows(rows: list[dict[str, Any]], title: str, top: int) -> str:
    if not rows:
        return f"{title}: no review candidates found.\n"
    lines = [f"{title}: {len(rows)} review candidate(s) (guidelines, not failures; nothing is modified)", ""]
    lines += [f"[{r['rule']}] {r['path']}:{r['line']} {r['name']} — {r['message']}" for r in rows[:top]]
    if len(rows) > top:
        lines.append(f"... {len(rows) - top} more (raise --top or use --json)")
    return "\n".join(lines) + "\n"


def render_plan(p: dict[str, Any], top: int) -> str:
    if "error" in p:
        return f"Error: {p['error']}\n"
    lines = [f"Rename plan {p['old']} -> {p['new']} ({p['files_scanned']} files). NOTHING IS CHANGED; this is a checklist.", ""]
    lines.append(f"Definite AST sites: {len(p['sites'])}")
    lines += [f"  {s['path']}:{s['line']} ({s['kind']})" for s in p["sites"][:top]]
    lines.append(f"Attribute sites (receiver type unknown; may be an unrelated `{p['old']}`): {len(p['attribute_sites'])}")
    lines += [f"  {s['path']}:{s['line']}" for s in p["attribute_sites"][:top]]
    lines.append(f"Text-only mentions an AST rename would MISS (strings, comments, docs): {len(p['text_only_mentions'])}")
    lines += [f"  {s['path']}:{s['line']}  {s['text']}" for s in p["text_only_mentions"][:top]]
    if p["collisions"]:
        lines.append("COLLISIONS: the new name is already used:")
        lines += [f"  {c['path']}: {c['message']}" for c in p["collisions"]]
    else:
        lines.append("No collision: the new name is not used in the scanned files.")
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Belshee {kind} report ({stamp})\n\n```\n{body}```\n", encoding="utf-8")
    return out


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PM Best Practices: Arlo Belshee (naming; detect and propose only)")
    p.add_argument("--vault", default=None)
    p.add_argument("--dry-run", action="store_true", default=True)
    p.add_argument("--apply", action="store_true", help="Save a report in the vault (never edits source files)")
    p.add_argument("--test", action="store_true")
    sub = p.add_subparsers(dest="command")
    for name in ("names", "proposals", "rename-plan"):
        s = sub.add_parser(name)
        s.add_argument("--path", required=True)
        s.add_argument("--include-tests", action="store_true")
        s.add_argument("--top", type=int, default=20)
        s.add_argument("--json", action="store_true")
        if name == "proposals":
            s.add_argument("--min-lines", type=int, default=15)
            s.add_argument("--min-comments", type=int, default=2)
        if name == "rename-plan":
            s.add_argument("--old", required=True)
            s.add_argument("--new", required=True)
    c = sub.add_parser("commits")
    c.add_argument("--repo", default=".", help="git repository (or a path inside one); default: current directory")
    c.add_argument("--variant", default="auto", help="auto | core | approvals | samman")
    c.add_argument("--max-lines", type=int, default=8, help="most lines a validated Feature/Bugfix may change")
    c.add_argument("--max-count", type=int, default=500, help="most recent commits to read")
    c.add_argument("--since", help="only commits after this date, passed to git log (e.g. 2026-01-01)")
    c.add_argument("--ref", default="HEAD")
    c.add_argument("--no-numstat", action="store_true", help="skip per-commit file stats (fast on partial clones); the size and doc-touches-code checks are then not run")
    c.add_argument("--top", type=int, default=20)
    c.add_argument("--json", action="store_true")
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
    print("PM Best Practices: belshee — Self-Test Suite")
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

    tmp = Path(tempfile.mkdtemp(prefix="belshee_test_"))

    def tree(files: dict[str, str]) -> Path:
        d = Path(tempfile.mkdtemp(dir=tmp))
        for n, s in files.items():
            (d / n).parent.mkdir(parents=True, exist_ok=True)
            (d / n).write_text(s)
        return d

    def nm(src: str, fname: str = "m.py"):
        d = tree({fname: src})
        return {(r["rule"], r["name"]) for r in analyse_names(collect(d, False), d)}

    try:
        def t_placeholder_short():
            got = nm("def f(data, x, n_items):\n    tmp = 1\n    q = 2\n    for i in range(3):\n        pass\n"
                     "    ys = [k for k in range(3)]\n    with open('f') as fh:\n        pass\n"
                     "    try:\n        pass\n    except OSError as e:\n        pass\n    return lambda z: z\n")
            assert ("placeholder-name", "data") in got and ("placeholder-name", "tmp") in got, got
            assert ("short-name", "x") in got and ("short-name", "q") in got, got
            assert not any(n in {"i", "k", "fh", "e", "z"} for _, n in got), f"loop/comprehension/with/except/lambda targets exempt: {got}"

        def t_generic():
            got = nm("class UserManager: pass\ndef parse_helper(): pass\nclass Order: pass\nclass TimeUtils: pass\n")
            assert {n for r, n in got if r == "generic-name"} == {"UserManager", "parse_helper", "TimeUtils"}, got
            assert ("generic-name", "utils") in nm("x = 1\n", "utils.py")
            assert not any(r == "generic-name" for r, _ in nm("x = 1\n", "orders.py"))

        def t_numbered():
            got = nm("def run(config, config2):\n    return config, config2\ndef lonely(sha256):\n    return sha256\n")
            assert ("numbered-name", "config2") in got and not any(n == "sha256" for _, n in got), got

        def t_misleading():
            got = nm("def is_ready():\n    print(1)\n"
                     "def is_ok() -> str:\n    return 'x'\n"
                     "def is_fine() -> bool:\n    return True\n"
                     "def get_total():\n    print(1)\n"
                     "def get_ok():\n    return 1\n"
                     "def get_abstract():\n    raise NotImplementedError\n"
                     "def has_stub():\n    pass\n")
            mis = {n for r, n in got if r == "misleading-name"}
            assert mis == {"is_ready", "is_ok", "get_total"}, mis

        def t_compound():
            got = nm("def read_and_parse(): pass\ndef read(): pass\ndef and_then(): pass\ndef save_or_update(): pass\n")
            assert {n for r, n in got if r == "compound-name"} == {"read_and_parse", "save_or_update"}, got

        def t_proposals():
            comments = "".join(f"    # step {i}: do the thing number {i}\n    a{i} = {i}\n" for i in range(8))
            src = "def big():\n" + comments + "    return a0\n" \
                  "def small():\n    # step one does something\n    # step two does more things\n    return 1\n" \
                  "def inl():\n    value = compute()\n    return value\n" \
                  "def keep():\n    value = compute()\n    print(value)\n    return value\n" \
                  "def pragma():\n" + "    # noqa: this is ignored text\n" * 3 + "    x = 1\n" * 12 + "    return x\n"
            d = tree({"m.py": src})
            rows = analyse_proposals(collect(d, False), d, 15, 2)
            got = {(r["rule"], r["name"]) for r in rows}
            assert ("extract-method", "big") in got, got
            assert ("extract-method", "small") not in got, "short functions are not proposed"
            assert not any(n == "pragma" for _, n in got), "noqa/pragma comments do not count"
            assert ("inline-variable", "value") in got and sum(1 for r, n in got if r == "inline-variable") == 1, got

        def t_rename_plan():
            d = tree({"a.py": "def calc(total):\n    # total is in cents\n    return total + 1\nx = calc(total=1)\n"
                              "s = 'total'\nclass C:\n    def m(self):\n        return self.total\n",
                      "b.py": "from a import calc\nsum_all = 0\n"})
            p = rename_plan(collect(d, False), d, "total", "amount")
            kinds = sorted(s["kind"] for s in p["sites"])
            assert kinds == ["keyword-argument", "name", "parameter"], kinds
            assert len(p["attribute_sites"]) == 1, p["attribute_sites"]
            assert {t["line"] for t in p["text_only_mentions"]} == {2, 5}, p["text_only_mentions"]
            assert p["collisions"] == []
            col = rename_plan(collect(d, False), d, "total", "sum_all")
            assert [c["path"] for c in col["collisions"]] == ["b.py"], col["collisions"]
            for bad in (("1x", "y"), ("x", "class"), ("x", "x")):
                assert "error" in rename_plan(collect(d, False), d, *bad), bad

        def t_never_modifies():
            src = "def f(data):\n    # first explain\n    # second explain\n" + "    pass\n" * 14
            d = tree({"m.py": src})
            before = (d / "m.py").read_text()
            analyse_names(collect(d, False), d)
            analyse_proposals(collect(d, False), d, 5, 1)
            rename_plan(collect(d, False), d, "data", "payload")
            assert (d / "m.py").read_text() == before

        def t_tests_syntax():
            d = tree({"tests/test_x.py": "def f(data): pass\n", "bad.py": "def (:\n", "ok.py": "def f(data): pass\n",
                      "tests.py": "def f(data): pass\n"})
            assert {r["path"] for r in analyse_names(collect(d, False), d)} == {"ok.py"}, "tests.py is skipped too"

        def t_repeats_collapsed():
            got = analyse_names(collect(d := tree({"m.py": "def f():\n    data = 1\n    data = 2\n    data = 3\n    return data\n"}), False), d)
            rows = [r for r in got if r["name"] == "data"]
            assert len(rows) == 1 and "used on 3 lines" in rows[0]["message"], rows

        def t_cli():
            import subprocess
            d = tree({"m.py": "def f(data):\n    value = g(data)\n    return value\n"})
            v = tmp / "vault"
            v.mkdir(exist_ok=True)
            base = [sys.executable, __file__, "--vault", str(v)]
            for argv in (["names"], ["proposals"], ["rename-plan", "--old", "data", "--new", "payload"]):
                r = subprocess.run(base + argv[:1] + ["--path", str(d), "--json"] + argv[1:], capture_output=True, text=True)
                assert r.returncode == 0, r.stderr
                json.loads(r.stdout)
            bad = subprocess.run(base + ["rename-plan", "--path", str(d), "--old", "data", "--new", "class"], capture_output=True, text=True)
            assert bad.returncode == 1 and "valid identifiers" in bad.stdout, bad.stdout
            ok = subprocess.run(base[:5] + ["--apply", "names", "--path", str(d)], capture_output=True, text=True)
            assert ok.returncode == 0 and list((_skill_dir(v) / "reports").glob("*.md")), ok.stdout + ok.stderr

        def mkrepo(commits: list[tuple[str, dict[str, str]]]) -> Path:
            import subprocess as sp
            d = Path(tempfile.mkdtemp(dir=tmp))
            g = lambda *a: sp.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a],
                                  capture_output=True, text=True, check=True)
            g("init", "-q")
            for msg, files in commits:
                for n, s in files.items():
                    (d / n).parent.mkdir(parents=True, exist_ok=True)
                    (d / n).write_text(s)
                g("add", "-A")
                g("commit", "-q", "--allow-empty", "-m", msg)
            return d

        def lint(d: Path, **kw):
            return commits_report(d, kw.get("variant", "auto"), kw.get("max_lines", 8), 500, None, "HEAD")

        def t_commits_core():
            big = "".join(f"line {i}\n" for i in range(12))
            d = mkrepo([(". r Rename variable", {"a.py": "x = 1\n"}),
                        ("^ F Add feature", {"a.py": "x = 2\n"}),
                        ("^ F Add a big feature", {"b.py": big}),
                        ("Fix typo", {"a.py": "x = 3\n"}),
                        ("@ @ wip", {"a.py": "x = 4\n"}),
                        (". F Developer tooling", {"c.py": "y = 1\n"}),
                        ("^ d Update docs", {"a.py": "x = 5\n", "README.md": "hi\n"}),
                        ("- r uses a dash", {"a.py": "x = 6\n"})])
            r = lint(d, variant="core")
            rules = {(f["rule"], f["subject"]) for f in r["findings"]}
            assert r["variant"] == "core", r["variant"]
            assert lint(d)["variant"] == "samman", "auto guesses samman because a '-' risk is in the history"
            assert ("validated-too-large", "^ F Add a big feature") in rules, rules
            assert not any(s == "^ F Add feature" for _, s in rules), "small validated feature must pass"
            assert ("no-notation", "Fix typo") in rules, rules
            assert ("safe-feature-claim", ". F Developer tooling") in rules, rules
            assert ("doc-touches-code", "^ d Update docs") in rules, rules
            assert ("risk-not-in-variant", "- r uses a dash") in rules, rules
            assert not any(s == "@ @ wip" for _, s in rules), "uncategorised @ @ is allowed"
            assert r["conforming"] == 6 and r["uncategorised"] == 1, r
            assert r["by_risk"] == {".": 2, "@": 1, "^": 3}, r["by_risk"]

        def t_commits_variants():
            d = mkrepo([("- r Rename", {"a.py": "1\n"}), ("- e Update CI", {"b.sh": "x\n"}), (". d Docs", {"R.md": "x\n"}), ("^ r hat", {"a.py": "2\n"})])
            r = lint(d)
            assert r["variant"] == "samman" and r["lenient"], r
            assert not any(f["rule"] == "risk-not-in-variant" for f in r["findings"]), "auto accepts a mixed ^ and -"
            assert "written two ways" in render_commits(r, 5)
            strict = lint(d, variant="samman")
            assert ("risk-not-in-variant", "^ r hat") in {(f["rule"], f["subject"]) for f in strict["findings"]}, "explicit variant stays strict"
            d2 = mkrepo([("- t Add test", {"t.py": "1\n"}), (". r Rename", {"a.py": "1\n"})])
            assert lint(d2)["variant"] == "approvals"
            assert lint(d2, variant="core")["variant"] == "core"
            big = "".join(f"line {i}\n" for i in range(12))
            d3 = mkrepo([("- F Big feature", {"b.py": big})])
            assert any(f["rule"] == "validated-too-large" for f in lint(d3, variant="samman")["findings"])
            assert not any(f["rule"] == "validated-too-large" for f in lint(d3, variant="approvals")["findings"]), \
                "approvals '-' means tested, the 8-line rule is not applied"
            assert "error" in lint(d3, variant="quatico")

        def t_commits_lines():
            d = mkrepo([("base", {"a.py": "".join(f"{i}\n" for i in range(20))})])
            (d / "a.py").write_text("".join(f"{i}\n" if i % 2 else f"x{i}\n" for i in range(20)))
            import subprocess as sp
            sp.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-a", "-m", "^ F Modify ten lines"], check=True)
            r = lint(d)
            f = [x for x in r["findings"] if x["rule"] == "validated-too-large"]
            assert f and "10 lines" in f[0]["message"], r["findings"]  # 10 modified lines count once, not twice

        def t_commits_edges():
            d = mkrepo([("^ r Real", {"a.py": "1\n"}), ("fixup! ^ r Real", {"a.py": "2\n"}), ("Revert \"x\"", {"a.py": "3\n"}), ("@mention thanks", {"a.py": "4\n"})])
            r = lint(d)
            assert r["exempt"] == 2, r
            assert any(f["rule"] == "no-notation" and f["subject"] == "@mention thanks" for f in r["findings"]), "'@mention' is not notation"
            assert r["adoption"] == round(1 / 2, 3), r["adoption"]
            e = tmp / "empty_repo"
            e.mkdir()
            import subprocess as sp
            sp.run(["git", "-C", str(e), "init", "-q"], check=True)
            assert lint(e).get("error") or lint(e)["commits"] == 0
            assert "does not exist" in lint(d / "nope").get("error", ""), "a missing path inside a repo must not fall back to the repo"
            assert "not a git repository" in lint(tmp / "no_such_dir_x").get("error", "") or "error" in lint(tmp)

        def t_commits_no_numstat():
            big = "".join(f"line {i}\n" for i in range(12))
            d = mkrepo([("^ F Add a big feature", {"b.py": big}), ("^ d Docs", {"a.py": "x\n"})])
            full = commits_report(d, "core", 8, 500, None, "HEAD", True)
            fast = commits_report(d, "core", 8, 500, None, "HEAD", False)
            assert {f["rule"] for f in full["findings"]} >= {"validated-too-large", "doc-touches-code"}, full["findings"]
            assert not fast["findings"] and fast["conforming"] == 2 and fast["numstat"] is False, fast
            assert "NOT run" in render_commits(fast, 5)

        def t_commits_readonly():
            import subprocess as sp
            d = mkrepo([("^ r Real", {"a.py": "1\n"})])
            (d / "dirty.txt").write_text("untracked\n")
            head = lambda: sp.run(["git", "-C", str(d), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
            stat = lambda: sp.run(["git", "-C", str(d), "status", "--porcelain"], capture_output=True, text=True).stdout
            h0, s0 = head(), stat()
            lint(d)
            assert head() == h0 and stat() == s0, "repository changed"
            try:
                git_ro(d, "commit", "-m", "x")
            except AssertionError as exc:
                assert "refusing" in str(exc)
            else:
                raise AssertionError("git_ro allowed a write command")

        def t_commits_cli():
            import subprocess as sp
            d = mkrepo([("^ r Real", {"a.py": "1\n"}), ("oops", {"a.py": "2\n"})])
            v = tmp / "vault_c"
            v.mkdir(exist_ok=True)
            base = [sys.executable, __file__, "--vault", str(v)]
            j = sp.run(base + ["commits", "--repo", str(d), "--json"], capture_output=True, text=True)
            assert j.returncode == 0 and json.loads(j.stdout)["conforming"] == 1, j.stdout + j.stderr
            assert sp.run(base + ["commits", "--repo", str(tmp / "nope")], capture_output=True, text=True).returncode == 1
            bad = sp.run(base + ["commits", "--repo", str(d), "--variant", "quatico"], capture_output=True, text=True)
            assert bad.returncode == 1 and "unknown --variant" in bad.stdout, bad.stdout
            ok = sp.run(base[:5] + ["--apply", "commits", "--repo", str(d)], capture_output=True, text=True)
            assert ok.returncode == 0 and list((_skill_dir(v) / "reports").glob("*.md")), ok.stdout + ok.stderr

        def t_commits_self_repo():
            here = Path(__file__).resolve().parent
            r = commits_report(here, "auto", 8, 20, None, "HEAD")
            assert "error" in r or r["commits"] >= 0

        def t_self():
            assert isinstance(analyse_names([Path(__file__)], Path(__file__).parent), list)

        check("names: placeholders and short names; loop/with/except/lambda targets exempt", t_placeholder_short)
        check("names: generic Manager/Helper/Utils words and module names", t_generic)
        check("names: numbered only when the unnumbered name exists (sha256 left alone)", t_numbered)
        check("names: misleading is_/has_/get_ (stubs and honest bool exempt)", t_misleading)
        check("names: compound _and_/_or_ only in the middle", t_compound)
        check("proposals: extract-method and inline-variable, noqa ignored, short fn skipped", t_proposals)
        check("rename-plan: AST sites, attribute sites, text-only mentions, collisions, bad args", t_rename_plan)
        check("NEVER modifies source files", t_never_modifies)
        check("tests skipped, syntax errors tolerated", t_tests_syntax)
        check("repeated uses of one bad name collapse into one finding with a count", t_repeats_collapsed)
        check("CLI: --json pure, bad rename args exit 1, --apply writes report only", t_cli)
        check("commits: core spec findings (format, size rule, safe claim, doc touches code, dash risk)", t_commits_core)
        check("commits: variant detection and the per-variant rules (samman, approvals, unknown)", t_commits_variants)
        check("commits: modified lines count once (10 changed lines, not 20)", t_commits_lines)
        check("commits: exempt prefixes, '@mention' is not notation, empty and missing repos", t_commits_edges)
        check("commits: --no-numstat skips size and doc checks and says so", t_commits_no_numstat)
        check("commits: repository is never modified; write git commands are refused", t_commits_readonly)
        check("commits: CLI --json pure, bad repo and variant exit 1, --apply writes a report only", t_commits_cli)
        check("commits: runs against its own repository", t_commits_self_repo)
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
        print("No command specified. Use: names, proposals, rename-plan, commits, adr, stats, or --test.")
        return 1
    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1
    if args.command == "commits":
        res = commits_report(Path(args.repo).expanduser(), args.variant, args.max_lines, args.max_count, args.since, args.ref,
                             not args.no_numstat)
        print(json.dumps(res, indent=2) if args.json else render_commits(res, args.top), end="\n" if args.json else "")
        note = sys.stderr if args.json else sys.stdout
        if "error" in res:
            return 1
        if args.apply:
            print(f"report written: {write_report(vault, 'commits', render_commits(res, 10**6))}", file=note)
        else:
            print("(dry-run: nothing written; add --apply to save a report in the vault. The repository is never modified.)", file=note)
        return 0
    if args.command in {"names", "proposals", "rename-plan"}:
        root = Path(args.path).expanduser()
        if not root.exists():
            print(f"Error: path not found: {root}")
            return 1
        files = collect(root, args.include_tests)
        if args.command == "names":
            res: Any = analyse_names(files, root)
            text = render_rows(res, f"names ({len(files)} files)", args.top)
        elif args.command == "proposals":
            res = analyse_proposals(files, root, args.min_lines, args.min_comments)
            text = render_rows(res, f"proposals ({len(files)} files)", args.top)
        else:
            res = rename_plan(files, root, args.old, args.new)
            text = render_plan(res, args.top)
        print(json.dumps(res, indent=2) if args.json else text, end="\n" if args.json else "")
        note = sys.stderr if args.json else sys.stdout
        if args.apply and "error" not in res:
            print(f"report written: {write_report(vault, args.command, render_plan(res, 10**6) if args.command == 'rename-plan' else render_rows(res, args.command, 10**6))}", file=note)
        elif "error" not in res:
            print("(dry-run: nothing written; add --apply to save a report in the vault. Source files are never modified.)", file=note)
        return 1 if isinstance(res, dict) and "error" in res else 0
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
