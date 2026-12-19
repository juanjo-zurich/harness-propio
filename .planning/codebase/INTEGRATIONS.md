# INTEGRATIONS.md

## Memoria persistente: Engram MCP
- **Origen**: `Gentleman-Programming/engram` (SQLite + FTS5 local, sin servicios en la nube).
- **Instalación**: `brew install gentleman-programming/tap/engram` o `go install github.com/Gentleman-Programming/engram/cmd/engram@latest` vía `scripts/install-deps.sh`.
- **Resolución de binario**: `PATH`, `/opt/homebrew/bin/engram`, `/usr/local/bin/engram`, `~/.local/bin/engram`, `~/go/bin/engram`.
- **Base de datos**: `$ENGRAM_DATA_DIR/engram.db` o `~/.engram/engram.db` (abierta en `?mode=ro` por `session_context.py` y `stop_verify_gate.py`).

## Flujo de planificación: GSD (`get-shit-done-cc`)
- Se instala con `npx --yes get-shit-done-cc@latest` al pasar `--with-gsd` (o `--all`).
- Lee `.planning/{config.json,PROJECT.md,REQUIREMENTS.md,ROADMAP.md,STATE.md,codebase/*}`.

## Agentes soportados
- **Antigravity**: hooks nativos en `hooks.json` (rutas absolutas), `rules/*.md`, `skills/`, `mcp_config.json`.
- **Claude Code**: `adapters/claude-code/hook_bridge.py`, `settings.json`, `rules/*.md`, `CLAUDE.md` (bloque marcado), `skills/`, `~/.claude.json` o `.mcp.json`.
- **Cursor**: `rules/*.mdc` con `alwaysApply: true`, `skills/`, `mcp.json`.
- **Codex**: `AGENTS.md` (bloque marcado), `skills/`, `config.toml` (`[mcp_servers.engram]`).
- **OpenCode**: `AGENTS.md` (bloque marcado), `skills/`, `opencode.json` (`mcp.engram`).
- **Freebuff**: `rules/*.md`, `AGENTS.md` (bloque marcado, prioridad sobre `CLAUDE.md`), `skills/` (`/skill:<nombre>`), `.agents/mcp.json` (requiere aceptar *trust prompt* la primera vez en cada repo).

## Plugins opcionales declarados en `mcp/mcp_config.template.json`
`context7`, `codegraph`, `home-assistant`, `google-developer-knowledge`, `blender`, `earshot` y `rea` — todos desactivados por defecto bajo `_optionalServers` con placeholders `${VARIABLE}`.
