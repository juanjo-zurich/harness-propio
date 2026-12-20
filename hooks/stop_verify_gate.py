#!/usr/bin/env python3
"""Antigravity Stop hook: enforces opt-in verify.sh, stack auto-verify, and Engram mem_save.

Set HARNESS_HOOKS_ENABLED=0 (or false/no/off) to disable at runtime.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any

DISABLED_VALUES = frozenset({"0", "false", "no", "off"})

GIT_TIMEOUT_S = 1.5
MARKER_FILENAME = ".verify_last_run"
ENGRAM_SAVE_TOOLS = frozenset({"mem_save", "mem_session_summary"})
ENGRAM_CLI_SAVE_RE = re.compile(r"\bengram\s+save\b")
AUTO_VERIFY_CMD_RE = re.compile(
    r"(?:"
    r"\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:test|lint|typecheck|check-types|check|build)\b"
    r"|\b(?:pytest|py\.test|mypy|pyright|ruff|flake8|tsc|eslint|biome|vitest|jest|playwright)\b"
    r"|\bpython3?\s+-m\s+(?:unittest|pytest|py_compile|mypy)\b"
    r"|\bgo\s+(?:test|vet|build)\b"
    r"|\bcargo\s+(?:test|check|clippy|build)\b"
    r"|\b(?:make|just)\s+(?:test|check|lint|verify)\b"
    r"|\bbash\s+-n\b"
    r")"
)
WRITE_TOOL_NAMES = frozenset({
    "write_file",
    "write_to_file",
    "edit_file",
    "replace_file_content",
    "multi_replace_file_content",
})
DOC_BASENAMES = frozenset({"license", "license.md", "license.txt", ".gitignore"})
GAUNTLET_MARKERS = ("blind_pair.py", "gauntlet-loop")
SUBAGENT_TOOL_NAMES = frozenset({"invoke_subagent", "agent", "task", "spawn_agent"})
GOLDFISH_MARKERS = ("egm-", "goldfish")


def get_egm_min_files() -> int:
    """Returns min distinct edited code files to trigger EGM hint/drift check (0 disables)."""
    raw = os.environ.get("HARNESS_EGM_MIN_FILES", "4").strip()
    try:
        val = int(raw)
        return val if val >= 0 else 4
    except ValueError:
        return 4


def is_egm_enforce_disabled() -> bool:
    return os.environ.get("HARNESS_EGM_ENFORCE", "1").strip().lower() in DISABLED_VALUES


def hooks_disabled() -> bool:
    return os.environ.get("HARNESS_HOOKS_ENABLED", "1").strip().lower() in DISABLED_VALUES


def resolve_engram_db_path() -> Path:
    """Resolves Engram SQLite DB path honoring ENGRAM_DATA_DIR."""
    data_dir = os.environ.get("ENGRAM_DATA_DIR", "").strip()
    base = Path(data_dir).expanduser() if data_dir else Path.home() / ".engram"
    return base / "engram.db"


def find_engram_bin() -> str | None:
    """Locates the Engram binary across PATH and standard macOS/Linux prefixes."""
    found = shutil.which("engram")
    if found:
        return found
    candidates = (
        Path("/opt/homebrew/bin/engram"),
        Path("/usr/local/bin/engram"),
        Path.home() / ".local" / "bin" / "engram",
        Path.home() / "go" / "bin" / "engram",
    )
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def is_engram_available() -> bool:
    """Returns True if Engram is explicitly enabled, DB exists, or CLI is installed."""
    if os.environ.get("ENGRAM_FORCE_ENABLE") == "1":
        return True
    if resolve_engram_db_path().is_file():
        return True
    return find_engram_bin() is not None


def _run_git(repo_dir: str, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout


def _find_git_root(candidate: str) -> str | None:
    if not candidate or not os.path.isdir(candidate):
        return None
    out = _run_git(candidate, "rev-parse", "--show-toplevel")
    return out.strip() if out else None


def _resolve_git_dir(repo_root: str) -> str | None:
    out = _run_git(repo_root, "rev-parse", "--git-dir")
    if not out:
        return None
    git_dir = out.strip()
    return git_dir if os.path.isabs(git_dir) else os.path.join(repo_root, git_dir)


def find_verify_script(repo_root: str) -> str | None:
    """Returns relative path to opt-in verify.sh if present, else None."""
    for rel in ("scripts/verify.sh", "verify.sh"):
        if os.path.isfile(os.path.join(repo_root, rel)):
            return rel
    return None


def has_egm_designs(repo_root: str) -> bool:
    """Returns True if docs/designs/ contains at least one markdown design file."""
    designs_dir = Path(repo_root) / "docs" / "designs"
    return designs_dir.is_dir() and any(designs_dir.glob("*.md"))


def has_egm_artifacts(repo_root: str) -> bool:
    """Returns True if docs/designs/*.md or active EGM drafts exist."""
    if has_egm_designs(repo_root):
        return True
    return any(
        os.path.isfile(os.path.join(repo_root, name))
        for name in ("concepts_brief.md", "design_draft.md")
    )


def is_egm_designs_dirty(repo_root: str) -> bool:
    """Returns True if docs/designs/ or an EGM draft/drift report has uncommitted edits."""
    out = _run_git(
        repo_root,
        "status",
        "--porcelain",
        "--",
        "docs/designs",
        "concepts_brief.md",
        "design_draft.md",
    )
    if out and out.strip():
        return True
    status_all = _run_git(repo_root, "status", "--porcelain", "-uall") or ""
    return any("_drift_report.md" in line.lower() for line in status_all.splitlines())


def _extract_write_path(args: dict[str, Any]) -> str:
    for key in ("Path", "TargetFile", "path", "file_path"):
        value = args.get(key)
        if isinstance(value, str):
            unquoted = _unquote_arg(value)
            if unquoted:
                return unquoted
    return ""


def _is_final_design_path(path: str) -> bool:
    normalized = path.replace("\\", "/").lower()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    in_designs = normalized.startswith("docs/designs/") or "/docs/designs/" in normalized
    return in_designs and normalized.endswith(".md")


def _is_goldfish_subagent_call(name: str, args: dict[str, Any]) -> bool:
    if name not in SUBAGENT_TOOL_NAMES:
        return False
    for value in args.values():
        if isinstance(value, str):
            low = _unquote_arg(value).lower()
            if any(marker in low for marker in GOLDFISH_MARKERS):
                return True
    return False


def _is_egm_doc_path(path: str) -> bool:
    normalized = path.replace("\\", "/").lower().rstrip("/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    base = os.path.basename(normalized)
    if base in ("concepts_brief.md", "design_draft.md") or base.endswith("_drift_report.md"):
        return True
    return normalized.startswith("docs/designs/") or "/docs/designs/" in normalized


def detect_stack_verify_commands(repo_root: str) -> list[str]:
    """Detects stack verification commands from project manifests when verify.sh is absent."""
    cmds: list[str] = []

    def _add(cmd: str) -> None:
        if cmd and cmd not in cmds:
            cmds.append(cmd)

    pkg_path = os.path.join(repo_root, "package.json")
    if os.path.isfile(pkg_path):
        try:
            with open(pkg_path, "r", encoding="utf-8") as fh:
                pkg = json.load(fh)
        except (OSError, json.JSONDecodeError):
            pkg = {}
        scripts = pkg.get("scripts") if isinstance(pkg, dict) else None
        if isinstance(scripts, dict):
            if os.path.isfile(os.path.join(repo_root, "pnpm-lock.yaml")):
                runner = "pnpm"
            elif os.path.isfile(os.path.join(repo_root, "yarn.lock")):
                runner = "yarn"
            elif os.path.isfile(os.path.join(repo_root, "bun.lock")) or os.path.isfile(
                os.path.join(repo_root, "bun.lockb")
            ):
                runner = "bun"
            else:
                runner = "npm"
            for name in ("typecheck", "check-types", "lint", "test", "check"):
                script_val = scripts.get(name)
                if not isinstance(script_val, str) or not script_val.strip():
                    continue
                if "Error: no test specified" in script_val:
                    continue
                _add(f"{runner} test" if name == "test" else f"{runner} run {name}")

    pyproject_path = os.path.join(repo_root, "pyproject.toml")
    pytest_ini_path = os.path.join(repo_root, "pytest.ini")
    if os.path.isfile(pyproject_path) or os.path.isfile(pytest_ini_path):
        _add("pytest")
        if os.path.isfile(pyproject_path):
            try:
                content = Path(pyproject_path).read_text(encoding="utf-8", errors="replace").lower()
            except OSError:
                content = ""
            if "ruff" in content:
                _add("ruff check .")
            if "mypy" in content:
                _add("mypy .")

    if os.path.isfile(os.path.join(repo_root, "go.mod")):
        _add("go vet ./...")
        _add("go test ./...")

    if os.path.isfile(os.path.join(repo_root, "Cargo.toml")):
        _add("cargo check")
        _add("cargo test")

    return cmds


def _is_pure_doc_path(rel_path: str) -> bool:
    normalized = rel_path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if normalized.lower().startswith("docs/designs/"):
        return True
    basename = os.path.basename(normalized).lower()
    if basename.endswith(".md") or basename in DOC_BASENAMES:
        return True
    return False


def _list_modified_code_files(repo_root: str) -> list[str]:
    status = _run_git(repo_root, "status", "--porcelain", "-uall")
    if not status:
        return []
    files: list[str] = []
    for line in status.splitlines():
        if len(line) < 4:
            continue
        path_part = line[3:].strip()
        if " -> " in path_part:
            path_part = path_part.split(" -> ", 1)[1].strip()
        path_part = path_part.strip('"')
        if path_part and not _is_pure_doc_path(path_part):
            files.append(path_part)
    return files


def has_modified_code_files(repo_root: str) -> bool:
    """Returns True if git status shows modified/untracked non-doc files."""
    return bool(_list_modified_code_files(repo_root))


def newest_modified_code_mtime(repo_root: str) -> float | None:
    """Returns newest st_mtime across modified/untracked non-doc files, or None."""
    files = _list_modified_code_files(repo_root)
    if not files:
        return None
    newest: float | None = None
    for rel in files:
        full_path = os.path.join(repo_root, rel)
        try:
            mtime = os.stat(full_path).st_mtime
        except OSError:
            continue
        if newest is None or mtime > newest:
            newest = mtime
    return newest


def compute_workspace_diff_hash(repo_root: str) -> str:
    """Computes a canonical sha256 fingerprint of working tree state."""
    status = _run_git(repo_root, "status", "--porcelain", "-uall") or ""
    status_lines = "\n".join(sorted(line for line in status.splitlines() if line))

    diff = _run_git(repo_root, "diff", "HEAD")
    if diff is None:
        diff = _run_git(repo_root, "diff") or ""

    untracked_raw = _run_git(repo_root, "ls-files", "--others", "--exclude-standard") or ""
    untracked_meta: list[str] = []
    for rel in sorted(line for line in untracked_raw.splitlines() if line):
        full_path = os.path.join(repo_root, rel)
        try:
            st = os.stat(full_path)
            untracked_meta.append(f"{rel}:{st.st_size}:{st.st_mtime_ns}")
        except OSError:
            untracked_meta.append(f"{rel}:missing")

    payload = "\n---\n".join([status_lines, diff, "\n".join(untracked_meta)])
    return hashlib.sha256(payload.encode("utf-8", errors="replace")).hexdigest()


def is_verified_in_marker(repo_root: str) -> bool:
    """Returns True if .git/.verify_last_run shows PASSED for current workspace hash."""
    git_dir = _resolve_git_dir(repo_root)
    if not git_dir:
        return False
    marker_path = os.path.join(git_dir, MARKER_FILENAME)
    if not os.path.isfile(marker_path):
        return False
    try:
        with open(marker_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict):
        return False
    if data.get("status") != "PASSED":
        return False
    recorded_hash = data.get("diffHash")
    if not isinstance(recorded_hash, str) or not recorded_hash:
        return False
    return recorded_hash == compute_workspace_diff_hash(repo_root)


def _parse_timestamp(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        ts = float(value)
        return ts / 1000.0 if ts > 1e12 else ts
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        try:
            num = float(raw)
            return num / 1000.0 if num > 1e12 else num
        except ValueError:
            pass
        normalized = raw.replace("Z", "+00:00")
        if " " in normalized and "T" not in normalized:
            normalized = normalized.replace(" ", "T", 1)
        try:
            dt = datetime.datetime.fromisoformat(normalized)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return dt.timestamp()
        except ValueError:
            return None
    return None


def has_fresh_engram_observation(min_mtime: float) -> bool:
    """Returns True if Engram DB has an observation newer than min_mtime - 2s."""
    db_path = resolve_engram_db_path()
    if not db_path.is_file():
        return False

    uri = "file:" + urllib.parse.quote(str(db_path.resolve())) + "?mode=ro"
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=0.5)
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(observations)")
        cols = {str(row[1]) for row in cur.fetchall()}
        if not cols:
            return False

        where_sql = " WHERE (deleted_at IS NULL OR deleted_at = '')" if "deleted_at" in cols else ""
        ts_cols = [c for c in ("updated_at", "created_at") if c in cols]
        if ts_cols:
            select_sql = ", ".join(ts_cols)
            order_sql = ", ".join(f"{c} DESC" for c in ts_cols)
            cur.execute(
                f"SELECT {select_sql} FROM observations{where_sql} ORDER BY {order_sql} LIMIT 5"
            )
            rows = cur.fetchall()
            parsed_any = False
            for row in rows:
                for value in row:
                    ts = _parse_timestamp(value)
                    if ts is not None:
                        parsed_any = True
                        if ts >= min_mtime - 2.0:
                            return True
            if parsed_any:
                return False

        cur.execute(f"SELECT COUNT(*) FROM observations{where_sql}")
        row = cur.fetchone()
        count = int(row[0]) if row else 0
        if count > 0:
            return os.stat(db_path).st_mtime >= min_mtime - 2.0
        return False
    except (sqlite3.Error, OSError, ValueError):
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def _iter_transcript_tool_calls(entry: dict[str, Any]) -> list[tuple[str, dict[str, Any], bool]]:
    calls: list[tuple[str, dict[str, Any], bool]] = []
    has_error = bool(entry.get("error"))
    for key in ("toolCall", "tool_call"):
        obj = entry.get(key)
        if isinstance(obj, dict):
            name = str(obj.get("name") or "").lower()
            args = obj.get("args") if isinstance(obj.get("args"), dict) else {}
            calls.append((name, args, has_error))
    tool_calls = entry.get("tool_calls")
    if isinstance(tool_calls, list):
        for obj in tool_calls:
            if isinstance(obj, dict):
                name = str(obj.get("name") or "").lower()
                args = obj.get("args") if isinstance(obj.get("args"), dict) else {}
                calls.append((name, args, has_error))
    return calls


def _unquote_arg(value: Any) -> str:
    """Unwraps JSON-encoded string literals stored inside Antigravity transcript args."""
    if not isinstance(value, str):
        return str(value or "")
    stripped = value.strip()
    if len(stripped) >= 2 and stripped[0] == '"' and stripped[-1] == '"':
        try:
            decoded = json.loads(stripped)
            if isinstance(decoded, str):
                return decoded
        except json.JSONDecodeError:
            pass
    return stripped


def _is_engram_save_call(name: str, args: dict[str, Any]) -> bool:
    if any(token in name for token in ENGRAM_SAVE_TOOLS):
        return True
    if name == "call_mcp_tool":
        server = _unquote_arg(
            args.get("ServerName") or args.get("serverName") or args.get("server_name") or ""
        ).lower()
        tool = _unquote_arg(
            args.get("ToolName") or args.get("toolName") or args.get("tool_name") or ""
        ).lower()
        return server == "engram" and tool in ENGRAM_SAVE_TOOLS
    return False


def inspect_transcript_activity(transcript_path: str, verify_rel_path: str | None) -> dict[str, Any]:
    """Scans transcript JSONL for last edit, verify.sh run, and Engram save indices."""
    state: dict[str, Any] = {
        "exists": False,
        "has_user_turns": False,
        "last_edit_idx": -1,
        "turn_edit_idx": -1,
        "last_code_edit_idx": -1,
        "turn_code_edit_idx": -1,
        "last_egm_doc_idx": -1,
        "turn_egm_doc_idx": -1,
        "last_goldfish_idx": -1,
        "turn_goldfish_idx": -1,
        "last_final_design_idx": -1,
        "turn_final_design_idx": -1,
        "turn_code_files": set(),
        "all_code_files": set(),
        "is_gauntlet_turn": False,
        "is_gauntlet_session": False,
        "last_verify_idx": -1,
        "turn_verify_idx": -1,
        "last_verify_failed": False,
        "last_auto_verify_idx": -1,
        "turn_auto_verify_idx": -1,
        "last_engram_save_idx": -1,
        "turn_engram_save_idx": -1,
    }
    if not transcript_path or not os.path.isfile(transcript_path):
        return state

    state["exists"] = True
    seq = 0
    try:
        with open(transcript_path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(entry, dict):
                    continue
                if entry.get("type") == "USER_INPUT" and entry.get("source") == "USER_EXPLICIT":
                    state["has_user_turns"] = True
                    state["turn_edit_idx"] = -1
                    state["turn_code_edit_idx"] = -1
                    state["turn_egm_doc_idx"] = -1
                    state["turn_goldfish_idx"] = -1
                    state["turn_final_design_idx"] = -1
                    state["turn_code_files"] = set()
                    state["is_gauntlet_turn"] = False
                    state["turn_verify_idx"] = -1
                    state["turn_auto_verify_idx"] = -1
                    state["turn_engram_save_idx"] = -1
                    content_str = str(entry.get("content") or "").lower()
                    if any(m in content_str for m in GAUNTLET_MARKERS):
                        state["is_gauntlet_turn"] = True
                        state["is_gauntlet_session"] = True
                    continue
                for name, args, has_error in _iter_transcript_tool_calls(entry):
                    seq += 1
                    if name in WRITE_TOOL_NAMES:
                        state["last_edit_idx"] = seq
                        state["turn_edit_idx"] = seq
                        write_path = _extract_write_path(args)
                        if write_path and _is_final_design_path(write_path):
                            state["last_final_design_idx"] = seq
                            state["turn_final_design_idx"] = seq
                        if write_path and _is_egm_doc_path(write_path):
                            state["last_egm_doc_idx"] = seq
                            state["turn_egm_doc_idx"] = seq
                        elif not write_path or not _is_pure_doc_path(write_path):
                            state["last_code_edit_idx"] = seq
                            state["turn_code_edit_idx"] = seq
                            if write_path:
                                norm_path = write_path.replace("\\", "/")
                                state["turn_code_files"].add(norm_path)
                                state["all_code_files"].add(norm_path)
                    elif _is_goldfish_subagent_call(name, args):
                        if not has_error:
                            state["last_goldfish_idx"] = seq
                            state["turn_goldfish_idx"] = seq
                    elif _is_engram_save_call(name, args):
                        if not has_error:
                            state["last_engram_save_idx"] = seq
                            state["turn_engram_save_idx"] = seq
                    elif name == "run_command":
                        cmd = ""
                        for key in ("CommandLine", "commandLine", "command"):
                            value = args.get(key)
                            if isinstance(value, str):
                                cmd = _unquote_arg(value)
                                break
                        if (verify_rel_path and verify_rel_path in cmd) or "verify.sh" in cmd:
                            state["last_verify_idx"] = seq
                            state["turn_verify_idx"] = seq
                            state["last_verify_failed"] = has_error
                        if not has_error and AUTO_VERIFY_CMD_RE.search(cmd):
                            state["last_auto_verify_idx"] = seq
                            state["turn_auto_verify_idx"] = seq
                        if any(m in cmd.lower() for m in GAUNTLET_MARKERS):
                            state["is_gauntlet_turn"] = True
                            state["is_gauntlet_session"] = True
                        if not has_error and ENGRAM_CLI_SAVE_RE.search(cmd):
                            state["last_engram_save_idx"] = seq
                            state["turn_engram_save_idx"] = seq
    except OSError:
        pass

    return state


def is_verified_in_transcript(transcript_path: str, verify_rel_path: str) -> bool:
    """Fallback check: True if last verify.sh command came after last file edit."""
    activity = inspect_transcript_activity(transcript_path, verify_rel_path)
    return activity["last_verify_idx"] > activity["last_edit_idx"] and not activity["last_verify_failed"]


def _resolve_candidate_dir(payload: dict[str, Any]) -> str:
    ws_paths = payload.get("workspacePaths")
    if isinstance(ws_paths, list):
        for path in ws_paths:
            if isinstance(path, str) and os.path.isdir(path):
                return path
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and os.path.isdir(cwd):
        return cwd
    return ""


def evaluate_stop(payload: dict[str, Any]) -> dict[str, str]:
    """Evaluates a Stop hook payload and returns allow or continue decision."""
    if hooks_disabled():
        return {"decision": "allow"}
    if payload.get("terminationReason") != "NO_TOOL_CALL":
        return {"decision": "allow"}
    if payload.get("continuationActive") is True:
        return {"decision": "allow"}
    try:
        if int(payload.get("executionNum") or 0) > 1:
            return {"decision": "allow"}
    except (TypeError, ValueError):
        pass

    candidate = _resolve_candidate_dir(payload)
    repo_root = _find_git_root(candidate)
    verify_rel_path = find_verify_script(repo_root) if repo_root else None
    newest_code_mtime = newest_modified_code_mtime(repo_root) if repo_root else None
    transcript_path = payload.get("transcriptPath")
    activity = inspect_transcript_activity(
        transcript_path if isinstance(transcript_path, str) else "",
        verify_rel_path,
    )

    reasons: list[str] = []

    # 1A. Explicit verify.sh gate (highest priority).
    if repo_root and verify_rel_path and newest_code_mtime is not None:
        verified_by_marker = is_verified_in_marker(repo_root)
        verified_by_transcript = (
            activity["last_verify_idx"] > activity["last_edit_idx"]
            and not activity["last_verify_failed"]
        )
        if not verified_by_marker and not verified_by_transcript:
            reasons.append(
                f"Hay cambios de código pendientes de verificar y este repositorio dispone de "
                f"`{verify_rel_path}`. Ejecútalo ahora y comprueba el resultado real "
                "(PASSED / FAILED / NOT_RUN) antes de cerrar la tarea."
            )
    # 1B. Auto-detected stack verification when verify.sh is absent.
    elif repo_root and not verify_rel_path:
        stack_cmds = detect_stack_verify_commands(repo_root)
        if stack_cmds:
            if activity["exists"] and activity["has_user_turns"]:
                has_edits = activity["turn_edit_idx"] > -1
                verified = activity["turn_auto_verify_idx"] > activity["turn_edit_idx"]
            elif activity["exists"]:
                has_edits = activity["last_edit_idx"] > -1
                verified = activity["last_auto_verify_idx"] > activity["last_edit_idx"]
            else:
                has_edits = newest_code_mtime is not None
                verified = False
            if has_edits and not verified:
                suggested = ", ".join(f"`{cmd}`" for cmd in stack_cmds[:3])
                reasons.append(
                    f"Hay cambios de código sin verificar en este proyecto. "
                    f"Ejecuta la verificación detectada ({suggested}) y comprueba el resultado antes de cerrar."
                )

    # 2. Mandatory Engram save gate (only when code edits occurred).
    if is_engram_available():
        needs_save = False
        if activity["exists"]:
            if activity["has_user_turns"]:
                if activity["turn_edit_idx"] > -1 and activity["turn_engram_save_idx"] < activity["turn_edit_idx"]:
                    fresh_in_db = newest_code_mtime is not None and has_fresh_engram_observation(newest_code_mtime)
                    if not fresh_in_db:
                        needs_save = True
            elif activity["last_edit_idx"] > -1 and activity["last_engram_save_idx"] < activity["last_edit_idx"]:
                fresh_in_db = newest_code_mtime is not None and has_fresh_engram_observation(newest_code_mtime)
                if not fresh_in_db:
                    needs_save = True
        elif newest_code_mtime is not None:
            if not has_fresh_engram_observation(newest_code_mtime):
                needs_save = True

        if needs_save:
            reasons.append(
                "Antes de cerrar: guarda un resumen conciso en Engram (`mem_save` en el "
                "servidor MCP `engram`) con los cambios, decisiones o bugs resueltos (sin secretos)."
            )

    # 3. EGM gate: require EGM brainstorming/design for >= HARNESS_EGM_MIN_FILES code files
    #    without docs/designs/, or drift report/design update when docs/designs/ exists.
    if repo_root and not is_egm_enforce_disabled():
        min_files = get_egm_min_files()
        is_gauntlet = (
            activity["is_gauntlet_turn"]
            if (activity["exists"] and activity["has_user_turns"])
            else activity["is_gauntlet_session"]
        )
        # 3A. Anti-fake: a final design written without fresh-context Goldfish reviewers.
        if activity["exists"] and not is_gauntlet:
            wrote_final_design = (
                activity["turn_final_design_idx"] > -1
                if activity["has_user_turns"]
                else activity["last_final_design_idx"] > -1
            )
            if wrote_final_design and activity["last_goldfish_idx"] == -1:
                reasons.append(
                    "Has escrito un diseño en `docs/designs/` sin lanzar revisores Goldfish en contexto fresco: "
                    "lee `plugins/egm/skills/egm-review/SKILL.md` y ejecuta los subagentes Goldfish "
                    "(`egm-synthesizer`, `egm-zoom-out`, `egm-design`, `egm-implementation-readiness`) "
                    "antes de cerrarlo (excepción: `HARNESS_EGM_ENFORCE=0`)."
                )
        if min_files > 0 and not is_gauntlet:
            if activity["exists"] and activity["has_user_turns"]:
                edited_count = len(activity["turn_code_files"])
                egm_updated = activity["turn_egm_doc_idx"] > -1 or activity["turn_goldfish_idx"] > -1
            elif activity["exists"]:
                edited_count = len(activity["all_code_files"])
                egm_updated = activity["last_egm_doc_idx"] > -1 or activity["last_goldfish_idx"] > -1
            else:
                edited_count = len(_list_modified_code_files(repo_root))
                egm_updated = False
            if edited_count >= min_files:
                if not has_egm_artifacts(repo_root):
                    reasons.append(
                        f"Has editado {edited_count} archivos de código sin especificación EGM (`docs/designs/`): "
                        "lee `plugins/egm/skills/egm-brainstorm/SKILL.md` -> `egm-draft` -> `egm-review` "
                        "y lanza los revisores Goldfish (`/egm:egm-brainstorm` -> `/egm:egm-draft` -> `/egm:egm-review`) "
                        "para cambios grandes, o confirma con el usuario (`HARNESS_EGM_MIN_FILES=0`)."
                    )
                elif not egm_updated and not is_egm_designs_dirty(repo_root):
                    reasons.append(
                        f"Este repositorio usa EGM (`docs/designs/`) y has editado {edited_count} archivos de código: "
                        "ejecuta `/egm:egm-drift-report` o actualiza el diseño en `docs/designs/` "
                        "(excepción puntual: `HARNESS_EGM_ENFORCE=0`)."
                    )

    if not reasons:
        return {"decision": "allow"}
    return {"decision": "continue", "reason": " ".join(reasons)}


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            sys.stdout.write('{"decision": "allow"}\n')
            return 0
        result = evaluate_stop(payload)
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    except Exception:
        sys.stdout.write('{"decision": "allow"}\n')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
