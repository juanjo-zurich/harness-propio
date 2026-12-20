#!/usr/bin/env bash
# Wrapper ligero para scripts/harness_cli.py (Python 3.9+ stdlib).
# Uso: bash install.sh [opciones]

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

need_deps=0
for arg in "$@"; do
  case "${arg}" in
    --with-deps|--all) need_deps=1 ;;
  esac
done

py_ok=0
if command -v python3 >/dev/null 2>&1; then
  if python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)'; then
    py_ok=1
  fi
fi

if [[ "${py_ok}" -eq 0 && "${need_deps}" -eq 1 ]]; then
  bash "${SCRIPT_DIR}/scripts/install-deps.sh"
  if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)'; then
    py_ok=1
  fi
fi

if [[ "${py_ok}" -eq 0 ]]; then
  echo "Error: harness-propio requiere python3 >= 3.9." >&2
  exit 1
fi

exec python3 "${SCRIPT_DIR}/scripts/harness_cli.py" install "$@"
