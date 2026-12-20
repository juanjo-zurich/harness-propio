#!/usr/bin/env python3
"""Lifecycle manager for harness-propio: state v2, drift detection, list-installed, and uninstall.

Zero external dependencies (Python 3.9+ stdlib only).
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import config_merge  # noqa: E402

ALL_AGENTS = ("antigravity", "claude", "cursor", "codex", "opencode", "freebuff")
MD_START = "<!-- harness-propio:start -->"
MD_END = "<!-- harness-propio:end -->"
ANTIGRAVITY_HOOK_KEYS = ("pre-tool-guard", "session-context", "stop-verify-gate")
TIMESTAMP_BACKUP_RE = re.compile(r"\.bak\.\d{8}_\d{6}(?:_\d{6})?$")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _atomic_write_text(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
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


def state_file_for(agent: str, mode: str, home: Path, project_dir: Path | None) -> Path:
    if mode == "project":
        if project_dir is None:
            raise ValueError("project_dir is required in project mode")
        mapping = {
            "antigravity": project_dir / ".agents",
            "claude": project_dir / ".claude",
            "cursor": project_dir / ".cursor",
            "codex": project_dir / ".codex",
            "opencode": project_dir / ".opencode",
            "freebuff": project_dir / ".agents",
        }
    else:
        mapping = {
            "antigravity": home / ".gemini" / "config",
            "claude": home / ".claude",
            "cursor": home / ".cursor",
            "codex": home / ".codex",
            "opencode": home / ".config" / "opencode",
            "freebuff": home / ".agents",
        }
    return mapping[agent] / f".harness-propio-state.{agent}.json"


def _agent_paths(agent: str, mode: str, home: Path, project_dir: Path | None) -> dict[str, Any]:
    sf = state_file_for(agent, mode, home, project_dir)
    base = sf.parent
    if mode == "project":
        assert project_dir is not None
        if agent == "antigravity":
            return {
                "state": sf,
                "base": base,
                "configs": [base / "hooks.json", base / "mcp_config.json"],
                "mcp_file": base / "mcp_config.json",
                "mcp_format": "mcpServers",
                "md_files": [],
                "shared_md": False,
                "hooks_kind": "antigravity",
                "hooks_file": base / "hooks.json",
                "toml_file": None,
            }
        if agent == "claude":
            return {
                "state": sf,
                "base": base,
                "configs": [base / "settings.json", project_dir / ".mcp.json"],
                "mcp_file": project_dir / ".mcp.json",
                "mcp_format": "mcpServers",
                "md_files": [project_dir / "CLAUDE.md"],
                "shared_md": False,
                "hooks_kind": "claude",
                "hooks_file": base / "settings.json",
                "toml_file": None,
            }
        if agent == "cursor":
            return {
                "state": sf,
                "base": base,
                "configs": [base / "hooks.json", base / "mcp.json"],
                "mcp_file": base / "mcp.json",
                "mcp_format": "mcpServers",
                "md_files": [],
                "shared_md": False,
                "hooks_kind": "cursor",
                "hooks_file": base / "hooks.json",
                "toml_file": None,
            }
        if agent == "codex":
            return {
                "state": sf,
                "base": base,
                "configs": [base / "hooks.json", base / "config.toml"],
                "mcp_file": base / "config.toml",
                "mcp_format": "codex",
                "md_files": [project_dir / "AGENTS.md"],
                "shared_md": True,
                "hooks_kind": "claude",
                "hooks_file": base / "hooks.json",
                "toml_file": base / "config.toml",
            }
        if agent == "opencode":
            return {
                "state": sf,
                "base": base,
                "configs": [project_dir / "opencode.json"],
                "mcp_file": project_dir / "opencode.json",
                "mcp_format": "opencode",
                "md_files": [project_dir / "AGENTS.md"],
                "shared_md": True,
                "hooks_kind": None,
                "hooks_file": None,
                "toml_file": None,
            }
        return {  # freebuff
            "state": sf,
            "base": base,
            "configs": [base / "mcp.json"],
            "mcp_file": base / "mcp.json",
            "mcp_format": "mcpServers",
            "md_files": [project_dir / "AGENTS.md"],
            "shared_md": True,
            "hooks_kind": None,
            "hooks_file": None,
            "toml_file": None,
        }

    if agent == "antigravity":
        return {
            "state": sf,
            "base": base,
            "configs": [base / "hooks.json", base / "mcp_config.json"],
            "mcp_file": base / "mcp_config.json",
            "mcp_format": "mcpServers",
            "md_files": [],
            "shared_md": False,
            "hooks_kind": "antigravity",
            "hooks_file": base / "hooks.json",
            "toml_file": None,
        }
    if agent == "claude":
        return {
            "state": sf,
            "base": base,
            "configs": [base / "settings.json", home / ".claude.json"],
            "mcp_file": home / ".claude.json",
            "mcp_format": "mcpServers",
            "md_files": [base / "CLAUDE.md"],
            "shared_md": False,
            "hooks_kind": "claude",
            "hooks_file": base / "settings.json",
            "toml_file": None,
        }
    if agent == "cursor":
        return {
            "state": sf,
            "base": base,
            "configs": [base / "hooks.json", base / "mcp.json"],
            "mcp_file": base / "mcp.json",
            "mcp_format": "mcpServers",
            "md_files": [],
            "shared_md": False,
            "hooks_kind": "cursor",
            "hooks_file": base / "hooks.json",
            "toml_file": None,
        }
    if agent == "codex":
        return {
            "state": sf,
            "base": base,
            "configs": [base / "hooks.json", base / "config.toml"],
            "mcp_file": base / "config.toml",
            "mcp_format": "codex",
            "md_files": [base / "AGENTS.md"],
            "shared_md": False,
            "hooks_kind": "claude",
            "hooks_file": base / "hooks.json",
            "toml_file": base / "config.toml",
        }
    if agent == "opencode":
        return {
            "state": sf,
            "base": base,
            "configs": [base / "opencode.json"],
            "mcp_file": base / "opencode.json",
            "mcp_format": "opencode",
            "md_files": [base / "AGENTS.md"],
            "shared_md": False,
            "hooks_kind": None,
            "hooks_file": None,
            "toml_file": None,
        }
    return {  # freebuff
        "state": sf,
        "base": base,
        "configs": [base / "mcp.json"],
        "mcp_file": base / "mcp.json",
        "mcp_format": "mcpServers",
        "md_files": [base / "AGENTS.md"],
        "shared_md": False,
        "hooks_kind": None,
        "hooks_file": None,
        "toml_file": None,
    }


def _load_state_safe(state_file: Path) -> dict[str, Any]:
    if not state_file.is_file():
        return {}
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def record_state(
    repo: Path,
    agent: str,
    mode: str,
    state_file: Path,
    items: list[str],
    *,
    managed_files_extra: dict[str, dict[str, str]] | None = None,
    managed_dirs: list[str] | None = None,
    mcp_keys: list[str] | None = None,
    prev_hooks_path: str | None = None,
    preserve_existing_meta: bool = False,
) -> None:
    existing = _load_state_safe(state_file)
    managed: dict[str, dict[str, str]] = {}
    for raw in items:
        if "=" not in raw:
            continue
        rel, dest_raw = raw.split("=", 1)
        dest = Path(dest_raw).expanduser().resolve()
        if dest.is_file():
            managed[rel] = {"dest": str(dest), "sha256": sha256_file(dest)}

    if managed_files_extra:
        for key, info in managed_files_extra.items():
            managed[key] = dict(info)

    prev_dirs = list(existing.get("managedDirs", [])) if isinstance(existing.get("managedDirs"), list) else []
    merged_dirs = sorted(
        {
            str(d)
            for d in (prev_dirs + list(managed_dirs or []))
            if isinstance(d, str) and d
        }
    )

    prev_mcp = list(existing.get("mcpKeys", [])) if isinstance(existing.get("mcpKeys"), list) else []
    merged_mcp = sorted(
        {
            str(k)
            for k in (prev_mcp + list(mcp_keys or []))
            if isinstance(k, str) and k
        }
    )

    if prev_hooks_path is not None:
        recorded_prev_hp: str | None = prev_hooks_path
    elif preserve_existing_meta and "prevHooksPath" in existing:
        recorded_prev_hp = existing.get("prevHooksPath")
    else:
        recorded_prev_hp = existing.get("prevHooksPath")

    payload: dict[str, Any] = {
        "schemaVersion": 2,
        "agent": agent,
        "mode": mode,
        "repoRoot": str(repo.resolve()),
        "updatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "managedFiles": managed,
        "managedDirs": merged_dirs,
        "mcpKeys": merged_mcp,
        "prevHooksPath": recorded_prev_hp,
    }
    _atomic_write_text(state_file, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def check_drift(repo: Path, state_file: Path) -> dict[str, Any]:
    if not state_file.is_file():
        return {"status": "missing-state", "checked": 0, "modified": [], "outdated": [], "missing": []}
    data = _load_state_safe(state_file)
    managed = data.get("managedFiles", {})
    if not isinstance(managed, dict):
        managed = {}
    modified: list[str] = []
    outdated: list[str] = []
    missing: list[str] = []

    for rel, info in sorted(managed.items()):
        if not isinstance(info, dict):
            continue
        dest = Path(str(info.get("dest", "")))
        recorded_hash = str(info.get("sha256", ""))
        if not dest.is_file():
            missing.append(rel)
            continue
        actual_hash = sha256_file(dest)
        if recorded_hash and actual_hash != recorded_hash:
            modified.append(rel)
        if rel.startswith("generated:"):
            src_rel = str(info.get("source", ""))
            src_hash_recorded = str(info.get("sourceSha256", ""))
            if src_rel and src_hash_recorded:
                src_path = repo / src_rel
                if src_path.is_file():
                    current_src_hash = sha256_file(src_path)
                    if current_src_hash != src_hash_recorded and rel not in modified:
                        outdated.append(rel)
        else:
            src = repo / rel
            if src.is_file():
                src_hash = sha256_file(src)
                if actual_hash != src_hash and rel not in modified:
                    outdated.append(rel)

    status = "drift" if (modified or outdated or missing) else "ok"
    return {
        "status": status,
        "checked": len(managed),
        "modified": modified,
        "outdated": outdated,
        "missing": missing,
    }


def _newest_timestamp_backup(config_path: Path) -> Path | None:
    """Returns newest .bak.<YYYYMMDD_HHMMSS[_ffffff]> backup, never .bak.orig."""
    candidates = [
        p
        for p in sorted(config_path.parent.glob(f"{config_path.name}.bak.*"))
        if TIMESTAMP_BACKUP_RE.search(p.name)
    ]
    return candidates[-1] if candidates else None


def _orig_backup(config_path: Path) -> Path | None:
    cand = config_path.with_name(f"{config_path.name}.bak.orig")
    return cand if cand.is_file() else None


def _remove_md_block(path: Path, dry_run: bool) -> None:
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(rf"\n?{re.escape(MD_START)}.*?{re.escape(MD_END)}\n?", re.DOTALL)
    if not pattern.search(text):
        return
    new_text = pattern.sub(lambda _: "\n", text).strip()
    if dry_run:
        action = "eliminar" if not new_text else "limpiar bloque harness-propio en"
        print(f"[dry-run] {action} {path}")
        return
    if not new_text:
        path.unlink()
        print(f"[uninstall] Eliminado {path} (solo contenía harness-propio)")
    else:
        _atomic_write_text(path, new_text + "\n")
        print(f"[uninstall] Bloque harness-propio retirado de {path}")


def _remove_codex_toml_block(path: Path, dry_run: bool) -> None:
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(
        r"\n?# harness-propio:(engram|mcp-[A-Za-z0-9_-]+):start.*?# harness-propio:\1:end\n?",
        re.DOTALL,
    )
    if not pattern.search(text):
        return
    new_text = pattern.sub(lambda _: "\n", text).strip()
    if dry_run:
        print(f"[dry-run] limpiar bloques harness-propio en {path}")
        return
    if not new_text:
        path.unlink()
        print(f"[uninstall] Eliminado {path} (solo contenía bloques harness-propio)")
    else:
        _atomic_write_text(path, new_text + "\n")
        print(f"[uninstall] Bloques harness-propio retirados de {path}")


def _clean_hooks_json(path: Path, kind: str, dry_run: bool) -> None:
    if not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(data, dict):
        return
    changed = False
    if kind == "antigravity":
        for key in ANTIGRAVITY_HOOK_KEYS:
            if key in data:
                del data[key]
                changed = True
    elif kind in ("claude", "cursor"):
        hooks = data.get("hooks")
        if isinstance(hooks, dict):
            for ev in list(hooks.keys()):
                items = hooks[ev]
                if not isinstance(items, list):
                    continue
                kept = []
                for item in items:
                    if kind == "cursor":
                        if isinstance(item, dict) and "hook_bridge.py" in str(item.get("command", "")):
                            changed = True
                            continue
                    else:
                        sub = item.get("hooks") if isinstance(item, dict) else None
                        if isinstance(sub, list) and any(
                            isinstance(sh, dict) and "hook_bridge.py" in str(sh.get("command", ""))
                            for sh in sub
                        ):
                            changed = True
                            continue
                    kept.append(item)
                if kept:
                    hooks[ev] = kept
                else:
                    del hooks[ev]
            if not hooks:
                del data["hooks"]
    if not changed:
        return
    if dry_run:
        print(f"[dry-run] limpiar hooks harness-propio en {path}")
        return
    remaining_meaningful = {k: v for k, v in data.items() if k != "version"}
    if not remaining_meaningful:
        path.unlink()
        print(f"[uninstall] Eliminado {path} (sin hooks restantes)")
    else:
        _atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        print(f"[uninstall] Hooks harness-propio retirados de {path}")


def _other_states_in_dir(directory: Path, exclude_state: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return [
        p
        for p in sorted(directory.glob(".harness-propio-state.*.json"))
        if p.resolve() != exclude_state.resolve()
    ]


def _other_project_states(project_dir: Path, exclude_state: Path, home: Path) -> list[Path]:
    found: list[Path] = []
    for ag in ALL_AGENTS:
        cand = state_file_for(ag, "project", home, project_dir)
        if cand.is_file() and cand.resolve() != exclude_state.resolve():
            found.append(cand)
    return found


def _other_global_states(home: Path, exclude_state: Path) -> list[Path]:
    found: list[Path] = []
    for ag in ALL_AGENTS:
        cand = state_file_for(ag, "global", home, None)
        if cand.is_file() and cand.resolve() != exclude_state.resolve():
            found.append(cand)
    return found


def _protected_paths_from_states(states: list[Path]) -> tuple[set[str], set[str]]:
    protected_files: set[str] = set()
    protected_dirs: set[str] = set()
    for sib in states:
        sib_data = _load_state_safe(sib)
        for info in sib_data.get("managedFiles", {}).values():
            if isinstance(info, dict) and isinstance(info.get("dest"), str):
                protected_files.add(str(Path(info["dest"]).resolve()))
        for d in sib_data.get("managedDirs", []):
            if isinstance(d, str) and d:
                protected_dirs.add(str(Path(d).expanduser().resolve()))
                protected_dirs.add(str(Path(d).expanduser()))
    return protected_files, protected_dirs


def _restore_git_hooks_path(
    *,
    scope_args: list[str],
    expected_dir: str,
    prev_hooks_path: str | None,
    is_global: bool,
) -> None:
    git_cmd = ["git"] if is_global else ["git", *scope_args]
    cfg_cmd = ["config", "--global"] if is_global else ["config"]
    hp = subprocess.run(
        [*git_cmd, *cfg_cmd, "--get", "core.hooksPath"],
        capture_output=True,
        text=True,
        check=False,
    )
    if hp.returncode != 0:
        return
    current = hp.stdout.strip()
    matches = False
    if is_global:
        matches = Path(current).expanduser().resolve() == Path(expected_dir).expanduser().resolve()
    else:
        matches = current == expected_dir or (
            Path(current).is_absolute()
            and Path(current).resolve() == Path(expected_dir).resolve()
        )
    if not matches:
        return
    if prev_hooks_path:
        subprocess.run(
            [*git_cmd, *cfg_cmd, "core.hooksPath", prev_hooks_path],
            check=False,
        )
        print(f"[uninstall] Restaurado core.hooksPath previo: {prev_hooks_path}")
    else:
        subprocess.run(
            [*git_cmd, *cfg_cmd, "--unset", "core.hooksPath"],
            check=False,
        )


def uninstall_agent(
    agent: str,
    mode: str,
    home: Path,
    project_dir: Path | None,
    restore_backup: bool,
    dry_run: bool,
    restore_orig: bool = False,
) -> None:
    paths = _agent_paths(agent, mode, home, project_dir)
    state_path: Path = paths["state"]
    base: Path = paths["base"]

    sibling_states = _other_states_in_dir(base, state_path)
    protected_files, protected_dirs = _protected_paths_from_states(sibling_states)
    state_data = _load_state_safe(state_path)
    recorded_prev_hp = state_data.get("prevHooksPath")
    prev_hp_str = str(recorded_prev_hp) if isinstance(recorded_prev_hp, str) and recorded_prev_hp else None

    if state_path.is_file():
        for info in state_data.get("managedFiles", {}).values():
            if not isinstance(info, dict):
                continue
            dest_raw = info.get("dest", "")
            if not dest_raw:
                continue
            dest = Path(dest_raw).resolve()
            if str(dest) in protected_files:
                continue
            if dest.is_file() or dest.is_symlink():
                if dry_run:
                    print(f"[dry-run] eliminar {dest}")
                else:
                    dest.unlink()
                    print(f"[uninstall] Eliminado {dest}")

        for dir_raw in state_data.get("managedDirs", []):
            if not isinstance(dir_raw, str) or not dir_raw:
                continue
            dpath = Path(dir_raw).expanduser()
            dresolved = str(dpath.resolve())
            if dresolved in protected_dirs or str(dpath) in protected_dirs:
                continue
            if dpath.is_symlink() or dpath.is_file():
                if dry_run:
                    print(f"[dry-run] eliminar enlace {dpath}")
                else:
                    dpath.unlink()
                    print(f"[uninstall] Eliminado enlace {dpath}")
            elif dpath.is_dir():
                if dry_run:
                    print(f"[dry-run] eliminar directorio {dpath}")
                else:
                    shutil.rmtree(dpath)
                    print(f"[uninstall] Eliminado directorio {dpath}")

    will_restore = restore_backup or restore_orig

    # Clean hooks entries (unless backup restore will overwrite)
    if not will_restore and paths["hooks_kind"] and paths["hooks_file"]:
        _clean_hooks_json(paths["hooks_file"], paths["hooks_kind"], dry_run)

    # Clean harness-created MCP keys only (when not restoring backups)
    mcp_keys = state_data.get("mcpKeys", [])
    if not will_restore and isinstance(mcp_keys, list) and mcp_keys:
        config_merge.remove_mcp_keys(
            paths["mcp_file"],
            paths["mcp_format"],
            [str(k) for k in mcp_keys],
            dry_run=dry_run,
        )
    elif not will_restore and paths["toml_file"] and "schemaVersion" not in state_data:
        _remove_codex_toml_block(paths["toml_file"], dry_run)
    elif not will_restore and paths["toml_file"] and int(state_data.get("schemaVersion", 1)) < 2:
        _remove_codex_toml_block(paths["toml_file"], dry_run)

    # Clean AGENTS.md / CLAUDE.md section (shared AGENTS.md only when last project agent leaves)
    other_proj = (
        _other_project_states(project_dir, state_path, home)
        if (mode == "project" and project_dir)
        else []
    )
    for md_path in paths["md_files"]:
        if paths["shared_md"] and other_proj:
            continue
        _remove_md_block(md_path, dry_run)

    # Restore backups if requested (.bak.<ts> by default, .bak.orig only on explicit --restore-orig)
    if restore_orig:
        for cfg in paths["configs"]:
            backup = _orig_backup(cfg)
            if backup is None:
                continue
            if dry_run:
                print(f"[dry-run] restaurar respaldo original {backup} -> {cfg}")
            else:
                shutil.copy2(backup, cfg)
                print(f"[uninstall] Restaurado respaldo original {backup} -> {cfg}")
    elif restore_backup:
        for cfg in paths["configs"]:
            backup = _newest_timestamp_backup(cfg)
            if backup is None:
                continue
            if dry_run:
                print(f"[dry-run] restaurar respaldo {backup} -> {cfg}")
            else:
                shutil.copy2(backup, cfg)
                print(f"[uninstall] Restaurado respaldo {backup} -> {cfg}")

    # Clean Git pre-commit hook when last agent leaves
    if mode == "project" and project_dir and not other_proj:
        gh_dir = project_dir / ".githooks"
        hook_file = gh_dir / "pre-commit"
        gh_harness = gh_dir / "harness"
        if hook_file.is_file() and "git_pre_commit.py" in hook_file.read_text(encoding="utf-8", errors="ignore"):
            if dry_run:
                print(f"[dry-run] eliminar {hook_file} y restaurar core.hooksPath")
            else:
                hook_file.unlink()
                print(f"[uninstall] Eliminado {hook_file}")
                if gh_harness.is_dir():
                    shutil.rmtree(gh_harness)
                    print(f"[uninstall] Eliminado {gh_harness}")
                _restore_git_hooks_path(
                    scope_args=["-C", str(project_dir)],
                    expected_dir=".githooks",
                    prev_hooks_path=prev_hp_str,
                    is_global=False,
                )
        elif gh_harness.is_dir() and not hook_file.exists():
            if dry_run:
                print(f"[dry-run] eliminar {gh_harness}")
            else:
                shutil.rmtree(gh_harness)
                print(f"[uninstall] Eliminado {gh_harness}")
    elif mode == "global":
        other_glob = _other_global_states(home, state_path)
        if not other_glob:
            gh_dir = home / ".githooks"
            gh_hook = gh_dir / "pre-commit"
            gh_harness = gh_dir / "harness"
            if gh_hook.is_file() and "git_pre_commit.py" in gh_hook.read_text(encoding="utf-8", errors="ignore"):
                if dry_run:
                    print(f"[dry-run] eliminar {gh_hook}, {gh_harness} y restaurar core.hooksPath global")
                else:
                    gh_hook.unlink()
                    print(f"[uninstall] Eliminado {gh_hook}")
                    if gh_harness.is_dir():
                        shutil.rmtree(gh_harness)
                        print(f"[uninstall] Eliminado {gh_harness}")
                    _restore_git_hooks_path(
                        scope_args=["--global"],
                        expected_dir=str(gh_dir),
                        prev_hooks_path=prev_hp_str,
                        is_global=True,
                    )
                    if gh_dir.is_dir() and not any(gh_dir.iterdir()):
                        gh_dir.rmdir()
            elif gh_harness.is_dir() and not gh_hook.exists():
                if dry_run:
                    print(f"[dry-run] eliminar {gh_harness}")
                else:
                    shutil.rmtree(gh_harness)
                    print(f"[uninstall] Eliminado {gh_harness}")

    if state_path.is_file():
        if dry_run:
            print(f"[dry-run] eliminar {state_path}")
        else:
            state_path.unlink()
            print(f"[uninstall] Estado eliminado: {state_path}")
    print(f"[uninstall] Completado para {agent} (modo={mode})")


def list_installed(mode: str, home: Path, project_dir: Path | None) -> list[str]:
    installed: list[str] = []
    for ag in ALL_AGENTS:
        if state_file_for(ag, mode, home, project_dir).is_file():
            installed.append(ag)
    return installed


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_rec = sub.add_parser("record-state")
    p_rec.add_argument("--repo", required=True)
    p_rec.add_argument("--agent", required=True, choices=ALL_AGENTS)
    p_rec.add_argument("--mode", required=True, choices=("global", "project"))
    p_rec.add_argument("--state-file", required=True)
    p_rec.add_argument("--item", action="append", default=[])
    p_rec.add_argument("--managed-dir", action="append", default=[])
    p_rec.add_argument("--mcp-key", action="append", default=[])
    p_rec.add_argument("--prev-hooks-path", default=None)

    p_drift = sub.add_parser("check-drift")
    p_drift.add_argument("--repo", required=True)
    p_drift.add_argument("--state", required=True)

    p_un = sub.add_parser("uninstall")
    p_un.add_argument("--agent", required=True, choices=ALL_AGENTS)
    p_un.add_argument("--mode", required=True, choices=("global", "project"))
    p_un.add_argument("--home", required=True)
    p_un.add_argument("--project-dir", default="")
    p_un.add_argument("--restore-backup", action="store_true")
    p_un.add_argument("--restore-orig", action="store_true")
    p_un.add_argument("--dry-run", action="store_true")

    p_ls = sub.add_parser("list-installed")
    p_ls.add_argument("--mode", required=True, choices=("global", "project"))
    p_ls.add_argument("--home", required=True)
    p_ls.add_argument("--project-dir", default="")

    args = parser.parse_args()
    if args.cmd == "record-state":
        record_state(
            Path(args.repo),
            args.agent,
            args.mode,
            Path(args.state_file),
            args.item,
            managed_dirs=args.managed_dir,
            mcp_keys=args.mcp_key,
            prev_hooks_path=args.prev_hooks_path,
        )
    elif args.cmd == "check-drift":
        print(json.dumps(check_drift(Path(args.repo), Path(args.state)), indent=2, ensure_ascii=False))
    elif args.cmd == "uninstall":
        proj = Path(args.project_dir).resolve() if args.project_dir else None
        uninstall_agent(
            args.agent,
            args.mode,
            Path(args.home),
            proj,
            args.restore_backup,
            args.dry_run,
            restore_orig=args.restore_orig,
        )
    elif args.cmd == "list-installed":
        proj = Path(args.project_dir).resolve() if args.project_dir else None
        print(" ".join(list_installed(args.mode, Path(args.home), proj)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
