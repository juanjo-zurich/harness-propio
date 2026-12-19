# ARCHITECTURE.md

## Capas del sistema
1. **Núcleo de hooks (`hooks/`)**: tres scripts puros en Python stdlib invocados por evento (`PreToolUse`, `SessionStart`, `Stop`) más `verify.template.sh` como plantilla opt-in de verificación por proyecto.
2. **Puente de eventos (`adapters/claude-code/hook_bridge.py`)**: traduce payloads JSON de Claude Code al contrato interno de `hooks/*.py` y convierte decisiones (`deny` → exit `2`, `force_ask` → `permissionDecision: "ask"`, `continue` → `decision: "block"`).
3. **Motor de fusión atómica (`scripts/config_merge.py`)**: actualiza JSON (`mcp_config.json`, `settings.json`, `mcp.json`, `opencode.json`), TOML (`config.toml`) y bloques marcados en Markdown (`AGENTS.md`, `CLAUDE.md`) de forma idempotente, con escritura atómica (`tempfile` + `os.replace`) y respaldo `.bak.<timestamp>`.
4. **Adaptadores por agente (`adapters/*/install.sh`)**: seis scripts delgados que mapean las mismas reglas, skills y MCP de Engram a la ubicación y esquema de cada herramienta.
5. **Orquestador y catálogo**: `install.sh` coordina `scripts/install-deps.sh`, los 6 adaptadores, `scripts/install-skills.sh` (leyendo `skills/manifest.json`) y opcionalmente `scripts/verify.sh`.

## Flujo de seguridad y verificación
- **Antes de cada herramienta (`PreToolUse`)**: validación determinista de `.env`, secretos, comandos destructivos, `git push --force`, `--no-verify` y SQL destructivo.
- **Al iniciar sesión (`SessionStart`)**: contexto acotado (<3.800 bytes) con rama, `git status`, commits, stack, `STATE.md` / aviso condicional GSD, memoria Engram y patrones repetidos.
- **Al cerrar turno (`Stop`)**: comprobación de `.git/.verify_last_run` (hash SHA-256 del árbol de trabajo) o checks del stack + `mem_save` en Engram con aislamiento por turno `USER_INPUT`.
