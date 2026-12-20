#!/usr/bin/env python3
"""Antigravity / Claude Code / Codex Stop hook.

Enforces:
  1A. Explicit scripts/verify.sh (hash marker or real command run) after code edits
  1B. Auto-detected stack verification when verify.sh is absent
  2.  Engram mem_save after code edits (scoped to current project or 'unknown')
  3A. Anti-fake Goldfish subagent check when writing docs/designs/*.md
  3B. EGM design threshold (>= HARNESS_EGM_MIN_FILES code files) / drift reminder
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shlex
import sqlite3
import sys
import urllib.parse
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import _common  # noqa: E402

MARKER_FILENAME = ".verify_last_run"
ENGRAM_SAVE_TOOLS = frozenset({"mem_save", "mem_session_summary"})
WRITE_TOOL_NAMES = frozenset({
    "write_file",
    "write_to_file",
    "edit_file",
    "replace_file_content",
    "multi_replace_file_content",
    "write",
    "edit",
    "multiedit",
    "apply_patch",
})
SUBAGENT_TOOL_NAMES = frozenset({"invoke_subagent", "agent", "task", "spawn_agent"})
_SHELL_TOOL_NAMES = frozenset({"run_command", "bash"})
_GOLDFISH_IDENTITY_KEYS = ("TypeName", "typeName", "subagent_type", "agent_type", "name")
_GOLDFISH_PREFIX = "egm-"

_VERIFY_SH_EXE_RE = re.compile(r"(?:^|/)verify\.sh$")
_AUTO_VERIFY_BINS = frozenset({
    "pytest", "py.test", "mypy", "pyright", "ruff", "flake8",
    "tsc", "eslint", "biome", "vitest", "jest", "playwright",
})
_PKG_RUNNERS = frozenset({"npm", "pnpm", "yarn", "bun"})
_PKG_VERIFY_SCRIPTS = frozenset({"test", "lint", "typecheck", "check-types", "check", "build"})
_GAUNTLET_NEGATION_RE = re.compile(
    r"(?:\bno\s+(?:uses?|utilices?|apliques?|ejecutes?)|sin|evita|don'?t\s+use|avoid|not)\s+/gauntlet-loop\b",
    re.IGNORECASE,
)
_GAUNTLET_CMD_RE = re.compile(r"(?:^|[\s(])/gauntlet-loop(?:\s|$|[.,;:)])", re.IGNORECASE)
_BLIND_PAIR_CMD_RE = re.compile(r"\bblind_pair\.py\s+(?:stage|reveal|report)\b")
_APPLY_PATCH_PATH_RE = re.compile(r"^\*\*\*\s+(?:Update|Add|Delete)\s+File:\s*(.+)$|^\*\*\*\s+Move\s+to:\s*(.+)$")
_FRAC_SECONDS_RE = re.compile(r"(\.\d{6})\d+")
_SEGMENT_SPLIT_RE = re.compile(r"(?:&&|\|\||[;|\n\r])")
_WRAPPER_BINS = frozenset({"sudo", "env", "command", "builtin", "exec", "nohup", "bash", "sh"})
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

# Re-export helpers for backwards compatibility
hooks_disabled = _common.hooks_disabled
get_egm_min_files = _common.get_egm_min_files
is_egm_enforce_disabled = _common.is_egm_enforce_disabled
resolve_engram_db_path = _common.resolve_engram_db_path
find_engram_bin = _common.find_engram_bin
detect_stack_verify_commands = _common.detect_stack_verify_commands
compute_workspace_diff_hash = _common.compute_workspace_diff_hash


def is_engram_available() -> bool:
    if os.environ.get("ENGRAM_FORCE_ENABLE") == "1":
        return True
    if _common.resolve_engram_db_path().is_file():
        return True
    return _common.find_engram_bin() is not None


def find_verify_script(repo_root: str) -> str | None:
    for rel in ("scripts/verify.sh", "verify.sh"):
        if os.path.isfile(os.path.join(repo_root, rel)):
            return rel
    return None


def has_egm_designs(repo_root: str) -> bool:
    return _common.has_approved_egm_design(repo_root)


def is_egm_designs_dirty(repo_root: str) -> bool:
    out = _common.run_git(repo_root, "status", "--porcelain", "--", "docs/designs")
    if isinstance(out, str) and out.strip():
        return True
    status_all = _common.run_git(repo_root, "status", "--porcelain", "-uall")
    if not isinstance(status_all, str):
        return False
    return any("_drift_report.md" in line.lower() for line in status_all.splitlines())


def _unquote_arg(value: Any) -> str:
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


def _extract_write_paths(name: str, args: dict[str, Any]) -> list[str]:
    if name == "apply_patch":
        patch = ""
        for key in ("patch", "input", "command", "Content", "content"):
            val = args.get(key)
            if isinstance(val, str) and "*** " in val:
                patch = _unquote_arg(val)
                break
        paths: list[str] = []
        for line in patch.splitlines():
            m = _APPLY_PATCH_PATH_RE.match(line.strip())
            if m:
                target = (m.group(1) or m.group(2) or "").strip()
                if target:
                    paths.append(target)
        return paths

    for key in ("Path", "TargetFile", "path", "file_path"):
        value = args.get(key)
        if isinstance(value, str):
            unquoted = _unquote_arg(value)
            if unquoted:
                return [unquoted]
    return []


def _list_modified_code_files(repo_root: str) -> list[str]:
    status = _common.run_git(repo_root, "status", "--porcelain", "-uall")
    if not isinstance(status, str) or not status:
        return []
    files: list[str] = []
    for line in status.splitlines():
        if len(line) < 4:
            continue
        path_part = line[3:].strip()
        if " -> " in path_part:
            path_part = path_part.split(" -> ", 1)[1].strip()
        path_part = path_part.strip('"')
        if path_part and not _common.is_pure_doc_path(path_part):
            files.append(path_part)
    return files


def has_modified_code_files(repo_root: str) -> bool:
    return bool(_list_modified_code_files(repo_root))


def newest_modified_code_mtime(repo_root: str) -> float | None:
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


def is_verified_in_marker(repo_root: str) -> bool:
    git_dir = _common.resolve_git_dir(repo_root)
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
    if not isinstance(data, dict) or data.get("status") != "PASSED":
        return False
    recorded_hash = data.get("diffHash")
    if not isinstance(recorded_hash, str) or not recorded_hash:
        return False
    return recorded_hash == _common.compute_workspace_diff_hash(repo_root)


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
        normalized = _FRAC_SECONDS_RE.sub(r"\1", raw.replace("Z", "+00:00"))
        if " " in normalized and "T" not in normalized:
            normalized = normalized.replace(" ", "T", 1)
        try:
            dt = datetime.datetime.fromisoformat(normalized)
            if dt.tzinfo is None:
                # Verified against live Engram SQLite DB: timestamps without offset are UTC.
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return dt.timestamp()
        except ValueError:
            return None
    return None


def has_fresh_engram_observation(min_mtime: float, project_candidates: list[str] | None = None) -> bool:
    """Returns True if Engram DB has a recent observation scoped to project (or 'unknown')."""
    db_path = _common.resolve_engram_db_path()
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

        where_parts: list[str] = []
        params: list[Any] = []
        if "deleted_at" in cols:
            where_parts.append("(deleted_at IS NULL OR deleted_at = '')")
        if project_candidates and "project" in cols:
            allowed = list(dict.fromkeys([*project_candidates, "unknown"]))
            placeholders = ", ".join("?" for _ in allowed)
            where_parts.append(f"(project IN ({placeholders}) OR project IS NULL OR project = '')")
            params.extend(allowed)

        where_sql = (" WHERE " + " AND ".join(where_parts)) if where_parts else ""
        ts_cols = [c for c in ("updated_at", "created_at") if c in cols]
        if ts_cols:
            select_sql = ", ".join(ts_cols)
            order_sql = ", ".join(f"{c} DESC" for c in ts_cols)
            cur.execute(
                f"SELECT {select_sql} FROM observations{where_sql} ORDER BY {order_sql} LIMIT 5",
                params,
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

        cur.execute(f"SELECT COUNT(*) FROM observations{where_sql}", params)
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


def _unwrap_cmd_tokens(tokens: list[str]) -> list[str]:
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if _ENV_ASSIGN_RE.match(tok):
            idx += 1
            continue
        exe = os.path.basename(tok).lower()
        if exe == "timeout" and idx + 1 < len(tokens):
            idx += 2
            continue
        if exe in _WRAPPER_BINS:
            idx += 1
            while idx < len(tokens) and tokens[idx].startswith("-") and tokens[idx] != "-":
                if tokens[idx] in ("-u", "-g"):
                    idx += 2
                else:
                    idx += 1
            continue
        break
    return tokens[idx:]


def _tokenize_shell_segment(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def _command_matches_verify_script(cmd: str, verify_rel_path: str | None) -> bool:
    for seg in _SEGMENT_SPLIT_RE.split(cmd):
        tokens = _unwrap_cmd_tokens(_tokenize_shell_segment(seg.strip()))
        if not tokens:
            continue
        first = tokens[0].replace("\\", "/")
        if verify_rel_path and (first == verify_rel_path or first.endswith("/" + verify_rel_path)):
            return True
        if _VERIFY_SH_EXE_RE.search(first):
            return True
    return False


def _command_matches_auto_verify(cmd: str) -> bool:
    for seg in _SEGMENT_SPLIT_RE.split(cmd):
        tokens = _unwrap_cmd_tokens(_tokenize_shell_segment(seg.strip()))
        if not tokens:
            continue
        exe = os.path.basename(tokens[0]).lower()
        rest = [t.lower() for t in tokens[1:]]
        if exe in _AUTO_VERIFY_BINS:
            return True
        if exe in _PKG_RUNNERS and rest:
            if rest[0] == "run" and len(rest) >= 2 and rest[1] in _PKG_VERIFY_SCRIPTS:
                return True
            if rest[0] in _PKG_VERIFY_SCRIPTS:
                return True
        if exe in ("python", "python3") and len(rest) >= 3 and rest[0] == "-m" and rest[1] in ("unittest", "pytest", "py_compile", "mypy"):
            return True
        if exe == "go" and rest and rest[0] in ("test", "vet", "build"):
            return True
        if exe == "cargo" and rest and rest[0] in ("test", "check", "clippy", "build"):
            return True
        if exe in ("make", "just") and rest and rest[0] in ("test", "check", "lint", "verify"):
            return True
        if exe == "bash" and "-n" in rest:
            return True
    return False


def _command_matches_engram_save(cmd: str) -> bool:
    for seg in _SEGMENT_SPLIT_RE.split(cmd):
        tokens = _unwrap_cmd_tokens(_tokenize_shell_segment(seg.strip()))
        if len(tokens) >= 2 and os.path.basename(tokens[0]).lower() == "engram" and tokens[1].lower() == "save":
            return True
    return False


def _prompt_activates_gauntlet(text: str) -> bool:
    if not text:
        return False
    low = text.lower()
    if _GAUNTLET_NEGATION_RE.search(low):
        return False
    return bool(_GAUNTLET_CMD_RE.search(low))


def _is_goldfish_subagent_call(name: str, args: dict[str, Any]) -> bool:
    if name not in SUBAGENT_TOOL_NAMES:
        return False
    for key in _GOLDFISH_IDENTITY_KEYS:
        val = args.get(key)
        if isinstance(val, str):
            cleaned = _unquote_arg(val).strip().lower()
            if cleaned.startswith(_GOLDFISH_PREFIX) or cleaned in ("goldfish",):
                return True
    return False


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
    """Scans Antigravity and Claude Code JSONL transcripts with tool_use_id correlation."""
    state: dict[str, Any] = {
        "exists": False,
        "recognized_events": 0,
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

    # Track calls sequentially; resolve Claude tool_result is_error before finalizing state.
    events: list[dict[str, Any]] = []
    tool_use_map: dict[str, dict[str, Any]] = {}

    def _reset_turn() -> None:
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

                entry_type = entry.get("type")

                # Antigravity explicit user prompt
                if entry_type == "USER_INPUT" and entry.get("source") == "USER_EXPLICIT":
                    state["recognized_events"] += 1
                    events.append({"kind": "user", "text": str(entry.get("content") or "")})
                    continue

                # Claude Code user message (either tool_result list or real user prompt)
                if entry_type == "user" and isinstance(entry.get("message"), dict):
                    msg_content = entry["message"].get("content")
                    if isinstance(msg_content, list):
                        non_result_texts: list[str] = []
                        saw_result = False
                        for block in msg_content:
                            if not isinstance(block, dict):
                                continue
                            if block.get("type") == "tool_result":
                                saw_result = True
                                state["recognized_events"] += 1
                                tuid = str(block.get("tool_use_id") or "")
                                if tuid and tuid in tool_use_map:
                                    if block.get("is_error") is True:
                                        tool_use_map[tuid]["has_error"] = True
                            elif block.get("type") == "text":
                                non_result_texts.append(str(block.get("text") or ""))
                        if not saw_result and non_result_texts:
                            state["recognized_events"] += 1
                            events.append({"kind": "user", "text": " ".join(non_result_texts)})
                        continue
                    if isinstance(msg_content, str):
                        state["recognized_events"] += 1
                        events.append({"kind": "user", "text": msg_content})
                        continue

                # Claude Code assistant tool_use blocks
                if entry_type == "assistant" and isinstance(entry.get("message"), dict):
                    msg_content = entry["message"].get("content")
                    if isinstance(msg_content, list):
                        for block in msg_content:
                            if not isinstance(block, dict) or block.get("type") != "tool_use":
                                continue
                            state["recognized_events"] += 1
                            ev: dict[str, Any] = {
                                "kind": "tool",
                                "name": str(block.get("name") or "").lower(),
                                "args": block.get("input") if isinstance(block.get("input"), dict) else {},
                                "has_error": False,
                            }
                            events.append(ev)
                            tuid = str(block.get("id") or "")
                            if tuid:
                                tool_use_map[tuid] = ev
                        continue

                # Antigravity toolCall / tool_call / tool_calls
                has_error = bool(entry.get("error"))
                for key in ("toolCall", "tool_call"):
                    obj = entry.get(key)
                    if isinstance(obj, dict):
                        state["recognized_events"] += 1
                        events.append({
                            "kind": "tool",
                            "name": str(obj.get("name") or "").lower(),
                            "args": obj.get("args") if isinstance(obj.get("args"), dict) else {},
                            "has_error": has_error,
                        })
                tool_calls = entry.get("tool_calls")
                if isinstance(tool_calls, list):
                    for obj in tool_calls:
                        if isinstance(obj, dict):
                            state["recognized_events"] += 1
                            events.append({
                                "kind": "tool",
                                "name": str(obj.get("name") or "").lower(),
                                "args": obj.get("args") if isinstance(obj.get("args"), dict) else {},
                                "has_error": has_error,
                            })
    except OSError:
        return state

    # Treat transcripts with zero recognized events (unknown schema) as unavailable so git status fallback runs.
    if state["recognized_events"] == 0:
        return state

    state["exists"] = True
    seq = 0
    for ev in events:
        if ev["kind"] == "user":
            _reset_turn()
            if _prompt_activates_gauntlet(ev.get("text", "")):
                state["is_gauntlet_turn"] = True
                state["is_gauntlet_session"] = True
            continue

        seq += 1
        name: str = ev["name"]
        args: dict[str, Any] = ev["args"]
        has_error: bool = ev["has_error"]

        if name in WRITE_TOOL_NAMES:
            state["last_edit_idx"] = seq
            state["turn_edit_idx"] = seq
            write_paths = _extract_write_paths(name, args)
            if not write_paths:
                state["last_code_edit_idx"] = seq
                state["turn_code_edit_idx"] = seq
            for write_path in write_paths:
                if _common.is_final_design_path(write_path):
                    state["last_final_design_idx"] = seq
                    state["turn_final_design_idx"] = seq
                    state["last_egm_doc_idx"] = seq
                    state["turn_egm_doc_idx"] = seq
                elif os.path.basename(write_path).lower().endswith("_drift_report.md"):
                    state["last_egm_doc_idx"] = seq
                    state["turn_egm_doc_idx"] = seq
                elif not _common.is_pure_doc_path(write_path):
                    state["last_code_edit_idx"] = seq
                    state["turn_code_edit_idx"] = seq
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
        elif name in _SHELL_TOOL_NAMES:
            cmd = ""
            for key in ("CommandLine", "commandLine", "command"):
                value = args.get(key)
                if isinstance(value, str):
                    cmd = _unquote_arg(value)
                    break
            if _command_matches_verify_script(cmd, verify_rel_path):
                state["last_verify_idx"] = seq
                state["turn_verify_idx"] = seq
                state["last_verify_failed"] = has_error
            if not has_error and _command_matches_auto_verify(cmd):
                state["last_auto_verify_idx"] = seq
                state["turn_auto_verify_idx"] = seq
            if _BLIND_PAIR_CMD_RE.search(cmd):
                state["is_gauntlet_turn"] = True
                state["is_gauntlet_session"] = True
            if not has_error and _command_matches_engram_save(cmd):
                state["last_engram_save_idx"] = seq
                state["turn_engram_save_idx"] = seq

    return state


def is_verified_in_transcript(transcript_path: str, verify_rel_path: str) -> bool:
    activity = inspect_transcript_activity(transcript_path, verify_rel_path)
    return activity["last_verify_idx"] > activity["last_code_edit_idx"] and not activity["last_verify_failed"]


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
    if _common.hooks_disabled():
        return {"decision": "allow"}
    if payload.get("terminationReason") != "NO_TOOL_CALL":
        return {"decision": "allow"}
    if payload.get("continuationActive") is True:
        return {"decision": "allow"}
    try:
        if int(payload.get("executionNum") or 0) > 1:
            sys.stderr.write("[harness stop_verify_gate] AVISO: executionNum > 1, dejando pasar para evitar bucle.\n")
            return {"decision": "allow"}
    except (TypeError, ValueError):
        pass

    candidate = _resolve_candidate_dir(payload)
    repo_root = _common.find_git_root(candidate)
    verify_rel_path = find_verify_script(repo_root) if repo_root else None
    newest_code_mtime = newest_modified_code_mtime(repo_root) if repo_root else None
    transcript_path = payload.get("transcriptPath")
    activity = inspect_transcript_activity(
        transcript_path if isinstance(transcript_path, str) else "",
        verify_rel_path,
    )
    project_candidates = _common.resolve_project_candidates(repo_root) if repo_root else []

    reasons: list[str] = []

    if activity["exists"] and activity["has_user_turns"]:
        has_code_edits = activity["turn_code_edit_idx"] > -1
        code_edit_idx = activity["turn_code_edit_idx"]
        verify_idx = activity["turn_verify_idx"]
        auto_verify_idx = activity["turn_auto_verify_idx"]
        engram_save_idx = activity["turn_engram_save_idx"]
    elif activity["exists"]:
        has_code_edits = activity["last_code_edit_idx"] > -1
        code_edit_idx = activity["last_code_edit_idx"]
        verify_idx = activity["last_verify_idx"]
        auto_verify_idx = activity["last_auto_verify_idx"]
        engram_save_idx = activity["last_engram_save_idx"]
    else:
        has_code_edits = newest_code_mtime is not None
        code_edit_idx = -1
        verify_idx = -1
        auto_verify_idx = -1
        engram_save_idx = -1

    # 1A. Explicit verify.sh gate (only when code edits occurred).
    if repo_root and verify_rel_path and newest_code_mtime is not None and (not activity["exists"] or has_code_edits):
        verified_by_marker = is_verified_in_marker(repo_root)
        verified_by_transcript = (
            activity["exists"] and verify_idx > code_edit_idx and not activity["last_verify_failed"]
        )
        if not verified_by_marker and not verified_by_transcript:
            reasons.append(
                f"Hay cambios de código pendientes de verificar y este repositorio dispone de "
                f"`{verify_rel_path}`. Ejecútalo ahora y comprueba el resultado real "
                "(PASSED / FAILED / NOT_RUN) antes de cerrar la tarea."
            )
    # 1B. Auto-detected stack verification when verify.sh is absent.
    elif repo_root and not verify_rel_path and has_code_edits:
        stack_cmds = _common.detect_stack_verify_commands(repo_root)
        if stack_cmds:
            verified = activity["exists"] and auto_verify_idx > code_edit_idx
            if not verified:
                suggested = ", ".join(f"`{cmd}`" for cmd in stack_cmds[:3])
                reasons.append(
                    f"Hay cambios de código sin verificar en este proyecto. "
                    f"Ejecuta la verificación detectada ({suggested}) y comprueba el resultado antes de cerrar."
                )

    # 2. Mandatory Engram save gate (only when code edits occurred).
    if is_engram_available() and has_code_edits:
        needs_save = False
        if activity["exists"]:
            if engram_save_idx < code_edit_idx:
                fresh_in_db = newest_code_mtime is not None and has_fresh_engram_observation(
                    newest_code_mtime, project_candidates
                )
                if not fresh_in_db:
                    needs_save = True
        elif newest_code_mtime is not None:
            if not has_fresh_engram_observation(newest_code_mtime, project_candidates):
                needs_save = True

        if needs_save:
            reasons.append(
                "Antes de cerrar: guarda un resumen conciso en Engram (`mem_save` en el "
                "servidor MCP `engram`) con los cambios, decisiones o bugs resueltos (sin secretos)."
            )

    # 3. EGM gates (3A anti-fake Goldfish + 3B threshold/drift).
    if repo_root and not _common.is_egm_enforce_disabled():
        min_files = _common.get_egm_min_files()
        is_gauntlet = (
            activity["is_gauntlet_turn"]
            if (activity["exists"] and activity["has_user_turns"])
            else activity["is_gauntlet_session"]
        )

        # 3A. Anti-fake Goldfish: final design written in docs/designs/*.md requires a Goldfish
        # subagent identified by TypeName/subagent_type/agent_type in the same turn (or session when turnless).
        if activity["exists"] and not is_gauntlet:
            if activity["has_user_turns"]:
                wrote_final_design = activity["turn_final_design_idx"] > -1
                goldfish_ran = activity["turn_goldfish_idx"] > -1
            else:
                wrote_final_design = activity["last_final_design_idx"] > -1
                goldfish_ran = activity["last_goldfish_idx"] > -1
            if wrote_final_design and not goldfish_ran:
                reasons.append(
                    "Has escrito un diseño en `docs/designs/` sin lanzar revisores Goldfish en contexto fresco: "
                    "lee `plugins/egm/skills/egm-review/SKILL.md` y ejecuta los subagentes Goldfish "
                    "(`egm-synthesizer`, `egm-zoom-out`, `egm-design`, `egm-implementation-readiness`) "
                    "antes de cerrarlo (excepción: `HARNESS_EGM_ENFORCE=0`)."
                )

        # 3B. >= HARNESS_EGM_MIN_FILES code files require approved docs/designs/*.md or drift report.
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
                if not _common.has_approved_egm_design(repo_root):
                    reasons.append(
                        f"Has editado {edited_count} archivos de código sin especificación EGM aprobada "
                        "(`docs/designs/*.md`): lee `plugins/egm/skills/egm-brainstorm/SKILL.md` -> "
                        "`egm-draft` -> `egm-review` y lanza los revisores Goldfish "
                        "(`/egm:egm-brainstorm` -> `/egm:egm-draft` -> `/egm:egm-review`) "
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
    except Exception as exc:
        _common.emit_hook_error("stop_verify_gate", exc)
        sys.stdout.write('{"decision": "allow"}\n')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
