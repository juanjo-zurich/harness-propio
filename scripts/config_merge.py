#!/usr/bin/env python3
"""Atomic, backup-preserving configuration mergers for multi-agent adapters (stdlib only)."""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shlex
import shutil
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

MARKER_START = "<!-- harness-propio:start -->"
MARKER_END = "<!-- harness-propio:end -->"
ANTIGRAVITY_HOOK_KEYS = ("pre-tool-guard", "session-context", "stop-verify-gate")
VALID_SERVER_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
ENV_PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
EXACT_ENV_PLACEHOLDER_RE = re.compile(r"^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$")


def _atomic_write(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    orig_mode: int | None = None
    raw_bytes_before: bytes | None = None
    raw_before: str | None = None
    if target.is_file():
        st = target.stat()
        orig_mode = stat.S_IMODE(st.st_mode)
        raw_bytes_before = target.read_bytes()
        raw_before = raw_bytes_before.decode("utf-8")
    if raw_before == content:
        return
    if raw_bytes_before is not None:
        bak_mode = orig_mode if orig_mode is not None else 0o600
        orig_backup = target.with_name(f"{target.name}.bak.orig")
        try:
            orig_fd = os.open(
                str(orig_backup),
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                bak_mode,
            )
            try:
                with os.fdopen(orig_fd, "wb") as orig_fh:
                    orig_fh.write(raw_bytes_before)
                    orig_fh.flush()
                    os.fsync(orig_fh.fileno())
            except Exception:
                if orig_backup.exists():
                    orig_backup.unlink()
                raise
            print(f"[config] Respaldo original creado: {orig_backup}")
        except FileExistsError:
            pass

        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        backup = target.with_name(f"{target.name}.bak.{ts}")
        shutil.copy2(target, backup)
        print(f"[config] Respaldo creado: {backup}")

    fd, tmp_path = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        if orig_mode is not None:
            os.chmod(tmp_path, orig_mode)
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


def _quote_hook_cmd(script_path: str | Path, *extra_args: str) -> str:
    py = shlex.quote(sys.executable or "python3")
    parts = [py, shlex.quote(str(script_path)), *(shlex.quote(a) for a in extra_args)]
    return " ".join(parts)


def _convert_env_ref(val: Any, fmt: str) -> Any:
    if not isinstance(val, str):
        return val
    if fmt == "opencode":
        return ENV_PLACEHOLDER_RE.sub(r"{env:\1}", val)
    return val


def _validate_server_name(name: str) -> None:
    if not VALID_SERVER_NAME_RE.match(name):
        raise SystemExit(
            f"Error: nombre de servidor MCP inválido '{name}' (solo [A-Za-z0-9_-]+)."
        )


def merge_mcp_json(target: Path, key: str, server_name: str, server_cfg: dict[str, Any]) -> bool:
    """Merges one MCP entry into JSON config; returns True if newly created."""
    _validate_server_name(server_name)
    data = _load_json_dict(target)
    container = data.get(key)
    if container is None:
        container = {}
        data[key] = container
    elif not isinstance(container, dict):
        raise SystemExit(f"Error: '{key}' en {target} no es un objeto JSON.")
    created = server_name not in container
    container[server_name] = server_cfg
    _atomic_write(target, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"[config] MCP '{server_name}' asegurado en {target} ({key})")
    return created


def merge_antigravity_hooks(target: Path, template_path: Path, hooks_dir: Path) -> None:
    """Non-destructive merge of the 3 harness-managed Antigravity hook entries."""
    tpl = _load_json_dict(template_path)
    data = _load_json_dict(target)
    hooks_root = hooks_dir.resolve()

    for key in ANTIGRAVITY_HOOK_KEYS:
        entry = tpl.get(key)
        if not isinstance(entry, dict):
            continue
        cloned = json.loads(json.dumps(entry))
        for field_val in cloned.values():
            if not isinstance(field_val, list):
                continue
            for group in field_val:
                if not isinstance(group, dict):
                    continue
                subhooks = group.get("hooks")
                if not isinstance(subhooks, list):
                    continue
                for sh in subhooks:
                    if not isinstance(sh, dict):
                        continue
                    cmd = str(sh.get("command", ""))
                    m = re.search(r"\./hooks/([A-Za-z0-9_.-]+\.py)", cmd)
                    if m:
                        sh["command"] = _quote_hook_cmd(hooks_root / m.group(1))
        data[key] = cloned

    _atomic_write(target, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"[config] Hooks de Antigravity asegurados en {target}")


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
                "matcher": "Bash|Write|Edit|MultiEdit|apply_patch",
                "hooks": [
                    {
                        "type": "command",
                        "command": _quote_hook_cmd(bridge_path, "pre-tool-use"),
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
                        "command": _quote_hook_cmd(bridge_path, "session-start"),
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
                        "command": _quote_hook_cmd(bridge_path, "stop"),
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
            "command": _quote_hook_cmd(bridge_path, "before-shell"),
            "timeout": 5,
            "failClosed": False,
        },
        "stop": {
            "command": _quote_hook_cmd(bridge_path, "stop"),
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


def merge_codex_toml(target: Path, engram_bin: str) -> bool:
    """Merges [mcp_servers.engram] block into Codex config.toml; returns True if newly created."""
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
        updated = pattern.sub(lambda _: block, existing)
        _atomic_write(target, updated)
        print(f"[config] MCP 'engram' asegurado en {target}")
        return False
    if "[mcp_servers.engram]" in existing:
        print(f"[config] [mcp_servers.engram] ya existe en {target}; sin cambios.")
        return False
    sep = "\n" if existing and not existing.endswith("\n\n") else ""
    if existing and not existing.endswith("\n"):
        sep = "\n\n"
    updated = existing + sep + block
    _atomic_write(target, updated)
    print(f"[config] MCP 'engram' asegurado en {target}")
    return True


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
                    for match in ENV_PLACEHOLDER_RE.findall(val):
                        found.add(match)
    return sorted(found)


def _merge_codex_named_block(
    existing: str, server_name: str, cfg: dict[str, Any]
) -> tuple[str, bool, bool]:
    """Returns (updated_text, changed_any, created_new)."""
    _validate_server_name(server_name)
    start_tag = f"# harness-propio:mcp-{server_name}:start"
    end_tag = f"# harness-propio:mcp-{server_name}:end"
    cmd = str(cfg.get("command", ""))
    args = list(cfg.get("args", []))
    env = cfg.get("env")

    env_vars: list[str] = []
    literal_env: dict[str, str] = {}
    if isinstance(env, dict):
        for k, v in env.items():
            sval = str(v)
            exact = EXACT_ENV_PLACEHOLDER_RE.match(sval)
            if exact and exact.group(1) == k:
                env_vars.append(k)
            else:
                literal_env[k] = sval

    lines = [
        start_tag,
        f"[mcp_servers.{server_name}]",
        f"command = {_format_toml_value(cmd)}",
        f"args = {_format_toml_value(args)}",
    ]
    if env_vars:
        lines.append(f"env_vars = {_format_toml_value(env_vars)}")
    if literal_env:
        lines.append(f"[mcp_servers.{server_name}.env]")
        for k, v in literal_env.items():
            lines.append(f"{k} = {_format_toml_value(v)}")
    lines.append(end_tag)
    block = "\n".join(lines) + "\n"

    pattern = re.compile(rf"{re.escape(start_tag)}.*?{re.escape(end_tag)}\n?", re.DOTALL)
    if pattern.search(existing):
        return pattern.sub(lambda _: block, existing), True, False
    if f"[mcp_servers.{server_name}]" in existing:
        return existing, False, False
    sep = "\n" if existing and not existing.endswith("\n\n") else ""
    if existing and not existing.endswith("\n"):
        sep = "\n\n"
    return existing + sep + block, True, True


def _load_optional_servers(
    template_path: Path, extra_template: Path | None = None
) -> dict[str, dict[str, Any]]:
    tpl = _load_json_dict(template_path)
    optional = tpl.get("_optionalServers")
    if not isinstance(optional, dict):
        raise SystemExit(f"Error: {template_path} no contiene '_optionalServers' válido.")
    merged: dict[str, dict[str, Any]] = {}
    for name, cfg in optional.items():
        _validate_server_name(str(name))
        if isinstance(cfg, dict):
            merged[str(name)] = cfg

    if extra_template is not None:
        extra = _load_json_dict(extra_template)
        extra_opt = extra.get("_optionalServers")
        if not isinstance(extra_opt, dict):
            raise SystemExit(f"Error: {extra_template} no contiene '_optionalServers' válido.")
        for name, cfg in extra_opt.items():
            _validate_server_name(str(name))
            if isinstance(cfg, dict):
                merged[str(name)] = cfg

    if not merged:
        raise SystemExit(f"Error: {template_path} no define servidores opcionales.")
    return merged


def merge_optional_mcps(
    template_path: Path,
    names_raw: str,
    fmt: str,
    target: Path,
    extra_template: Path | None = None,
) -> list[str]:
    """Merges optional MCPs; returns list of newly created server names."""
    optional = _load_optional_servers(template_path, extra_template)

    raw_list = [n.strip() for n in names_raw.split(",") if n.strip()]
    if not raw_list:
        return []
    if "all" in raw_list:
        selected_names = list(optional.keys())
    else:
        for n in raw_list:
            _validate_server_name(n)
        unknown = [n for n in raw_list if n not in optional]
        if unknown:
            valid = ", ".join(sorted(optional.keys()))
            raise SystemExit(
                f"Error: MCP opcional desconocido ({', '.join(unknown)}). Válidos: {valid}, all"
            )
        selected_names = list(dict.fromkeys(raw_list))

    selected: dict[str, dict[str, Any]] = {n: optional[n] for n in selected_names}
    created_keys: list[str] = []

    if fmt == "mcpServers":
        data = _load_json_dict(target)
        container = data.get("mcpServers")
        if container is None:
            container = {}
            data["mcpServers"] = container
        elif not isinstance(container, dict):
            raise SystemExit(f"Error: 'mcpServers' en {target} no es un objeto JSON.")
        for name, cfg in selected.items():
            if name not in container:
                created_keys.append(name)
            container[name] = json.loads(json.dumps(cfg))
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
            if name not in container:
                created_keys.append(name)
            oc_cfg: dict[str, Any] = {
                "type": "local",
                "command": [str(cfg.get("command", "")), *list(cfg.get("args", []))],
                "enabled": True,
            }
            if isinstance(cfg.get("env"), dict) and cfg["env"]:
                oc_cfg["environment"] = {
                    str(k): _convert_env_ref(v, "opencode") for k, v in cfg["env"].items()
                }
            container[name] = oc_cfg
        _atomic_write(target, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    elif fmt == "codex":
        existing = target.read_text(encoding="utf-8") if target.is_file() else ""
        updated = existing
        changed_any = False
        for name, cfg in selected.items():
            updated, changed, created = _merge_codex_named_block(updated, name, cfg)
            changed_any = changed_any or changed
            if created:
                created_keys.append(name)
        if changed_any:
            _atomic_write(target, updated)
    else:
        raise SystemExit(f"Error: formato desconocido '{fmt}'.")

    print(f"[config] MCPs opcionales ({', '.join(selected_names)}) asegurados en {target} ({fmt})")
    env_vars = _extract_env_placeholders(selected)
    if env_vars:
        print(f"[config] Variables de entorno requeridas: {', '.join(env_vars)}")
    return created_keys


def remove_mcp_keys(target: Path, fmt: str, keys: list[str], dry_run: bool = False) -> None:
    """Removes only the specified harness-created MCP keys from JSON or Codex TOML."""
    clean_keys = [k for k in dict.fromkeys(keys) if VALID_SERVER_NAME_RE.match(k)]
    if not clean_keys or not target.is_file():
        return

    if fmt in ("mcpServers", "opencode"):
        container_key = "mcp" if fmt == "opencode" else "mcpServers"
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(data, dict):
            return
        container = data.get(container_key)
        if not isinstance(container, dict):
            return
        removed: list[str] = []
        for k in clean_keys:
            if k in container:
                del container[k]
                removed.append(k)
        if not removed:
            return
        if not container:
            del data[container_key]
        if dry_run:
            action = "eliminar" if not data else f"retirar MCPs {removed} en"
            print(f"[dry-run] {action} {target}")
            return
        if not data:
            target.unlink()
            print(f"[uninstall] Eliminado {target} (sin configuración MCP restante)")
        else:
            _atomic_write(target, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
            print(f"[uninstall] MCPs retirados ({', '.join(removed)}) de {target}")
    elif fmt == "codex":
        text = target.read_text(encoding="utf-8")
        updated = text
        removed_toml: list[str] = []
        for k in clean_keys:
            tag = "engram" if k == "engram" else f"mcp-{k}"
            pat = re.compile(
                rf"\n?# harness-propio:{re.escape(tag)}:start.*?# harness-propio:{re.escape(tag)}:end\n?",
                re.DOTALL,
            )
            if pat.search(updated):
                updated = pat.sub(lambda _: "\n", updated)
                removed_toml.append(k)
        if not removed_toml:
            return
        cleaned = updated.strip()
        if dry_run:
            action = "eliminar" if not cleaned else f"retirar MCPs {removed_toml} en"
            print(f"[dry-run] {action} {target}")
            return
        if not cleaned:
            target.unlink()
            print(f"[uninstall] Eliminado {target} (sin bloques TOML restantes)")
        else:
            _atomic_write(target, cleaned + "\n")
            print(f"[uninstall] MCPs retirados ({', '.join(removed_toml)}) de {target}")


def merge_markdown_section(target: Path, source: Path) -> None:
    section_body = source.read_text(encoding="utf-8").strip()
    block = f"{MARKER_START}\n{section_body}\n{MARKER_END}\n"
    existing = target.read_text(encoding="utf-8") if target.is_file() else ""
    pattern = re.compile(rf"{re.escape(MARKER_START)}.*?{re.escape(MARKER_END)}\n?", re.DOTALL)
    if pattern.search(existing):
        updated = pattern.sub(lambda _: block, existing)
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

    p_ag = sub.add_parser("antigravity-hooks")
    p_ag.add_argument("--target", required=True)
    p_ag.add_argument("--template", required=True)
    p_ag.add_argument("--hooks-dir", required=True)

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
    p_opt.add_argument("--extra-template", default="")
    p_opt.add_argument("--names", required=True)
    p_opt.add_argument("--format", required=True, choices=("mcpServers", "opencode", "codex"))
    p_opt.add_argument("--target", required=True)

    p_rm = sub.add_parser("remove-mcp-keys")
    p_rm.add_argument("--target", required=True)
    p_rm.add_argument("--format", required=True, choices=("mcpServers", "opencode", "codex"))
    p_rm.add_argument("--keys", required=True)
    p_rm.add_argument("--dry-run", action="store_true")

    args = parser.parse_args()
    if args.cmd == "mcp-json":
        if args.opencode:
            cfg: dict[str, Any] = {
                "type": "local",
                "command": [args.command, *args.args],
                "enabled": True,
            }
            merge_mcp_json(Path(args.target), "mcp", args.name, cfg)
        else:
            cfg = {"command": args.command, "args": list(args.args)}
            merge_mcp_json(Path(args.target), args.key, args.name, cfg)
    elif args.cmd == "antigravity-hooks":
        merge_antigravity_hooks(Path(args.target), Path(args.template), Path(args.hooks_dir))
    elif args.cmd == "claude-settings":
        merge_claude_settings(Path(args.target), args.bridge)
    elif args.cmd == "cursor-hooks":
        merge_cursor_hooks(Path(args.target), args.bridge)
    elif args.cmd == "codex-toml":
        merge_codex_toml(Path(args.target), args.command)
    elif args.cmd == "md-section":
        merge_markdown_section(Path(args.target), Path(args.source))
    elif args.cmd == "merge-optional-mcps":
        extra = Path(args.extra_template) if args.extra_template else None
        merge_optional_mcps(Path(args.template), args.names, args.format, Path(args.target), extra)
    elif args.cmd == "remove-mcp-keys":
        keys = [k.strip() for k in args.keys.split(",") if k.strip()]
        remove_mcp_keys(Path(args.target), args.format, keys, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
