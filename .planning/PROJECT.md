# PROJECT.md — `harness-propio`

## Visión general
Harness portátil, ligero y listo para GitHub que replica la configuración completa de Antigravity para **6 agentes de programación con IA**: **Antigravity, Claude Code, Cursor, Codex, OpenCode y Freebuff**.

## Línea base actual (`v1.0.0`)
- Commit base: `2469b06` en rama `main` (35 archivos rastreados).
- Verificación: `bash scripts/verify.sh` → `PASSED` (`typecheck`, `lint`, `test` 31/31 OK).
- Evaluación `/gauntlet-loop` frente a `affaan-m/everything-claude-code`: 3/3 piezas ganaron en Ronda 1 a ciegas.

## Principios irrenunciables
1. **Cero dependencias externas en hooks**: Python 3.9+ librería estándar + Bash.
2. **Cero secretos y cero rutas personales**: todo por variables de entorno y `.env.example`; validado en cada ejecución de `scripts/check_hygiene.py`.
3. **Instalación idempotente y atómica**: fusiones JSON/TOML/Markdown con respaldo `.bak.<timestamp>` antes de sobrescribir.
4. **Memoria persistente MCP (`Engram`)**: SQLite + FTS5 en local; lectura con `mem_search` y escritura obligatoria con `mem_save` al cerrar cambios de código.
5. **Convivencia GSD + `/gauntlet-loop` (Opción B)**: si no hay `.planning/` y el usuario invoca `/gauntlet-loop`, el bucle dirige la entrega sin crear `.planning/`. Si `.planning/` existe o el proyecto es largo, GSD mantiene las fases y `/gauntlet-loop` valida cada entrega.

## Alcance de los 6 agentes
| Agente | Global | Proyecto | Hooks automáticos | MCP Engram |
|---|---|---|---|---|
| Antigravity | `~/.gemini/config/` | `.agents/` | `hooks.json` (rutas absolutas) | `mcp_config.json` |
| Claude Code | `~/.claude/` | `.claude/` | `hook_bridge.py` + `settings.json` | `~/.claude.json` / `.mcp.json` |
| Cursor | `~/.cursor/` | `.cursor/` | — | `mcp.json` |
| Codex | `~/.codex/` | `.codex/` + raíz | — | `config.toml` |
| OpenCode | `~/.config/opencode/` | raíz + `.opencode/` | — | `opencode.json` |
| Freebuff | `~/.agents/` | `.agents/` + raíz | — | `.agents/mcp.json` |
