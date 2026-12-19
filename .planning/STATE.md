# STATE.md — `harness-propio`

## Estado actual
- **Milestone activo**: `v1.1` (listo para planificar; `v1.0` completado)
- **Último hito**: Cumplimiento determinista de GSD en los 6 agentes + reubicación workflows Antigravity (`HOOK-06`, `HOOK-07`)
- **Verificación**: `bash scripts/verify.sh` → `PASSED` (38/38 tests, 0 secretos, 0 rutas personales)
- **Siguiente acción**: Implementar CI en GitHub Actions (`CI-01`) o ejecutar `/gsd-plan-phase 4`

## Decisiones clave
- **D-01 (Hooks stdlib)**: Hooks escritos en Python 3.9+ librería estándar (cero `npm install`) para máxima portabilidad y velocidad.
- **D-02 (Rutas absolutas en Antigravity)**: `adapters/antigravity/install.sh` vincula `hooks.json` a rutas absolutas para evitar fallos en subdirectorios o *shadowing*.
- **D-03 (Coexistencia Antigravity + Freebuff)**: En proyecto, Antigravity usa `.agents/mcp_config.json` y Freebuff usa `.agents/mcp.json`, evitando colisiones con `--agent all`.
- **D-04 (Convivencia GSD + `/gauntlet-loop`)**: Opción B en `rules/gsd-auto.md` + aviso condicional de 1 línea en `hooks/session_context.py` cuando falta `.planning/`.
- **D-05 (Cumplimiento GSD determinista en los 6 agentes)**: `stop_verify_gate.py` (`STATE.md` + umbral `HARNESS_GSD_MIN_FILES=4`), `hooks/git_pre_commit.py` (`.githooks/pre-commit`), puentes nativos para Claude Code, Cursor, Codex y OpenCode, `WITH_GSD=1` por defecto y workflows GSD en `~/.gemini/config/get-shit-done/`.

## Métricas
| Métrica | Valor |
|---|---|
| Agentes soportados | 6 (`antigravity`, `claude`, `cursor`, `codex`, `opencode`, `freebuff`) |
| Tests automatizados | 38/38 OK (`test_hooks.py` + `test_installer.py`) |
| Global hooks tests | 26 OK (1 skipped) |
| Gauntlet-loop vs `everything-claude-code` | 3/3 piezas ganadas en Ronda 1 |

## Pendientes
- Crear CI `.github/workflows/verify.yml` (`CI-01`).
- Planificar Phases 5 y 6 (`--uninstall`, `--update`, E2E en entorno limpio).
