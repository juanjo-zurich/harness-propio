#!/usr/bin/env bash
# Instalador unificado idempotente de harness-propio para 6 agentes:
#   antigravity | claude | cursor | codex | opencode | freebuff | all
#
# Ejemplos:
#   bash install.sh                                     # Antigravity global (hooks + reglas + skills bundled + Engram MCP)
#   bash install.sh --all --profile full                # Los 6 agentes + deps + GSD + skills + MCP
#   bash install.sh --agent freebuff --with-deps        # Instala Freebuff + Engram + reglas + skills + .agents/mcp.json
#   bash install.sh --agent all --project /ruta/repo    # Instala los 6 agentes en un proyecto concreto
#   bash install.sh --all --profile full --dry-run      # Previsualiza todas las acciones sin tocar nada

# Re-exec under bash if invoked via POSIX sh (e.g. `sh install.sh`).
if ! (eval '[[ 1 == 1 ]]' >/dev/null 2>&1); then
  exec bash "$0" "$@"
fi

set -euo pipefail

SCRIPT_PATH="$0"
while [ -L "${SCRIPT_PATH}" ]; do
  link_dir="$(cd "$(dirname "${SCRIPT_PATH}")" && pwd)"
  SCRIPT_PATH="$(readlink "${SCRIPT_PATH}")"
  [[ "${SCRIPT_PATH}" != /* ]] && SCRIPT_PATH="${link_dir}/${SCRIPT_PATH}"
done
SCRIPT_DIR="$(cd "$(dirname "${SCRIPT_PATH}")" && pwd)"

AGENT="antigravity"
EXPLICIT_AGENT=0
MODE="global"
PROJECT_DIR=""
ACTION="install"
RESTORE_BACKUP=0
WITH_DEPS=0
WITH_GSD=1
EXPLICIT_GSD=0
WITH_SKILLS=1
WITH_GIT_HOOKS=-1
GLOBAL_GIT_HOOKS=0
EXPLICIT_NO_GIT_HOOKS=0
PROFILE="core"
PACK=""
WITH_MCP=1
OPTIONAL_MCPS=""
DRY_RUN=0
RUN_VERIFY=0
FROM_LOCAL=""

usage() {
  cat <<'EOF'
Uso: bash install.sh [opciones]

Opciones:
  --agent <nombre>      antigravity | claude | cursor | codex | opencode | freebuff | all (def: antigravity)
  --global              Instalación global en el directorio de usuario (por defecto)
  --project <ruta>      Instalación por proyecto dentro de <ruta>
  --all                 Atajo: --agent all --with-deps --with-gsd --with-skills --with-mcp
  --update              Actualiza los agentes ya instalados (hooks, reglas, plugins y estado; offline-safe)
  --uninstall           Desinstala únicamente archivos/bloques gestionados por harness-propio
  --restore-backup      Con --uninstall, restaura los respaldos .bak.<timestamp> más recientes
  --with-deps           Comprueba e instala dependencias (git, python3, node, sqlite3, jq, Engram, etc.)
  --with-gsd            Ejecuta el instalador de GSD (npx --yes get-shit-done-cc@latest) [defecto]
  --no-gsd              Omite la instalación de GSD
  --with-git-hooks      Instala .githooks/pre-commit (secretos + GSD) en proyectos Git [defecto en --project]
  --global-git-hooks    Instala ~/.githooks/pre-commit global encadenando hooks locales [defecto en --all]
  --no-git-hooks        Omite la instalación de hooks Git (local y global)
  --with-skills         Instala skills bundled y catálogo externo (activado por defecto)
  --no-skills           Omite la instalación de skills externas (mantiene hooks y reglas)
  --profile <p>         Perfil de dependencias/skills: core | full (def: core)
  --pack <nombre>       Filtra skills externas por pack (separado por comas)
  --from-local <dir>    Copia también skills locales desde <dir> al destino de cada agente
  --with-mcp            Registra el servidor MCP de Engram (activado por defecto)
  --with-optional-mcps <csv|all>  Registra MCPs opcionales de mcp_config.template.json (sin secretos)
  --no-mcp              Omite el registro de MCP
  --dry-run             Muestra lo que se haría sin modificar ningún archivo
  --verify              Ejecuta ./scripts/verify.sh al terminar
  -h, --help            Muestra esta ayuda
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --agent) AGENT="${2:-}"; EXPLICIT_AGENT=1; shift 2 ;;
    --global) MODE="global"; PROJECT_DIR=""; shift ;;
    --project)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "Error: --project requiere una ruta." >&2
        exit 1
      fi
      MODE="project"
      PROJECT_DIR="$2"
      shift 2
      ;;
    --all)
      AGENT="all"
      EXPLICIT_AGENT=1
      WITH_DEPS=1
      WITH_GSD=1
      EXPLICIT_GSD=1
      WITH_SKILLS=1
      WITH_MCP=1
      if [[ "${EXPLICIT_NO_GIT_HOOKS}" -eq 0 ]]; then GLOBAL_GIT_HOOKS=1; fi
      shift
      ;;
    --update)
      ACTION="update"
      if [[ "${EXPLICIT_GSD}" -eq 0 ]]; then WITH_GSD=0; fi
      shift
      ;;
    --uninstall)
      ACTION="uninstall"
      shift
      ;;
    --restore-backup)
      RESTORE_BACKUP=1
      shift
      ;;
    --with-deps) WITH_DEPS=1; shift ;;
    --with-gsd) WITH_GSD=1; EXPLICIT_GSD=1; shift ;;
    --no-gsd) WITH_GSD=0; EXPLICIT_GSD=1; shift ;;
    --with-git-hooks) WITH_GIT_HOOKS=1; shift ;;
    --global-git-hooks) GLOBAL_GIT_HOOKS=1; shift ;;
    --no-git-hooks)
      WITH_GIT_HOOKS=0
      GLOBAL_GIT_HOOKS=0
      EXPLICIT_NO_GIT_HOOKS=1
      shift
      ;;
    --with-skills) WITH_SKILLS=1; shift ;;
    --no-skills)
      WITH_SKILLS=0
      if [[ "${EXPLICIT_GSD}" -eq 0 ]]; then WITH_GSD=0; fi
      shift
      ;;
    --profile) PROFILE="${2:-core}"; shift 2 ;;
    --pack) PACK="${2:-}"; shift 2 ;;
    --from-local) FROM_LOCAL="${2:-}"; shift 2 ;;
    --with-mcp) WITH_MCP=1; shift ;;
    --with-optional-mcps)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "Error: --with-optional-mcps requiere una lista separada por comas o 'all'." >&2
        exit 1
      fi
      OPTIONAL_MCPS="$2"
      WITH_MCP=1
      shift 2
      ;;
    --no-mcp) WITH_MCP=0; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --verify) RUN_VERIFY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *)
      echo "Error: opción no reconocida: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

case "${PROFILE}" in
  core|full) ;;
  *) echo "Error: --profile inválido '${PROFILE}' (usa core o full)." >&2; exit 1 ;;
esac

case "${AGENT}" in
  antigravity|claude|cursor|codex|opencode|freebuff|all) ;;
  *) echo "Error: --agent inválido '${AGENT}'." >&2; exit 1 ;;
esac

if [[ "${AGENT}" == "all" ]]; then
  AGENTS=(antigravity claude cursor codex opencode freebuff)
else
  AGENTS=("${AGENT}")
fi

if [[ "${MODE}" == "project" ]]; then
  if [[ "${WITH_GIT_HOOKS}" -eq -1 ]]; then WITH_GIT_HOOKS=1; fi
  mkdir -p "${PROJECT_DIR}" || true
  if [[ -d "${PROJECT_DIR}" ]]; then
    PROJECT_DIR="$(cd "${PROJECT_DIR}" && pwd)"
  fi
elif [[ "${WITH_GIT_HOOKS}" -eq -1 ]]; then
  WITH_GIT_HOOKS=0
fi

if [[ "${ACTION}" == "update" && "${EXPLICIT_AGENT}" -eq 0 ]]; then
  LS_ARGS=(list-installed --mode "${MODE}" --home "${HOME}")
  [[ "${MODE}" == "project" ]] && LS_ARGS+=(--project-dir "${PROJECT_DIR}")
  DETECTED="$(python3 "${SCRIPT_DIR}/scripts/lifecycle.py" "${LS_ARGS[@]}")"
  if [[ -z "${DETECTED}" ]]; then
    echo "[update] No se encontraron agentes instalados previamente en modo ${MODE}."
    exit 0
  fi
  read -r -a AGENTS <<< "${DETECTED}"
fi

if [[ "${ACTION}" == "uninstall" ]]; then
  for ag in "${AGENTS[@]}"; do
    UN_ARGS=(uninstall --agent "${ag}" --mode "${MODE}" --home "${HOME}")
    [[ "${MODE}" == "project" ]] && UN_ARGS+=(--project-dir "${PROJECT_DIR}")
    [[ "${RESTORE_BACKUP}" -eq 1 ]] && UN_ARGS+=(--restore-backup)
    [[ "${DRY_RUN}" -eq 1 ]] && UN_ARGS+=(--dry-run)
    python3 "${SCRIPT_DIR}/scripts/lifecycle.py" "${UN_ARGS[@]}"
  done
  exit 0
fi

if [[ "${ACTION}" == "update" && "${PACK}" == "" ]]; then
  # Offline-safe update: refresh adapters, hooks, rules, bundled skills, and state checksums.
  PACK="none"
fi

# Detect Engram binary portably
ENGRAM_BIN="$(command -v engram || true)"
if [[ -z "${ENGRAM_BIN}" ]]; then
  for cand in /opt/homebrew/bin/engram /usr/local/bin/engram "${HOME}/.local/bin/engram" "${HOME}/go/bin/engram"; do
    if [[ -x "${cand}" ]]; then
      ENGRAM_BIN="${cand}"
      break
    fi
  done
fi
if [[ -z "${ENGRAM_BIN}" ]]; then
  ENGRAM_BIN="engram"
fi

echo "[install] Agentes: ${AGENTS[*]} | Modo: ${MODE} | Perfil: ${PROFILE} | Deps: ${WITH_DEPS} | GSD: ${WITH_GSD} | Skills: ${WITH_SKILLS} | MCP: ${WITH_MCP} | dry-run: ${DRY_RUN}"

# 1. Dependencies (optional or --all)
if [[ "${WITH_DEPS}" -eq 1 ]]; then
  DEPS_ARGS=(--profile "${PROFILE}")
  if [[ "${AGENT}" == "all" || "${AGENT}" == "freebuff" ]]; then
    DEPS_ARGS+=(--with-freebuff)
  fi
  [[ "${DRY_RUN}" -eq 1 ]] && DEPS_ARGS+=(--dry-run)
  bash "${SCRIPT_DIR}/scripts/install-deps.sh" "${DEPS_ARGS[@]}"
fi

# 2. Per-agent adapters + skills
resolve_skills_dest() {
  local ag="$1"
  if [[ "${MODE}" == "project" ]]; then
    case "${ag}" in
      antigravity|codex|freebuff) echo "${PROJECT_DIR}/.agents/skills" ;;
      claude) echo "${PROJECT_DIR}/.claude/skills" ;;
      cursor) echo "${PROJECT_DIR}/.cursor/skills" ;;
      opencode) echo "${PROJECT_DIR}/.opencode/skills" ;;
    esac
  else
    case "${ag}" in
      antigravity) echo "${HOME}/.gemini/config/skills" ;;
      claude) echo "${HOME}/.claude/skills" ;;
      cursor) echo "${HOME}/.cursor/skills" ;;
      codex) echo "${HOME}/.codex/skills" ;;
      opencode) echo "${HOME}/.config/opencode/skills" ;;
      freebuff) echo "${HOME}/.agents/skills" ;;
    esac
  fi
}

adapter_dir_for() {
  local ag="$1"
  case "${ag}" in
    claude) echo "claude-code" ;;
    *) echo "${ag}" ;;
  esac
}

resolve_mcp_target() {
  local ag="$1"
  if [[ "${MODE}" == "project" ]]; then
    case "${ag}" in
      antigravity) echo "mcpServers|${PROJECT_DIR}/.agents/mcp_config.json" ;;
      claude) echo "mcpServers|${PROJECT_DIR}/.mcp.json" ;;
      cursor) echo "mcpServers|${PROJECT_DIR}/.cursor/mcp.json" ;;
      codex) echo "codex|${PROJECT_DIR}/.codex/config.toml" ;;
      opencode) echo "opencode|${PROJECT_DIR}/opencode.json" ;;
      freebuff) echo "mcpServers|${PROJECT_DIR}/.agents/mcp.json" ;;
    esac
  else
    case "${ag}" in
      antigravity) echo "mcpServers|${HOME}/.gemini/config/mcp_config.json" ;;
      claude) echo "mcpServers|${HOME}/.claude.json" ;;
      cursor) echo "mcpServers|${HOME}/.cursor/mcp.json" ;;
      codex) echo "codex|${HOME}/.codex/config.toml" ;;
      opencode) echo "opencode|${HOME}/.config/opencode/opencode.json" ;;
      freebuff) echo "mcpServers|${HOME}/.agents/mcp.json" ;;
    esac
  fi
}

GSD_RAN=0
for ag in "${AGENTS[@]}"; do
  ad="$(adapter_dir_for "${ag}")"
  bash "${SCRIPT_DIR}/adapters/${ad}/install.sh" \
    "${SCRIPT_DIR}" "${MODE}" "${PROJECT_DIR}" "${WITH_MCP}" "${DRY_RUN}" "${ENGRAM_BIN}"

  if [[ "${WITH_MCP}" -eq 1 && -n "${OPTIONAL_MCPS}" ]]; then
    spec="$(resolve_mcp_target "${ag}")"
    mcp_fmt="${spec%%|*}"
    mcp_target="${spec#*|}"
    OPT_CMD=(
      python3 "${SCRIPT_DIR}/scripts/config_merge.py" merge-optional-mcps
      --template "${SCRIPT_DIR}/mcp/mcp_config.template.json"
      --names "${OPTIONAL_MCPS}"
      --format "${mcp_fmt}"
      --target "${mcp_target}"
    )
    if [[ "${DRY_RUN}" -eq 1 ]]; then
      echo "[dry-run] ${OPT_CMD[*]}"
    else
      "${OPT_CMD[@]}"
    fi
  fi

  if [[ "${WITH_SKILLS}" -eq 1 ]]; then
    DEST_SKILLS="$(resolve_skills_dest "${ag}")"
    SKILL_ARGS=(--dest "${DEST_SKILLS}" --agent "${ag}" --profile "${PROFILE}")
    [[ -n "${PACK}" ]] && SKILL_ARGS+=(--pack "${PACK}")
    [[ -n "${FROM_LOCAL}" ]] && SKILL_ARGS+=(--from-local "${FROM_LOCAL}")
    if [[ "${WITH_GSD}" -eq 1 ]]; then
      if [[ "${GSD_RAN}" -eq 0 ]]; then
        SKILL_ARGS+=(--with-gsd)
        GSD_RAN=1
      fi
      SKILL_ARGS+=(--propagate-gsd)
    fi
    [[ "${DRY_RUN}" -eq 1 ]] && SKILL_ARGS+=(--dry-run)
    bash "${SCRIPT_DIR}/scripts/install-skills.sh" "${SKILL_ARGS[@]}"
  fi
done

# 3. Universal Git pre-commit hook (enforces secrets + GSD across ALL 6 agents incl. Freebuff)
if [[ "${MODE}" == "project" && "${WITH_GIT_HOOKS}" -eq 1 && -d "${PROJECT_DIR}/.git" ]]; then
  HOOKS_SRC_DIR="${PROJECT_DIR}/.agents/hooks"
  if [[ ! -f "${HOOKS_SRC_DIR}/git_pre_commit.py" ]]; then
    HOOKS_SRC_DIR="${SCRIPT_DIR}/hooks"
  fi
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[dry-run] instalar ${PROJECT_DIR}/.githooks/pre-commit -> python3 ${HOOKS_SRC_DIR}/git_pre_commit.py"
    echo "[dry-run] git -C ${PROJECT_DIR} config core.hooksPath .githooks"
  else
    mkdir -p "${PROJECT_DIR}/.githooks"
    cat > "${PROJECT_DIR}/.githooks/pre-commit" <<EOF
#!/usr/bin/env bash
exec python3 "${HOOKS_SRC_DIR}/git_pre_commit.py"
EOF
    chmod +x "${PROJECT_DIR}/.githooks/pre-commit"
    git -C "${PROJECT_DIR}" config core.hooksPath .githooks
    echo "[install] Git pre-commit universal instalado en ${PROJECT_DIR}/.githooks/pre-commit (secretos + GSD para todos los agentes)"
  fi
elif [[ "${MODE}" == "global" && "${GLOBAL_GIT_HOOKS}" -eq 1 ]]; then
  GLOBAL_HOOKS_DIR="${HOME}/.githooks"
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[dry-run] copiar git_pre_commit.py y pre_tool_guard.py -> ${GLOBAL_HOOKS_DIR}/harness/"
    echo "[dry-run] instalar ${GLOBAL_HOOKS_DIR}/pre-commit (encadena hook local + git_pre_commit.py)"
    echo "[dry-run] git config --global core.hooksPath ${GLOBAL_HOOKS_DIR}"
  else
    mkdir -p "${GLOBAL_HOOKS_DIR}/harness"
    cp "${SCRIPT_DIR}/hooks/git_pre_commit.py" "${GLOBAL_HOOKS_DIR}/harness/git_pre_commit.py"
    cp "${SCRIPT_DIR}/hooks/pre_tool_guard.py" "${GLOBAL_HOOKS_DIR}/harness/pre_tool_guard.py"
    chmod +x "${GLOBAL_HOOKS_DIR}/harness/git_pre_commit.py" "${GLOBAL_HOOKS_DIR}/harness/pre_tool_guard.py"
    cat > "${GLOBAL_HOOKS_DIR}/pre-commit" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
GIT_DIR_LOCAL="$(git rev-parse --git-dir 2>/dev/null || true)"
if [[ -n "${GIT_DIR_LOCAL}" && -x "${GIT_DIR_LOCAL}/hooks/pre-commit" ]]; then
  "${GIT_DIR_LOCAL}/hooks/pre-commit" "$@" || exit $?
fi
exec python3 "${HOME}/.githooks/harness/git_pre_commit.py"
EOF
    chmod +x "${GLOBAL_HOOKS_DIR}/pre-commit"
    git config --global core.hooksPath "${GLOBAL_HOOKS_DIR}"
    echo "[install] Git pre-commit global instalado en ${GLOBAL_HOOKS_DIR}/pre-commit (encadena hooks locales)"
  fi
fi

# 4. Optional verification pass
if [[ "${RUN_VERIFY}" -eq 1 ]]; then
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[dry-run] bash ${SCRIPT_DIR}/scripts/verify.sh"
  else
    bash "${SCRIPT_DIR}/scripts/verify.sh"
  fi
fi

echo ""
echo "[install] Completado."
if [[ "${WITH_GSD}" -eq 0 ]]; then
  echo "[install] AVISO GSD: la regla gsd-auto.md está instalada, pero faltan las skills gsd-* (añade --with-gsd o --all para instalarlas)."
fi
echo "[install] Diagnóstico recomendado: bash scripts/doctor.sh --agent ${AGENT}"
if [[ "${MODE}" == "global" ]]; then
  echo "[install] Para activar verify.sh en un repo: cp hooks/verify.template.sh <tu-repo>/scripts/verify.sh"
fi
