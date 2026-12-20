#!/usr/bin/env python3
"""Claude Code lifecycle hook bridge reusing the shared Python stdlib hooks.

Usage (called from Claude Code settings.json):
  python3 hook_bridge.py pre-tool-use
  python3 hook_bridge.py session-start
  python3 hook_bridge.py stop

Set HARNESS_HOOKS_ENABLED=0 to bypass at runtime without modifying settings.json.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

_APPLY_PATCH_HEADER_RE = re.compile(
    r"^\*\*\*\s+(?:Update|Add|Delete)\s+File:\s*(.+)$|^\*\*\*\s+Move\s+to:\s*(.+)$"
)

# Locate shared hooks/ directory whether run from repo or installed under ~/.claude/hooks/
_THIS_DIR = Path(__file__).resolve().parent
_CANDIDATE_DIRS = (
    _THIS_DIR,
    _THIS_DIR.parent,
    _THIS_DIR.parent.parent / "hooks",
)
for _cand in _CANDIDATE_DIRS:
    if (_cand / "pre_tool_guard.py").is_file():
        sys.path.insert(0, str(_cand))
        break

import pre_tool_guard  # noqa: E402
import session_context  # noqa: E402
import stop_verify_gate  # noqa: E402

_DISABLED_VALUES = frozenset({"0", "false", "no", "off"})


def _is_disabled() -> bool:
    return os.environ.get("HARNESS_HOOKS_ENABLED", "1").strip().lower() in _DISABLED_VALUES


def _translate_pre_tool_payload(payload: dict[str, Any]) -> dict[str, Any]:
    tool_name = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = {}
    cwd = str(payload.get("cwd") or os.getcwd())
    lower_name = tool_name.lower()

    if lower_name == "bash":
        return {
            "toolCall": {
                "name": "run_command",
                "args": {"CommandLine": str(tool_input.get("command") or "")},
            },
            "cwd": cwd,
        }
    if lower_name == "write":
        return {
            "toolCall": {
                "name": "write_file",
                "args": {
                    "Path": str(tool_input.get("file_path") or ""),
                    "Content": str(tool_input.get("content") or ""),
                },
            },
            "cwd": cwd,
        }
    if lower_name == "edit":
        return {
            "toolCall": {
                "name": "edit_file",
                "args": {
                    "Path": str(tool_input.get("file_path") or ""),
                    "Replacement": str(tool_input.get("new_string") or ""),
                },
            },
            "cwd": cwd,
        }
    if lower_name == "multiedit":
        edits = tool_input.get("edits") if isinstance(tool_input.get("edits"), list) else []
        translated_edits = [
            {"Replacement": str(item.get("new_string") or "")}
            for item in edits
            if isinstance(item, dict)
        ]
        return {
            "toolCall": {
                "name": "edit_file",
                "args": {
                    "Path": str(tool_input.get("file_path") or ""),
                    "Edits": translated_edits,
                },
            },
            "cwd": cwd,
        }
    return {}


def _evaluate_apply_patch(tool_input: dict[str, Any], cwd: str) -> dict[str, str]:
    patch = ""
    for key in ("patch", "input", "command", "content"):
        val = tool_input.get(key)
        if isinstance(val, str) and "*** " in val:
            patch = val
            break
    if not patch:
        return {}

    paths: list[str] = []
    added_lines: list[str] = []
    for line in patch.splitlines():
        m = _APPLY_PATCH_HEADER_RE.match(line.strip())
        if m:
            target = (m.group(1) or m.group(2) or "").strip()
            if target:
                paths.append(target)
        elif line.startswith("+") and not line.startswith("+++"):
            added_lines.append(line[1:])

    added_text = "\n".join(added_lines)
    pending_ask: dict[str, str] | None = None
    for path in paths:
        res = pre_tool_guard.evaluate_pre_tool_use(
            {
                "toolCall": {
                    "name": "write_file",
                    "args": {"Path": path, "Content": added_text},
                },
                "cwd": cwd,
            }
        )
        if res.get("decision") == "deny":
            return res
        if res.get("decision") == "force_ask" and pending_ask is None:
            pending_ask = res
    if not paths and added_text:
        category = pre_tool_guard.scan_secrets(added_text)
        if category is not None:
            return {
                "decision": "deny",
                "reason": (
                    f"Bloqueado: se detectó un posible secreto ({category}) en el patch. "
                    "Usa variables de entorno o !secret."
                ),
            }
    return pending_ask or {}


def handle_pre_tool_use(payload: dict[str, Any]) -> tuple[int, str, str]:
    tool_name = str(payload.get("tool_name") or "").lower()
    if tool_name == "apply_patch":
        tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
        cwd = str(payload.get("cwd") or os.getcwd())
        res = _evaluate_apply_patch(tool_input, cwd)
    else:
        translated = _translate_pre_tool_payload(payload)
        if not translated:
            return 0, "", ""
        res = pre_tool_guard.evaluate_pre_tool_use(translated)
    decision = res.get("decision")
    reason = res.get("reason", "")
    if decision == "deny":
        return 2, "", reason or "Bloqueado por pre_tool_guard."
    if decision == "force_ask":
        out = json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "ask",
                    "permissionDecisionReason": reason,
                }
            },
            ensure_ascii=False,
        )
        return 0, out, ""
    return 0, "", ""


def handle_session_start(payload: dict[str, Any]) -> tuple[int, str, str]:
    cwd = str(payload.get("cwd") or os.getcwd())
    res = session_context.evaluate_session_start({"cwd": cwd, "workspacePaths": [cwd]})
    steps = res.get("injectSteps") or []
    if not steps:
        return 0, "", ""
    msg = steps[0].get("systemMessage", {}).get("systemMessage", "")
    if not msg:
        return 0, "", ""
    out = json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": msg,
            }
        },
        ensure_ascii=False,
    )
    return 0, out, ""


def handle_stop(payload: dict[str, Any]) -> tuple[int, str, str]:
    if payload.get("stop_hook_active") is True:
        return 0, "", ""
    cwd = str(payload.get("cwd") or os.getcwd())
    transcript_path = str(payload.get("transcript_path") or "")
    res = stop_verify_gate.evaluate_stop(
        {
            "terminationReason": "NO_TOOL_CALL",
            "continuationActive": False,
            "executionNum": 1,
            "cwd": cwd,
            "workspacePaths": [cwd],
            "transcriptPath": transcript_path,
        }
    )
    if res.get("decision") == "continue":
        reason = res.get("reason", "Verifica los cambios pendientes antes de cerrar.")
        out = json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False)
        return 0, out, ""
    return 0, "", ""


def main(argv: list[str] | None = None) -> int:
    if _is_disabled():
        return 0
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or args[0] not in ("pre-tool-use", "session-start", "stop"):
        sys.stderr.write("Uso: hook_bridge.py <pre-tool-use|session-start|stop>\n")
        return 0
    event = args[0]
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            return 0
        if event == "pre-tool-use":
            code, out, err = handle_pre_tool_use(payload)
        elif event == "session-start":
            code, out, err = handle_session_start(payload)
        else:
            code, out, err = handle_stop(payload)
        if out:
            sys.stdout.write(out + "\n")
        if err:
            sys.stderr.write(err + "\n")
        return code
    except Exception:
        # Fail open: never wedge the host agent on unexpected bridge errors.
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
