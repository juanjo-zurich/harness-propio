#!/usr/bin/env bash
# Comprueba e instala dependencias base del harness (git, python3, node/npm, sqlite3, jq, Engram y opcionales).
# Uso: bash scripts/install-deps.sh [--profile core|full] [--with-freebuff] [--dry-run]

set -euo pipefail

PROFILE="core"
WITH_FREEBUFF=0
DRY_RUN=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile)
      PROFILE="${2:-core}"
      shift 2
      ;;
    --with-freebuff)
      WITH_FREEBUFF=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      echo "Uso: bash scripts/install-deps.sh [--profile core|full] [--with-freebuff] [--dry-run]"
      exit 0
      ;;
    *)
      echo "Error: opción desconocida en install-deps.sh: $1" >&2
      exit 1
      ;;
  esac
done

run_cmd() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

check_bin() {
  local name="$1"
  if command -v "${name}" >/dev/null 2>&1; then
    echo "[deps] OK: ${name} -> $(command -v "${name}")"
    return 0
  fi
  echo "[deps] FALTA: ${name}"
  return 1
}

install_pkg_hint() {
  local pkg="$1"
  if command -v brew >/dev/null 2>&1; then
    run_cmd brew install "${pkg}"
  elif command -v apt-get >/dev/null 2>&1; then
    echo "[deps] Sugerencia Debian/Ubuntu: sudo apt-get install -y ${pkg}"
  elif command -v dnf >/dev/null 2>&1; then
    echo "[deps] Sugerencia Fedora: sudo dnf install -y ${pkg}"
  else
    echo "[deps] Instala manualmente: ${pkg}"
  fi
}

echo "[deps] Comprobando dependencias (perfil=${PROFILE}, dry-run=${DRY_RUN})..."

# Core system tools
for tool in git python3 node npm sqlite3 jq; do
  if ! check_bin "${tool}"; then
    case "${tool}" in
      node|npm) install_pkg_hint "node" ;;
      *) install_pkg_hint "${tool}" ;;
    esac
  fi
done

# Python >= 3.9 version check
if command -v python3 >/dev/null 2>&1; then
  PY_VER="$(python3 -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
  echo "[deps] Python detectado: ${PY_VER}"
  if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)'; then
    echo "[deps] AVISO: se recomienda Python >= 3.9 (actual: ${PY_VER})." >&2
  fi
fi

# Engram persistent memory binary
if ! check_bin engram; then
  if command -v brew >/dev/null 2>&1; then
    echo "[deps] Instalando Engram vía Homebrew..."
    run_cmd brew install gentleman-programming/tap/engram
  elif command -v go >/dev/null 2>&1; then
    echo "[deps] Instalando Engram vía go install..."
    run_cmd go install github.com/Gentleman-Programming/engram/cmd/engram@latest
  else
    echo "[deps] Instala Engram manualmente: brew install gentleman-programming/tap/engram (o https://github.com/Gentleman-Programming/engram)"
  fi
fi

# Freebuff CLI (opcional o cuando se pasa --with-freebuff)
if [[ "${WITH_FREEBUFF}" -eq 1 ]]; then
  if ! check_bin freebuff; then
    if command -v npm >/dev/null 2>&1; then
      echo "[deps] Instalando Freebuff CLI..."
      run_cmd npm install -g freebuff
    else
      echo "[deps] AVISO: npm no está disponible; instala Node.js y luego ejecuta: npm install -g freebuff"
    fi
  fi
fi

# Full profile extras (video-motion / cloud)
if [[ "${PROFILE}" == "full" ]]; then
  for opt in ffmpeg yt-dlp gh; do
    if ! check_bin "${opt}"; then
      install_pkg_hint "${opt}"
    fi
  done
fi

echo "[deps] Comprobación de dependencias finalizada."
