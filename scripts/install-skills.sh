#!/usr/bin/env bash
# Instala skills propias (bundled), plugin completo Google EGM (elephant-goldfish-model), catálogo externo o copia local.
# Uso:
#   bash scripts/install-skills.sh --dest <skills-dir> [--agent <name>] [--mode global|project] [--project-dir <dir>]
#     [--profile core|full] [--pack <csv>] [--manifest <extra.json>] [--with-egm] [--egm-source <dir>]
#     [--egm-only | --skills-only | --external-only] [--skip-external] [--from-local <dir>] [--dry-run]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
MANIFEST="${REPO_ROOT}/skills/manifest.json"
EXTRA_MANIFEST=""
EGM_REPO_URL="https://github.com/google/elephant-goldfish-model.git"
EGM_MARKETPLACE="google/elephant-goldfish-model"

DEST=""
EGM_DEST=""
AGENT="antigravity"
MODE="global"
PROJECT_DIR=""
PROFILE="core"
PACK=""
WITH_EGM=0
EGM_SOURCE=""
FROM_LOCAL=""
EGM_ONLY=0
SKILLS_ONLY=0
EXTERNAL_ONLY=0
SKIP_EXTERNAL=0
DRY_RUN=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dest) DEST="${2:-}"; shift 2 ;;
    --egm-dest) EGM_DEST="${2:-}"; shift 2 ;;
    --agent) AGENT="${2:-antigravity}"; shift 2 ;;
    --mode) MODE="${2:-global}"; shift 2 ;;
    --project-dir) PROJECT_DIR="${2:-}"; shift 2 ;;
    --profile) PROFILE="${2:-core}"; shift 2 ;;
    --pack) PACK="${2:-}"; shift 2 ;;
    --manifest) EXTRA_MANIFEST="${2:-}"; shift 2 ;;
    --with-egm) WITH_EGM=1; shift ;;
    --egm-source) EGM_SOURCE="${2:-}"; shift 2 ;;
    --from-local) FROM_LOCAL="${2:-}"; shift 2 ;;
    --egm-only) EGM_ONLY=1; WITH_EGM=1; shift ;;
    --skills-only) SKILLS_ONLY=1; WITH_EGM=0; shift ;;
    --external-only) EXTERNAL_ONLY=1; WITH_EGM=0; shift ;;
    --skip-external) SKIP_EXTERNAL=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help)
      echo "Uso: bash scripts/install-skills.sh --dest <dir> [--agent <name>] [--mode global|project] [--project-dir <dir>] [--profile core|full] [--pack <csv>] [--manifest <extra.json>] [--with-egm] [--egm-source <dir>] [--egm-only|--skills-only|--external-only] [--skip-external] [--from-local <dir>] [--dry-run]"
      exit 0
      ;;
    *)
      echo "Error: opción desconocida en install-skills.sh: $1" >&2
      exit 1
      ;;
  esac
done

if [[ "${EXTERNAL_ONLY}" -eq 0 && -z "${DEST}" ]]; then
  echo "Error: --dest <skills-dir> es obligatorio (salvo con --external-only)." >&2
  exit 1
fi

if [[ "${MODE}" == "project" && "${EXTERNAL_ONLY}" -eq 1 && -z "${PROJECT_DIR}" ]]; then
  echo "Error: --project-dir es obligatorio con --mode project --external-only." >&2
  exit 1
fi

run_cmd() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

if [[ "${EXTERNAL_ONLY}" -eq 0 ]]; then
  echo "[skills] Agente: ${AGENT} | Destino: ${DEST} | Modo: ${MODE} | Perfil: ${PROFILE} | EGM: ${WITH_EGM} | dry-run=${DRY_RUN}"
else
  echo "[skills] Catálogo externo | Modo: ${MODE} | Perfil: ${PROFILE} | dry-run=${DRY_RUN}"
fi

# 1. Bundled skills (offline, zero network)
if [[ "${EGM_ONLY}" -eq 0 && "${EXTERNAL_ONLY}" -eq 0 && -d "${REPO_ROOT}/skills/bundled" ]]; then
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
if [[ "${EGM_ONLY}" -eq 0 && "${EXTERNAL_ONLY}" -eq 0 && -n "${FROM_LOCAL}" ]]; then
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
validate_copy_paths() {
  local src="$1"
  local dst="$2"
  SRC_ARG="${src}" DST_ARG="${dst}" python3 - <<'PY'
import os
import sys
from pathlib import Path

src = Path(os.environ["SRC_ARG"]).expanduser().resolve()
dst_raw = Path(os.environ["DST_ARG"]).expanduser()
dst_parent = dst_raw.parent.resolve()
dst = dst_raw.resolve()

if not src.is_dir():
    print(f"[skills] ERROR: origen EGM inválido: {src}", file=sys.stderr)
    raise SystemExit(1)

if dst == src:
    print(f"[skills] ERROR: destino EGM igual al origen ({dst}); abortando borrado.", file=sys.stderr)
    raise SystemExit(1)

try:
    src.relative_to(dst)
    print(f"[skills] ERROR: destino EGM ({dst}) es ancestro del origen ({src}); abortando borrado.", file=sys.stderr)
    raise SystemExit(1)
except ValueError:
    pass

try:
    dst.relative_to(src)
    print(f"[skills] ERROR: destino EGM ({dst}) está dentro del origen ({src}); abortando borrado.", file=sys.stderr)
    raise SystemExit(1)
except ValueError:
    pass

if dst_raw.is_symlink():
    try:
        dst.relative_to(dst_parent)
    except ValueError:
        print(f"[skills] ERROR: destino EGM ({dst_raw}) es un symlink fuera de {dst_parent}; abortando.", file=sys.stderr)
        raise SystemExit(1)
PY
}

copy_egm_bundle() {
  local src="$1"
  local dst="$2"
  validate_copy_paths "${src}" "${dst}" || return 1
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
  PLUGIN_DIR="${plugin_dir}" SKILLS_DEST="${skills_dest}" python3 - <<'PY'
import os
from pathlib import Path

plugin_dir = Path(os.environ["PLUGIN_DIR"]).resolve()
skills_dest = Path(os.environ["SKILLS_DEST"]).resolve()
for skill_dir in sorted((plugin_dir / "skills").glob("egm-*")):
    if skill_dir.is_dir() and (skill_dir / "SKILL.md").is_file():
        target = skills_dest / skill_dir.name
        if target.is_symlink() or target.is_file():
            target.unlink()
        elif target.is_dir():
            import shutil
            shutil.rmtree(target)
        rel_target = os.path.relpath(skill_dir, skills_dest)
        os.symlink(rel_target, target)
PY
  echo "[skills] Skills egm-* enlazadas (relativas) en ${skills_dest} -> ${plugin_dir}/skills/"
}

ensure_egm_bundle_in() {
  local dst="$1"
  local local_egm="${HOME}/.gemini/config/plugins/egm"
  if [[ -n "${EGM_SOURCE}" && -f "${EGM_SOURCE}/plugin.json" ]]; then
    copy_egm_bundle "${EGM_SOURCE}" "${dst}" || return 1
    return 0
  fi
  if [[ -f "${local_egm}/plugin.json" ]]; then
    if validate_copy_paths "${local_egm}" "${dst}" >/dev/null 2>&1; then
      copy_egm_bundle "${local_egm}" "${dst}"
      return 0
    fi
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

is_valid_egm_dir() {
  local d="$1"
  [[ -f "${d}/plugin.json" && -d "${d}/agents" && -f "${d}/skills/egm-review/SKILL.md" ]]
}

install_egm_plugin() {
  local base_dir plugin_dir
  if [[ -n "${EGM_DEST}" ]]; then
    plugin_dir="${EGM_DEST}"
  else
    base_dir="$(dirname "${DEST%/}")"
    plugin_dir="${base_dir}/plugins/egm"
  fi

  case "${AGENT}" in
    antigravity)
      if [[ "${DRY_RUN}" -eq 1 ]]; then
        echo "[dry-run] instalar plugin completo EGM (google/elephant-goldfish-model) -> ${plugin_dir} (o vía agy plugin install)"
        return 0
      fi
      if [[ -n "${EGM_SOURCE}" && -f "${EGM_SOURCE}/plugin.json" ]]; then
        copy_egm_bundle "${EGM_SOURCE}" "${plugin_dir}"
      elif [[ "${MODE}" == "global" ]] && command -v agy >/dev/null 2>&1 && [[ "${plugin_dir}" == "${HOME}/.gemini/config/plugins/egm" ]]; then
        agy plugin install "https://github.com/${EGM_MARKETPLACE}" || true
        if ! is_valid_egm_dir "${plugin_dir}"; then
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
      elif [[ "${MODE}" == "global" ]] && command -v claude >/dev/null 2>&1; then
        claude plugin marketplace add "${EGM_MARKETPLACE}" || echo "[skills] AVISO: error añadiendo marketplace EGM en Claude Code." >&2
        claude plugin install egm@egm || echo "[skills] AVISO: error instalando egm@egm en Claude Code." >&2
        if ! is_valid_egm_dir "${plugin_dir}"; then
          ensure_egm_bundle_in "${plugin_dir}" || true
        fi
      else
        ensure_egm_bundle_in "${plugin_dir}" || true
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
      elif [[ "${MODE}" == "global" ]] && command -v codex >/dev/null 2>&1; then
        codex plugin marketplace add "${EGM_MARKETPLACE}" || echo "[skills] AVISO: error añadiendo marketplace EGM en Codex." >&2
        codex plugin add egm@egm || echo "[skills] AVISO: error instalando egm@egm en Codex." >&2
        if ! is_valid_egm_dir "${plugin_dir}"; then
          ensure_egm_bundle_in "${plugin_dir}" || true
        fi
      else
        ensure_egm_bundle_in "${plugin_dir}" || true
      fi
      ;;
    cursor|opencode|freebuff)
      if [[ "${DRY_RUN}" -eq 1 ]]; then
        echo "[dry-run] instalar bundle completo EGM -> ${plugin_dir} y enlazar skills/egm-* -> ${DEST}"
        return 0
      fi
      if ensure_egm_bundle_in "${plugin_dir}"; then
        link_egm_skills "${plugin_dir}" "${DEST}"
      else
        return 1
      fi
      if [[ "${AGENT}" == "freebuff" ]]; then
        echo "[skills] Nota Freebuff: las revisiones Goldfish requieren subagentes en contexto fresco; usa /egm-review desde Antigravity, Claude Code o Codex."
      fi
      ;;
  esac
}

if [[ "${WITH_EGM}" -eq 1 && "${EXTERNAL_ONLY}" -eq 0 ]]; then
  install_egm_plugin
fi

# 4. External skills declared in skills/manifest.json (+ optional --manifest additive merge by id)
if [[ "${EGM_ONLY}" -eq 0 && "${SKIP_EXTERNAL}" -eq 0 && -f "${MANIFEST}" ]]; then
  EXTERNAL_LINES="$(MANIFEST="${MANIFEST}" EXTRA_MANIFEST="${EXTRA_MANIFEST}" AGENT="${AGENT}" PROFILE="${PROFILE}" PACK="${PACK}" EXTERNAL_ONLY="${EXTERNAL_ONLY}" python3 - <<'PY'
import json
import os
import re
import sys
from pathlib import Path

OWNER_REPO_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")

base = json.loads(Path(os.environ["MANIFEST"]).read_text(encoding="utf-8"))
by_id: dict[str, dict] = {}
order: list[str] = []
for item in base.get("skills", []):
    if isinstance(item, dict) and item.get("id"):
        sid = str(item["id"])
        by_id[sid] = dict(item)
        order.append(sid)

profiles: dict[str, list[str]] = {
    k: list(v) for k, v in base.get("profiles", {}).items() if isinstance(v, list)
}

extra_raw = os.environ.get("EXTRA_MANIFEST", "").strip()
if extra_raw:
    extra_path = Path(extra_raw).expanduser()
    if not extra_path.is_file():
        print(f"Error: --manifest no existe: {extra_path}", file=sys.stderr)
        raise SystemExit(1)
    extra = json.loads(extra_path.read_text(encoding="utf-8"))
    for k, v in extra.get("profiles", {}).items():
        if isinstance(v, list):
            merged_p = list(dict.fromkeys([*profiles.get(k, []), *v]))
            profiles[k] = merged_p
    for item in extra.get("skills", []):
        if not isinstance(item, dict) or not item.get("id"):
            continue
        sid = str(item["id"])
        if sid not in by_id:
            order.append(sid)
        by_id[sid] = dict(item)

agent = os.environ["AGENT"]
profile = os.environ["PROFILE"]
pack_filter = os.environ["PACK"].strip()
external_only = os.environ.get("EXTERNAL_ONLY") == "1"

if pack_filter:
    allowed_packs = {p.strip() for p in pack_filter.split(",") if p.strip()}
elif extra_raw and profile == "full":
    allowed_packs = {str(by_id[sid].get("pack", "")) for sid in order if by_id[sid].get("pack")}
else:
    allowed_packs = set(profiles.get(profile, ["core"]))

for sid in order:
    item = by_id[sid]
    if item.get("pack") not in allowed_packs:
        continue
    if not external_only:
        agents = item.get("agents", [])
        if agents and agent not in agents:
            continue
    kind = str(item.get("kind", ""))
    src = str(item.get("source", "")).strip()
    skill_name = str(item.get("skill", "")).strip()
    if kind == "skills-cli":
        if not OWNER_REPO_RE.match(src):
            print(f"Error: entrada skills-cli '{sid}' inválida (se requiere owner/repo): {src}", file=sys.stderr)
            raise SystemExit(1)
        print(f"{kind}\t{sid}\t{src}\t{skill_name}")
PY
)"
  while IFS=$'\t' read -r kind sid source skill_name; do
    [[ -z "${kind}" ]] && continue
    if [[ "${kind}" == "skills-cli" ]]; then
      NPX_ARGS=(--yes skills add "${source}")
      [[ -n "${skill_name}" ]] && NPX_ARGS+=(--skill "${skill_name}")
      if [[ "${MODE}" == "global" ]]; then
        NPX_ARGS+=(-g -y)
      else
        NPX_ARGS+=(-y)
      fi
      if [[ "${DRY_RUN}" -eq 1 ]]; then
        if [[ "${MODE}" == "project" && -n "${PROJECT_DIR}" ]]; then
          echo "[dry-run] (cd ${PROJECT_DIR} && npx ${NPX_ARGS[*]})"
        else
          echo "[dry-run] npx ${NPX_ARGS[*]}"
        fi
      elif command -v npx >/dev/null 2>&1; then
        echo "[skills] Instalando desde catálogo: ${sid} (${source}${skill_name:+ --skill ${skill_name}})"
        if [[ "${MODE}" == "project" && -n "${PROJECT_DIR}" ]]; then
          (cd "${PROJECT_DIR}" && npx "${NPX_ARGS[@]}") || echo "[skills] AVISO: no se pudo instalar automáticamente ${sid} (${source}); instálala manualmente si procede." >&2
        else
          npx "${NPX_ARGS[@]}" || echo "[skills] AVISO: no se pudo instalar automáticamente ${sid} (${source}); instálala manualmente si procede." >&2
        fi
      else
        echo "[skills] AVISO: falta npx para instalar ${sid} (${source})."
      fi
    fi
  done <<< "${EXTERNAL_LINES}"
fi

echo "[skills] Finalizado para ${AGENT}."
