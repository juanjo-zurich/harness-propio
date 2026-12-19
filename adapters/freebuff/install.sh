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
run_cmd mkdir -p "${AGENTS_DIR}/rules" "${AGENTS_DIR}/skills"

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
