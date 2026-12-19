#!/usr/bin/env python3
"""Lifecycle manager for harness-propio: state recording, drift detection, list-installed, and uninstall.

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

ALL_AGENTS = ("antigravity", "claude", "cursor", "codex", "opencode", "freebuff")
MD_START = "<!-- harness-propio:start -->"
MD_END = "<!-- harness-propio:end -->"
TOML_START = "# harness-propio:engram:start"
TOML_END = "# harness-propio:engram:end"
ANTIGRAVITY_HOOK_KEYS = ("pre-tool-guard", "session-context", "stop-verify-gate")


def _sha256_file(path: Path) -> str:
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
            "md_files": [project_dir / "AGENTS.md"],
            "shared_md": True,
            "hooks_kind": None,
            "hooks_file": None,
            "toml_file": None,
        }
    else:
        if agent == "antigravity":
            return {
                "state": sf,
                "base": base,
                "configs": [base / "hooks.json", base / "mcp_config.json"],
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
            "md_files": [base / "AGENTS.md"],
            "shared_md": False,
            "hooks_kind": None,
            "hooks_file": None,
            "toml_file": None,
        }


def record_state(repo: Path, agent: str, mode: str, state_file: Path, items: list[str]) -> None:
    managed: dict[str, dict[str, str]] = {}
    for raw in items:
        if "=" not in raw:
            continue
        rel, dest_raw = raw.split("=", 1)
        dest = Path(dest_raw).expanduser().resolve()
        if dest.is_file():
            managed[rel] = {"dest": str(dest), "sha256": _sha256_file(dest)}
    payload = {
        "schemaVersion": 1,
        "agent": agent,
        "mode": mode,
        "repoRoot": str(repo.resolve()),
        "updatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "managedFiles": managed,
    }
    _atomic_write_text(state_file, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def check_drift(repo: Path, state_file: Path) -> dict[str, Any]:
    if not state_file.is_file():
        return {"status": "missing-state", "checked": 0, "modified": [], "outdated": [], "missing": []}
    data = json.loads(state_file.read_text(encoding="utf-8"))
    managed = data.get("managedFiles", {})
    modified: list[str] = []
    outdated: list[str] = []
    missing: list[str] = []

    for rel, info in sorted(managed.items()):
        dest = Path(info.get("dest", ""))
        recorded_hash = str(info.get("sha256", ""))
        if not dest.is_file():
            missing.append(rel)
            continue
        actual_hash = _sha256_file(dest)
        if recorded_hash and actual_hash != recorded_hash:
            modified.append(rel)
        if not rel.startswith("generated:"):
            src = repo / rel
            if src.is_file():
                src_hash = _sha256_file(src)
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


def _newest_backup(config_path: Path) -> Path | None:
    backups = sorted(config_path.parent.glob(f"{config_path.name}.bak.*"))
    return backups[-1] if backups else None


def _remove_md_block(path: Path, dry_run: bool) -> None:
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(rf"\n?{re.escape(MD_START)}.*?{re.escape(MD_END)}\n?", re.DOTALL)
    if not pattern.search(text):
        return
    new_text = pattern.sub("\n", text).strip()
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
    new_text = pattern.sub("\n", text).strip()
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


def _other_project_states(project_dir: Path, exclude_state: Path) -> list[Path]:
    found: list[Path] = []
    for ag in ALL_AGENTS:
        cand = state_file_for(ag, "project", Path.home(), project_dir)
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


def uninstall_agent(
    agent: str,
    mode: str,
    home: Path,
    project_dir: Path | None,
    restore_backup: bool,
    dry_run: bool,
) -> None:
    paths = _agent_paths(agent, mode, home, project_dir)
    state_path: Path = paths["state"]
    base: Path = paths["base"]

    sibling_states = _other_states_in_dir(base, state_path)
    protected_dests: set[str] = set()
    for sib in sibling_states:
        try:
            sib_data = json.loads(sib.read_text(encoding="utf-8"))
            for info in sib_data.get("managedFiles", {}).values():
                if isinstance(info, dict) and isinstance(info.get("dest"), str):
                    protected_dests.add(str(Path(info["dest"]).resolve()))
        except (OSError, json.JSONDecodeError):
            pass

    if state_path.is_file():
        data = json.loads(state_path.read_text(encoding="utf-8"))
        for info in data.get("managedFiles", {}).values():
            dest_raw = info.get("dest", "")
            if not dest_raw:
                continue
            dest = Path(dest_raw).resolve()
            if str(dest) in protected_dests:
                continue
            if dest.is_file():
                if dry_run:
                    print(f"[dry-run] eliminar {dest}")
                else:
                    dest.unlink()
                    print(f"[uninstall] Eliminado {dest}")

    # Clean hooks entries (unless backup restore will overwrite)
    if paths["hooks_kind"] and paths["hooks_file"]:
        _clean_hooks_json(paths["hooks_file"], paths["hooks_kind"], dry_run)

    # Clean TOML block
    if paths["toml_file"]:
        _remove_codex_toml_block(paths["toml_file"], dry_run)

    # Clean AGENTS.md / CLAUDE.md section (shared AGENTS.md only when last project agent leaves)
    other_proj = _other_project_states(project_dir, state_path) if (mode == "project" and project_dir) else []
    for md_path in paths["md_files"]:
        if paths["shared_md"] and other_proj:
            continue
        _remove_md_block(md_path, dry_run)

    # Restore newest .bak.<ts> backups if requested
    if restore_backup:
        for cfg in paths["configs"]:
            backup = _newest_backup(cfg)
            if backup is None:
                continue
            if dry_run:
                print(f"[dry-run] restaurar respaldo {backup} -> {cfg}")
            else:
                shutil.copy2(backup, cfg)
                print(f"[uninstall] Restaurado respaldo {backup} -> {cfg}")

    # In project mode, remove .githooks/pre-commit when last agent is uninstalled
    if mode == "project" and project_dir and not other_proj:
        hook_file = project_dir / ".githooks" / "pre-commit"
        if hook_file.is_file() and "git_pre_commit.py" in hook_file.read_text(encoding="utf-8", errors="ignore"):
            if dry_run:
                print(f"[dry-run] eliminar {hook_file} y limpiar core.hooksPath")
            else:
                hook_file.unlink()
                print(f"[uninstall] Eliminado {hook_file}")
                hp = subprocess.run(
                    ["git", "-C", str(project_dir), "config", "--get", "core.hooksPath"],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if hp.returncode == 0 and hp.stdout.strip() == ".githooks":
                    subprocess.run(
                        ["git", "-C", str(project_dir), "config", "--unset", "core.hooksPath"],
                        check=False,
                    )
    elif mode == "global":
        other_glob = _other_global_states(home, state_path)
        if not other_glob:
            gh_dir = home / ".githooks"
            gh_hook = gh_dir / "pre-commit"
            gh_harness = gh_dir / "harness"
            if gh_hook.is_file() and "git_pre_commit.py" in gh_hook.read_text(encoding="utf-8", errors="ignore"):
                if dry_run:
                    print(f"[dry-run] eliminar {gh_hook}, {gh_harness} y limpiar core.hooksPath global")
                else:
                    gh_hook.unlink()
                    print(f"[uninstall] Eliminado {gh_hook}")
                    if gh_harness.is_dir():
                        shutil.rmtree(gh_harness)
                        print(f"[uninstall] Eliminado {gh_harness}")
                    hp = subprocess.run(
                        ["git", "config", "--global", "--get", "core.hooksPath"],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if hp.returncode == 0 and Path(hp.stdout.strip()).expanduser().resolve() == gh_dir.resolve():
                        subprocess.run(
                            ["git", "config", "--global", "--unset", "core.hooksPath"],
                            check=False,
                        )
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

    p_drift = sub.add_parser("check-drift")
    p_drift.add_argument("--repo", required=True)
    p_drift.add_argument("--state", required=True)

    p_un = sub.add_parser("uninstall")
    p_un.add_argument("--agent", required=True, choices=ALL_AGENTS)
    p_un.add_argument("--mode", required=True, choices=("global", "project"))
    p_un.add_argument("--home", required=True)
    p_un.add_argument("--project-dir", default="")
    p_un.add_argument("--restore-backup", action="store_true")
    p_un.add_argument("--dry-run", action="store_true")

    p_ls = sub.add_parser("list-installed")
    p_ls.add_argument("--mode", required=True, choices=("global", "project"))
    p_ls.add_argument("--home", required=True)
    p_ls.add_argument("--project-dir", default="")

    args = parser.parse_args()
    if args.cmd == "record-state":
        record_state(Path(args.repo), args.agent, args.mode, Path(args.state_file), args.item)
    elif args.cmd == "check-drift":
        print(json.dumps(check_drift(Path(args.repo), Path(args.state)), indent=2, ensure_ascii=False))
    elif args.cmd == "uninstall":
        proj = Path(args.project_dir).resolve() if args.project_dir else None
        uninstall_agent(args.agent, args.mode, Path(args.home), proj, args.restore_backup, args.dry_run)
    elif args.cmd == "list-installed":
        proj = Path(args.project_dir).resolve() if args.project_dir else None
        print(" ".join(list_installed(args.mode, Path(args.home), proj)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
