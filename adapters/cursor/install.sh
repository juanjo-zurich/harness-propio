#!/usr/bin/env bash
# Adaptador Cursor: convierte rules/*.md a .cursor/rules/*.mdc (alwaysApply: true), skills y mcp.json.
set -euo pipefail

REPO_ROOT="$1"
MODE="$2"
PROJECT_DIR="$3"
WITH_MCP="$4"
DRY_RUN="$5"
ENGRAM_BIN="$6"

if [[ "${MODE}" == "project" ]]; then
  TARGET_DIR="${PROJECT_DIR%/}/.cursor"
else
  TARGET_DIR="${HOME}/.cursor"
fi

run_cmd() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then echo "[dry-run] $*"; else "$@"; fi
}

echo "[cursor] Destino: ${TARGET_DIR} (modo=${MODE})"
run_cmd mkdir -p "${TARGET_DIR}/rules" "${TARGET_DIR}/skills"

if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo "[dry-run] convertir rules/*.md -> ${TARGET_DIR}/rules/*.mdc"
else
  REPO_ROOT="${REPO_ROOT}" TARGET_DIR="${TARGET_DIR}" python3 - <<'PY'
import os, re
from pathlib import Path

repo_root = Path(os.environ["REPO_ROOT"])
out_rules = Path(os.environ["TARGET_DIR"]) / "rules"
out_rules.mkdir(parents=True, exist_ok=True)
for src in sorted((repo_root / "rules").glob("*.md")):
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
            body = text[end + 4:].lstrip("\n")
    mdc = f"---\ndescription: {desc}\nalwaysApply: true\n---\n\n{body}"
    (out_rules / f"{src.stem}.mdc").write_text(mdc, encoding="utf-8")
PY
fi

if [[ "${WITH_MCP}" -eq 1 ]]; then
  run_cmd python3 "${REPO_ROOT}/scripts/config_merge.py" mcp-json \
    --target "${TARGET_DIR}/mcp.json" \
    --key mcpServers \
    --name engram \
    --command "${ENGRAM_BIN}" \
    --args mcp
fi
