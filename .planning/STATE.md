# STATE.md — `harness-propio`

## Estado actual
- **Milestone activo**: `v1.1` (listo para planificar; `v1.0` completado)
- **Último hito**: Workflows GSD reubicados en `~/.gemini/config/skills/gsd-help/references/get-shit-done/` (legibles por Antigravity) y subagente verificador obligatorio por fase en `rules/gsd-auto.md` y `AGENTS.md`
- **Verificación**: `bash scripts/verify.sh` → `PASSED` (47/47 tests, 0 secretos, 0 rutas personales)
- **Siguiente acción**: Completar `E2E-01` (validación E2E real con Freebuff, Claude Code y Codex en entorno limpio)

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
| Tests automatizados | 47/47 OK (`test_hooks.py` + `test_installer.py`) |
| Global hooks tests | 26 OK (1 skipped) |
| Gauntlet-loop vs `everything-claude-code` | 3/3 piezas ganadas en Ronda 1 |

## Pendientes
- Completar `E2E-01` (validación E2E real multi-SO con Freebuff, Claude Code y Codex).
