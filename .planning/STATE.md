# STATE.md — `harness-propio`

## Estado actual
- **Milestone activo**: `v1.1` (listo para planificar; `v1.0` completado)
- **Último hito**: Repositorio público publicado en GitHub (`https://github.com/juanjo-zurich/harness-propio`) — `PUB-01` completado
- **Verificación**: `bash scripts/verify.sh` → `PASSED` (33/33 tests, 0 secretos, 0 rutas personales)
- **Siguiente acción**: Implementar CI en GitHub Actions (`CI-01`) o ejecutar `/gsd-plan-phase 4`

## Decisiones clave
- **D-01 (Hooks stdlib)**: Hooks escritos en Python 3.9+ librería estándar (cero `npm install`) para máxima portabilidad y velocidad.
- **D-02 (Rutas absolutas en Antigravity)**: `adapters/antigravity/install.sh` vincula `hooks.json` a rutas absolutas para evitar fallos en subdirectorios o *shadowing*.
- **D-03 (Coexistencia Antigravity + Freebuff)**: En proyecto, Antigravity usa `.agents/mcp_config.json` y Freebuff usa `.agents/mcp.json`, evitando colisiones con `--agent all`.
- **D-04 (Convivencia GSD + `/gauntlet-loop`)**: Opción B en `rules/gsd-auto.md` + aviso condicional de 1 línea en `hooks/session_context.py` cuando falta `.planning/`.
- **D-05 (Cumplimiento GSD determinista)**: `stop_verify_gate.py` exige actualizar `.planning/STATE.md` tras editar código en repos GSD; `doctor.sh` comprueba skills `gsd-*`, `install.sh` avisa si falta `--with-gsd` y `AGENTS.md` fija el checklist inicial.

## Métricas
| Métrica | Valor |
|---|---|
| Archivos rastreados | 47 (incluyendo `.planning/`) |
| Agentes soportados | 6 (`antigravity`, `claude`, `cursor`, `codex`, `opencode`, `freebuff`) |
| Tests automatizados | 33/33 OK (`test_hooks.py` + `test_installer.py`) |
| Global hooks tests | 26 OK (1 skipped) |
| Gauntlet-loop vs `everything-claude-code` | 3/3 piezas ganadas en Ronda 1 |

## Pendientes
- Crear CI `.github/workflows/verify.yml` (`CI-01`).
- Planificar Phases 5 y 6 (`--uninstall`, `--update`, E2E en entorno limpio).
