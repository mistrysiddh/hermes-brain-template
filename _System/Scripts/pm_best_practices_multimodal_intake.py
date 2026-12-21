#!/usr/bin/env python3
"""
Hermes Brain — Agent Skill: PM Best Practices — multimodal-intake

Turn non-text inputs (images, audio, video) into vault-searchable text, as an OPTIONAL step
(Discussion #45: "vision/OCR + transcription/ASR might be necessary as an optional").

What it really does
  ocr     image  -> text via the `tesseract` CLI        (runs only with --apply)
  asr     audio/video -> transcript via the `whisper` CLI (runs only with --apply)
  vision  image  -> NOT run here. A script cannot call a vision model, so this writes a
          `pending-agent` handoff record for the agent's own vision toolset to fulfil.

Engines are external CLIs and are NOT bundled. If one is missing the job is recorded as
`engine-missing` with an install hint; nothing is faked.

Multi-harness compliant: --vault, --dry-run default (writes nothing), --apply, stdlib-only, --test.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_DIR = Path("02-Areas") / "Skills" / "pm_best_practices_multimodal_intake"

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".gif"}
MEDIA_EXT = {
    ".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus", ".aac",
    ".mp4", ".mkv", ".webm", ".mov", ".avi",
}
KINDS = {
    "ocr": "Image -> text via tesseract (--apply runs it)",
    "asr": "Audio/video -> transcript via whisper (--apply runs it)",
    "vision": "Image -> description; handoff record for the agent's vision toolset (never run here)",
}
ENGINE_FOR_KIND = {"ocr": "tesseract", "asr": "whisper"}
INSTALL_HINT = {
    "tesseract": "install tesseract-ocr (e.g. `apt install tesseract-ocr` / `dnf install tesseract`)",
    "whisper": "install openai-whisper (`pip install openai-whisper`) and ffmpeg",
}
DEFAULT_TIMEOUT = 600


@dataclass
class IntakeRecord:
    id: str
    kind: str
    source: str
    source_sha256: str
    engine: str
    command: str
    status: str  # planned | completed | failed | engine-missing | engine-invalid | pending-agent
    output_file: str = ""
    chars: int = 0
    error: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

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

def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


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


def classify(source: Path, kind: str = "auto") -> str:
    """Decide the job kind from --kind or the file extension."""
    if kind != "auto":
        if kind not in KINDS:
            raise ValueError(f"unknown kind {kind!r}; choose one of {sorted(KINDS)} or auto")
        return kind
    ext = source.suffix.lower()
    if ext in IMAGE_EXT:
        return "ocr"
    if ext in MEDIA_EXT:
        return "asr"
    raise ValueError(f"cannot infer kind from extension {ext!r}; pass --kind ocr|asr|vision")


# A binary found on PATH is only trusted if its --help shows these markers. A name match is
# not enough: e.g. a `whisper` shell alias that forwards to a different tool was seen in the wild.
ENGINE_MARKER = {"tesseract": "--list-langs", "whisper": "--output_format"}


def engine_status(name: str) -> tuple[str | None, str]:
    """Return (path, problem). problem is '' when the engine is present AND looks genuine."""
    path = shutil.which(name)
    if not path:
        return None, f"{name} not found on PATH; {INSTALL_HINT[name]}"
    try:
        proc = subprocess.run([path, "--help"], capture_output=True, text=True, timeout=30, check=False)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return path, f"{path} did not answer --help ({exc}); {INSTALL_HINT[name]}"
    if ENGINE_MARKER[name] not in (proc.stdout or "") + (proc.stderr or ""):
        return path, (f"{path} does not look like the real {name} "
                      f"(--help lacks {ENGINE_MARKER[name]!r}); {INSTALL_HINT[name]}")
    return path, ""


def detect_engines() -> dict[str, str | None]:
    """Name -> path for engines that are present and verified; None otherwise."""
    out: dict[str, str | None] = {}
    for name in ENGINE_FOR_KIND.values():
        path, problem = engine_status(name)
        out[name] = path if not problem else None
    return out


def build_command(kind: str, engine_bin: str, source: Path, out_dir: Path,
                  language: str | None, model: str) -> list[str]:
    if kind == "ocr":
        return [engine_bin, str(source), "stdout", "-l", language or "eng"]
    if kind == "asr":
        cmd = [engine_bin, str(source), "--model", model,
               "--output_format", "txt", "--output_dir", str(out_dir)]
        if language:
            cmd += ["--language", language]
        return cmd
    raise ValueError(f"kind {kind!r} has no command")


def _execute(kind: str, cmd: list[str], source: Path, work: Path, timeout: int) -> tuple[str, str]:
    """Run the engine. Returns (text, error); error is '' on success."""
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return "", f"timed out after {timeout}s"
    except OSError as exc:
        return "", f"could not start engine: {exc}"
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()[-500:]
        return "", f"engine exited {proc.returncode}: {tail}"
    if kind == "ocr":
        return proc.stdout, ""
    produced = work / f"{source.stem}.txt"
    if not produced.exists():
        return "", f"engine finished but {produced.name} was not produced"
    return produced.read_text(encoding="utf-8", errors="replace"), ""


def run_job(vault: Path, source: Path, kind: str = "auto", engine_bin: str | None = None,
            language: str | None = None, model: str = "base", apply: bool = False,
            timeout: int = DEFAULT_TIMEOUT) -> IntakeRecord:
    """Plan (dry-run) or execute (apply) one intake job. Dry-run writes nothing."""
    source = source.expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"source not found: {source}")
    kind = classify(source, kind)
    sha = _sha256_file(source)
    engine = ENGINE_FOR_KIND.get(kind, "agent-vision-toolset")
    rec = IntakeRecord(id=_record_id(kind, sha, engine), kind=kind, source=str(source),
                       source_sha256=sha, engine=engine, command="", status="planned")
    records_path = _skill_dir(vault) / "records.json"

    def persist() -> None:
        records = [r for r in _load_json(records_path) if r.get("id") != rec.id]
        records.append(rec.to_dict())
        _save_json(records_path, records)

    if kind == "vision":
        rec.status = "pending-agent"
        rec.command = "(none) hand this image to the agent's vision toolset"
        if apply:
            persist()
        return rec

    if engine_bin:
        bin_path = engine_bin  # explicit --engine-bin: the caller vouches for it, no probe
    else:
        found, problem = engine_status(engine)
        if problem:
            rec.status = "engine-missing" if not found else "engine-invalid"
            rec.error = problem
            if apply:
                persist()
            return rec
        bin_path = str(found)

    with tempfile.TemporaryDirectory(prefix="mmi_") as tmp:
        work = Path(tmp)
        cmd = build_command(kind, bin_path, source, work, language, model)
        rec.command = " ".join(cmd)
        if not apply:
            return rec  # planned only; nothing executed, nothing written
        text, err = _execute(kind, cmd, source, work, timeout)
    if err:
        rec.status, rec.error = "failed", err
    else:
        out = _skill_dir(vault) / "outputs" / f"{rec.id}.txt"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        rec.status, rec.output_file, rec.chars = "completed", str(out.relative_to(vault)), len(text)
    persist()
    return rec


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PM Best Practices: multimodal-intake (optional OCR/ASR/vision intake)")
    p.add_argument("--vault", required=True, help="Path to vault directory")
    p.add_argument("--dry-run", action="store_true", default=True, help="Dry run (default): write nothing")
    p.add_argument("--apply", action="store_true", help="Actually run the engine and write records")
    p.add_argument("--test", action="store_true", help="Run self-test suite")
    sub = p.add_subparsers(dest="command")

    m = sub.add_parser("multimodal-intake", help="Plan or run an intake job")
    m.add_argument("--list", action="store_true", help="List job kinds")
    m.add_argument("--detect", action="store_true", help="Show which engines are installed")
    m.add_argument("--run", action="store_true", help="Plan (default) or execute (--apply) a job")
    m.add_argument("--source", help="Image/audio/video file")
    m.add_argument("--kind", default="auto", help="auto | ocr | asr | vision")
    m.add_argument("--engine-bin", help="Explicit path to the engine binary")
    m.add_argument("--language", help="Engine language (tesseract: eng; whisper: en)")
    m.add_argument("--model", default="base", help="whisper model size (default: base)")
    m.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="Engine timeout seconds")

    a = sub.add_parser("adr", help="Architecture Decision Record")
    a.add_argument("--list", action="store_true")
    a.add_argument("--add", action="store_true")
    a.add_argument("--title")
    a.add_argument("--status", default="proposed", help="proposed/accepted/rejected/superseded")
    a.add_argument("--context")
    a.add_argument("--decision")
    a.add_argument("--consequences")
    a.add_argument("--alternatives")

    sub.add_parser("stats", help="Job counts and installed engines")
    return p.parse_args()


def cmd_test() -> int:
    print("PM Best Practices: multimodal-intake — Self-Test Suite")
    print("=" * 50)
    passed = failed = 0

    def check(name: str, fn) -> None:
        nonlocal passed, failed
        try:
            fn()
            print(f"  ✅ {name}")
            passed += 1
        except Exception as exc:  # noqa: BLE001 - report any failure, keep going
            print(f"  ❌ {name}: {type(exc).__name__}: {exc}")
            failed += 1

    tmp = Path(tempfile.mkdtemp(prefix="mmi_test_"))
    try:
        vault = tmp / "vault"
        vault.mkdir()
        img = tmp / "scan.png"
        img.write_bytes(b"\x89PNG fake")
        aud = tmp / "talk.mp3"
        aud.write_bytes(b"ID3 fake")
        txt = tmp / "notes.txt"
        txt.write_text("x")

        def shim(name: str, body: str) -> str:
            path = tmp / name
            path.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
            path.chmod(0o755)
            return str(path)

        ok_tess = shim("tess_ok", "print('HELLO OCR', end='')")
        ok_whisper = shim(
            "whisper_ok",
            "import sys, pathlib\n"
            "a = sys.argv\n"
            "out = a[a.index('--output_dir') + 1]\n"
            "pathlib.Path(out, pathlib.Path(a[1]).stem + '.txt').write_text('hello asr')",
        )
        bad_engine = shim("engine_bad", "import sys; sys.stderr.write('boom'); sys.exit(3)")

        def t_classify():
            assert classify(img) == "ocr" and classify(aud) == "asr"
            assert classify(txt, "vision") == "vision"
            try:
                classify(txt)
            except ValueError:
                return
            raise AssertionError("expected ValueError for .txt with kind=auto")

        def t_commands():
            c = build_command("ocr", "tesseract", img, tmp, None, "base")
            assert c == ["tesseract", str(img), "stdout", "-l", "eng"], c
            c = build_command("asr", "whisper", aud, tmp, "en", "tiny")
            assert c[:5] == ["whisper", str(aud), "--model", "tiny", "--output_format"], c
            assert c[-2:] == ["--language", "en"], c

        def t_dry_run_writes_nothing():
            rec = run_job(vault, img, engine_bin=ok_tess, apply=False)
            assert rec.status == "planned" and "stdout" in rec.command
            assert not _skill_dir(vault).exists(), "dry-run must not create files"

        def t_ocr_apply():
            rec = run_job(vault, img, engine_bin=ok_tess, apply=True)
            assert rec.status == "completed", rec
            out = vault / rec.output_file
            assert out.read_text() == "HELLO OCR"
            assert rec.chars == len("HELLO OCR")

        def t_asr_apply():
            rec = run_job(vault, aud, engine_bin=ok_whisper, apply=True)
            assert rec.status == "completed", rec
            assert (vault / rec.output_file).read_text() == "hello asr"

        def t_engine_failure():
            rec = run_job(vault, img, engine_bin=bad_engine, apply=True)
            assert rec.status == "failed" and "exited 3" in rec.error and "boom" in rec.error, rec

        def t_engine_missing():
            import os
            old = os.environ.get("PATH", "")
            os.environ["PATH"] = str(tmp / "empty")
            try:
                rec = run_job(vault, img, apply=True)
            finally:
                os.environ["PATH"] = old
            assert rec.status == "engine-missing" and "tesseract" in rec.error, rec

        def with_path(directory: Path, fn):
            import os
            old = os.environ.get("PATH", "")
            os.environ["PATH"] = str(directory)
            try:
                return fn()
            finally:
                os.environ["PATH"] = old

        def t_engine_invalid():
            # a `whisper` that is really some other tool must be rejected, not run
            d = tmp / "fakebin"
            d.mkdir(exist_ok=True)
            fake = d / "whisper"
            fake.write_text(f"#!{sys.executable}\nprint('usage: hermes [-h] [--version]')\n")
            fake.chmod(0o755)
            rec = with_path(d, lambda: run_job(vault, aud, apply=True))
            assert rec.status == "engine-invalid" and "does not look like the real whisper" in rec.error, rec

        def t_engine_probe_accepts_genuine():
            d = tmp / "goodbin"
            d.mkdir(exist_ok=True)
            good = d / "tesseract"
            good.write_text(f"#!{sys.executable}\nimport sys\n"
                            "print('Usage: tesseract ... --list-langs' if '--help' in sys.argv else 'PROBED OCR', end='')\n")
            good.chmod(0o755)
            rec = with_path(d, lambda: run_job(vault, img, apply=True))
            assert rec.status == "completed" and (vault / rec.output_file).read_text() == "PROBED OCR", rec

        def t_vision_handoff():
            rec = run_job(vault, img, kind="vision", apply=True)
            assert rec.status == "pending-agent" and not rec.output_file

        def t_records_deduped():
            run_job(vault, img, engine_bin=ok_tess, apply=True)
            run_job(vault, img, engine_bin=ok_tess, apply=True)
            ids = [r["id"] for r in _load_json(_skill_dir(vault) / "records.json")]
            assert len(ids) == len(set(ids)), "same job must not create duplicate records"

        def t_adr():
            rec = ADRecord(id=_record_id("adr", "t"), title="Optional multimodal intake", status="proposed")
            _save_json(_skill_dir(vault) / "adrs.json", [rec.to_dict()])
            assert _load_json(_skill_dir(vault) / "adrs.json")[0]["title"] == "Optional multimodal intake"

        check("kind classification by extension / override", t_classify)
        check("engine command construction (tesseract, whisper)", t_commands)
        check("dry-run writes nothing", t_dry_run_writes_nothing)
        check("OCR --apply with engine shim -> output file", t_ocr_apply)
        check("ASR --apply with engine shim -> transcript file", t_asr_apply)
        check("engine failure captured (exit code + stderr)", t_engine_failure)
        check("missing engine -> engine-missing + install hint", t_engine_missing)
        check("wrong program named `whisper` -> engine-invalid, not run", t_engine_invalid)
        check("genuine engine on PATH passes the --help probe", t_engine_probe_accepts_genuine)
        check("vision -> pending-agent handoff, never executed", t_vision_handoff)
        check("re-running a job does not duplicate records", t_records_deduped)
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
    if not args.command:
        print("No command specified. Use: multimodal-intake, adr, stats, or --test.")
        return 1
    vault = Path(args.vault)
    if not vault.exists():
        print(f"Error: vault not found: {vault}")
        return 1

    if args.command == "multimodal-intake":
        if args.list:
            for key, desc in KINDS.items():
                print(f"  {key} — {desc}")
            return 0
        if args.detect:
            for name in ENGINE_FOR_KIND.values():
                path, problem = engine_status(name)
                print(f"  {name}: {path} (verified)" if not problem else f"  {name}: UNAVAILABLE — {problem}")
            print("  vision: handled by the agent's own vision toolset (not a CLI)")
            return 0
        if args.run:
            if not args.source:
                print("--source is required for --run")
                return 1
            try:
                rec = run_job(vault, Path(args.source), args.kind, args.engine_bin,
                              args.language, args.model, args.apply, args.timeout)
            except (FileNotFoundError, ValueError) as exc:
                print(f"Error: {exc}")
                return 1
            prefix = "" if args.apply else "[DRY-RUN] "
            print(f"{prefix}{rec.kind} job {rec.id}: {rec.status}")
            print(f"  source:  {rec.source}")
            print(f"  engine:  {rec.engine}")
            print(f"  command: {rec.command}")
            if rec.output_file:
                print(f"  output:  {rec.output_file} ({rec.chars} chars)")
            if rec.error:
                print(f"  error:   {rec.error}")
            if not args.apply and rec.status == "planned":
                print("  (nothing executed or written; re-run with --apply)")
            return 0 if rec.status in {"planned", "completed", "pending-agent"} else 2
        print("No action specified. Use --list, --detect or --run.")
        return 1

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
        records = _load_json(_skill_dir(vault) / "records.json")
        by_status: dict[str, int] = {}
        for r in records:
            by_status[r["status"]] = by_status.get(r["status"], 0) + 1
        print(json.dumps({"jobs": len(records), "by_status": by_status,
                          "engines": {k: bool(v) for k, v in detect_engines().items()}}, indent=2))
        return 0

    print("Unknown command.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
