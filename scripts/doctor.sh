#!/usr/bin/env bash
# Diagnóstico integral del harness portátil multiagente (Antigravity, Claude Code, Cursor, Codex, OpenCode, Freebuff).
# Uso: bash scripts/doctor.sh [--agent all|antigravity|claude|cursor|codex|opencode|freebuff] [--project <ruta>] [--json]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

AGENT="all"
PROJECT_DIR=""
AS_JSON=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --agent) AGENT="${2:-all}"; shift 2 ;;
    --project) PROJECT_DIR="${2:-}"; shift 2 ;;
    --json) AS_JSON=1; shift ;;
    -h|--help)
      echo "Uso: bash scripts/doctor.sh [--agent all|antigravity|claude|cursor|codex|opencode|freebuff] [--project <ruta>] [--json]"
      exit 0
      ;;
    *)
      echo "Error: opción desconocida en doctor.sh: $1" >&2
      exit 1
      ;;
  esac
done

REPO_ROOT="${REPO_ROOT}" AGENT="${AGENT}" PROJECT_DIR="${PROJECT_DIR}" AS_JSON="${AS_JSON}" python3 - <<'PY'
import json
import os
import shutil
import sys
from pathlib import Path

repo_root = Path(os.environ["REPO_ROOT"]).resolve()
sys.path.insert(0, str(repo_root / "scripts"))
import lifecycle  # noqa: E402

agent_arg = os.environ["AGENT"].strip().lower()
project_raw = os.environ["PROJECT_DIR"].strip()
as_json = os.environ["AS_JSON"] == "1"
home = Path.home()
proj = Path(project_raw).resolve() if project_raw else None
mode = "project" if proj else "global"

ALL_AGENTS = ("antigravity", "claude", "cursor", "codex", "opencode", "freebuff")
if agent_arg == "all":
    targets = list(ALL_AGENTS)
elif agent_arg in ALL_AGENTS:
    targets = [agent_arg]
else:
    raise SystemExit(f"Error: agente desconocido '{agent_arg}'")

checks: list[dict[str, str]] = []

def add_check(category: str, name: str, status: str, detail: str) -> None:
    checks.append({"category": category, "name": name, "status": status, "detail": detail})

def valid_json(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        json.loads(path.read_text(encoding="utf-8"))
        return True
    except (OSError, json.JSONDecodeError):
        return False


def has_gsd_skills(skills_dir: Path, extra_dirs: tuple[Path, ...] = ()) -> bool:
    if skills_dir.is_dir():
        for entry in skills_dir.iterdir():
            if entry.is_dir() and entry.name.startswith("gsd-"):
                return True
    for extra in extra_dirs:
        if extra.is_dir() and any(extra.iterdir()):
            return True
    return False


def check_gsd_for_agent(ag: str, skills_dir: Path, extra_dirs: tuple[Path, ...] = ()) -> None:
    if has_gsd_skills(skills_dir, extra_dirs):
        add_check(ag, "gsd", "ok", f"skills gsd-* detectadas en {skills_dir}")
    else:
        add_check(ag, "gsd", "warning", f"skills gsd-* no detectadas; ejecuta: bash install.sh --agent {ag} --with-gsd")

# 1. Core binaries
for bin_name, required in (("git", True), ("python3", True), ("node", False), ("npx", False), ("sqlite3", False), ("jq", False)):
    found = shutil.which(bin_name)
    if found:
        add_check("deps", bin_name, "ok", found)
    else:
        add_check("deps", bin_name, "error" if required else "warning", "no encontrado en PATH")

# Engram binary
engram_bin = shutil.which("engram")
if not engram_bin:
    for cand in (Path("/opt/homebrew/bin/engram"), Path("/usr/local/bin/engram"), home / ".local/bin/engram", home / "go/bin/engram"):
        if cand.is_file() and os.access(cand, os.X_OK):
            engram_bin = str(cand)
            break
add_check("deps", "engram", "ok" if engram_bin else "warning", engram_bin or "no instalado (opcional en dry-run; requerido para memoria MCP)")

# Freebuff CLI check when relevant
if "freebuff" in targets:
    fb_bin = shutil.which("freebuff")
    add_check("deps", "freebuff", "ok" if fb_bin else "warning", fb_bin or "no instalado (npm install -g freebuff)")

# 2. Agent-specific installation checks
for ag in targets:
    if ag == "antigravity":
        base = (proj / ".agents") if proj else (home / ".gemini" / "config")
        h_json = base / "hooks.json"
        add_check("antigravity", "hooks.json", "ok" if valid_json(h_json) else "missing", str(h_json))
        add_check("antigravity", "rules", "ok" if (base / "rules" / "engram-mandatory.md").is_file() else "missing", str(base / "rules"))
        check_gsd_for_agent("antigravity", base / "skills")
        gsd_refs = base / "skills" / "gsd-help" / "references" / "get-shit-done"
        gsd_cfg = home / ".gemini" / "config" / "get-shit-done"
        gsd_blocked = home / ".gemini" / "antigravity" / "get-shit-done"
        if gsd_refs.is_dir():
            add_check("antigravity", "gsd-workflows", "ok", str(gsd_refs))
        elif gsd_cfg.is_dir() or gsd_blocked.is_dir():
            add_check(
                "antigravity",
                "gsd-workflows",
                "warning",
                f"workflows GSD fuera de skills/references (bloqueados por Antigravity); ejecuta: bash scripts/install-skills.sh --dest {base / 'skills'} --agent antigravity --pack none",
            )
    elif ag == "claude":
        base = (proj / ".claude") if proj else (home / ".claude")
        s_json = base / "settings.json"
        add_check("claude", "settings.json", "ok" if valid_json(s_json) else "missing", str(s_json))
        add_check("claude", "hook_bridge.py", "ok" if (base / "hooks" / "hook_bridge.py").is_file() else "missing", str(base / "hooks" / "hook_bridge.py"))
        check_gsd_for_agent("claude", base / "skills", (base / "commands" / "gsd",))
    elif ag == "cursor":
        base = (proj / ".cursor") if proj else (home / ".cursor")
        m_json = base / "mcp.json"
        h_json = base / "hooks.json"
        rules_ok = any((base / "rules").glob("*.mdc")) if (base / "rules").is_dir() else False
        add_check("cursor", "rules/*.mdc", "ok" if rules_ok else "missing", str(base / "rules"))
        add_check("cursor", "hooks.json", "ok" if valid_json(h_json) else "missing", str(h_json))
        add_check("cursor", "mcp.json", "ok" if valid_json(m_json) else "missing", str(m_json))
        check_gsd_for_agent("cursor", base / "skills")
    elif ag == "codex":
        codex_dir = (proj / ".codex") if proj else (home / ".codex")
        agents_md = (proj / "AGENTS.md") if proj else (home / ".codex" / "AGENTS.md")
        cfg_toml = codex_dir / "config.toml"
        h_json = codex_dir / "hooks.json"
        skills_dir = (proj / ".agents" / "skills") if proj else (home / ".codex" / "skills")
        add_check("codex", "AGENTS.md", "ok" if agents_md.is_file() else "missing", str(agents_md))
        add_check("codex", "hooks.json", "ok" if valid_json(h_json) else "missing", str(h_json))
        add_check("codex", "config.toml", "ok" if cfg_toml.is_file() else "missing", str(cfg_toml))
        check_gsd_for_agent("codex", skills_dir)
    elif ag == "opencode":
        agents_md = (proj / "AGENTS.md") if proj else (home / ".config" / "opencode" / "AGENTS.md")
        oc_json = (proj / "opencode.json") if proj else (home / ".config" / "opencode" / "opencode.json")
        oc_data = (proj / ".opencode") if proj else (home / ".config" / "opencode")
        plugin_js = oc_data / "plugins" / "harness-propio.js"
        skills_dir = oc_data / "skills"
        add_check("opencode", "AGENTS.md", "ok" if agents_md.is_file() else "missing", str(agents_md))
        add_check("opencode", "opencode.json", "ok" if valid_json(oc_json) else "missing", str(oc_json))
        add_check("opencode", "plugin", "ok" if plugin_js.is_file() else "missing", str(plugin_js))
        check_gsd_for_agent("opencode", skills_dir)
    elif ag == "freebuff":
        agents_dir = (proj / ".agents") if proj else (home / ".agents")
        agents_md = (proj / "AGENTS.md") if proj else (home / ".agents" / "AGENTS.md")
        mcp_json = agents_dir / "mcp.json"
        skills_dir = agents_dir / "skills"
        add_check("freebuff", "AGENTS.md", "ok" if agents_md.is_file() else "missing", str(agents_md))
        add_check("freebuff", "mcp.json", "ok" if valid_json(mcp_json) else "missing", str(mcp_json))
        add_check("freebuff", "skills", "ok" if skills_dir.is_dir() else "missing", str(skills_dir))
        check_gsd_for_agent("freebuff", skills_dir)

    state_path = lifecycle.state_file_for(ag, mode, home, proj)
    if state_path.is_file():
        drift = lifecycle.check_drift(repo_root, state_path)
        if drift["status"] == "ok":
            add_check(ag, "drift", "ok", f"sin drift ({drift['checked']} archivos sincronizados)")
        else:
            add_check(
                ag,
                "drift",
                "warning",
                f"drift detectado (modified={len(drift['modified'])}, outdated={len(drift['outdated'])}, missing={len(drift['missing'])}); ejecuta: bash install.sh --update --agent {ag}",
            )

if proj and (proj / ".git").is_dir():
    hook_file = proj / ".githooks" / "pre-commit"
    add_check("git", "pre-commit", "ok" if hook_file.is_file() else "warning", str(hook_file))
elif not proj:
    global_hook = home / ".githooks" / "pre-commit"
    if global_hook.is_file() and "git_pre_commit.py" in global_hook.read_text(encoding="utf-8", errors="ignore"):
        add_check("git", "global-pre-commit", "ok", str(global_hook))

errors = sum(1 for c in checks if c["status"] == "error")
warnings = sum(1 for c in checks if c["status"] == "warning")
missing = sum(1 for c in checks if c["status"] == "missing")

if as_json:
    print(json.dumps({"checks": checks, "summary": {"errors": errors, "warnings": warnings, "missing": missing}}, indent=2, ensure_ascii=False))
else:
    print("Doctor report (harness-propio):\n")
    for c in checks:
        print(f"  [{c['status'].upper():7}] {c['category']}/{c['name']}: {c['detail']}")
    print(f"\nResumen: errors={errors}, warnings={warnings}, missing={missing}")

raise SystemExit(1 if errors > 0 else 0)
PY
