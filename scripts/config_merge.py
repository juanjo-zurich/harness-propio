#!/usr/bin/env python3
"""Atomic, backup-preserving configuration mergers for multi-agent adapters (stdlib only)."""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

MARKER_START = "<!-- harness-propio:start -->"
MARKER_END = "<!-- harness-propio:end -->"


def _atomic_write(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    raw_before: str | None = target.read_text(encoding="utf-8") if target.is_file() else None
    if raw_before == content:
        return
    if raw_before is not None:
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = target.with_name(f"{target.name}.bak.{ts}")
        shutil.copy2(target, backup)
        print(f"[config] Respaldo creado: {backup}")
    fd, tmp_path = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def _load_json_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit(f"Error: {path} no contiene un objeto JSON válido.")
    return data


def merge_mcp_json(target: Path, key: str, server_name: str, server_cfg: dict[str, Any]) -> None:
    data = _load_json_dict(target)
    container = data.get(key)
    if container is None:
        container = {}
        data[key] = container
    elif not isinstance(container, dict):
        raise SystemExit(f"Error: '{key}' en {target} no es un objeto JSON.")
    container[server_name] = server_cfg
    _atomic_write(target, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"[config] MCP '{server_name}' asegurado en {target} ({key})")


def merge_claude_settings(target: Path, bridge_path: str) -> None:
    data = _load_json_dict(target)
    hooks = data.get("hooks")
    if hooks is None:
        hooks = {}
        data["hooks"] = hooks
    elif not isinstance(hooks, dict):
        raise SystemExit(f"Error: 'hooks' en {target} no es un objeto JSON.")

    desired_events: dict[str, list[dict[str, Any]]] = {
        "PreToolUse": [
            {
                "matcher": "Bash|Write|Edit|MultiEdit",
                "hooks": [
                    {
                        "type": "command",
                        "command": f"python3 {bridge_path} pre-tool-use",
                        "timeout": 5,
                    }
                ],
            }
        ],
        "SessionStart": [
            {
                "matcher": "",
                "hooks": [
                    {
                        "type": "command",
                        "command": f"python3 {bridge_path} session-start",
                        "timeout": 5,
                    }
                ],
            }
        ],
        "Stop": [
            {
                "matcher": "",
                "hooks": [
                    {
                        "type": "command",
                        "command": f"python3 {bridge_path} stop",
                        "timeout": 5,
                    }
                ],
            }
        ],
    }

    for event_name, desired_list in desired_events.items():
        existing = hooks.get(event_name)
        if not isinstance(existing, list):
            existing = []
        # Strip any previous harness-propio hook_bridge.py entry to stay idempotent.
        filtered: list[dict[str, Any]] = []
        for entry in existing:
            if not isinstance(entry, dict):
                continue
            subhooks = entry.get("hooks")
            if isinstance(subhooks, list) and any(
                isinstance(sh, dict) and "hook_bridge.py" in str(sh.get("command", ""))
                for sh in subhooks
            ):
                continue
            filtered.append(entry)
        filtered.extend(desired_list)
        hooks[event_name] = filtered

    _atomic_write(target, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"[config] Hooks de Claude Code asegurados en {target}")


def merge_cursor_hooks(target: Path, bridge_path: str) -> None:
    data = _load_json_dict(target)
    data["version"] = 1
    hooks = data.get("hooks")
    if hooks is None:
        hooks = {}
        data["hooks"] = hooks
    elif not isinstance(hooks, dict):
        raise SystemExit(f"Error: 'hooks' en {target} no es un objeto JSON.")

    desired: dict[str, dict[str, Any]] = {
        "beforeShellExecution": {
            "command": f"python3 {bridge_path} before-shell",
            "timeout": 5,
            "failClosed": False,
        },
        "stop": {
            "command": f"python3 {bridge_path} stop",
            "timeout": 5,
        },
    }
    for event_name, entry in desired.items():
        existing = hooks.get(event_name)
        if not isinstance(existing, list):
            existing = []
        filtered = [
            item
            for item in existing
            if not (isinstance(item, dict) and "hook_bridge.py" in str(item.get("command", "")))
        ]
        filtered.append(entry)
        hooks[event_name] = filtered

    _atomic_write(target, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"[config] Hooks de Cursor asegurados en {target}")


def merge_codex_toml(target: Path, engram_bin: str) -> None:
    existing = target.read_text(encoding="utf-8") if target.is_file() else ""
    start_tag = "# harness-propio:engram:start"
    end_tag = "# harness-propio:engram:end"
    escaped_bin = engram_bin.replace("\\", "\\\\").replace('"', '\\"')
    block = (
        f"{start_tag}\n"
        "[mcp_servers.engram]\n"
        f'command = "{escaped_bin}"\n'
        'args = ["mcp"]\n'
        f"{end_tag}\n"
    )
    pattern = re.compile(rf"{re.escape(start_tag)}.*?{re.escape(end_tag)}\n?", re.DOTALL)
    if pattern.search(existing):
        updated = pattern.sub(block, existing)
    elif "[mcp_servers.engram]" in existing:
        # Respect an existing unmanaged [mcp_servers.engram] block.
        print(f"[config] [mcp_servers.engram] ya existe en {target}; sin cambios.")
        return
    else:
        sep = "\n" if existing and not existing.endswith("\n\n") else ""
        if existing and not existing.endswith("\n"):
            sep = "\n\n"
        updated = existing + sep + block
    _atomic_write(target, updated)
    print(f"[config] MCP 'engram' asegurado en {target}")


def _format_toml_value(value: Any) -> str:
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    if isinstance(value, list):
        return "[" + ", ".join(_format_toml_value(item) for item in value) + "]"
    return f'"{value}"'


def _extract_env_placeholders(servers: dict[str, dict[str, Any]]) -> list[str]:
    found: set[str] = set()
    for cfg in servers.values():
        env = cfg.get("env")
        if isinstance(env, dict):
            for val in env.values():
                if isinstance(val, str):
                    for match in re.findall(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", val):
                        found.add(match)
    return sorted(found)


def _merge_codex_named_block(existing: str, server_name: str, cfg: dict[str, Any]) -> tuple[str, bool]:
    start_tag = f"# harness-propio:mcp-{server_name}:start"
    end_tag = f"# harness-propio:mcp-{server_name}:end"
    cmd = str(cfg.get("command", ""))
    args = list(cfg.get("args", []))
    env = cfg.get("env")
    lines = [
        start_tag,
        f"[mcp_servers.{server_name}]",
        f"command = {_format_toml_value(cmd)}",
        f"args = {_format_toml_value(args)}",
    ]
    if isinstance(env, dict) and env:
        lines.append(f"[mcp_servers.{server_name}.env]")
        for k, v in env.items():
            lines.append(f"{k} = {_format_toml_value(str(v))}")
    lines.append(end_tag)
    block = "\n".join(lines) + "\n"

    pattern = re.compile(rf"{re.escape(start_tag)}.*?{re.escape(end_tag)}\n?", re.DOTALL)
    if pattern.search(existing):
        return pattern.sub(block, existing), True
    if f"[mcp_servers.{server_name}]" in existing:
        return existing, False
    sep = "\n" if existing and not existing.endswith("\n\n") else ""
    if existing and not existing.endswith("\n"):
        sep = "\n\n"
    return existing + sep + block, True


def merge_optional_mcps(template_path: Path, names_raw: str, fmt: str, target: Path) -> None:
    tpl = _load_json_dict(template_path)
    optional = tpl.get("_optionalServers")
    if not isinstance(optional, dict) or not optional:
        raise SystemExit(f"Error: {template_path} no contiene '_optionalServers' válido.")

    raw_list = [n.strip() for n in names_raw.split(",") if n.strip()]
    if not raw_list:
        return
    if "all" in raw_list:
        selected_names = list(optional.keys())
    else:
        unknown = [n for n in raw_list if n not in optional]
        if unknown:
            valid = ", ".join(sorted(optional.keys()))
            raise SystemExit(
                f"Error: MCP opcional desconocido ({', '.join(unknown)}). Válidos: {valid}, all"
            )
        selected_names = list(dict.fromkeys(raw_list))

    selected: dict[str, dict[str, Any]] = {n: optional[n] for n in selected_names}

    if fmt == "mcpServers":
        data = _load_json_dict(target)
        container = data.get("mcpServers")
        if container is None:
            container = {}
            data["mcpServers"] = container
        elif not isinstance(container, dict):
            raise SystemExit(f"Error: 'mcpServers' en {target} no es un objeto JSON.")
        for name, cfg in selected.items():
            container[name] = cfg
        _atomic_write(target, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    elif fmt == "opencode":
        data = _load_json_dict(target)
        container = data.get("mcp")
        if container is None:
            container = {}
            data["mcp"] = container
        elif not isinstance(container, dict):
            raise SystemExit(f"Error: 'mcp' en {target} no es un objeto JSON.")
        for name, cfg in selected.items():
            oc_cfg: dict[str, Any] = {
                "type": "local",
                "command": [str(cfg.get("command", "")), *list(cfg.get("args", []))],
                "enabled": True,
            }
            if isinstance(cfg.get("env"), dict) and cfg["env"]:
                oc_cfg["environment"] = dict(cfg["env"])
            container[name] = oc_cfg
        _atomic_write(target, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    elif fmt == "codex":
        existing = target.read_text(encoding="utf-8") if target.is_file() else ""
        updated = existing
        changed_any = False
        for name, cfg in selected.items():
            updated, changed = _merge_codex_named_block(updated, name, cfg)
            changed_any = changed_any or changed
        if changed_any:
            _atomic_write(target, updated)
    else:
        raise SystemExit(f"Error: formato desconocido '{fmt}'.")

    print(f"[config] MCPs opcionales ({', '.join(selected_names)}) asegurados en {target} ({fmt})")
    env_vars = _extract_env_placeholders(selected)
    if env_vars:
        print(f"[config] Variables de entorno requeridas: {', '.join(env_vars)}")


def merge_markdown_section(target: Path, source: Path) -> None:
    section_body = source.read_text(encoding="utf-8").strip()
    block = f"{MARKER_START}\n{section_body}\n{MARKER_END}\n"
    existing = target.read_text(encoding="utf-8") if target.is_file() else ""
    pattern = re.compile(rf"{re.escape(MARKER_START)}.*?{re.escape(MARKER_END)}\n?", re.DOTALL)
    if pattern.search(existing):
        updated = pattern.sub(block, existing)
    elif not existing:
        updated = block
    else:
        sep = "\n" if existing.endswith("\n\n") else ("\n\n" if not existing.endswith("\n") else "\n")
        updated = existing + sep + block
    _atomic_write(target, updated)
    print(f"[config] Sección harness-propio asegurada en {target}")


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_mcp = sub.add_parser("mcp-json")
    p_mcp.add_argument("--target", required=True)
    p_mcp.add_argument("--key", default="mcpServers")
    p_mcp.add_argument("--name", default="engram")
    p_mcp.add_argument("--command", required=True)
    p_mcp.add_argument("--args", nargs="*", default=["mcp"])
    p_mcp.add_argument("--opencode", action="store_true")

    p_cs = sub.add_parser("claude-settings")
    p_cs.add_argument("--target", required=True)
    p_cs.add_argument("--bridge", required=True)

    p_cur = sub.add_parser("cursor-hooks")
    p_cur.add_argument("--target", required=True)
    p_cur.add_argument("--bridge", required=True)

    p_toml = sub.add_parser("codex-toml")
    p_toml.add_argument("--target", required=True)
    p_toml.add_argument("--command", required=True)

    p_md = sub.add_parser("md-section")
    p_md.add_argument("--target", required=True)
    p_md.add_argument("--source", required=True)

    p_opt = sub.add_parser("merge-optional-mcps")
    p_opt.add_argument("--template", required=True)
    p_opt.add_argument("--names", required=True)
    p_opt.add_argument("--format", required=True, choices=("mcpServers", "opencode", "codex"))
    p_opt.add_argument("--target", required=True)

    args = parser.parse_args()
    if args.cmd == "mcp-json":
        if args.opencode:
            cfg: dict[str, Any] = {"type": "local", "command": [args.command, *args.args], "enabled": True}
            merge_mcp_json(Path(args.target), "mcp", args.name, cfg)
        else:
            cfg = {"command": args.command, "args": list(args.args)}
            merge_mcp_json(Path(args.target), args.key, args.name, cfg)
    elif args.cmd == "claude-settings":
        merge_claude_settings(Path(args.target), args.bridge)
    elif args.cmd == "cursor-hooks":
        merge_cursor_hooks(Path(args.target), args.bridge)
    elif args.cmd == "codex-toml":
        merge_codex_toml(Path(args.target), args.command)
    elif args.cmd == "md-section":
        merge_markdown_section(Path(args.target), Path(args.source))
    elif args.cmd == "merge-optional-mcps":
        merge_optional_mcps(Path(args.template), args.names, args.format, Path(args.target))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
