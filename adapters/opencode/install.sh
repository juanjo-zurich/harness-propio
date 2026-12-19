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
  SKILLS_DIR="${PROJECT_DIR%/}/.opencode/skills"
else
  OC_DIR="${HOME}/.config/opencode"
  AGENTS_MD="${HOME}/.config/opencode/AGENTS.md"
  OC_JSON="${HOME}/.config/opencode/opencode.json"
  SKILLS_DIR="${HOME}/.config/opencode/skills"
fi

run_cmd() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then echo "[dry-run] $*"; else "$@"; fi
}

echo "[opencode] Destino: ${OC_DIR} (modo=${MODE})"
run_cmd mkdir -p "${OC_DIR}" "${SKILLS_DIR}"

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
