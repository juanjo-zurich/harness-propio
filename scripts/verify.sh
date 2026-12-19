#!/usr/bin/env bash
# Puerta de verificación oficial de harness-propio.
# Comprueba sintaxis (Python + Bash), higiene (secretos, rutas locales, JSON, frontmatter) y tests.

set -u -o pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

CMD_TYPECHECK='python3 -m py_compile hooks/*.py adapters/*/*.py skills/bundled/gauntlet-loop/scripts/blind_pair.py scripts/check_hygiene.py tests/*.py && bash -n install.sh scripts/*.sh hooks/verify.template.sh adapters/*/install.sh && (command -v node >/dev/null 2>&1 && node --check adapters/opencode/harness-plugin.js || true)'
CMD_LINT='python3 scripts/check_hygiene.py'
CMD_TEST='python3 -m unittest discover -s tests -v'

PASSED=0
FAILED=0
NOT_RUN=0
SUMMARY=""

run_check() {
  local label="$1"
  local cmd="$2"
  if [[ -z "${cmd}" ]]; then
    SUMMARY="${SUMMARY}\n  - ${label}: NOT_RUN (sin configurar)"
    NOT_RUN=$((NOT_RUN + 1))
    return 0
  fi

  echo "[verify] Ejecutando ${label}: ${cmd}"
  if bash -c "${cmd}"; then
    SUMMARY="${SUMMARY}\n  - ${label}: PASSED"
    PASSED=$((PASSED + 1))
  else
    SUMMARY="${SUMMARY}\n  - ${label}: FAILED"
    FAILED=$((FAILED + 1))
  fi
}

run_check "typecheck" "${CMD_TYPECHECK}"
run_check "lint" "${CMD_LINT}"
run_check "test" "${CMD_TEST}"

RAN=$((PASSED + FAILED))
if [[ ${FAILED} -gt 0 ]]; then
  OVERALL_STATUS="FAILED"
  EXIT_CODE=1
elif [[ ${RAN} -eq 0 ]]; then
  OVERALL_STATUS="NOT_RUN"
  EXIT_CODE=2
else
  OVERALL_STATUS="PASSED"
  EXIT_CODE=0
fi

if git rev-parse --show-toplevel >/dev/null 2>&1; then
  VERIFY_STATUS="${OVERALL_STATUS}" python3 - <<'PY'
import datetime
import hashlib
import json
import os
import subprocess

def run_git(*args: str):
    res = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    return res.stdout if res.returncode == 0 else None

repo_root = (run_git("rev-parse", "--show-toplevel") or "").strip()
git_dir = (run_git("rev-parse", "--git-dir") or "").strip()
if repo_root and git_dir:
    if not os.path.isabs(git_dir):
        git_dir = os.path.join(repo_root, git_dir)
    status = run_git("status", "--porcelain", "-uall") or ""
    status_lines = "\n".join(sorted(line for line in status.splitlines() if line))
    diff = run_git("diff", "HEAD")
    if diff is None:
        diff = run_git("diff") or ""
    untracked_raw = run_git("ls-files", "--others", "--exclude-standard") or ""
    untracked_meta = []
    for rel in sorted(line for line in untracked_raw.splitlines() if line):
        full_path = os.path.join(repo_root, rel)
        try:
            st = os.stat(full_path)
            untracked_meta.append(f"{rel}:{st.st_size}:{st.st_mtime_ns}")
        except OSError:
            untracked_meta.append(f"{rel}:missing")
    payload = "\n---\n".join([status_lines, diff, "\n".join(untracked_meta)])
    diff_hash = hashlib.sha256(payload.encode("utf-8", errors="replace")).hexdigest()
    marker = {
        "status": os.environ.get("VERIFY_STATUS", "NOT_RUN"),
        "diffHash": diff_hash,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    marker_path = os.path.join(git_dir, ".verify_last_run")
    with open(marker_path, "w", encoding="utf-8") as fh:
        json.dump(marker, fh)
PY
fi

echo ""
echo "[verify] Resumen (${OVERALL_STATUS}):"
printf "%b\n" "${SUMMARY}"

exit "${EXIT_CODE}"
