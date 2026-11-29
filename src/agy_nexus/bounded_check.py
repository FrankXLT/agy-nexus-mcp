#!/usr/bin/env python3
"""
agy_nexus.bounded_check — Runner-agnostic Bounded Check Digest & scratch logger.

Executes test/typecheck/lint commands with process-group cleanup, persists raw
output (0600) to session scratch or fallback temp log, parses runner-specific
summaries, and emits a strict <=1500-byte digest. Zero external dependencies.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json, os, re, signal, subprocess, tempfile, time
from pathlib import Path
from typing import Any

MAX_DIGEST_BYTES = 1500
TIMEOUT_EXIT_CODE = 124
SUPPORTED_RUNNERS = ("auto", "pytest", "gotest", "vitest", "jest", "cargotest", "tsc", "lint", "generic")

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_CONV_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,80}$")
_SLUG_RE = re.compile(r"[^a-z0-9_-]+")
_LINT_TOOLS = frozenset({"ruff", "flake8", "mypy", "eslint", "golangci-lint", "clippy", "clang-tidy", "cppcheck"})

_PYTEST_SUMMARY_RE = re.compile(r"^=+\s*(.+?)\s*=+\s*$")
_PYTEST_COUNT_RE = re.compile(r"(\d+)\s+(passed|failed|errors?|skipped|warnings?|xfailed|xpassed)\b")
_PYTEST_DUR_RE = re.compile(r"\bin\s+([\d.]+s)\b")
_GOTEST_STAT_RE = re.compile(r"^\s*---\s+(PASS|FAIL|SKIP):\s+(\S+)(?:\s+\(([\d.]+s)\))?")
_GOTEST_PKG_RE = re.compile(r"^(ok|FAIL)\s+(\S+)\s*(?:([\d.]+s|\(cached\)|\[[^\]]+\]))?")
_CARGO_RES_RE = re.compile(
    r"^test result:\s+(ok|FAILED)\.\s+(\d+)\s+passed;\s+(\d+)\s+failed;"
    r"\s+(\d+)\s+ignored;\s+(\d+)\s+measured;\s+(\d+)\s+filtered out(?:;\s+finished in\s+([\d.]+s))?"
)
_TSC_DIAG_RE = re.compile(r"^(.+?)(?:\((\d+),(\d+)\):|:(\d+):(\d+)\s+-)\s+(error|warning)\s+(TS\d+):\s+(.+)$")
_LINT_STD_RE = re.compile(
    r"^(.+?):(\d+)(?::(\d+))?:\s*(?:(error|warning|note|style|performance|portability):?\s+)?"
    r"(?:\[([A-Za-z0-9_./-]+)\]\s+)?(.+?)(?:\s+\[([A-Za-z0-9_./-]+)\])?$"
)
_CLIPPY_HEAD_RE = re.compile(r"^(error|warning)(?:\[([A-Z]\d+)\])?:\s+(.+)$", re.M)
_CLIPPY_LOC_RE = re.compile(r"^\s*-->\s+(.+?):(\d+):(\d+)\s*$")
_ESLINT_ITEM_RE = re.compile(r"^\s+(\d+):(\d+)\s+(error|warning)\s+(.+?)\s{2,}(\S+)\s*$")
_ESLINT_SUM_RE = re.compile(r"(\d+)\s+problems?\s+\((\d+)\s+errors?,\s+(\d+)\s+warnings?\)")
_OUTPUT_DETECT_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("pytest", re.compile(r"={3,}\s*.*\b(passed|failed|skipped|errors?)\b.*={3,}")),
    ("gotest", re.compile(r"^(?:---|===)\s+(?:RUN|PASS|FAIL|SKIP)\b", re.M)),
    ("cargotest", re.compile(r"^test result:\s+(?:ok|FAILED)\.", re.M)),
    ("vitest", re.compile(r"^\s*Test Files\s+\d+", re.M)),
    ("jest", re.compile(r"^\s*Test Suites:\s+\d+", re.M)),
    ("tsc", re.compile(r"\berror TS\d+:")),
    ("lint", _ESLINT_SUM_RE),
    ("lint", _CLIPPY_HEAD_RE),
    ("lint", re.compile(r"^.+?:\d+(?::\d+)?:\s+(?:error|warning|[A-Z]\d{3,4})\b", re.M)),
)


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text).replace("\r\n", "\n").replace("\r", "\n")


def _is_valid_conv_id(conv_id: str) -> bool:
    if not conv_id or not isinstance(conv_id, str):
        return False
    clean = conv_id.strip()
    if ".." in clean or "/" in clean or "\\" in clean:
        return False
    try:
        from agy_nexus.sessions import validate_conv_id

        return bool(validate_conv_id(clean))
    except Exception:
        return bool(_CONV_ID_RE.match(clean))


def _resolve_brain_dir() -> Path:
    if env_brain := os.getenv("AGY_BRAIN_DIR", "").strip():
        return Path(env_brain).expanduser()
    if env_data := os.getenv("AGY_DATA_DIR", "").strip():
        return Path(env_data).expanduser() / "brain"
    try:
        from agy_nexus.config import AGY_BRAIN_DIR

        return Path(AGY_BRAIN_DIR)
    except Exception:
        return Path.home() / ".gemini" / "antigravity" / "brain"


def _resolve_log_path(cmd: list[str], runner: str, conv_id: str = "", log_dir: str | None = None) -> Path:
    exe = Path(cmd[0]).name.lower() if cmd else "check"
    base = runner.lower() if runner and runner not in ("auto", "generic") else exe
    slug = (_SLUG_RE.sub("_", base).strip("_-") or "check")[:32]
    filename = f"check_{slug}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')}.log"

    target_dir: Path | None = None
    if conv_id and _is_valid_conv_id(conv_id):
        sess_dir = _resolve_brain_dir() / conv_id.strip()
        if sess_dir.is_dir():
            target_dir = sess_dir / "scratch"
    if target_dir is None:
        uid = getattr(os, "getuid", lambda: 0)()
        target_dir = Path(log_dir).expanduser() if log_dir else (Path(tempfile.gettempdir()) / f"agy-check-digest-{uid}")
    target_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(target_dir, 0o700)
    except OSError:
        pass
    return target_dir / filename


def _write_raw_log(log_path: Path, content: str) -> None:
    """Write raw log content cleanly with 0600 permissions and symlink protection."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(log_path), flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as fh:
        fh.write(content)
    try:
        os.chmod(log_path, 0o600)
    except OSError:
        pass


def _terminate_process_group(proc: subprocess.Popen[str]) -> None:
    """Terminate subprocess and any child process group cleanly across platforms."""
    if proc.poll() is not None:
        return
    steps = (
        [(lambda s=sig: os.killpg(proc.pid, s)) for sig in (signal.SIGTERM, signal.SIGKILL)]
        if os.name != "nt"
        else [proc.terminate, proc.kill]
    )
    for step in steps:
        try:
            step()
            proc.wait(timeout=2)
            return
        except ProcessLookupError:
            return
        except (OSError, subprocess.TimeoutExpired):
            continue


def _execute_command(cmd: list[str], cwd: str | None, timeout: int) -> tuple[int, str, bool, float]:
    """Run command capturing combined stdout+stderr with timeout and process-group cleanup."""
    kwargs: dict[str, Any] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "cwd": cwd or None,
    }
    if os.name != "nt":
        kwargs["start_new_session"] = True
    else:
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

    t0 = time.monotonic()
    try:
        proc = subprocess.Popen(cmd, **kwargs)
    except FileNotFoundError:
        return 127, f"Command not found: {cmd[0]}\n", False, time.monotonic() - t0
    except OSError as exc:
        return 126, f"Failed to execute {cmd[0]}: {exc}\n", False, time.monotonic() - t0

    try:
        out, _ = proc.communicate(timeout=max(1, int(timeout)))
        return int(proc.returncode or 0), out or "", False, time.monotonic() - t0
    except subprocess.TimeoutExpired as exc:
        partial = exc.output if isinstance(exc.output, str) else (exc.output or b"").decode("utf-8", "replace")
        _terminate_process_group(proc)
        try:
            tail, _ = proc.communicate(timeout=2)
        except Exception:
            tail = ""
        return TIMEOUT_EXIT_CODE, f"{partial}{tail}\n[bounded_check] Timed out after {timeout}s\n", True, time.monotonic() - t0
    except KeyboardInterrupt:
        _terminate_process_group(proc)
        raise


def detect_runner(cmd: list[str] | None = None, output: str = "") -> str:
    """Detect test/lint/typecheck runner from command tokens first, then output."""
    tokens = [Path(t).name.lower() for t in (cmd or []) if t]
    if any("pytest" in t or t == "py.test" for t in tokens):
        return "pytest"
    if len(tokens) >= 2 and tokens[0] == "go" and tokens[1] == "test":
        return "gotest"
    if len(tokens) >= 2 and tokens[0] == "cargo":
        if tokens[1] == "test":
            return "cargotest"
        if tokens[1] == "clippy":
            return "lint"
    for name in ("vitest", "jest", "tsc"):
        if any(t == name or t.endswith(f"/{name}") for t in tokens):
            return name
    if any(t in _LINT_TOOLS for t in tokens):
        return "lint"

    clean = _strip_ansi(output)
    for runner_name, pattern in _OUTPUT_DETECT_RULES:
        if pattern.search(clean):
            return runner_name
    return "generic"


def _empty_counts() -> dict[str, Any]:
    return {"passed": None, "failed": None, "skipped": None, "errors": None, "warnings": None, "duration": None}


def _inc(counts: dict[str, Any], key: str, amount: int = 1) -> None:
    counts[key] = (counts[key] or 0) + amount


def _append_unique(items: list[str], text: str, limit: int = 25) -> None:
    clean = " ".join(text.strip().split())
    if clean and clean not in items and len(items) < limit:
        items.append(clean[:220])


def _parse_pytest(lines: list[str]) -> tuple[dict[str, Any], list[str], str]:
    counts, failures, summary = _empty_counts(), [], ""
    for line in lines:
        s = line.strip()
        if s.startswith(("FAILED ", "ERROR ")) or line.startswith("E   "):
            _append_unique(failures, s)
        m_sum = _PYTEST_SUMMARY_RE.match(s)
        if m_sum and _PYTEST_COUNT_RE.search(m_sum.group(1)):
            summary = m_sum.group(1)
            for val, key in _PYTEST_COUNT_RE.findall(summary):
                norm = "errors" if key.startswith("error") else ("warnings" if key.startswith("warning") else key)
                if norm in counts:
                    _inc(counts, norm, int(val))
            m_dur = _PYTEST_DUR_RE.search(summary)
            if m_dur:
                counts["duration"] = m_dur.group(1)
    return counts, failures, summary


def _parse_gotest(lines: list[str]) -> tuple[dict[str, Any], list[str], str]:
    counts, failures = _empty_counts(), []
    pkg_fail = pkg_pass = 0
    in_fail = False
    for line in lines:
        s = line.strip()
        m_stat = _GOTEST_STAT_RE.match(line)
        if m_stat:
            kind, name, _ = m_stat.groups()
            in_fail = kind == "FAIL"
            if kind == "PASS":
                _inc(counts, "passed")
            elif kind == "FAIL":
                _inc(counts, "failed")
                _append_unique(failures, f"FAIL {name}")
            elif kind == "SKIP":
                _inc(counts, "skipped")
            continue
        m_pkg = _GOTEST_PKG_RE.match(s)
        if m_pkg:
            in_fail = False
            status, pkg, dur = m_pkg.groups()
            if status == "FAIL":
                pkg_fail += 1
                _append_unique(failures, f"FAIL {pkg}")
            else:
                pkg_pass += 1
            if dur and not dur.startswith(("(", "[")):
                counts["duration"] = dur
            continue
        if (in_fail and (".go:" in s or s.startswith(("panic:", "Error:", "expected", "got:", "want:")))
                and not s.startswith(("goroutine ", "created by "))):
            _append_unique(failures, s)
        elif s.startswith("panic:"):
            _append_unique(failures, s)
    if counts["passed"] is None and pkg_pass:
        counts["passed"] = pkg_pass
    if counts["failed"] is None and pkg_fail:
        counts["failed"] = pkg_fail
    return counts, failures, ""


def _parse_js_test(lines: list[str]) -> tuple[dict[str, Any], list[str], str]:
    counts, failures, summary = _empty_counts(), [], ""
    for line in lines:
        s = line.strip()
        if s.startswith(("Tests:", "Tests ")):
            summary = s
            for key in ("passed", "failed", "skipped"):
                m = re.search(rf"(\d+)\s+{key}\b", s)
                if m:
                    counts[key] = int(m.group(1))
        elif s.startswith(("Duration ", "Time:")):
            m_d = re.search(r"([\d.]+\s*m?s)\b", s)
            if m_d:
                counts["duration"] = m_d.group(1).replace(" ", "")
        elif s.startswith(("FAIL ", "× ", "✕ ", "● ", "AssertionError", "Error:", "Expected:", "Received:")):
            _append_unique(failures, s)
    return counts, failures, summary


def _parse_cargotest(lines: list[str]) -> tuple[dict[str, Any], list[str], str]:
    counts, failures, summary = _empty_counts(), [], ""
    in_failures = False
    for line in lines:
        s = line.strip()
        m_res = _CARGO_RES_RE.match(s)
        if m_res:
            _, p, f, ign, _, _, dur = m_res.groups()
            _inc(counts, "passed", int(p))
            _inc(counts, "failed", int(f))
            _inc(counts, "skipped", int(ign))
            if dur:
                counts["duration"] = dur
            summary, in_failures = s, False
        elif s == "failures:":
            in_failures = True
        elif s.startswith("test ") and s.endswith("... FAILED"):
            _append_unique(failures, s)
        elif "panicked at " in s:
            _append_unique(failures, s)
        elif in_failures and line.startswith("    ") and s:
            _append_unique(failures, f"FAILED {s}")
    return counts, failures, summary


def _parse_tsc(lines: list[str]) -> tuple[dict[str, Any], list[str], str]:
    counts, failures, summary = _empty_counts(), [], ""
    for line in lines:
        s = line.strip()
        m = _TSC_DIAG_RE.match(s)
        if m:
            fpath, l1, c1, l2, c2, sev, code, msg = m.groups()
            _inc(counts, "warnings" if sev == "warning" else "errors")
            _append_unique(failures, f"{fpath}:{l1 or l2}:{c1 or c2} {code} {msg}")
            continue
        m_found = re.match(r"^Found\s+(\d+)\s+errors?", s)
        if m_found:
            counts["errors"] = int(m_found.group(1))
            summary = s
    return counts, failures, summary


def _parse_lint(lines: list[str]) -> tuple[dict[str, Any], list[str], str]:
    counts, failures, summary = _empty_counts(), [], ""
    eslint_file = ""
    clippy_pending: tuple[str, str, str] | None = None
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if m_clip := _CLIPPY_HEAD_RE.match(s):
            clippy_pending = (m_clip.group(1), m_clip.group(2) or "", m_clip.group(3))
        elif clippy_pending and (m_loc := _CLIPPY_LOC_RE.match(line)):
            sev, code, msg = clippy_pending
            _inc(counts, "warnings" if sev == "warning" else "errors")
            _append_unique(failures, f"{m_loc.group(1)}:{m_loc.group(2)}:{m_loc.group(3)} {f'{code} ' if code else ''}{msg}")
            clippy_pending = None
        elif m_esum := _ESLINT_SUM_RE.search(s):
            counts["errors"], counts["warnings"], summary = int(m_esum.group(2)), int(m_esum.group(3)), s
        elif eslint_file and (m_eitem := _ESLINT_ITEM_RE.match(line)):
            ln, col, sev, msg, rule = m_eitem.groups()
            _inc(counts, "warnings" if sev == "warning" else "errors")
            _append_unique(failures, f"{eslint_file}:{ln}:{col} {rule} {msg}")
        elif not line[0].isspace() and re.match(r"^(?:[A-Za-z]:)?[^\s:]+\.\w{1,8}$", s):
            eslint_file = s
        elif m_std := _LINT_STD_RE.match(s):
            fpath, ln, col, sev, r1, msg, r2 = m_std.groups()
            _inc(counts, "warnings" if sev == "warning" else "errors")
            loc = f"{fpath}:{ln}:{col}" if col else f"{fpath}:{ln}"
            _append_unique(failures, f"{loc} {r1 or r2 or ''} {msg}".replace("  ", " "))
        elif m_rf := re.match(r"^Found\s+(\d+)\s+errors?", s):
            counts["errors"], summary = int(m_rf.group(1)), s
    return counts, failures, summary


def _parse_generic(lines: list[str], exit_code: int) -> tuple[dict[str, Any], list[str], str]:
    counts, failures = _empty_counts(), []
    if exit_code != 0:
        pat = re.compile(r"\b(error|fail|failed|fatal|exception|panic|traceback)\b", re.I)
        for line in lines:
            if line.strip() and pat.search(line):
                _append_unique(failures, line)
        if not failures:
            for line in lines[-5:]:
                if line.strip():
                    _append_unique(failures, line)
    return counts, failures, ""


def parse_check_output(
    output: str, runner: str = "auto", cmd: list[str] | None = None, exit_code: int = 0,
) -> dict[str, Any]:
    """Parse raw command output into structured counts and concise diagnostics."""
    resolved = runner if runner and runner != "auto" else detect_runner(cmd, output)
    if resolved not in SUPPORTED_RUNNERS or resolved == "auto":
        resolved = "generic"
    lines = _strip_ansi(output).splitlines()
    parsers = {
        "pytest": _parse_pytest, "gotest": _parse_gotest, "vitest": _parse_js_test,
        "jest": _parse_js_test, "cargotest": _parse_cargotest, "tsc": _parse_tsc, "lint": _parse_lint,
    }
    counts, failures, summary = parsers[resolved](lines) if resolved in parsers else _parse_generic(lines, exit_code)
    if exit_code != 0 and not failures and resolved in parsers:
        _, failures, gen_sum = _parse_generic(lines, exit_code)
        summary = summary or gen_sum
    return {"runner": resolved, "counts": counts, "failures": failures, "summary": summary}


def _truncate_utf8(text: str, max_bytes: int) -> str:
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    if max_bytes <= 0:
        return ""
    suffix = "..." if max_bytes >= 6 else ""
    return f"{raw[: max_bytes - len(suffix)].decode('utf-8', errors='ignore')}{suffix}"


def _format_json_digest(result: dict[str, Any], cap: int) -> str:
    counts = {k: v for k, v in (result.get("counts") or {}).items() if v is not None}
    payload: dict[str, Any] = {
        "status": result.get("status", "FAIL"), "runner": result.get("runner", "generic"),
        "exit_code": result.get("exit_code", 1), "timed_out": bool(result.get("timed_out", False)),
        "counts": counts, "log_path": result.get("log_path", ""), "failures": list(result.get("failures") or []),
    }
    dump = lambda obj: json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    if len((rendered := dump(payload)).encode("utf-8")) <= cap:
        return rendered
    payload["truncated"] = True
    while payload["failures"] and len(dump(payload).encode("utf-8")) > cap:
        payload["failures"].pop()
    if len((rendered := dump(payload)).encode("utf-8")) <= cap:
        return rendered
    payload["log_path"] = Path(str(payload["log_path"])).name
    if len((rendered := dump(payload)).encode("utf-8")) <= cap:
        return rendered
    rendered = dump({"status": payload["status"], "runner": payload["runner"], "exit_code": payload["exit_code"]})
    return rendered if len(rendered.encode("utf-8")) <= cap else _truncate_utf8(rendered, cap)


def _format_text_digest(result: dict[str, Any], cap: int) -> str:
    counts = result.get("counts") or {}
    c_parts = [f"{k}={counts[k]}" for k in ("passed", "failed", "skipped", "errors", "warnings", "duration") if counts.get(k) is not None]
    header = (
        f"STATUS {result.get('status', 'FAIL')} | runner={result.get('runner', 'generic')} "
        f"| exit={result.get('exit_code', 1)} | {' '.join(c_parts) or 'counts=none'} | log={result.get('log_path', '')}"
    )
    failures: list[str] = list(result.get("failures") or [])
    if not failures:
        return _truncate_utf8(header, cap)

    included: list[str] = []
    for item in failures:
        if len(f"{header} | failures: {'; '.join(included + [item])}".encode("utf-8")) <= cap:
            included.append(item)
        else:
            break
    if not included and len(header.encode("utf-8")) + 16 < cap:
        included.append(_truncate_utf8(failures[0], cap - len(f"{header} | failures: ".encode("utf-8"))))
    if not included:
        return _truncate_utf8(header, cap)

    rem = len(failures) - len(included)
    full = f"{header} | failures: {'; '.join(included)}" + (f" (+{rem} more)" if rem > 0 else "")
    return full if len(full.encode("utf-8")) <= cap else _truncate_utf8(f"{header} | failures: {'; '.join(included)}", cap)


def format_bounded_digest(result: dict[str, Any], max_bytes: int = MAX_DIGEST_BYTES, json_mode: bool = False) -> str:
    """Format parsed check result strictly within min(max_bytes, 1500) UTF-8 bytes."""
    cap = min(max(1, int(max_bytes)), MAX_DIGEST_BYTES)
    return _format_json_digest(result, cap) if json_mode else _format_text_digest(result, cap)


def run_bounded_check(
    cmd: list[str], runner: str = "auto", cwd: str | None = None, timeout: int = 180,
    conv_id: str = "", log_dir: str | None = None, max_bytes: int = MAX_DIGEST_BYTES, json_mode: bool = False,
) -> dict[str, Any]:
    """Execute command, persist full raw output, parse diagnostics, and build bounded digest."""
    if not cmd:
        raise ValueError("cmd must be a non-empty list of command arguments")
    exit_code, raw_output, timed_out, duration_s = _execute_command(cmd, cwd=cwd, timeout=timeout)
    parsed = parse_check_output(raw_output, runner=runner, cmd=cmd, exit_code=exit_code)
    if parsed["counts"].get("duration") is None:
        parsed["counts"]["duration"] = f"{duration_s:.2f}s"

    log_path = _resolve_log_path(cmd, parsed["runner"], conv_id=conv_id, log_dir=log_dir)
    _write_raw_log(log_path, raw_output)
    result: dict[str, Any] = {
        "status": "PASS" if exit_code == 0 else "FAIL", "runner": parsed["runner"],
        "exit_code": exit_code, "timed_out": timed_out, "counts": parsed["counts"],
        "failures": parsed["failures"], "summary": parsed["summary"],
        "log_path": str(log_path), "duration_s": round(duration_s, 3),
        "raw_bytes": len(raw_output.encode("utf-8", errors="replace")),
    }
    result["digest"] = format_bounded_digest(result, max_bytes=max_bytes, json_mode=json_mode)
    return result
