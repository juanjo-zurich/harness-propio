#!/usr/bin/env bash
# Adaptador OpenCode: actualiza AGENTS.md con bloque marcado, skills y opencode.json (mcp.engram).
set -euo pipefail

REPO_ROOT="$1"
MODE="$2"
PROJECT_DIR="$3"
WITH_MCP="$4"
DRY_RUN="$5"
ENGRAM_BIN="$6"

if [[ "${MODE}" == "project" ]]; then
  OC_DIR="${PROJECT_DIR%/}"
  AGENTS_MD="${PROJECT_DIR%/}/AGENTS.md"
  OC_JSON="${PROJECT_DIR%/}/opencode.json"
  OC_DATA_DIR="${PROJECT_DIR%/}/.opencode"
  SKILLS_DIR="${PROJECT_DIR%/}/.opencode/skills"
else
  OC_DIR="${HOME}/.config/opencode"
  AGENTS_MD="${HOME}/.config/opencode/AGENTS.md"
  OC_JSON="${HOME}/.config/opencode/opencode.json"
  OC_DATA_DIR="${HOME}/.config/opencode"
  SKILLS_DIR="${HOME}/.config/opencode/skills"
fi

run_cmd() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then echo "[dry-run] $*"; else "$@"; fi
}

echo "[opencode] Destino: ${OC_DIR} (modo=${MODE})"
run_cmd mkdir -p "${OC_DIR}" "${OC_DATA_DIR}/hooks" "${OC_DATA_DIR}/plugins" "${SKILLS_DIR}"

for f in _common.py pre_tool_guard.py session_context.py stop_verify_gate.py git_pre_commit.py verify.template.sh; do
  run_cmd cp "${REPO_ROOT}/hooks/${f}" "${OC_DATA_DIR}/hooks/${f}"
done
run_cmd cp "${REPO_ROOT}/adapters/opencode/harness-plugin.js" "${OC_DATA_DIR}/plugins/harness-propio.js"
if [[ "${DRY_RUN}" -eq 0 ]]; then
  chmod +x "${OC_DATA_DIR}/hooks/"*.py "${OC_DATA_DIR}/hooks/verify.template.sh"
fi

run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" md-section \
  --target "${AGENTS_MD}" \
  --source "${REPO_ROOT}/AGENTS.md"

if [[ "${WITH_MCP}" -eq 1 ]]; then
  run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" mcp-json \
    --target "${OC_JSON}" \
    --name engram \
    --command "${ENGRAM_BIN}" \
    --args mcp \
    --opencode
fi

if [[ "${DRY_RUN}" -eq 0 ]]; then
  STATE_ITEMS=(--item "adapters/opencode/harness-plugin.js=${OC_DATA_DIR}/plugins/harness-propio.js")
  for f in _common.py pre_tool_guard.py session_context.py stop_verify_gate.py git_pre_commit.py verify.template.sh; do
    STATE_ITEMS+=(--item "hooks/${f}=${OC_DATA_DIR}/hooks/${f}")
  done
  python3 "${REPO_ROOT}/scripts/lifecycle.py" record-state \
    --repo "${REPO_ROOT}" --agent opencode --mode "${MODE}" \
    --state-file "${OC_DATA_DIR}/.harness-propio-state.opencode.json" \
    "${STATE_ITEMS[@]}"
fi
