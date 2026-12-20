# AGENTS.md — Instrucciones Multiagente (`harness-propio` v2)

Este repositorio replica un harness portátil para **Antigravity, Claude Code, Cursor, Codex, OpenCode y Freebuff** mediante `scripts/harness_cli.py`, hooks deterministas en Python 3.9+ stdlib (`hooks/_common.py`), **Engram MCP** y **Google EGM** (`google/elephant-goldfish-model`).

> **Protocolo obligatorio al empezar:**
> - Si existe `docs/designs/*.md`: lee los diseños relevantes antes de editar y ejecuta `/egm:egm-drift-report` tras cambios grandes.
> - Si NO existe `docs/designs/*.md` no vacío y el encargo toca ≥ `HARNESS_EGM_MIN_FILES` (`4`) archivos de código (salvo `/gauntlet-loop` explícito): activa **EGM** siguiendo **Elephant → Goldfish → Humano** (`egm-brainstorm` → `egm-draft` → `egm-review` → `egm-resolve` → `docs/designs/*.md`). `concepts_brief.md` y `design_draft.md` no desbloquean código de producción.
> - **Arranque autónomo**: lee `plugins/egm/skills/egm-*/SKILL.md` directamente (declaran `disable-model-invocation: true`) y lanza subagentes Goldfish con contexto limpio.
> - En agentes sin subagentes frescos (**Freebuff**), no simules una revisión Goldfish en el mismo hilo: ejecuta auto-auditoría + `scripts/verify.sh` + `git_pre_commit.py`, o lanza `/egm-review` desde Antigravity, Claude Code o Codex.

1. **Seguridad y secretos**: Prohibido escribir claves API, tokens, contraseñas o archivos `.env` reales en código o Git. Usa variables de entorno y `.env.example`.
2. **Memoria persistente (`engram` MCP)**:
   - Al iniciar tareas técnicas, consulta contexto previo con `mem_search` o `mem_context`.
   - Antes de cerrar cambios, decisiones o bugs resueltos, guarda un resumen conciso con `mem_save` (rutas relativas, sin secretos).
3. **Hooks y puertas deterministas**:
   - `PreToolUse` (`pre_tool_guard.py`): bloquea `.env`, secretos, comandos destructivos, `git push --force` sobre `main`/`master` y bypasses de shell; pide confirmación en `--no-verify`, `reset --hard`, `clean -f`, SQL destructivo, `git -c core.hooksPath`, overrides inline de `HARNESS_*` y el 4.º archivo de código sin `docs/designs/*.md`.
   - `SessionStart` (`session_context.py`): contexto compacto (<3.800 bytes) sin fugas inter-proyecto de Engram.
   - `Stop` (`stop_verify_gate.py`): exige verificación (`scripts/verify.sh` o stack auto-detectado) y `mem_save` tras editar **código**; valida identidad Goldfish en el turno actual.
   - `git_pre_commit.py`: escanea contenido staged en bytes (soporta binarios, rutas no-ASCII y null-byte spoofing) y exige `docs/designs/*.md` no vacío para ≥ `HARNESS_EGM_MIN_FILES` archivos.
   - Variables heredadas del entorno del usuario: `HARNESS_HOOKS_ENABLED=0` (kill-switch), `HARNESS_EGM_ENFORCE=0` (solo EGM), `HARNESS_EGM_MIN_FILES`, `HARNESS_OPENCODE_STRICT=1` (OpenCode bloquea `force_ask`).
4. **Estándares de entrega**:
   - Código modular, tipado estricto, idempotente y con pruebas automatizadas.
   - En interfaces gráficas: 4 estados (carga con esqueleto fijo, vacío, error claro, datos), actualización optimista, 60 fps y accesibilidad ARIA/teclado.
   - Cierra siempre indicando qué hiciste, cómo verificarlo y qué queda pendiente.
