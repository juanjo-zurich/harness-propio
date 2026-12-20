#!/usr/bin/env bash
# Adaptador Freebuff: instala reglas, skills (/skill:<nombre>), AGENTS.md y .agents/mcp.json (Engram).
# Nota: en proyecto, Freebuff usa .agents/mcp.json (sin colisionar con .agents/mcp_config.json de Antigravity)
# y muestra un aviso de confianza la primera vez que se ejecuta en el repositorio.
set -euo pipefail

REPO_ROOT="$1"
MODE="$2"
PROJECT_DIR="$3"
WITH_MCP="$4"
DRY_RUN="$5"
ENGRAM_BIN="$6"

if [[ "${MODE}" == "project" ]]; then
  AGENTS_DIR="${PROJECT_DIR%/}/.agents"
  AGENTS_MD="${PROJECT_DIR%/}/AGENTS.md"
else
  AGENTS_DIR="${HOME}/.agents"
  AGENTS_MD="${HOME}/.agents/AGENTS.md"
fi

run_cmd() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then echo "[dry-run] $*"; else "$@"; fi
}

echo "[freebuff] Destino: ${AGENTS_DIR} (modo=${MODE})"
run_cmd mkdir -p "${AGENTS_DIR}/hooks" "${AGENTS_DIR}/rules" "${AGENTS_DIR}/skills"

for f in _common.py pre_tool_guard.py session_context.py stop_verify_gate.py git_pre_commit.py verify.template.sh; do
  run_cmd cp "${REPO_ROOT}/hooks/${f}" "${AGENTS_DIR}/hooks/${f}"
done
if [[ "${DRY_RUN}" -eq 0 ]]; then
  chmod +x "${AGENTS_DIR}/hooks/"*.py "${AGENTS_DIR}/hooks/verify.template.sh"
fi

for rule in "${REPO_ROOT}/rules/"*.md; do
  [[ -f "${rule}" ]] && run_cmd cp "${rule}" "${AGENTS_DIR}/rules/$(basename "${rule}")"
done

run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" md-section \
  --target "${AGENTS_MD}" \
  --source "${REPO_ROOT}/AGENTS.md"

if [[ "${WITH_MCP}" -eq 1 ]]; then
  run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" mcp-json \
    --target "${AGENTS_DIR}/mcp.json" \
    --key mcpServers \
    --name engram \
    --command "${ENGRAM_BIN}" \
    --args mcp
fi

if [[ "${DRY_RUN}" -eq 0 ]]; then
  STATE_ITEMS=()
  for f in _common.py pre_tool_guard.py session_context.py stop_verify_gate.py git_pre_commit.py verify.template.sh; do
    STATE_ITEMS+=(--item "hooks/${f}=${AGENTS_DIR}/hooks/${f}")
  done
  for rule in "${REPO_ROOT}/rules/"*.md; do
    if [[ -f "${rule}" ]]; then
      rname="$(basename "${rule}")"
      STATE_ITEMS+=(--item "rules/${rname}=${AGENTS_DIR}/rules/${rname}")
    fi
  done
  python3 "${REPO_ROOT}/scripts/lifecycle.py" record-state \
    --repo "${REPO_ROOT}" --agent freebuff --mode "${MODE}" \
    --state-file "${AGENTS_DIR}/.harness-propio-state.freebuff.json" \
    "${STATE_ITEMS[@]}"
fi
