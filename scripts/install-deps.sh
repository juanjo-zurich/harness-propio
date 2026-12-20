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

run_optional() {
  local label="$1"
  shift
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[dry-run] $*"
    return 0
  fi
  if ! "$@"; then
    echo "[deps] AVISO: instalación opcional de '${label}' falló; continuando." >&2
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
  local optional="${2:-0}"
  if command -v brew >/dev/null 2>&1; then
    if [[ "${optional}" -eq 1 ]]; then
      run_optional "${pkg}" brew install "${pkg}"
    else
      run_cmd brew install "${pkg}"
    fi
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
      node|npm) install_pkg_hint "node" 0 ;;
      jq) install_pkg_hint "${tool}" 1 ;;
      *) install_pkg_hint "${tool}" 0 ;;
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

install_engram_github_release() {
  local target_dir="${HOME}/.local/bin"
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[dry-run] descargar Engram desde GitHub Releases (verificación SHA-256) -> ${target_dir}/engram"
    return 0
  fi
  echo "[deps] Instalando Engram desde GitHub Releases (verificando SHA-256)..."
  TARGET_DIR="${target_dir}" python3 - <<'PY'
import hashlib
import json
import os
import platform
import shutil
import stat
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

ALLOWED_HOSTS = frozenset({
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
})
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_CHECKSUMS_BYTES = 1 * 1024 * 1024
REQ_HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "harness-propio"}


def validate_github_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in ALLOWED_HOSTS:
        raise ValueError(f"URL de descarga no permitida: {url}")
    return url


def download_limited(url: str, dest: Path, max_bytes: int) -> None:
    validate_github_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "harness-propio"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        final_url = resp.geturl()
        if final_url:
            validate_github_url(final_url)
        total = 0
        with dest.open("wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"Descarga excede límite de {max_bytes} bytes: {dest.name}")
                out.write(chunk)


os_name = platform.system().lower()
machine = platform.machine().lower()
arch_map = {
    "x86_64": "amd64",
    "amd64": "amd64",
    "aarch64": "arm64",
    "arm64": "arm64",
}
if os_name not in ("linux", "darwin") or machine not in arch_map:
    print(f"[deps] AVISO: plataforma sin binario precompilado ({os_name}/{machine}).", file=sys.stderr)
    raise SystemExit(1)
arch = arch_map[machine]

api_url = "https://api.github.com/repos/Gentleman-Programming/engram/releases/latest"
req = urllib.request.Request(api_url, headers=REQ_HEADERS)
with urllib.request.urlopen(req, timeout=30) as resp:
    release = json.loads(resp.read().decode("utf-8"))

assets = {
    a["name"]: a["browser_download_url"]
    for a in release.get("assets", [])
    if "name" in a and "browser_download_url" in a
}
archive_suffix = f"_{os_name}_{arch}.tar.gz"
archive_name = next((n for n in sorted(assets) if n.startswith("engram_") and n.endswith(archive_suffix)), None)
checksums_name = "checksums.txt" if "checksums.txt" in assets else None

if not archive_name or not checksums_name:
    print(f"[deps] AVISO: no se encontró {archive_suffix} o checksums.txt en la última release de Engram.", file=sys.stderr)
    raise SystemExit(1)

with tempfile.TemporaryDirectory() as tmp:
    tmp_path = Path(tmp)
    archive_path = tmp_path / archive_name
    checksums_path = tmp_path / checksums_name
    download_limited(assets[archive_name], archive_path, MAX_ARCHIVE_BYTES)
    download_limited(assets[checksums_name], checksums_path, MAX_CHECKSUMS_BYTES)

    expected = None
    for line in checksums_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[1].lstrip("*") == archive_name:
            expected = parts[0].lower()
            break
    if not expected:
        print(f"[deps] ERROR: checksum no encontrado para {archive_name}.", file=sys.stderr)
        raise SystemExit(1)

    sha = hashlib.sha256()
    with archive_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            sha.update(chunk)
    actual = sha.hexdigest().lower()
    if actual != expected:
        print(f"[deps] ERROR: SHA-256 inválido para {archive_name} (esperado {expected}, real {actual}).", file=sys.stderr)
        raise SystemExit(1)

    target_dir = Path(os.environ["TARGET_DIR"])
    target_dir.mkdir(parents=True, exist_ok=True)
    target_bin = target_dir / "engram"

    with tarfile.open(archive_path, "r:gz") as tf:
        bin_member = None
        for member in tf.getmembers():
            member_path = Path(member.name)
            if member_path.is_absolute() or ".." in member_path.parts:
                print(f"[deps] ERROR: ruta insegura en archivo tar: {member.name}", file=sys.stderr)
                raise SystemExit(1)
            if member.isfile() and member_path.name == "engram":
                bin_member = member
                break
        if bin_member is None:
            print("[deps] ERROR: no se encontró el binario 'engram' dentro del archivo.", file=sys.stderr)
            raise SystemExit(1)
        extracted = tf.extractfile(bin_member)
        if extracted is None:
            raise SystemExit(1)
        fd, tmp_bin = tempfile.mkstemp(prefix=".engram.", dir=str(target_dir))
        try:
            with os.fdopen(fd, "wb") as out:
                shutil.copyfileobj(extracted, out)
                out.flush()
                os.fsync(out.fileno())
            os.chmod(tmp_bin, stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH)
            os.replace(tmp_bin, target_bin)
        except Exception:
            if os.path.exists(tmp_bin):
                os.unlink(tmp_bin)
            raise

    print(f"[deps] Engram instalado y verificado (SHA-256): {target_bin}")
PY
  if [[ ":${PATH}:" != *":${target_dir}:"* ]]; then
    echo "[deps] Nota: añade ${target_dir} a tu PATH si aún no está incluido."
  fi
}

# Engram persistent memory binary
if ! check_bin engram; then
  if command -v brew >/dev/null 2>&1; then
    echo "[deps] Instalando Engram vía Homebrew..."
    run_optional "engram" brew install gentleman-programming/tap/engram
  elif command -v go >/dev/null 2>&1; then
    echo "[deps] Instalando Engram vía go install..."
    run_optional "engram" go install github.com/Gentleman-Programming/engram/cmd/engram@latest
  elif command -v python3 >/dev/null 2>&1; then
    install_engram_github_release || echo "[deps] AVISO: fallback GitHub Releases falló; instala Engram manualmente desde https://github.com/Gentleman-Programming/engram" >&2
  else
    echo "[deps] Instala Engram manualmente: brew install gentleman-programming/tap/engram (o https://github.com/Gentleman-Programming/engram)"
  fi
fi

# Freebuff CLI (opcional; no fatal)
if [[ "${WITH_FREEBUFF}" -eq 1 ]]; then
  if ! check_bin freebuff; then
    if command -v npm >/dev/null 2>&1; then
      echo "[deps] Instalando Freebuff CLI..."
      run_optional "freebuff" npm install -g freebuff
    else
      echo "[deps] AVISO: npm no está disponible; instala Node.js y luego ejecuta: npm install -g freebuff" >&2
    fi
  fi
fi

# Full profile extras (opcionales; no fatales)
if [[ "${PROFILE}" == "full" ]]; then
  for opt in ffmpeg yt-dlp gh; do
    if ! check_bin "${opt}"; then
      install_pkg_hint "${opt}" 1
    fi
  done
fi

echo "[deps] Comprobación de dependencias finalizada."
