#!/usr/bin/env bash
# Instala skills propias (bundled), plugin completo Google EGM (elephant-goldfish-model), catálogo externo o copia local.
# Uso: bash scripts/install-skills.sh --dest <skills-dir> [--agent <name>] [--profile core|full] [--pack <name>] [--with-egm] [--egm-source <dir>] [--from-local <dir>] [--dry-run]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
MANIFEST="${REPO_ROOT}/skills/manifest.json"
EGM_REPO_URL="https://github.com/google/elephant-goldfish-model.git"
EGM_MARKETPLACE="google/elephant-goldfish-model"

DEST=""
AGENT="antigravity"
PROFILE="core"
PACK=""
WITH_EGM=0
EGM_SOURCE=""
FROM_LOCAL=""
DRY_RUN=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dest) DEST="${2:-}"; shift 2 ;;
    --agent) AGENT="${2:-antigravity}"; shift 2 ;;
    --profile) PROFILE="${2:-core}"; shift 2 ;;
    --pack) PACK="${2:-}"; shift 2 ;;
    --with-egm) WITH_EGM=1; shift ;;
    --egm-source) EGM_SOURCE="${2:-}"; shift 2 ;;
    --from-local) FROM_LOCAL="${2:-}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help)
      echo "Uso: bash scripts/install-skills.sh --dest <dir> [--agent <name>] [--profile core|full] [--pack <name>] [--with-egm] [--egm-source <dir>] [--from-local <dir>] [--dry-run]"
      exit 0
      ;;
    *)
      echo "Error: opción desconocida en install-skills.sh: $1" >&2
      exit 1
      ;;
  esac
done

if [[ -z "${DEST}" ]]; then
  echo "Error: --dest <skills-dir> es obligatorio." >&2
  exit 1
fi

run_cmd() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

echo "[skills] Agente: ${AGENT} | Destino: ${DEST} | Perfil: ${PROFILE} | EGM: ${WITH_EGM} | dry-run=${DRY_RUN}"

# 1. Bundled skills (always installed offline, zero network)
if [[ -d "${REPO_ROOT}/skills/bundled" ]]; then
  run_cmd mkdir -p "${DEST}"
  for skill_dir in "${REPO_ROOT}/skills/bundled/"*; do
    if [[ -d "${skill_dir}" && -f "${skill_dir}/SKILL.md" ]]; then
      name="$(basename "${skill_dir}")"
      target="${DEST}/${name}"
      if [[ "${DRY_RUN}" -eq 1 ]]; then
        echo "[dry-run] copiar skill bundled: ${name} -> ${target}"
      else
        rm -rf "${target}"
        cp -R "${skill_dir}" "${target}"
        echo "[skills] Instalada skill propia: ${name} -> ${target}"
      fi
    fi
  done
fi

# 2. Optional local mirror (--from-local /ruta/skills)
if [[ -n "${FROM_LOCAL}" ]]; then
  if [[ ! -d "${FROM_LOCAL}" ]]; then
    echo "[skills] AVISO: --from-local no existe: ${FROM_LOCAL}" >&2
  else
    run_cmd mkdir -p "${DEST}"
    for local_skill in "${FROM_LOCAL}/"*; do
      if [[ -d "${local_skill}" && -f "${local_skill}/SKILL.md" ]]; then
        name="$(basename "${local_skill}")"
        if [[ "${DRY_RUN}" -eq 1 ]]; then
          echo "[dry-run] mirror local skill: ${name} -> ${DEST}/${name}"
        else
          rm -rf "${DEST}/${name}"
          cp -R "${local_skill}" "${DEST}/${name}"
          echo "[skills] Copiada skill local: ${name}"
        fi
      fi
    done
  fi
fi

# 3. Google EGM plugin (google/elephant-goldfish-model) — install full plugin bundle, never skills/ alone
copy_egm_bundle() {
  local src="$1"
  local dst="$2"
  rm -rf "${dst}"
  mkdir -p "${dst}"
  local item
  for item in plugin.json README.md LICENSE skills agents resources docs assets; do
    if [[ -e "${src}/${item}" ]]; then
      cp -R "${src}/${item}" "${dst}/${item}"
    fi
  done
  echo "[skills] Bundle completo EGM instalado en: ${dst}"
}

link_egm_skills() {
  local plugin_dir="$1"
  local skills_dest="$2"
  if [[ ! -d "${plugin_dir}/skills" ]]; then
    return 0
  fi
  mkdir -p "${skills_dest}"
  local skill_dir name target
  for skill_dir in "${plugin_dir}/skills/"egm-*; do
    if [[ -d "${skill_dir}" && -f "${skill_dir}/SKILL.md" ]]; then
      name="$(basename "${skill_dir}")"
      target="${skills_dest}/${name}"
      rm -rf "${target}"
      ln -s "${skill_dir}" "${target}"
    fi
  done
  echo "[skills] Skills egm-* enlazadas en ${skills_dest} -> ${plugin_dir}/skills/"
}

ensure_egm_bundle_in() {
  local dst="$1"
  local local_egm="${HOME}/.gemini/config/plugins/egm"
  if [[ -n "${EGM_SOURCE}" && -f "${EGM_SOURCE}/plugin.json" ]]; then
    copy_egm_bundle "${EGM_SOURCE}" "${dst}"
    return 0
  fi
  if [[ -f "${local_egm}/plugin.json" && "$(cd "${local_egm}" && pwd)" != "${dst}" ]]; then
    copy_egm_bundle "${local_egm}" "${dst}"
    return 0
  fi
  if command -v git >/dev/null 2>&1; then
    local tmp_clone
    tmp_clone="$(mktemp -d)"
    if git clone --depth 1 "${EGM_REPO_URL}" "${tmp_clone}/egm" >/dev/null 2>&1; then
      copy_egm_bundle "${tmp_clone}/egm" "${dst}"
      rm -rf "${tmp_clone}"
      return 0
    fi
    rm -rf "${tmp_clone}"
    echo "[skills] AVISO: no se pudo clonar ${EGM_REPO_URL}; instala EGM manualmente." >&2
    return 1
  fi
  echo "[skills] AVISO: git no disponible para instalar EGM desde ${EGM_REPO_URL}." >&2
  return 1
}

install_egm_plugin() {
  local base_dir plugin_dir
  base_dir="$(dirname "${DEST%/}")"
  plugin_dir="${base_dir}/plugins/egm"

  case "${AGENT}" in
    antigravity)
      if [[ "${DRY_RUN}" -eq 1 ]]; then
        echo "[dry-run] instalar plugin completo EGM (google/elephant-goldfish-model) -> ${plugin_dir} (o vía agy plugin install)"
        return 0
      fi
      if [[ -n "${EGM_SOURCE}" && -f "${EGM_SOURCE}/plugin.json" ]]; then
        copy_egm_bundle "${EGM_SOURCE}" "${plugin_dir}"
      elif command -v agy >/dev/null 2>&1 && [[ "${plugin_dir}" == "${HOME}/.gemini/config/plugins/egm" ]]; then
        agy plugin install "https://github.com/${EGM_MARKETPLACE}" || true
        if [[ ! -f "${plugin_dir}/plugin.json" ]]; then
          ensure_egm_bundle_in "${plugin_dir}" || true
        fi
      else
        ensure_egm_bundle_in "${plugin_dir}" || true
      fi
      ;;
    claude)
      if [[ "${DRY_RUN}" -eq 1 ]]; then
        echo "[dry-run] claude plugin marketplace add ${EGM_MARKETPLACE} && claude plugin install egm@egm"
        echo "[dry-run] fallback bundle completo EGM -> ${plugin_dir}"
        return 0
      fi
      if [[ -n "${EGM_SOURCE}" && -f "${EGM_SOURCE}/plugin.json" ]]; then
        copy_egm_bundle "${EGM_SOURCE}" "${plugin_dir}"
      elif command -v claude >/dev/null 2>&1; then
        claude plugin marketplace add "${EGM_MARKETPLACE}" || echo "[skills] AVISO: error añadiendo marketplace EGM en Claude Code." >&2
        claude plugin install egm@egm || echo "[skills] AVISO: error instalando egm@egm en Claude Code." >&2
      else
        ensure_egm_bundle_in "${plugin_dir}" || true
        echo "[skills] Sugerencia Claude Code: claude plugin marketplace add ${EGM_MARKETPLACE} && claude plugin install egm@egm"
      fi
      ;;
    codex)
      if [[ "${DRY_RUN}" -eq 1 ]]; then
        echo "[dry-run] codex plugin marketplace add ${EGM_MARKETPLACE} && codex plugin add egm@egm"
        echo "[dry-run] fallback bundle completo EGM -> ${plugin_dir}"
        return 0
      fi
      if [[ -n "${EGM_SOURCE}" && -f "${EGM_SOURCE}/plugin.json" ]]; then
        copy_egm_bundle "${EGM_SOURCE}" "${plugin_dir}"
      elif command -v codex >/dev/null 2>&1; then
        codex plugin marketplace add "${EGM_MARKETPLACE}" || echo "[skills] AVISO: error añadiendo marketplace EGM en Codex." >&2
        codex plugin add egm@egm || echo "[skills] AVISO: error instalando egm@egm en Codex." >&2
      else
        ensure_egm_bundle_in "${plugin_dir}" || true
        echo "[skills] Sugerencia Codex CLI: codex plugin marketplace add ${EGM_MARKETPLACE} && codex plugin add egm@egm"
      fi
      ;;
    cursor|opencode|freebuff)
      if [[ "${DRY_RUN}" -eq 1 ]]; then
        echo "[dry-run] instalar bundle completo EGM -> ${plugin_dir} y enlazar skills/egm-* -> ${DEST}"
        return 0
      fi
      if ensure_egm_bundle_in "${plugin_dir}"; then
        link_egm_skills "${plugin_dir}" "${DEST}"
      fi
      if [[ "${AGENT}" == "freebuff" ]]; then
        echo "[skills] Nota Freebuff: las revisiones Goldfish requieren subagentes en contexto fresco; usa /egm-review desde Antigravity, Claude Code o Codex."
      fi
      ;;
  esac
}

if [[ "${WITH_EGM}" -eq 1 ]]; then
  install_egm_plugin
fi

# 4. External skills declared in skills/manifest.json
if [[ -f "${MANIFEST}" ]]; then
  EXTERNAL_LINES="$(MANIFEST="${MANIFEST}" AGENT="${AGENT}" PROFILE="${PROFILE}" PACK="${PACK}" python3 - <<'PY'
import json
import os
from pathlib import Path

data = json.loads(Path(os.environ["MANIFEST"]).read_text(encoding="utf-8"))
agent = os.environ["AGENT"]
profile = os.environ["PROFILE"]
pack_filter = os.environ["PACK"].strip()

allowed_packs = set(data.get("profiles", {}).get(profile, ["core"]))
if pack_filter:
    allowed_packs = {p.strip() for p in pack_filter.split(",") if p.strip()}

for item in data.get("skills", []):
    if item.get("pack") not in allowed_packs:
        continue
    agents = item.get("agents", [])
    if agents and agent not in agents:
        continue
    kind = item.get("kind", "")
    if kind in ("skills-cli", "local-mirror", "antigravity-plugin"):
        print(f"{kind}\t{item.get('id', '')}\t{item.get('source', '')}\t{item.get('skill', '')}")
PY
)"
  while IFS=$'\t' read -r kind sid source skill_name; do
    [[ -z "${kind}" ]] && continue
    case "${kind}" in
      skills-cli)
        if [[ -n "${skill_name}" ]]; then
          if [[ "${DRY_RUN}" -eq 1 ]]; then
            echo "[dry-run] npx --yes skills add ${source} --skill ${skill_name} -g -y"
          elif command -v npx >/dev/null 2>&1; then
            echo "[skills] Instalando desde catálogo: ${sid} (${source} --skill ${skill_name})"
            npx --yes skills add "${source}" --skill "${skill_name}" -g -y || echo "[skills] AVISO: no se pudo instalar automáticamente ${sid} (${source}); instálala manualmente si procede." >&2
          else
            echo "[skills] AVISO: falta npx para instalar ${sid} (${source})."
          fi
        else
          if [[ "${DRY_RUN}" -eq 1 ]]; then
            echo "[dry-run] npx --yes skills add ${source} -g -y"
          elif command -v npx >/dev/null 2>&1; then
            echo "[skills] Instalando desde catálogo: ${sid} (${source})"
            npx --yes skills add "${source}" -g -y || echo "[skills] AVISO: no se pudo instalar automáticamente ${sid} (${source}); instálala manualmente si procede." >&2
          else
            echo "[skills] AVISO: falta npx para instalar ${sid} (${source})."
          fi
        fi
        ;;
      local-mirror)
        echo "[skills] Skill opcional '${sid}' (${source}): usa --from-local <dir> para replicarla desde tu entorno."
        ;;
      antigravity-plugin)
        echo "[skills] Plugin nativo de Antigravity '${sid}' (${source}): instálalo/actívalo desde el Plugins Manager."
        ;;
    esac
  done <<< "${EXTERNAL_LINES}"
fi

echo "[skills] Finalizado para ${AGENT}."
