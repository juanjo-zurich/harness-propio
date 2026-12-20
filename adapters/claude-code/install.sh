#!/usr/bin/env bash
# Adaptador Claude Code: instala hooks + hook_bridge.py, settings.json, reglas, CLAUDE.md y MCP.
set -euo pipefail

REPO_ROOT="$1"
MODE="$2"
PROJECT_DIR="$3"
WITH_MCP="$4"
DRY_RUN="$5"
ENGRAM_BIN="$6"

if [[ "${MODE}" == "project" ]]; then
  TARGET_DIR="${PROJECT_DIR%/}/.claude"
  CLAUDE_MD="${PROJECT_DIR%/}/CLAUDE.md"
  MCP_JSON="${PROJECT_DIR%/}/.mcp.json"
else
  TARGET_DIR="${HOME}/.claude"
  CLAUDE_MD="${HOME}/.claude/CLAUDE.md"
  MCP_JSON="${HOME}/.claude.json"
fi

run_cmd() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then echo "[dry-run] $*"; else "$@"; fi
}

echo "[claude] Destino: ${TARGET_DIR} (modo=${MODE})"
run_cmd mkdir -p "${TARGET_DIR}/hooks" "${TARGET_DIR}/rules" "${TARGET_DIR}/skills"

for f in _common.py pre_tool_guard.py session_context.py stop_verify_gate.py git_pre_commit.py verify.template.sh; do
  run_cmd cp "${REPO_ROOT}/hooks/${f}" "${TARGET_DIR}/hooks/${f}"
done
run_cmd cp "${REPO_ROOT}/adapters/claude-code/hook_bridge.py" "${TARGET_DIR}/hooks/hook_bridge.py"
if [[ "${DRY_RUN}" -eq 0 ]]; then
  chmod +x "${TARGET_DIR}/hooks/"*.py "${TARGET_DIR}/hooks/verify.template.sh"
fi

for rule in "${REPO_ROOT}/rules/"*.md; do
  [[ -f "${rule}" ]] && run_cmd cp "${rule}" "${TARGET_DIR}/rules/$(basename "${rule}")"
done

run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" claude-settings \
  --target "${TARGET_DIR}/settings.json" \
  --bridge "${TARGET_DIR}/hooks/hook_bridge.py"

run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" md-section \
  --target "${CLAUDE_MD}" \
  --source "${REPO_ROOT}/AGENTS.md"

if [[ "${WITH_MCP}" -eq 1 ]]; then
  run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" mcp-json \
    --target "${MCP_JSON}" \
    --key mcpServers \
    --name engram \
    --command "${ENGRAM_BIN}" \
    --args mcp
fi

if [[ "${DRY_RUN}" -eq 0 ]]; then
  STATE_ITEMS=(--item "adapters/claude-code/hook_bridge.py=${TARGET_DIR}/hooks/hook_bridge.py")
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
    --repo "${REPO_ROOT}" --agent claude --mode "${MODE}" \
    --state-file "${TARGET_DIR}/.harness-propio-state.claude.json" \
    "${STATE_ITEMS[@]}"
fi
