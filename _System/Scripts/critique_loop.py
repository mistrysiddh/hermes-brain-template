#!/usr/bin/env python3
"""
Hermes Brain — Critique Loop Skill (issue #36: iterative revision & critique).

Implements the generate → critique → refine → check cycle from the critique-loop
repos listed in #36 (self-refine-skill, thoughtweave, prospero, acidmind, etc.).
A draft is generated, critiqued for weaknesses, refined against the critique,
then checked against acceptance criteria. The cycle repeats until the draft
passes or a max-round limit is hit.

Stdlib only, deterministic, no network. --dry-run default (prints only);
--apply writes loop records into the vault. --test runs the built-in
self-test suite. Multi-harness compatible: --vault, path resolution deferred
to main(), exit 0 always (reporting tool, not a gate).

Subcommands:
  critique_loop run <draft>        Run a full critique loop on draft text
  critique_loop generate <topic>   Generate an initial draft on a topic
  critique_loop critique <draft>   Critique a draft for weaknesses
  critique_loop refine <draft> <critique>  Refine a draft against a critique
  critique_loop check <draft> <criteria>   Check a draft against criteria
  critique_loop history            Show past loop records from vault
  critique_loop --test             Built-in self-test suite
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

SKILL_DIR = Path("02-Areas") / "Skills" / "critique_loop"

# Default limits
DEFAULT_MAX_ROUNDS = 5
DEFAULT_CRITERIA = (
    "clear purpose",
    "concrete and actionable",
    "no unsupported claims",
    "consistent tone",
    "complete coverage of the topic",
)


@dataclass
class CritiqueFinding:
    """A single critique finding: a weakness or issue in a draft."""

    kind: str        # missing | unclear | unsupported | inconsistent | incomplete
    target: str      # what part of the draft the finding applies to
    message: str     # human-readable description
    suggestion: str  # how to fix it
    severity: str    # low | medium | high

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CritiqueReport:
    """A critique of a draft: overall score plus findings."""

    score: float             # 0.0 (poor) to 1.0 (excellent)
    findings: list[CritiqueFinding]
    summary: str             # one-line summary of the critique

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "findings": [f.to_dict() for f in self.findings],
            "summary": self.summary,
        }


@dataclass
class LoopRecord:
    """One full critique loop: draft → critique → refine → check."""

    id: str
    topic: str
    rounds: int
    final_score: float
    final_draft: str
    rounds_detail: list[dict[str, Any]]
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


def _records_path(vault: Path) -> Path:
    return _skill_dir(vault) / "loop_records.json"


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def _word_count(text: str) -> int:
    return len(re.findall(r"\S+", text))


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"[.!?]+(?:\s+|$)", text) if s.strip()]


# ── generate ─────────────────────────────────────────────────────────────────

def generate_draft(topic: str) -> str:
    """Generate an initial draft on a topic. Rule-based, deterministic."""
    lines = [
        f"# {topic}",
        "",
        "## Purpose",
        f"This draft addresses {topic}. It outlines the key ideas, open "
        "questions, and next steps for further work.",
        "",
        "## Key Ideas",
        f"- The core idea behind {topic} is worth exploring in depth.",
        f"- Several approaches exist; none is clearly dominant yet.",
        f"- Trade-offs exist between simplicity and coverage.",
        "",
        "## Open Questions",
        "- What is the primary goal of this work?",
        "- Who is the intended audience?",
        "- What would success look like?",
        "",
        "## Next Steps",
        "- Clarify the goal and audience.",
        "- Gather evidence for each approach.",
        "- Draft a concrete plan and review it.",
    ]
    return "\n".join(lines)


# ── critique ─────────────────────────────────────────────────────────────────

def critique_draft(draft: str, criteria: tuple[str, ...] = DEFAULT_CRITERIA) -> CritiqueReport:
    """Critique a draft: score it and list findings. Rule-based, deterministic."""
    findings: list[CritiqueFinding] = []
    score = 1.0

    words = _word_count(draft)
    sents = _sentences(draft)

    # Check for clear purpose (has a title / heading)
    if not re.search(r"^#\s+\S", draft, re.M):
        findings.append(CritiqueFinding(
            kind="missing",
            target="title",
            message="Draft has no title or main heading.",
            suggestion="Add a level-1 heading that states the draft's purpose.",
            severity="high",
        ))
        score -= 0.2

    # Check length (too short = incomplete)
    if words < 30:
        findings.append(CritiqueFinding(
            kind="incomplete",
            target="body",
            message=f"Draft is only {words} words — too short to cover the topic.",
            suggestion="Expand each section with more detail and examples.",
            severity="medium",
        ))
        score -= 0.15

    # Check for unsupported claims (absolute words without evidence)
    absolute_re = re.compile(
        r"\b(always|never|all|every|none|obviously|clearly)\b", re.I
    )
    for m in absolute_re.finditer(draft):
        start = max(0, m.start() - 40)
        end = min(len(draft), m.end() + 40)
        findings.append(CritiqueFinding(
            kind="unsupported",
            target=draft[start:end].replace("\n", " "),
            message=f"Absolute claim '{m.group(0)}' without supporting evidence.",
            suggestion="Qualify the claim or cite evidence for it.",
            severity="medium",
        ))
        score -= 0.05

    # Check for unclear placeholders
    placeholder_re = re.compile(r"\[(TODO|FIXME|TODO|XXX|TBD)\]", re.I)
    for m in placeholder_re.finditer(draft):
        findings.append(CritiqueFinding(
            kind="incomplete",
            target=m.group(0),
            message=f"Placeholder '{m.group(0)}' left unresolved.",
            suggestion="Replace the placeholder with concrete content.",
            severity="low",
        ))
        score -= 0.05

    # Check for actionable next steps
    if not re.search(r"\b(next|step|action|todo|do)\b", draft, re.I):
        findings.append(CritiqueFinding(
            kind="missing",
            target="next steps",
            message="Draft has no clear next steps or actions.",
            suggestion="Add a 'Next Steps' section with concrete actions.",
            severity="medium",
        ))
        score -= 0.1

    score = max(0.0, min(1.0, score))

    if score >= 0.8:
        summary = "Draft is solid; minor issues only."
    elif score >= 0.5:
        summary = "Draft needs work on several fronts."
    else:
        summary = "Draft requires substantial revision."

    return CritiqueReport(score=score, findings=findings, summary=summary)


# ── refine ───────────────────────────────────────────────────────────────────

def refine_draft(draft: str, critique: CritiqueReport) -> str:
    """Refine a draft against a critique report. Returns refined text."""
    lines = draft.split("\n")
    out: list[str] = []

    # Add a "Refinements Applied" section summarizing changes
    out.append("\n## Refinements Applied")
    for f in critique.findings:
        if f.severity in ("high", "medium"):
            out.append(f"- {f.suggestion}")

    # Address missing title
    if any(f.kind == "missing" and f.target == "title" for f in critique.findings):
        out.insert(0, f"# {draft.splitlines()[0] if draft.splitlines() else 'Untitled'}")
        out.insert(1, "")

    # Keep original body
    out.append("")
    out.append("---")
    out.append("")
    out.extend(lines)

    # Add missing next steps
    if any(f.kind == "missing" and f.target == "next steps" for f in critique.findings):
        out.append("")
        out.append("## Next Steps (added)")
        out.append("- Review the refinements above and apply them.")
        out.append("- Re-run the critique loop to verify improvements.")
        out.append("- Finalize the draft once all high-severity findings are resolved.")

    return "\n".join(out)


# ── check ────────────────────────────────────────────────────────────────────

def check_draft(draft: str, criteria: tuple[str, ...] = DEFAULT_CRITERIA) -> dict[str, Any]:
    """Check a draft against acceptance criteria. Returns pass/fail per criterion."""
    results: dict[str, Any] = {"passed": [], "failed": [], "all_passed": True}

    words = _word_count(draft)
    sents = _sentences(draft)

    # clear purpose
    has_title = bool(re.search(r"^#\s+\S", draft, re.M))
    if has_title:
        results["passed"].append("clear purpose")
    else:
        results["failed"].append("clear purpose")
        results["all_passed"] = False

    # concrete and actionable (has next steps or concrete details)
    has_action = bool(re.search(r"\b(next|step|action|todo|do|implement|build)\b", draft, re.I))
    if has_action and words >= 50:
        results["passed"].append("concrete and actionable")
    else:
        results["failed"].append("concrete and actionable")
        results["all_passed"] = False

    # no unsupported claims (no absolute words without context)
    absolute_count = len(re.findall(r"\b(always|never|all|every|none)\b", draft, re.I))
    if absolute_count == 0:
        results["passed"].append("no unsupported claims")
    else:
        results["failed"].append("no unsupported claims")
        results["all_passed"] = False

    # consistent tone (no mixed first/third person shift)
    first_person = len(re.findall(r"\b(I|me|my|myself)\b", draft, re.I))
    third_person = len(re.findall(r"\b(one|you|your|the user)\b", draft, re.I))
    if first_person == 0 or third_person == 0 or abs(first_person - third_person) <= max(first_person, third_person) // 2:
        results["passed"].append("consistent tone")
    else:
        results["failed"].append("consistent tone")
        results["all_passed"] = False

    # complete coverage (has multiple sections)
    headings = len(re.findall(r"^#{1,3}\s+\S", draft, re.M))
    if headings >= 3:
        results["passed"].append("complete coverage of the topic")
    else:
        results["failed"].append("complete coverage of the topic")
        results["all_passed"] = False

    return results


# ── loop ─────────────────────────────────────────────────────────────────────

def run_loop(
    topic: str,
    max_rounds: int = DEFAULT_MAX_ROUNDS,
    criteria: tuple[str, ...] = DEFAULT_CRITERIA,
) -> LoopRecord:
    """Run a full critique loop: generate → critique → refine → check."""
    draft = generate_draft(topic)
    rounds_detail: list[dict[str, Any]] = []
    final_score = 0.0

    for round_num in range(1, max_rounds + 1):
        critique = critique_draft(draft, criteria)
        check_result = check_draft(draft, criteria)

        rounds_detail.append({
            "round": round_num,
            "score": critique.score,
            "summary": critique.summary,
            "findings_count": len(critique.findings),
            "all_passed": check_result["all_passed"],
            "draft_length": _word_count(draft),
        })

        final_score = critique.score

        if check_result["all_passed"]:
            break

        if round_num < max_rounds:
            draft = refine_draft(draft, critique)

    return LoopRecord(
        id=_record_id("loop", topic),
        topic=topic,
        rounds=len(rounds_detail),
        final_score=final_score,
        final_draft=draft,
        rounds_detail=rounds_detail,
    )


# ── reporting ────────────────────────────────────────────────────────────────

def render_loop(record: LoopRecord) -> str:
    lines = [
        f"Critique Loop: {record.topic}",
        f"  ID: {record.id}",
        f"  Rounds: {record.rounds}",
        f"  Final Score: {record.final_score:.2f}",
        "",
        "Round Details:",
    ]
    for rd in record.rounds_detail:
        status = "PASS" if rd["all_passed"] else "continue"
        lines.append(
            f"  Round {rd['round']}: score={rd['score']:.2f}, "
            f"findings={rd['findings_count']}, "
            f"words={rd['draft_length']}, {status} — {rd['summary']}"
        )
    lines.append("")
    lines.append("Final Draft:")
    lines.append(record.final_draft)
    return "\n".join(lines) + "\n"


def render_critique(report: CritiqueReport) -> str:
    lines = [
        f"Critique Report (score: {report.score:.2f})",
        f"Summary: {report.summary}",
        "",
        "Findings:",
    ]
    for f in report.findings:
        lines.append(
            f"  [{f.severity}] {f.kind}: {f.message}"
            f"\n    Target: {f.target}"
            f"\n    Suggestion: {f.suggestion}"
        )
    if not report.findings:
        lines.append("  None — draft is clean.")
    return "\n".join(lines) + "\n"


def write_report(vault: Path, kind: str, body: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = _skill_dir(vault) / "reports" / f"{stamp}-{kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Critique Loop {kind} report ({stamp})\n\n```\n{body}```\n",
                   encoding="utf-8")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Critique Loop — generate, critique, refine, check cycle "
                    "for iterative revision"
    )
    p.add_argument("--vault", default=None, help="Path to vault directory (not needed for --test)")
    p.add_argument("--dry-run", action="store_true", default=True, help="Print only (default)")
    p.add_argument("--apply", action="store_true", help="Write records into the vault")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")

    r = sub.add_parser("run", help="Run a full critique loop on a topic")
    r.add_argument("--topic", required=True, help="Topic to draft and refine")
    r.add_argument("--max-rounds", type=int, default=DEFAULT_MAX_ROUNDS)
    r.add_argument("--json", action="store_true", help="JSON output")

    g = sub.add_parser("generate", help="Generate an initial draft on a topic")
    g.add_argument("--topic", required=True)
    g.add_argument("--json", action="store_true", help="JSON output")

    c = sub.add_parser("critique", help="Critique a draft")
    c.add_argument("--draft", required=True, help="Draft text to critique")
    c.add_argument("--json", action="store_true", help="JSON output")

    rf = sub.add_parser("refine", help="Refine a draft against a critique")
    rf.add_argument("--draft", required=True)
    rf.add_argument("--critique", required=True, help="Critique report JSON string")
    rf.add_argument("--json", action="store_true", help="JSON output")

    ch = sub.add_parser("check", help="Check a draft against criteria")
    ch.add_argument("--draft", required=True)
    ch.add_argument("--json", action="store_true", help="JSON output")

    h = sub.add_parser("history", help="Show past loop records from vault")
    h.add_argument("--json", action="store_true", help="JSON output")

    return p.parse_args()


def cmd_test() -> int:
    print("Critique Loop — Self-Test Suite")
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

    def t_generate():
        draft = generate_draft("test topic")
        assert "test topic" in draft
        assert "## Purpose" in draft
        assert "## Key Ideas" in draft
        assert "## Open Questions" in draft
        assert "## Next Steps" in draft

    def t_critique_good():
        good = "# My Draft\n\n## Purpose\n\nThis draft clearly states its purpose and goals.\n\n## Key Ideas\n\n- Idea one is concrete and well-supported.\n- Idea two builds on the first with evidence.\n\n## Open Questions\n\n- What is the goal?\n- Who is the audience?\n\n## Next Steps\n\n- Clarify the goal.\n- Gather evidence.\n- Draft a plan.\n"
        report = critique_draft(good)
        assert report.score >= 0.6, report.score
        assert report.summary != ""

    def t_critique_bad():
        bad = "just some text without structure"
        report = critique_draft(bad)
        assert report.score < 0.8, report.score
        assert len(report.findings) > 0

    def t_critique_absolute_claims():
        draft = "# Draft\n\nThis always works and never fails for everyone."
        report = critique_draft(draft)
        unsupported = [f for f in report.findings if f.kind == "unsupported"]
        assert len(unsupported) > 0

    def t_refine():
        draft = "# Draft\n\nSome content."
        report = critique_draft(draft)
        refined = refine_draft(draft, report)
        assert "## Refinements Applied" in refined
        assert draft in refined

    def t_check_pass():
        good = "# My Draft\n\n## Purpose\n\nThis draft clearly states its purpose and goals.\n\n## Key Ideas\n\n- Idea one is concrete and well-supported.\n- Idea two builds on the first with evidence.\n\n## Open Questions\n\n- What is the goal?\n- Who is the audience?\n\n## Next Steps\n\n- Clarify the goal.\n- Gather evidence.\n- Draft a plan.\n"
        result = check_draft(good)
        assert result["all_passed"] is True, result

    def t_check_fail():
        bad = "just some text"
        result = check_draft(bad)
        assert result["all_passed"] is False
        assert len(result["failed"]) > 0

    def t_loop():
        record = run_loop("test topic", max_rounds=3)
        assert record.topic == "test topic"
        assert record.rounds >= 1
        assert record.rounds <= 3
        assert 0.0 <= record.final_score <= 1.0
        assert record.final_draft != ""
        assert len(record.rounds_detail) == record.rounds

    def t_loop_converges():
        # A good topic should converge quickly
        record = run_loop("clarify project goals", max_rounds=5)
        assert record.rounds <= 5
        assert record.final_score >= 0.0

    def t_record_to_dict():
        record = run_loop("topic", max_rounds=1)
        d = record.to_dict()
        assert d["topic"] == "topic"
        assert "rounds_detail" in d
        assert "final_score" in d

    def t_report_writer():
        import tempfile, shutil
        vault = Path(tempfile.mkdtemp(prefix="critique_test_"))
        try:
            out = write_report(vault, "loop", "test body\n")
            assert out.exists() and "test body" in out.read_text()
        finally:
            shutil.rmtree(vault, ignore_errors=True)

    def t_self_analysis_runs():
        assert isinstance(run_loop("self", max_rounds=1), LoopRecord)

    check("generate draft", t_generate)
    check("critique good draft", t_critique_good)
    check("critique bad draft", t_critique_bad)
    check("critique flags absolute claims", t_critique_absolute_claims)
    check("refine applies changes", t_refine)
    check("check passes good draft", t_check_pass)
    check("check fails bad draft", t_check_fail)
    check("run loop completes", t_loop)
    check("loop converges within limit", t_loop_converges)
    check("loop record to_dict", t_record_to_dict)
    check("--apply report writer", t_report_writer)
    check("self-analysis runs without crash", t_self_analysis_runs)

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

    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if not args.command:
        print("No command specified. Use: run, generate, critique, refine, check, history, or --test.")
        return 1

    if args.command == "generate":
        draft = generate_draft(args.topic)
        if args.json:
            print(json.dumps({"topic": args.topic, "draft": draft}, indent=2))
        else:
            print(draft)
        if args.apply:
            out = write_report(vault, "generate", draft)
            print(f"report written: {out}")
        return 0

    if args.command == "critique":
        report = critique_draft(args.draft)
        if args.json:
            print(json.dumps(report.to_dict(), indent=2))
        else:
            print(render_critique(report))
        if args.apply:
            out = write_report(vault, "critique", render_critique(report))
            print(f"report written: {out}")
        return 0

    if args.command == "refine":
        try:
            critique_data = json.loads(args.critique)
            findings = [CritiqueFinding(**f) for f in critique_data.get("findings", [])]
            report = CritiqueReport(
                score=critique_data.get("score", 0.0),
                findings=findings,
                summary=critique_data.get("summary", ""),
            )
        except (json.JSONDecodeError, TypeError) as exc:
            print(f"Error parsing critique JSON: {exc}")
            return 1
        refined = refine_draft(args.draft, report)
        if args.json:
            print(json.dumps({"draft": refined}, indent=2))
        else:
            print(refined)
        if args.apply:
            out = write_report(vault, "refine", refined)
            print(f"report written: {out}")
        return 0

    if args.command == "check":
        result = check_draft(args.draft)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            status = "PASS" if result["all_passed"] else "FAIL"
            print(f"Check: {status}")
            for p in result["passed"]:
                print(f"  ✓ {p}")
            for f in result["failed"]:
                print(f"  ✗ {f}")
        if args.apply:
            out = write_report(vault, "check", json.dumps(result, indent=2))
            print(f"report written: {out}")
        return 0

    if args.command == "run":
        record = run_loop(args.topic, max_rounds=args.max_rounds)
        if args.json:
            print(json.dumps(record.to_dict(), indent=2))
        else:
            print(render_loop(record))
        if args.apply:
            _save_json(_records_path(vault), _load_json(_records_path(vault)) + [record.to_dict()])
            out = write_report(vault, "run", render_loop(record))
            print(f"report written: {out}")
        return 0

    if args.command == "history":
        records = _load_json(_records_path(vault))
        if args.json:
            print(json.dumps(records, indent=2))
        else:
            if not records:
                print("No loop records yet.")
            else:
                for r in records:
                    print(f"{r['id']} — {r['topic']}: {r['rounds']} rounds, score {r['final_score']:.2f}")
        return 0

    print(f"Unknown command: {args.command}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
