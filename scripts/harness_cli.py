#!/usr/bin/env python3
"""Unified CLI installer, updater, uninstaller, and doctor for harness-propio v2.

Zero external dependencies (Python 3.9+ stdlib only).
Single declarative AGENT_SPECS table replaces the 6 legacy adapters/*/install.sh scripts.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import config_merge  # noqa: E402
import lifecycle  # noqa: E402

HOOK_FILES_FULL = (
    "_common.py",
    "pre_tool_guard.py",
    "session_context.py",
    "stop_verify_gate.py",
    "git_pre_commit.py",
    "verify.template.sh",
)
GIT_HOOK_HELPER_FILES = ("_common.py", "git_pre_commit.py", "pre_tool_guard.py")
NON_EXEC_HOOK_LIBS = frozenset({"_common.py"})
ALL_AGENTS = ("antigravity", "claude", "cursor", "codex", "opencode", "freebuff")


@dataclasses.dataclass(frozen=True)
class AgentSpec:
    name: str
    tier: int
    global_base: str
    project_base: str
    hooks_mode: str  # antigravity | claude | codex | cursor | opencode | none
    mcp_format: str  # mcpServers | codex | opencode
    mcp_global_target: str
    mcp_project_target: str
    skills_global_dir: str
    skills_project_dir: str
    egm_mode: str  # antigravity-plugin | claude-marketplace | codex-marketplace | bundle-symlink
    egm_global_dir: str
    egm_project_dir: str
    agents_md_global: str | None = None
    agents_md_project: str | None = None
    shared_md_project: bool = False
    bridge_src: str | None = None
    plugin_src: str | None = None


AGENT_SPECS: dict[str, AgentSpec] = {
    "antigravity": AgentSpec(
        name="antigravity",
        tier=1,
        global_base=".gemini/config",
        project_base=".agents",
        hooks_mode="antigravity",
        mcp_format="mcpServers",
        mcp_global_target=".gemini/config/mcp_config.json",
        mcp_project_target=".agents/mcp_config.json",
        skills_global_dir=".gemini/config/skills",
        skills_project_dir=".agents/skills",
        egm_mode="antigravity-plugin",
        egm_global_dir=".gemini/config/plugins/egm",
        egm_project_dir=".agents/plugins/egm",
    ),
    "claude": AgentSpec(
        name="claude",
        tier=1,
        global_base=".claude",
        project_base=".claude",
        hooks_mode="claude",
        mcp_format="mcpServers",
        mcp_global_target=".claude.json",
        mcp_project_target=".mcp.json",
        skills_global_dir=".claude/skills",
        skills_project_dir=".claude/skills",
        egm_mode="claude-marketplace",
        egm_global_dir=".claude/plugins/egm",
        egm_project_dir=".claude/plugins/egm",
        agents_md_global=".claude/CLAUDE.md",
        agents_md_project="CLAUDE.md",
        shared_md_project=False,
        bridge_src="adapters/claude-code/hook_bridge.py",
    ),
    "codex": AgentSpec(
        name="codex",
        tier=1,
        global_base=".codex",
        project_base=".codex",
        hooks_mode="codex",
        mcp_format="codex",
        mcp_global_target=".codex/config.toml",
        mcp_project_target=".codex/config.toml",
        skills_global_dir=".codex/skills",
        skills_project_dir=".agents/skills",
        egm_mode="codex-marketplace",
        egm_global_dir=".codex/plugins/egm",
        egm_project_dir=".agents/plugins/egm",
        agents_md_global=".codex/AGENTS.md",
        agents_md_project="AGENTS.md",
        shared_md_project=True,
        bridge_src="adapters/claude-code/hook_bridge.py",
    ),
    "cursor": AgentSpec(
        name="cursor",
        tier=2,
        global_base=".cursor",
        project_base=".cursor",
        hooks_mode="cursor",
        mcp_format="mcpServers",
        mcp_global_target=".cursor/mcp.json",
        mcp_project_target=".cursor/mcp.json",
        skills_global_dir=".cursor/skills",
        skills_project_dir=".cursor/skills",
        egm_mode="bundle-symlink",
        egm_global_dir=".cursor/plugins/egm",
        egm_project_dir=".cursor/plugins/egm",
        bridge_src="adapters/cursor/hook_bridge.py",
    ),
    "opencode": AgentSpec(
        name="opencode",
        tier=2,
        global_base=".config/opencode",
        project_base=".opencode",
        hooks_mode="opencode",
        mcp_format="opencode",
        mcp_global_target=".config/opencode/opencode.json",
        mcp_project_target="opencode.json",
        skills_global_dir=".config/opencode/skills",
        skills_project_dir=".opencode/skills",
        egm_mode="bundle-symlink",
        egm_global_dir=".config/opencode/plugins/egm",
        egm_project_dir=".opencode/plugins/egm",
        agents_md_global=".config/opencode/AGENTS.md",
        agents_md_project="AGENTS.md",
        shared_md_project=True,
        plugin_src="adapters/opencode/harness-plugin.js",
    ),
    "freebuff": AgentSpec(
        name="freebuff",
        tier=3,
        global_base=".agents",
        project_base=".agents",
        hooks_mode="none",
        mcp_format="mcpServers",
        mcp_global_target=".agents/mcp.json",
        mcp_project_target=".agents/mcp.json",
        skills_global_dir=".agents/skills",
        skills_project_dir=".agents/skills",
        egm_mode="bundle-symlink",
        egm_global_dir=".agents/plugins/egm",
        egm_project_dir=".agents/plugins/egm",
        agents_md_global=".agents/AGENTS.md",
        agents_md_project="AGENTS.md",
        shared_md_project=True,
    ),
}


def _root_for_mode(mode: str, home: Path, project_dir: Path | None) -> Path:
    if mode == "project":
        assert project_dir is not None
        return project_dir
    return home


def _agent_base_dir(spec: AgentSpec, mode: str, home: Path, project_dir: Path | None) -> Path:
    root = _root_for_mode(mode, home, project_dir)
    return root / (spec.project_base if mode == "project" else spec.global_base)


def _mcp_target(spec: AgentSpec, mode: str, home: Path, project_dir: Path | None) -> Path:
    root = _root_for_mode(mode, home, project_dir)
    return root / (spec.mcp_project_target if mode == "project" else spec.mcp_global_target)


def _skills_dir(spec: AgentSpec, mode: str, home: Path, project_dir: Path | None) -> Path:
    root = _root_for_mode(mode, home, project_dir)
    return root / (spec.skills_project_dir if mode == "project" else spec.skills_global_dir)


def _egm_dir(spec: AgentSpec, mode: str, home: Path, project_dir: Path | None) -> Path:
    root = _root_for_mode(mode, home, project_dir)
    return root / (spec.egm_project_dir if mode == "project" else spec.egm_global_dir)


def _agents_md_target(spec: AgentSpec, mode: str, home: Path, project_dir: Path | None) -> Path | None:
    rel = spec.agents_md_project if mode == "project" else spec.agents_md_global
    if not rel:
        return None
    return _root_for_mode(mode, home, project_dir) / rel


def resolve_engram_bin(home: Path) -> str:
    found = shutil.which("engram")
    if found:
        return found
    for cand in (
        Path("/opt/homebrew/bin/engram"),
        Path("/usr/local/bin/engram"),
        home / ".local" / "bin" / "engram",
        home / "go" / "bin" / "engram",
    ):
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return "engram"


def _copy_file(src: Path, dst: Path, executable: bool, dry_run: bool) -> None:
    if dry_run:
        print(f"[dry-run] copiar {src} -> {dst}")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    mode = dst.stat().st_mode
    if executable:
        dst.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    else:
        dst.chmod(mode & ~(stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))


def _render_cursor_mdc(src: Path) -> str:
    text = src.read_text(encoding="utf-8")
    desc = "Regla de harness-propio"
    body = text
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            fm = text[4:end]
            m = re.search(r"(?m)^description\s*:\s*(.+)$", fm)
            if m:
                desc = m.group(1).strip()
            body = text[end + 4 :].lstrip("\n")
    return f"---\ndescription: {desc}\nalwaysApply: true\n---\n\n{body}"


def _run_subprocess(cmd: list[str], dry_run: bool, env: dict[str, str] | None = None) -> int:
    if dry_run:
        print(f"[dry-run] {' '.join(shlex.quote(c) for c in cmd)}")
        return 0
    proc = subprocess.run(cmd, env=env, check=False)
    return proc.returncode


def _is_git_repo(project_dir: Path) -> bool:
    if not project_dir.exists():
        return False
    proc = subprocess.run(
        ["git", "-C", str(project_dir), "rev-parse", "--git-dir"],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode == 0


def _git_config_get(scope_args: list[str], key: str) -> str | None:
    proc = subprocess.run(
        ["git", *scope_args, "config", "--get", key],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    val = proc.stdout.strip()
    return val if val else None


def _read_existing_prev_hooks_path(mode: str, home: Path, project_dir: Path | None) -> str | None:
    for ag in ALL_AGENTS:
        sf = lifecycle.state_file_for(ag, mode, home, project_dir)
        data = lifecycle._load_state_safe(sf)
        val = data.get("prevHooksPath")
        if isinstance(val, str) and val:
            return val
    return None


def _setup_project_git_hooks(
    project_dir: Path,
    dry_run: bool,
    home: Path | None = None,
) -> tuple[str | None, bool]:
    """Installs .githooks/pre-commit supporting worktrees and non-recursive chaining.

    Returns (prev_hooks_path, installed_flag).
    """
    if not _is_git_repo(project_dir):
        return None, False

    gh_dir = project_dir / ".githooks"
    gh_hook = gh_dir / "pre-commit"
    gh_harness = gh_dir / "harness"
    antigravity_hooks = project_dir / ".agents" / "hooks"
    if (antigravity_hooks / "git_pre_commit.py").is_file() and (antigravity_hooks / "_common.py").is_file():
        hook_script = antigravity_hooks / "git_pre_commit.py"
        copy_helpers = False
    else:
        hook_script = gh_harness / "git_pre_commit.py"
        copy_helpers = True

    existing_hp = _git_config_get(["-C", str(project_dir)], "core.hooksPath")
    prev_hp: str | None = None
    if existing_hp:
        resolved_existing = (
            Path(existing_hp).expanduser().resolve()
            if Path(existing_hp).is_absolute()
            else (project_dir / existing_hp).resolve()
        )
        if resolved_existing != gh_dir.resolve():
            prev_hp = existing_hp
        elif home is not None:
            prev_hp = _read_existing_prev_hooks_path("project", home, project_dir)

    py_cmd = shlex.quote(sys.executable or "python3")
    script_q = shlex.quote(str(hook_script))

    if dry_run:
        if copy_helpers:
            print(f"[dry-run] copiar {', '.join(GIT_HOOK_HELPER_FILES)} -> {gh_harness}/")
        print(f"[dry-run] instalar {gh_hook} -> {py_cmd} {script_q}")
        print(f"[dry-run] git -C {project_dir} config core.hooksPath .githooks")
        return prev_hp, True

    gh_dir.mkdir(parents=True, exist_ok=True)
    if copy_helpers:
        gh_harness.mkdir(parents=True, exist_ok=True)
        for name in GIT_HOOK_HELPER_FILES:
            _copy_file(
                REPO_ROOT / "hooks" / name,
                gh_harness / name,
                executable=(name not in NON_EXEC_HOOK_LIBS),
                dry_run=False,
            )

    prev_hook_cand = ""
    if prev_hp:
        p = Path(prev_hp).expanduser()
        cand_path = (p if p.is_absolute() else (project_dir / p)) / "pre-commit"
        prev_hook_cand = str(cand_path)

    content = _build_chained_pre_commit_script(
        py_cmd=py_cmd,
        hook_script_q=script_q,
        prev_hook_path=prev_hook_cand,
    )
    gh_hook.write_text(content, encoding="utf-8")
    gh_hook.chmod(0o755)
    subprocess.run(["git", "-C", str(project_dir), "config", "core.hooksPath", ".githooks"], check=True)
    print(f"[install] Git pre-commit universal instalado en {gh_hook} (secretos + EGM para todos los agentes)")
    return prev_hp, True


def _setup_global_git_hooks(home: Path, dry_run: bool) -> tuple[str | None, bool]:
    gh_dir = home / ".githooks"
    gh_hook = gh_dir / "pre-commit"
    gh_harness = gh_dir / "harness"
    existing_hp = _git_config_get([], "core.hooksPath")
    prev_hp: str | None = None
    if existing_hp and Path(existing_hp).expanduser().resolve() != gh_dir.resolve():
        prev_hp = existing_hp
    elif existing_hp:
        prev_hp = _read_existing_prev_hooks_path("global", home, None)

    py_cmd = shlex.quote(sys.executable or "python3")
    hook_script_q = shlex.quote(str(gh_harness / "git_pre_commit.py"))

    if dry_run:
        print(f"[dry-run] copiar {', '.join(GIT_HOOK_HELPER_FILES)} -> {gh_harness}/")
        print(f"[dry-run] instalar {gh_hook} (encadena hook local + git_pre_commit.py)")
        print(f"[dry-run] git config --global core.hooksPath {gh_dir}")
        return prev_hp, True

    gh_harness.mkdir(parents=True, exist_ok=True)
    for name in GIT_HOOK_HELPER_FILES:
        _copy_file(
            REPO_ROOT / "hooks" / name,
            gh_harness / name,
            executable=(name not in NON_EXEC_HOOK_LIBS),
            dry_run=False,
        )

    prev_hook_cand = str(Path(prev_hp).expanduser() / "pre-commit") if prev_hp else ""
    content = _build_chained_pre_commit_script(
        py_cmd=py_cmd,
        hook_script_q=hook_script_q,
        prev_hook_path=prev_hook_cand,
    )
    gh_hook.write_text(content, encoding="utf-8")
    gh_hook.chmod(0o755)
    subprocess.run(["git", "config", "--global", "core.hooksPath", str(gh_dir)], check=True)
    print(f"[install] Git pre-commit global instalado en {gh_hook} (encadena hooks locales)")
    return prev_hp, True


def _build_chained_pre_commit_script(
    *,
    py_cmd: str,
    hook_script_q: str,
    prev_hook_path: str,
) -> str:
    prev_q = shlex.quote(prev_hook_path) if prev_hook_path else '""'
    return f"""#!/usr/bin/env bash
set -euo pipefail
SELF_PATH="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
PREV_HOOK={prev_q}
if [[ -n "${{PREV_HOOK}}" && -x "${{PREV_HOOK}}" && "${{PREV_HOOK}}" != "${{SELF_PATH}}" ]]; then
  "${{PREV_HOOK}}" "$@" || exit $?
fi
COMMON_DIR="$(git rev-parse --git-common-dir 2>/dev/null || true)"
if [[ -n "${{COMMON_DIR}}" ]]; then
  LOCAL_HOOK="$(cd "${{COMMON_DIR}}" 2>/dev/null && pwd)/hooks/pre-commit"
  if [[ -x "${{LOCAL_HOOK}}" && "${{LOCAL_HOOK}}" != "${{SELF_PATH}}" && "${{LOCAL_HOOK}}" != "${{PREV_HOOK}}" ]]; then
    "${{LOCAL_HOOK}}" "$@" || exit $?
  fi
fi
exec {py_cmd} {hook_script_q}
"""


def _snapshot_dirs(parent: Path) -> set[str]:
    if not parent.is_dir():
        return set()
    return {p.name for p in parent.iterdir()}


def _install_one_agent(
    spec: AgentSpec,
    *,
    mode: str,
    home: Path,
    project_dir: Path | None,
    with_mcp: bool,
    optional_mcps: str,
    mcp_template_extra: Path | None,
    with_skills: bool,
    with_egm: bool,
    egm_source: str,
    profile: str,
    pack: str,
    extra_manifest: str,
    from_local: str,
    engram_bin: str,
    dry_run: bool,
) -> tuple[Path, list[str], list[str], list[str], dict[str, dict[str, str]]]:
    """Installs one agent; returns (state_file, state_items, managed_dirs, mcp_keys, extra_managed)."""
    base = _agent_base_dir(spec, mode, home, project_dir)
    skills_dir = _skills_dir(spec, mode, home, project_dir)
    egm_dir = _egm_dir(spec, mode, home, project_dir)
    mcp_target = _mcp_target(spec, mode, home, project_dir)
    agents_md = _agents_md_target(spec, mode, home, project_dir)
    state_file = lifecycle.state_file_for(spec.name, mode, home, project_dir)

    print(f"[{spec.name}] Destino: {base} (modo={mode})")
    if dry_run:
        print(f"[dry-run] mkdir -p {base}")
    else:
        base.mkdir(parents=True, exist_ok=True)
        skills_dir.mkdir(parents=True, exist_ok=True)

    state_items: list[str] = []
    extra_managed: dict[str, dict[str, str]] = {}
    managed_dirs: list[str] = []
    created_mcp_keys: list[str] = []

    # 1. Local per-agent hooks (Decision 1B; Freebuff skips dead lifecycle hooks)
    if spec.hooks_mode != "none":
        hooks_dir = base / "hooks"
        for name in HOOK_FILES_FULL:
            src = REPO_ROOT / "hooks" / name
            dst = hooks_dir / name
            _copy_file(src, dst, executable=(name not in NON_EXEC_HOOK_LIBS), dry_run=dry_run)
            state_items.append(f"hooks/{name}={dst}")

        if spec.bridge_src:
            bsrc = REPO_ROOT / spec.bridge_src
            bdst = hooks_dir / "hook_bridge.py"
            _copy_file(bsrc, bdst, executable=True, dry_run=dry_run)
            state_items.append(f"{spec.bridge_src}={bdst}")

        if spec.hooks_mode == "antigravity":
            hjson = base / "hooks.json"
            if dry_run:
                print(f"[dry-run] merge no destructivo de {hjson} con rutas citadas hacia {hooks_dir}")
            else:
                config_merge.merge_antigravity_hooks(hjson, REPO_ROOT / "hooks.json", hooks_dir)
        elif spec.hooks_mode in ("claude", "codex"):
            hfile = (base / "settings.json") if spec.hooks_mode == "claude" else (base / "hooks.json")
            if dry_run:
                print(f"[dry-run] merge hooks {spec.hooks_mode} en {hfile}")
            else:
                config_merge.merge_claude_settings(hfile, str((hooks_dir / "hook_bridge.py").resolve()))
        elif spec.hooks_mode == "cursor":
            hfile = base / "hooks.json"
            if dry_run:
                print(f"[dry-run] merge hooks cursor en {hfile}")
            else:
                config_merge.merge_cursor_hooks(hfile, str((hooks_dir / "hook_bridge.py").resolve()))
        elif spec.hooks_mode == "opencode" and spec.plugin_src:
            psrc = REPO_ROOT / spec.plugin_src
            pdst = base / "plugins" / "harness-propio.js"
            _copy_file(psrc, pdst, executable=False, dry_run=dry_run)
            state_items.append(f"{spec.plugin_src}={pdst}")

    # 2. Rules (.md or Cursor .mdc with sourceSha256 tracking)
    if spec.hooks_mode == "cursor":
        rules_out = base / "rules"
        if dry_run:
            print(f"[dry-run] convertir rules/*.md -> {rules_out}/*.mdc")
        else:
            rules_out.mkdir(parents=True, exist_ok=True)
            for src in sorted((REPO_ROOT / "rules").glob("*.md")):
                mdc_path = rules_out / f"{src.stem}.mdc"
                mdc_path.write_text(_render_cursor_mdc(src), encoding="utf-8")
                key = f"generated:rules/{mdc_path.name}"
                extra_managed[key] = {
                    "dest": str(mdc_path.resolve()),
                    "sha256": lifecycle.sha256_file(mdc_path),
                    "source": src.relative_to(REPO_ROOT).as_posix(),
                    "sourceSha256": lifecycle.sha256_file(src),
                }
    elif spec.name in ("antigravity", "claude", "freebuff"):
        rules_out = base / "rules"
        for src in sorted((REPO_ROOT / "rules").glob("*.md")):
            dst = rules_out / src.name
            _copy_file(src, dst, executable=False, dry_run=dry_run)
            state_items.append(f"rules/{src.name}={dst}")

    # 3. AGENTS.md / CLAUDE.md marked section
    if agents_md is not None:
        if dry_run:
            print(f"[dry-run] merge sección harness-propio en {agents_md}")
        else:
            config_merge.merge_markdown_section(agents_md, REPO_ROOT / "AGENTS.md")

    # 4. MCP configuration (Engram + optional servers)
    if with_mcp:
        if dry_run:
            print(f"[dry-run] asegurar MCP 'engram' en {mcp_target} ({spec.mcp_format})")
        elif spec.mcp_format == "codex":
            if config_merge.merge_codex_toml(mcp_target, engram_bin):
                created_mcp_keys.append("engram")
        elif spec.mcp_format == "opencode":
            cfg: dict[str, Any] = {"type": "local", "command": [engram_bin, "mcp"], "enabled": True}
            if config_merge.merge_mcp_json(mcp_target, "mcp", "engram", cfg):
                created_mcp_keys.append("engram")
        else:
            cfg = {"command": engram_bin, "args": ["mcp"]}
            if config_merge.merge_mcp_json(mcp_target, "mcpServers", "engram", cfg):
                created_mcp_keys.append("engram")

        if optional_mcps:
            tpl_base = REPO_ROOT / "mcp" / "mcp_config.template.json"
            if dry_run:
                extra_msg = f" + {mcp_template_extra}" if mcp_template_extra else ""
                print(
                    f"[dry-run] merge MCPs opcionales ({optional_mcps}) en {mcp_target} ({spec.mcp_format}) desde {tpl_base}{extra_msg}"
                )
            else:
                new_keys = config_merge.merge_optional_mcps(
                    tpl_base,
                    optional_mcps,
                    spec.mcp_format,
                    mcp_target,
                    extra_template=mcp_template_extra,
                )
                created_mcp_keys.extend(new_keys)

    # 5. Bundled skills + EGM plugin (external npx skills run ONCE outside the agent loop)
    if with_skills or with_egm:
        before_skills = _snapshot_dirs(skills_dir) if not dry_run else set()
        existed_egm = egm_dir.exists() if not dry_run else False
        cmd = [
            "bash",
            str(REPO_ROOT / "scripts" / "install-skills.sh"),
            "--dest",
            str(skills_dir),
            "--egm-dest",
            str(egm_dir),
            "--agent",
            spec.name,
            "--mode",
            mode,
            "--profile",
            profile,
            "--skip-external",
        ]
        if mode == "project" and project_dir is not None:
            cmd.extend(["--project-dir", str(project_dir)])
        if pack:
            cmd.extend(["--pack", pack])
        if extra_manifest:
            cmd.extend(["--manifest", extra_manifest])
        if from_local:
            cmd.extend(["--from-local", from_local])
        if egm_source:
            cmd.extend(["--egm-source", egm_source])
        if with_egm and not with_skills:
            cmd.append("--egm-only")
        elif with_egm and with_skills:
            cmd.append("--with-egm")
        elif with_skills and not with_egm:
            cmd.append("--skills-only")
        if dry_run:
            cmd.append("--dry-run")

        env = os.environ.copy()
        env["HOME"] = str(home)
        rc = _run_subprocess(cmd, dry_run=False, env=env)
        if rc != 0:
            raise SystemExit(rc)

        if not dry_run:
            after_skills = _snapshot_dirs(skills_dir)
            for name in sorted(after_skills - before_skills):
                managed_dirs.append(str(skills_dir / name))
            # Always track bundled skills and egm-* symlinks created/refreshed for this agent
            if with_skills and (REPO_ROOT / "skills" / "bundled").is_dir():
                for bdir in (REPO_ROOT / "skills" / "bundled").iterdir():
                    if bdir.is_dir() and (bdir / "SKILL.md").is_file():
                        target_b = skills_dir / bdir.name
                        if target_b.exists() or target_b.is_symlink():
                            managed_dirs.append(str(target_b))
            if with_egm and egm_dir.exists() and not existed_egm:
                managed_dirs.append(str(egm_dir))
            if with_egm and skills_dir.is_dir():
                for link in skills_dir.glob("egm-*"):
                    if link.is_symlink():
                        managed_dirs.append(str(link))

    return state_file, state_items, sorted(set(managed_dirs)), sorted(set(created_mcp_keys)), extra_managed


def _check_hook_command_executable(cmd_str: str) -> tuple[bool, str]:
    try:
        tokens = shlex.split(cmd_str)
    except ValueError as exc:
        return False, f"comando mal citado ({exc})"
    if not tokens:
        return False, "comando vacío"
    for tok in tokens[1:]:
        if tok.startswith("-"):
            continue
        p = Path(tok).expanduser()
        if not p.is_file():
            return False, f"script no encontrado: {tok}"
        return True, tok
    return False, f"sin script en comando: {cmd_str}"


def _is_valid_egm_bundle(plugin_dir: Path) -> bool:
    return (
        (plugin_dir / "plugin.json").is_file()
        and (plugin_dir / "agents").is_dir()
        and (plugin_dir / "skills" / "egm-review" / "SKILL.md").is_file()
    )


def _find_egm_bundle(base: Path, skills_dir: Path) -> Path | None:
    direct = base / "plugins" / "egm"
    if _is_valid_egm_bundle(direct):
        return direct
    review_skill = skills_dir / "egm-review" / "SKILL.md"
    if review_skill.is_file():
        resolved_root = review_skill.resolve().parent.parent.parent
        if _is_valid_egm_bundle(resolved_root):
            return resolved_root
    plugins_root = base / "plugins"
    if plugins_root.is_dir():
        for match in sorted(plugins_root.rglob("plugin.json")):
            if match.parent.name == "egm" or "elephant-goldfish-model" in str(match.parent):
                if _is_valid_egm_bundle(match.parent):
                    return match.parent
    return None


def cmd_doctor(args: argparse.Namespace) -> int:
    home = Path(os.environ.get("HOME") or str(Path.home()))
    proj = Path(args.project).resolve() if args.project else None
    mode = "project" if proj else "global"
    agent_arg = args.agent.strip().lower()
    if agent_arg == "all":
        targets = list(ALL_AGENTS)
    elif agent_arg in AGENT_SPECS:
        targets = [agent_arg]
    else:
        raise SystemExit(f"Error: agente desconocido '{agent_arg}'")

    checks: list[dict[str, str]] = []

    def add_check(category: str, name: str, status: str, detail: str) -> None:
        checks.append({"category": category, "name": name, "status": status, "detail": detail})

    def valid_json_obj(path: Path) -> dict[str, Any] | None:
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except (OSError, json.JSONDecodeError):
            return None

    # 1. Core binaries
    for bin_name, required in (
        ("git", True),
        ("python3", True),
        ("node", False),
        ("npx", False),
        ("sqlite3", False),
        ("jq", False),
    ):
        found = shutil.which(bin_name)
        if found:
            add_check("deps", bin_name, "ok", found)
        else:
            add_check("deps", bin_name, "error" if required else "warning", "no encontrado en PATH")

    engram_found = resolve_engram_bin(home)
    engram_ok = engram_found != "engram" or shutil.which("engram") is not None
    add_check(
        "deps",
        "engram",
        "ok" if engram_ok else "warning",
        engram_found if engram_ok else "no instalado (opcional en dry-run; requerido para memoria MCP)",
    )

    if "freebuff" in targets:
        fb_bin = shutil.which("freebuff")
        add_check("deps", "freebuff", "ok" if fb_bin else "warning", fb_bin or "no instalado (npm install -g freebuff)")

    # 2. Agent-specific checks
    for ag in targets:
        spec = AGENT_SPECS[ag]
        base = _agent_base_dir(spec, mode, home, proj)
        skills_dir = _skills_dir(spec, mode, home, proj)
        egm_dir = _egm_dir(spec, mode, home, proj)
        mcp_path = _mcp_target(spec, mode, home, proj)
        agents_md = _agents_md_target(spec, mode, home, proj)

        if ag == "antigravity":
            h_data = valid_json_obj(base / "hooks.json")
            add_check("antigravity", "hooks.json", "ok" if h_data is not None else "missing", str(base / "hooks.json"))
            if h_data is not None:
                for hkey in config_merge.ANTIGRAVITY_HOOK_KEYS:
                    entry = h_data.get(hkey, {})
                    if not isinstance(entry, dict):
                        continue
                    for val in entry.values():
                        if not isinstance(val, list):
                            continue
                        for grp in val:
                            for sh in grp.get("hooks", []) if isinstance(grp, dict) else []:
                                if isinstance(sh, dict) and sh.get("command"):
                                    ok, detail = _check_hook_command_executable(str(sh["command"]))
                                    if not ok:
                                        add_check("antigravity", f"hook:{hkey}", "error", detail)
            add_check(
                "antigravity",
                "rules",
                "ok" if (base / "rules" / "engram-mandatory.md").is_file() else "missing",
                str(base / "rules"),
            )
        elif ag == "claude":
            s_data = valid_json_obj(base / "settings.json")
            add_check("claude", "settings.json", "ok" if s_data is not None else "missing", str(base / "settings.json"))
            if s_data is not None and isinstance(s_data.get("hooks"), dict):
                for ev, entries in s_data["hooks"].items():
                    if not isinstance(entries, list):
                        continue
                    for grp in entries:
                        for sh in grp.get("hooks", []) if isinstance(grp, dict) else []:
                            if isinstance(sh, dict) and "hook_bridge.py" in str(sh.get("command", "")):
                                ok, detail = _check_hook_command_executable(str(sh["command"]))
                                if not ok:
                                    add_check("claude", f"hook:{ev}", "error", detail)
            add_check(
                "claude",
                "hook_bridge.py",
                "ok" if (base / "hooks" / "hook_bridge.py").is_file() else "missing",
                str(base / "hooks" / "hook_bridge.py"),
            )
        elif ag == "cursor":
            rules_ok = any((base / "rules").glob("*.mdc")) if (base / "rules").is_dir() else False
            add_check("cursor", "rules/*.mdc", "ok" if rules_ok else "missing", str(base / "rules"))
            h_data = valid_json_obj(base / "hooks.json")
            add_check("cursor", "hooks.json", "ok" if h_data is not None else "missing", str(base / "hooks.json"))
            if h_data is not None and isinstance(h_data.get("hooks"), dict):
                for ev, entries in h_data["hooks"].items():
                    if not isinstance(entries, list):
                        continue
                    for item in entries:
                        if isinstance(item, dict) and "hook_bridge.py" in str(item.get("command", "")):
                            ok, detail = _check_hook_command_executable(str(item["command"]))
                            if not ok:
                                add_check("cursor", f"hook:{ev}", "error", detail)
            add_check("cursor", "mcp.json", "ok" if valid_json_obj(mcp_path) is not None else "missing", str(mcp_path))
        elif ag == "codex":
            add_check("codex", "AGENTS.md", "ok" if (agents_md and agents_md.is_file()) else "missing", str(agents_md))
            h_data = valid_json_obj(base / "hooks.json")
            add_check("codex", "hooks.json", "ok" if h_data is not None else "missing", str(base / "hooks.json"))
            if h_data is not None and isinstance(h_data.get("hooks"), dict):
                for ev, entries in h_data["hooks"].items():
                    if not isinstance(entries, list):
                        continue
                    for grp in entries:
                        for sh in grp.get("hooks", []) if isinstance(grp, dict) else []:
                            if isinstance(sh, dict) and "hook_bridge.py" in str(sh.get("command", "")):
                                ok, detail = _check_hook_command_executable(str(sh["command"]))
                                if not ok:
                                    add_check("codex", f"hook:{ev}", "error", detail)
            add_check("codex", "config.toml", "ok" if mcp_path.is_file() else "missing", str(mcp_path))
        elif ag == "opencode":
            add_check("opencode", "AGENTS.md", "ok" if (agents_md and agents_md.is_file()) else "missing", str(agents_md))
            add_check("opencode", "opencode.json", "ok" if valid_json_obj(mcp_path) is not None else "missing", str(mcp_path))
            plugin_js = base / "plugins" / "harness-propio.js"
            add_check("opencode", "plugin", "ok" if plugin_js.is_file() else "missing", str(plugin_js))
        elif ag == "freebuff":
            add_check("freebuff", "AGENTS.md", "ok" if (agents_md and agents_md.is_file()) else "missing", str(agents_md))
            add_check("freebuff", "mcp.json", "ok" if valid_json_obj(mcp_path) is not None else "missing", str(mcp_path))
            add_check("freebuff", "skills", "ok" if skills_dir.is_dir() else "missing", str(skills_dir))

        egm_found = _find_egm_bundle(egm_dir.parent.parent, skills_dir)
        if egm_found is not None:
            add_check(ag, "egm", "ok", f"plugin completo EGM detectado en {egm_found}")
        else:
            add_check(
                ag,
                "egm",
                "warning",
                f"plugin EGM completo no detectado; ejecuta: bash install.sh --agent {ag} --with-egm",
            )

        state_path = lifecycle.state_file_for(ag, mode, home, proj)
        if state_path.is_file():
            drift = lifecycle.check_drift(REPO_ROOT, state_path)
            if drift["status"] == "ok":
                add_check(ag, "drift", "ok", f"sin drift ({drift['checked']} archivos sincronizados)")
            else:
                add_check(
                    ag,
                    "drift",
                    "warning",
                    (
                        f"drift detectado (modified={len(drift['modified'])}, "
                        f"outdated={len(drift['outdated'])}, missing={len(drift['missing'])}); "
                        f"ejecuta: bash install.sh --update --agent {ag}"
                    ),
                )

    # 3. Git pre-commit checks
    if proj and _is_git_repo(proj):
        hook_file = proj / ".githooks" / "pre-commit"
        hp = _git_config_get(["-C", str(proj)], "core.hooksPath")
        if hook_file.is_file() and hp == ".githooks":
            add_check("git", "pre-commit", "ok", str(hook_file))
        elif hook_file.is_file():
            add_check("git", "pre-commit", "warning", f"{hook_file} existe pero core.hooksPath={hp!r}")
        else:
            add_check("git", "pre-commit", "warning", str(hook_file))
    elif not proj:
        global_hook = home / ".githooks" / "pre-commit"
        if global_hook.is_file() and "git_pre_commit.py" in global_hook.read_text(encoding="utf-8", errors="ignore"):
            hp = _git_config_get([], "core.hooksPath")
            if hp and Path(hp).expanduser().resolve() == (home / ".githooks").resolve():
                add_check("git", "global-pre-commit", "ok", str(global_hook))
            else:
                add_check("git", "global-pre-commit", "warning", f"{global_hook} existe pero core.hooksPath={hp!r}")

    errors = sum(1 for c in checks if c["status"] == "error")
    warnings = sum(1 for c in checks if c["status"] == "warning")
    missing = sum(1 for c in checks if c["status"] == "missing")

    if args.json:
        print(
            json.dumps(
                {"checks": checks, "summary": {"errors": errors, "warnings": warnings, "missing": missing}},
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        print("Doctor report (harness-propio):\n")
        for c in checks:
            print(f"  [{c['status'].upper():7}] {c['category']}/{c['name']}: {c['detail']}")
        print(f"\nResumen: errors={errors}, warnings={warnings}, missing={missing}")

    if args.strict and (errors > 0 or missing > 0):
        return 1
    return 1 if errors > 0 else 0


def _parse_install_argv(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="install.sh", add_help=True)
    parser.add_argument("--agent", default=None, choices=(*ALL_AGENTS, "all"))
    parser.add_argument("--global", dest="is_global", action="store_true")
    parser.add_argument("--project", default="")
    parser.add_argument("--all", dest="install_all", action="store_true")
    parser.add_argument("--update", action="store_true")
    parser.add_argument("--uninstall", action="store_true")
    parser.add_argument("--restore-backup", action="store_true")
    parser.add_argument("--restore-orig", action="store_true")
    parser.add_argument("--with-deps", action="store_true")
    parser.add_argument("--with-egm", dest="egm_flag", action="store_const", const=True, default=None)
    parser.add_argument("--no-egm", dest="egm_flag", action="store_const", const=False)
    parser.add_argument("--with-git-hooks", dest="git_hooks_flag", action="store_const", const=True, default=None)
    parser.add_argument("--global-git-hooks", action="store_true")
    parser.add_argument("--no-git-hooks", action="store_true")
    parser.add_argument("--with-skills", dest="skills_flag", action="store_const", const=True, default=None)
    parser.add_argument("--no-skills", dest="skills_flag", action="store_const", const=False)
    parser.add_argument("--profile", default="core", choices=("core", "full"))
    parser.add_argument("--pack", default="")
    parser.add_argument("--manifest", default="")
    parser.add_argument("--mcp-template", default="")
    parser.add_argument("--egm-source", default="")
    parser.add_argument("--from-local", default="")
    parser.add_argument("--with-mcp", dest="mcp_flag", action="store_const", const=True, default=None)
    parser.add_argument("--no-mcp", dest="mcp_flag", action="store_const", const=False)
    parser.add_argument("--with-optional-mcps", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verify", action="store_true")
    return parser.parse_args(argv)


def cmd_install(argv: list[str]) -> int:
    args = _parse_install_argv(argv)
    home = Path(os.environ.get("HOME") or str(Path.home()))

    mode = "project" if args.project else "global"
    if args.is_global:
        mode = "global"
    project_dir = Path(args.project).expanduser().resolve() if mode == "project" else None

    explicit_agent = args.agent is not None or args.install_all
    if args.install_all:
        agent_val = "all"
    elif args.agent is not None:
        agent_val = args.agent
    else:
        agent_val = "antigravity"

    agents: list[str] = list(ALL_AGENTS) if agent_val == "all" else [agent_val]

    with_deps = bool(args.with_deps or args.install_all)
    with_skills = True if args.skills_flag is None else bool(args.skills_flag)
    if args.install_all and args.skills_flag is None:
        with_skills = True

    if args.egm_flag is not None:
        with_egm = bool(args.egm_flag)
    elif args.update:
        with_egm = False
    elif args.skills_flag is False:
        with_egm = False
    else:
        with_egm = True

    with_mcp = True if args.mcp_flag is None else bool(args.mcp_flag)
    if args.with_optional_mcps:
        with_mcp = True

    if args.no_git_hooks:
        with_git_hooks = False
        global_git_hooks = False
    else:
        with_git_hooks = (mode == "project") if args.git_hooks_flag is None else bool(args.git_hooks_flag)
        global_git_hooks = bool(args.global_git_hooks or (args.install_all and mode == "global"))

    mcp_template_extra = Path(args.mcp_template).expanduser() if args.mcp_template else None
    if mcp_template_extra is not None and not mcp_template_extra.is_file():
        raise SystemExit(f"Error: --mcp-template no existe: {mcp_template_extra}")

    # Auto-detect installed agents on --update and --uninstall when --agent is omitted
    if (args.update or args.uninstall) and not explicit_agent:
        detected = lifecycle.list_installed(mode, home, project_dir)
        if not detected:
            label = "update" if args.update else "uninstall"
            print(f"[{label}] No se encontraron agentes instalados previamente en modo {mode}.")
            return 0
        agents = detected

    if args.uninstall:
        for ag in agents:
            lifecycle.uninstall_agent(
                ag,
                mode,
                home,
                project_dir,
                restore_backup=args.restore_backup,
                dry_run=args.dry_run,
                restore_orig=args.restore_orig,
            )
        return 0

    pack = args.pack
    if args.update and not pack:
        pack = "none"

    print(
        f"[install] Agentes: {' '.join(agents)} | Modo: {mode} | Perfil: {args.profile} | "
        f"Deps: {int(with_deps)} | EGM: {int(with_egm)} | Skills: {int(with_skills)} | "
        f"MCP: {int(with_mcp)} | dry-run: {int(args.dry_run)}"
    )

    # 1. Dependencies BEFORE resolving ENGRAM_BIN
    if with_deps:
        deps_cmd = ["bash", str(REPO_ROOT / "scripts" / "install-deps.sh"), "--profile", args.profile]
        if agent_val == "all" or agent_val == "freebuff":
            deps_cmd.append("--with-freebuff")
        if args.dry_run:
            deps_cmd.append("--dry-run")
        rc = _run_subprocess(deps_cmd, dry_run=False)
        if rc != 0:
            raise SystemExit(rc)

    # Resolve ENGRAM_BIN strictly after install-deps.sh
    engram_bin = resolve_engram_bin(home)

    # 2. Ensure project_dir exists ONLY when not dry-run
    if mode == "project" and project_dir is not None and not args.dry_run:
        project_dir.mkdir(parents=True, exist_ok=True)

    # 3. Install per-agent configs, hooks, rules, MCP, bundled skills, and EGM
    pending_states: list[tuple[str, Path, list[str], list[str], list[str], dict[str, dict[str, str]]]] = []
    for ag in agents:
        sf, items, mdirs, mkeys, extra = _install_one_agent(
            AGENT_SPECS[ag],
            mode=mode,
            home=home,
            project_dir=project_dir,
            with_mcp=with_mcp,
            optional_mcps=args.with_optional_mcps,
            mcp_template_extra=mcp_template_extra,
            with_skills=with_skills,
            with_egm=with_egm,
            egm_source=args.egm_source,
            profile=args.profile,
            pack=pack,
            extra_manifest=args.manifest,
            from_local=args.from_local,
            engram_bin=engram_bin,
            dry_run=args.dry_run,
        )
        pending_states.append((ag, sf, items, mdirs, mkeys, extra))

    # 4. External skills catalog ONCE outside the agent loop
    if with_skills and pack != "none":
        ext_cmd = [
            "bash",
            str(REPO_ROOT / "scripts" / "install-skills.sh"),
            "--external-only",
            "--mode",
            mode,
            "--profile",
            args.profile,
        ]
        if mode == "project" and project_dir is not None:
            ext_cmd.extend(["--project-dir", str(project_dir)])
        if pack:
            ext_cmd.extend(["--pack", pack])
        if args.manifest:
            ext_cmd.extend(["--manifest", args.manifest])
        if args.dry_run:
            ext_cmd.append("--dry-run")
        env = os.environ.copy()
        env["HOME"] = str(home)
        rc = _run_subprocess(ext_cmd, dry_run=False, env=env)
        if rc != 0:
            raise SystemExit(rc)

    # 5. Universal Git pre-commit hook (enforces secrets + EGM across ALL 6 agents)
    prev_hooks_path: str | None = None
    if mode == "project" and with_git_hooks and project_dir is not None:
        prev_hooks_path, _ = _setup_project_git_hooks(project_dir, dry_run=args.dry_run, home=home)
    elif mode == "global" and global_git_hooks:
        prev_hooks_path, _ = _setup_global_git_hooks(home, dry_run=args.dry_run)

    # 6. Record v2 state JSON for each installed agent (with single-source prevHooksPath)
    if not args.dry_run:
        for ag, sf, items, mdirs, mkeys, extra in pending_states:
            lifecycle.record_state(
                REPO_ROOT,
                ag,
                mode,
                sf,
                items,
                managed_files_extra=extra,
                managed_dirs=mdirs,
                mcp_keys=mkeys,
                prev_hooks_path=prev_hooks_path,
                preserve_existing_meta=True,
            )

    # 7. Optional verification pass
    if args.verify:
        if args.dry_run:
            print(f"[dry-run] bash {REPO_ROOT / 'scripts' / 'verify.sh'}")
        else:
            rc = subprocess.run(["bash", str(REPO_ROOT / "scripts" / "verify.sh")], check=False).returncode
            if rc != 0:
                return rc

    print("")
    print("[install] Completado.")
    if not with_egm:
        print(
            "[install] AVISO EGM: la regla egm-auto.md está instalada, pero falta el plugin EGM "
            "(añade --with-egm o --all para instalarlo)."
        )
    print(f"[install] Diagnóstico recomendado: bash scripts/doctor.sh --agent {agent_val}")
    if mode == "global":
        print("[install] Para activar verify.sh en un repo: cp hooks/verify.template.sh <tu-repo>/scripts/verify.sh")
    return 0


def cmd_update(argv: list[str]) -> int:
    return cmd_install(["--update", *argv])


def cmd_uninstall(argv: list[str]) -> int:
    return cmd_install(["--uninstall", *argv])


def cmd_list_installed(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="harness_cli.py list-installed")
    parser.add_argument("--project", default="")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    home = Path(os.environ.get("HOME") or str(Path.home()))
    proj = Path(args.project).resolve() if args.project else None
    mode = "project" if proj else "global"
    installed = lifecycle.list_installed(mode, home, proj)
    if args.json:
        print(json.dumps({"mode": mode, "installed": installed}, ensure_ascii=False))
    else:
        print(" ".join(installed))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        return cmd_install([])
    sub = args[0]
    rest = args[1:]
    if sub == "install":
        return cmd_install(rest)
    if sub == "update":
        return cmd_update(rest)
    if sub == "uninstall":
        return cmd_uninstall(rest)
    if sub == "list-installed":
        return cmd_list_installed(rest)
    if sub == "doctor":
        p = argparse.ArgumentParser(prog="scripts/doctor.sh")
        p.add_argument("--agent", default="all")
        p.add_argument("--project", default="")
        p.add_argument("--json", action="store_true")
        p.add_argument("--strict", action="store_true")
        return cmd_doctor(p.parse_args(rest))
    if sub in ("-h", "--help"):
        print("Uso: python3 scripts/harness_cli.py <install|update|uninstall|doctor|list-installed> [opciones]")
        return 0
    return cmd_install(args)


if __name__ == "__main__":
    raise SystemExit(main())
