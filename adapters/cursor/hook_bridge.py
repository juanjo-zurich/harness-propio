#!/usr/bin/env python3
"""Cursor v1.7+ lifecycle hook bridge reusing shared Python stdlib hooks.

Usage (configured in .cursor/hooks.json or ~/.cursor/hooks.json):
  python3 hook_bridge.py before-shell
  python3 hook_bridge.py stop
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
for _cand in (_THIS_DIR, _THIS_DIR.parent, _THIS_DIR.parent.parent / "hooks"):
    if (_cand / "pre_tool_guard.py").is_file():
        sys.path.insert(0, str(_cand))
        break

import pre_tool_guard  # noqa: E402
import stop_verify_gate  # noqa: E402

_DISABLED_VALUES = frozenset({"0", "false", "no", "off"})


def _is_disabled() -> bool:
    return os.environ.get("HARNESS_HOOKS_ENABLED", "1").strip().lower() in _DISABLED_VALUES


def handle_before_shell(payload: dict[str, Any]) -> tuple[int, str, str]:
    command = str(payload.get("command") or "")
    cwd = str(payload.get("cwd") or os.getcwd())
    res = pre_tool_guard.inspect_shell_command(command, cwd)
    decision = res.get("decision")
    reason = res.get("reason", "")
    if decision == "deny":
        out = json.dumps(
            {
                "permission": "deny",
                "user_message": reason,
                "agent_message": reason,
            },
            ensure_ascii=False,
        )
        return 0, out, ""
    if decision == "force_ask":
        out = json.dumps(
            {
                "permission": "ask",
                "user_message": reason,
                "agent_message": reason,
            },
            ensure_ascii=False,
        )
        return 0, out, ""
    return 0, json.dumps({"permission": "allow"}), ""


def handle_stop(payload: dict[str, Any]) -> tuple[int, str, str]:
    cwd = str(payload.get("cwd") or os.getcwd())
    res = stop_verify_gate.evaluate_stop(
        {
            "terminationReason": "NO_TOOL_CALL",
            "continuationActive": False,
            "executionNum": 1,
            "cwd": cwd,
            "workspacePaths": [cwd],
            "transcriptPath": "",
        }
    )
    if res.get("decision") == "continue":
        reason = res.get("reason", "")
        if reason:
            return 0, "", f"[harness stop reminder] {reason}"
    return 0, "", ""


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if _is_disabled():
        if args and args[0] == "before-shell":
            sys.stdout.write('{"permission": "allow"}\n')
        return 0
    if len(args) != 1 or args[0] not in ("before-shell", "stop"):
        sys.stderr.write("Uso: hook_bridge.py <before-shell|stop>\n")
        return 0
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            payload = {}
        if args[0] == "before-shell":
            code, out, err = handle_before_shell(payload)
        else:
            code, out, err = handle_stop(payload)
        if out:
            sys.stdout.write(out + "\n")
        if err:
            sys.stderr.write(err + "\n")
        return code
    except Exception:
        if args[0] == "before-shell":
            sys.stdout.write('{"permission": "allow"}\n')
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
