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
run_cmd mkdir -p "${CODEX_DIR}" "${SKILLS_DIR}"

run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" md-section \
  --target "${AGENTS_MD}" \
  --source "${REPO_ROOT}/AGENTS.md"

if [[ "${WITH_MCP}" -eq 1 ]]; then
  run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" codex-toml \
    --target "${CODEX_DIR}/config.toml" \
    --command "${ENGRAM_BIN}"
fi
