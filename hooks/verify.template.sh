#!/usr/bin/env bash
# Plantilla reutilizable de puerta de verificación (opt-in).
# Copia este archivo a ./scripts/verify.sh (o ./verify.sh) en tu proyecto y ajusta los 3 comandos.
# Regla de oro: un check vacío se informa como NOT_RUN, nunca como PASSED.

set -u -o pipefail

# --- Configura aquí los comandos de tu proyecto ---
# Ejemplos Node/TS:
#   CMD_TYPECHECK="npm run typecheck"
#   CMD_LINT="npm run lint"
#   CMD_TEST="npm test"
# Ejemplos Python:
#   CMD_TYPECHECK="mypy ."
#   CMD_LINT="ruff check ."
#   CMD_TEST="pytest"
# Ejemplos Go:
#   CMD_TYPECHECK="go vet ./..."
#   CMD_LINT=""
#   CMD_TEST="go test ./..."
CMD_TYPECHECK=""
CMD_LINT=""
CMD_TEST=""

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

# Registra la marca de verificación dentro de .git/.verify_last_run (si es un repo git).
if git rev-parse --show-toplevel >/dev/null 2>&1; then
  VERIFY_STATUS="${OVERALL_STATUS}" python3 - <<'PY'
import datetime
import hashlib
import json
import os
import subprocess

def run_git(cwd: str, *args: str):
    res = subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    return res.stdout if res.returncode == 0 else None

repo_root = (run_git(os.getcwd(), "rev-parse", "--show-toplevel") or "").strip()
if repo_root:
    git_dir = (run_git(repo_root, "rev-parse", "--absolute-git-dir") or "").strip()
    if git_dir:
        status = run_git(repo_root, "status", "--porcelain", "-uall") or ""
        status_lines = "\n".join(sorted(line for line in status.splitlines() if line))
        diff = run_git(repo_root, "diff", "HEAD")
        if diff is None:
            diff = run_git(repo_root, "diff") or ""
        untracked_raw = run_git(repo_root, "ls-files", "-z", "--others", "--exclude-standard") or ""
        untracked_meta = []
        for rel in sorted(item for item in untracked_raw.split("\0") if item):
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

if [[ ${OVERALL_STATUS} == "NOT_RUN" ]]; then
  echo "[verify] AVISO: ningún check está configurado todavía en este verify.sh."
fi

exit "${EXIT_CODE}"
