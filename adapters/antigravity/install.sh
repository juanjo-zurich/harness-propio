#!/usr/bin/env bash
# Adaptador Antigravity: instala hooks nativos (rutas absolutas confiables), reglas, skills y MCP de Engram.
set -euo pipefail

REPO_ROOT="$1"
MODE="$2"          # global | project
PROJECT_DIR="$3"   # vacío en global
WITH_MCP="$4"      # 1 | 0
DRY_RUN="$5"       # 1 | 0
ENGRAM_BIN="$6"

if [[ "${MODE}" == "project" ]]; then
  TARGET_DIR="${PROJECT_DIR%/}/.agents"
else
  TARGET_DIR="${HOME}/.gemini/config"
fi

run_cmd() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then echo "[dry-run] $*"; else "$@"; fi
}

echo "[antigravity] Destino: ${TARGET_DIR} (modo=${MODE})"
run_cmd mkdir -p "${TARGET_DIR}/hooks" "${TARGET_DIR}/rules" "${TARGET_DIR}/skills"

for f in _common.py pre_tool_guard.py session_context.py stop_verify_gate.py git_pre_commit.py verify.template.sh; do
  run_cmd cp "${REPO_ROOT}/hooks/${f}" "${TARGET_DIR}/hooks/${f}"
done
if [[ "${DRY_RUN}" -eq 0 ]]; then
  chmod +x "${TARGET_DIR}/hooks/"*.py "${TARGET_DIR}/hooks/verify.template.sh"
fi

for rule in "${REPO_ROOT}/rules/"*.md; do
  [[ -f "${rule}" ]] && run_cmd cp "${rule}" "${TARGET_DIR}/rules/$(basename "${rule}")"
done

# Bind hooks.json to resolved absolute paths (prevents workspace shadowing & subdir failures)
if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo "[dry-run] escribir ${TARGET_DIR}/hooks.json con rutas absolutas a ${TARGET_DIR}/hooks/*.py"
else
  REPO_ROOT="${REPO_ROOT}" TARGET_DIR="${TARGET_DIR}" python3 - <<'PY'
import datetime, json, os, shutil
from pathlib import Path

repo_root = Path(os.environ["REPO_ROOT"])
target_dir = Path(os.environ["TARGET_DIR"]).resolve()
data = json.loads((repo_root / "hooks.json").read_text(encoding="utf-8"))
for entry in data.values():
    if not isinstance(entry, dict):
        continue
    for event_key in ("PreToolUse", "SessionStart", "Stop"):
        blocks = entry.get(event_key)
        if not isinstance(blocks, list):
            continue
        for block in blocks:
            for hook in block.get("hooks", []):
                cmd = str(hook.get("command", ""))
                for script in ("pre_tool_guard.py", "session_context.py", "stop_verify_gate.py"):
                    if f"./hooks/{script}" in cmd:
                        hook["command"] = f"python3 {target_dir / 'hooks' / script}"
rendered = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
dest = target_dir / "hooks.json"
if dest.is_file() and dest.read_text(encoding="utf-8") != rendered:
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = dest.with_name(f"hooks.json.bak.{ts}")
    shutil.copy2(dest, backup)
    print(f"[antigravity] Respaldo creado: {backup}")
dest.write_text(rendered, encoding="utf-8")
PY
fi

if [[ "${WITH_MCP}" -eq 1 ]]; then
  run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" mcp-json \
    --target "${TARGET_DIR}/mcp_config.json" \
    --key mcpServers \
    --name engram \
    --command "${ENGRAM_BIN}" \
    --args mcp
fi

if [[ "${DRY_RUN}" -eq 0 ]]; then
  STATE_ITEMS=()
  for f in _common.py pre_tool_guard.py session_context.py stop_verify_gate.py git_pre_commit.py verify.template.sh; do
    STATE_ITEMS+=(--item "hooks/${f}=${TARGET_DIR}/hooks/${f}")
  done
  for rule in "${REPO_ROOT}/rules/"*.md; do
    if [[ -f "${rule}" ]]; then
      rname="$(basename "${rule}")"
      STATE_ITEMS+=(--item "rules/${rname}=${TARGET_DIR}/rules/${rname}")
    fi
  done
  python3 "${REPO_ROOT}/scripts/lifecycle.py" record-state \
    --repo "${REPO_ROOT}" --agent antigravity --mode "${MODE}" \
    --state-file "${TARGET_DIR}/.harness-propio-state.antigravity.json" \
    "${STATE_ITEMS[@]}"
fi
