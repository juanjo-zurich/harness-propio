#!/usr/bin/env bash
# Wrapper ligero de diagnóstico para scripts/harness_cli.py doctor.
# Uso: bash scripts/doctor.sh [--agent all|<nombre>] [--project <ruta>] [--json] [--strict]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

exec python3 "${REPO_ROOT}/scripts/harness_cli.py" doctor "$@"
