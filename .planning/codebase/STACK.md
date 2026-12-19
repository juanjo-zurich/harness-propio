# STACK.md

## Tecnologías principales
- **Python 3.9+ (solo librería estándar)**: hooks (`hooks/*.py`), puente de Claude Code (`adapters/claude-code/hook_bridge.py`), fusión atómica (`scripts/config_merge.py`), higiene (`scripts/check_hygiene.py`), `blind_pair.py` y suite de tests (`unittest`).
- **Bash (`set -euo pipefail`)**: `install.sh` (con re-exec POSIX `sh`→`bash`), `scripts/{install-deps,install-skills,doctor,verify}.sh`, `hooks/verify.template.sh` y los 6 adaptadores (`adapters/*/install.sh`).
- **SQLite3 (solo lectura `?mode=ro`)**: integración con la base de datos local de **Engram** (`~/.engram/engram.db` o `$ENGRAM_DATA_DIR/engram.db`).
- **Node.js / `npx` (opcional para instalación de terceros)**: usado únicamente para ejecutar `get-shit-done-cc@latest`, `skills add` e instalación global de `freebuff`.

## Requisitos de entorno
- Obligatorios: `git`, `python3` (≥ 3.9), `bash`.
- Recomendados: `node` (≥ 20), `npm`/`npx`, `sqlite3`, `jq`, `engram`.
- Opcionales (perfil `full`): `ffmpeg`, `yt-dlp`, `gh`, `freebuff`.
