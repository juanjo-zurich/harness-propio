#!/usr/bin/env bash
# Adaptador Codex CLI: actualiza AGENTS.md con bloque marcado, skills y config.toml ([mcp_servers.engram]).
set -euo pipefail

REPO_ROOT="$1"
MODE="$2"
PROJECT_DIR="$3"
WITH_MCP="$4"
DRY_RUN="$5"
ENGRAM_BIN="$6"

if [[ "${MODE}" == "project" ]]; then
  CODEX_DIR="${PROJECT_DIR%/}/.codex"
  AGENTS_MD="${PROJECT_DIR%/}/AGENTS.md"
  SKILLS_DIR="${PROJECT_DIR%/}/.agents/skills"
else
  CODEX_DIR="${HOME}/.codex"
  AGENTS_MD="${HOME}/.codex/AGENTS.md"
  SKILLS_DIR="${HOME}/.codex/skills"
fi

run_cmd() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then echo "[dry-run] $*"; else "$@"; fi
}

echo "[codex] Destino: ${CODEX_DIR} (modo=${MODE})"
run_cmd mkdir -p "${CODEX_DIR}/hooks" "${SKILLS_DIR}"

for f in _common.py pre_tool_guard.py session_context.py stop_verify_gate.py git_pre_commit.py verify.template.sh; do
  run_cmd cp "${REPO_ROOT}/hooks/${f}" "${CODEX_DIR}/hooks/${f}"
done
run_cmd cp "${REPO_ROOT}/adapters/claude-code/hook_bridge.py" "${CODEX_DIR}/hooks/hook_bridge.py"
if [[ "${DRY_RUN}" -eq 0 ]]; then
  chmod +x "${CODEX_DIR}/hooks/"*.py "${CODEX_DIR}/hooks/verify.template.sh"
fi

run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" claude-settings \
  --target "${CODEX_DIR}/hooks.json" \
  --bridge "${CODEX_DIR}/hooks/hook_bridge.py"

run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" md-section \
  --target "${AGENTS_MD}" \
  --source "${REPO_ROOT}/AGENTS.md"

if [[ "${WITH_MCP}" -eq 1 ]]; then
  run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" codex-toml \
    --target "${CODEX_DIR}/config.toml" \
    --command "${ENGRAM_BIN}"
fi

if [[ "${DRY_RUN}" -eq 0 ]]; then
  STATE_ITEMS=(--item "adapters/claude-code/hook_bridge.py=${CODEX_DIR}/hooks/hook_bridge.py")
  for f in _common.py pre_tool_guard.py session_context.py stop_verify_gate.py git_pre_commit.py verify.template.sh; do
    STATE_ITEMS+=(--item "hooks/${f}=${CODEX_DIR}/hooks/${f}")
  done
  python3 "${REPO_ROOT}/scripts/lifecycle.py" record-state \
    --repo "${REPO_ROOT}" --agent codex --mode "${MODE}" \
    --state-file "${CODEX_DIR}/.harness-propio-state.codex.json" \
    "${STATE_ITEMS[@]}"
fi
