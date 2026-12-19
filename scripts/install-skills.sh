#!/usr/bin/env bash
# Instala skills propias (bundled), GSD (get-shit-done-cc), catálogo externo o copia local.
# Uso: bash scripts/install-skills.sh --dest <skills-dir> [--agent <name>] [--profile core|full] [--pack <name>] [--with-gsd] [--propagate-gsd] [--from-local <dir>] [--dry-run]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
MANIFEST="${REPO_ROOT}/skills/manifest.json"

DEST=""
AGENT="antigravity"
PROFILE="core"
PACK=""
WITH_GSD=0
PROPAGATE_GSD=0
FROM_LOCAL=""
DRY_RUN=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dest) DEST="${2:-}"; shift 2 ;;
    --agent) AGENT="${2:-antigravity}"; shift 2 ;;
    --profile) PROFILE="${2:-core}"; shift 2 ;;
    --pack) PACK="${2:-}"; shift 2 ;;
    --with-gsd) WITH_GSD=1; shift ;;
    --propagate-gsd) PROPAGATE_GSD=1; shift ;;
    --from-local) FROM_LOCAL="${2:-}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help)
      echo "Uso: bash scripts/install-skills.sh --dest <dir> [--agent <name>] [--profile core|full] [--pack <name>] [--with-gsd] [--propagate-gsd] [--from-local <dir>] [--dry-run]"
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

echo "[skills] Agente: ${AGENT} | Destino: ${DEST} | Perfil: ${PROFILE} | GSD: ${WITH_GSD} | dry-run=${DRY_RUN}"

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

# 3. GSD suite (get-shit-done-cc)
relocate_antigravity_gsd() {
  if [[ "${AGENT}" != "antigravity" ]]; then
    return 0
  fi
  local src_gsd=""
  if [[ -d "${HOME}/.gemini/antigravity/get-shit-done" ]]; then
    src_gsd="${HOME}/.gemini/antigravity/get-shit-done"
  elif [[ -d "${HOME}/.gemini/config/get-shit-done" ]]; then
    src_gsd="${HOME}/.gemini/config/get-shit-done"
  fi
  local dst_gsd="${DEST%/}/gsd-help/references/get-shit-done"

  if [[ -n "${src_gsd}" ]]; then
    if [[ "${DRY_RUN}" -eq 1 ]]; then
      echo "[dry-run] copiar ${src_gsd} -> ${dst_gsd} y reescribir rutas GSD en ${DEST}/gsd-*/SKILL.md y ${dst_gsd}/**/*.md"
    else
      mkdir -p "${DEST%/}/gsd-help/references"
      rm -rf "${dst_gsd}"
      cp -R "${src_gsd}" "${dst_gsd}"
      echo "[skills] Workflows GSD reubicados a estructura oficial legible por Antigravity: ${dst_gsd}"
    fi
  fi
  if [[ -d "${dst_gsd}" && -d "${DEST}" ]]; then
    if [[ "${DRY_RUN}" -eq 1 ]]; then
      echo "[dry-run] reescribir referencias get-shit-done -> ${dst_gsd}/ en ${DEST}/gsd-*/SKILL.md y ${dst_gsd}/**/*.md"
    else
      DEST="${DEST}" DST_GSD="${dst_gsd}" python3 - <<'PY'
import os
from pathlib import Path

home = Path.home().resolve()
dest = Path(os.environ["DEST"]).resolve()
dst_gsd = Path(os.environ["DST_GSD"]).resolve()

global_skills = (home / ".gemini" / "config" / "skills").resolve()
if dest == global_skills:
    new_tilde = "~/.gemini/config/skills/gsd-help/references/get-shit-done/"
    new_home = "$HOME/.gemini/config/skills/gsd-help/references/get-shit-done/"
else:
    prefix = str(dst_gsd).rstrip("/") + "/"
    new_tilde = prefix
    new_home = prefix

replacements = (
    ("~/.gemini/antigravity/get-shit-done/", new_tilde),
    ("~/.gemini/config/get-shit-done/", new_tilde),
    ("$HOME/.gemini/antigravity/get-shit-done/", new_home),
    ("$HOME/.gemini/config/get-shit-done/", new_home),
)

targets = list(sorted(dest.glob("gsd-*/SKILL.md"))) + list(sorted(dst_gsd.rglob("*.md")))
updated = 0
for md_file in targets:
    if not md_file.is_file():
        continue
    text = md_file.read_text(encoding="utf-8", errors="replace")
    new_text = text
    for old, new in replacements:
        if old in new_text:
            new_text = new_text.replace(old, new)
    if new_text != text:
        md_file.write_text(new_text, encoding="utf-8")
        updated += 1
if updated:
    print(f"[skills] Actualizados {updated} archivos Markdown GSD hacia {new_tilde}")
PY
    fi
  fi
}

propagate_gsd_skills() {
  local dest_real
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[dry-run] propagar skills gsd-* disponibles hacia ${DEST}"
    return 0
  fi
  mkdir -p "${DEST}"
  dest_real="$(cd "${DEST}" && pwd)"
  DEST_REAL="${dest_real}" python3 - <<'PY'
import os
import shutil
from pathlib import Path

home = Path.home()
dest = Path(os.environ["DEST_REAL"]).resolve()
candidates = (
    home / ".gemini" / "config" / "skills",
    home / ".claude" / "skills",
    home / ".agents" / "skills",
    home / ".codex" / "skills",
    home / ".cursor" / "skills",
    home / ".config" / "opencode" / "skills",
)

copied = 0
for src_root in candidates:
    if not src_root.is_dir():
        continue
    if src_root.resolve() == dest:
        continue
    for entry in sorted(src_root.glob("gsd-*")):
        if not entry.is_dir() or not (entry / "SKILL.md").is_file():
            continue
        target = dest / entry.name
        if target.exists():
            continue
        shutil.copytree(entry, target)
        copied += 1

if copied:
    print(f"[skills] Propagadas {copied} skills gsd-* hacia {dest}")
PY
}

if [[ "${WITH_GSD}" -eq 1 ]]; then
  if command -v npx >/dev/null 2>&1 || [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[skills] Ejecutando instalador GSD (get-shit-done-cc@latest) para ${AGENT}..."
    if [[ "${DRY_RUN}" -eq 1 ]]; then
      echo "[dry-run] npx --yes get-shit-done-cc@latest  # Selecciona runtime '${AGENT}' si es interactivo"
    else
      npx --yes get-shit-done-cc@latest || echo "[skills] AVISO: el instalador de GSD terminó con errores o fue cancelado." >&2
    fi
    relocate_antigravity_gsd
    propagate_gsd_skills
  else
    echo "[skills] AVISO: npx no disponible; instala Node.js para instalar GSD." >&2
  fi
elif [[ "${AGENT}" == "antigravity" ]]; then
  relocate_antigravity_gsd
fi

if [[ "${PROPAGATE_GSD}" -eq 1 && "${WITH_GSD}" -eq 0 ]]; then
  propagate_gsd_skills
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
