# AGENTS.md — Instrucciones Multiagente (`harness-propio`)

Este repositorio replica un harness portátil para **Antigravity, Claude Code, Cursor, Codex, OpenCode y Freebuff** con:

> **Protocolo obligatorio al empezar (Cursor, Codex, OpenCode, Freebuff y todos los agentes):**
> - Si existe `.planning/STATE.md`: léelo primero (o ejecuta `/gsd-progress`) antes de editar código; al ejecutar una fase, sigue `gsd-plan-phase` → `gsd-execute-phase` → `gsd-verify-work` delegando en un subagente verificador de contexto fresco (si el agente soporta subagentes) y actualiza `.planning/STATE.md` al cerrar.
> - Si NO existe `.planning/` y el encargo es grande/multi-módulo (salvo `/gauntlet-loop` explícito): activa GSD (`gsd-new-project` / `gsd-map-codebase`) antes de implementar.

1. **Seguridad y secretos**: Prohibido escribir claves API, tokens, contraseñas o archivos `.env` reales en código o Git. Usa variables de entorno y plantillas `.env.example`.
2. **Memoria persistente (`engram` MCP)**:
   - Al iniciar tareas técnicas, consulta contexto previo con `mem_search` o `mem_context`.
   - Antes de cerrar cambios, decisiones o bugs resueltos, guarda un resumen conciso con `mem_save` (sin secretos).
3. **Flujo GSD automático**:
   - Preguntas o análisis sin edición: responde directamente sin crear `.planning/`.
   - Cambios puntuales (1–3 archivos): aplica cambios mínimos y verifica.
   - Proyectos nuevos o cambios grandes multi-módulo: activa GSD (`gsd-new-project`, `gsd-map-codebase` / `gsd-plan-phase`), crea `scripts/verify.sh` desde `hooks/verify.template.sh` y cierra cada fase con subagente verificador independiente (en Freebuff: auto-auditoría + `scripts/verify.sh`).
4. **Hooks y verificación**:
   - `PreToolUse`: bloquea secretos, `.env`, comandos destructivos y `git push --force` a `main`/`master`; pide confirmación en `--no-verify`, `reset --hard`, `clean -f` y SQL destructivo.
   - `SessionStart`: inyecta contexto compacto (<3.800 bytes) con estado git, GSD, hints del stack y memoria Engram.
   - `Stop`: exige ejecutar `scripts/verify.sh` (o los checks del stack) y `mem_save` cuando hubo cambios de código.
   - Control en tiempo de ejecución: `HARNESS_HOOKS_ENABLED=0` desactiva los hooks temporalmente sin editar la configuración.
5. **Estándares de entrega**:
   - Código modular, tipado estricto, idempotente y con pruebas automatizadas.
   - En interfaces gráficas: 4 estados (carga con esqueleto fijo, vacío, error claro, datos), actualización optimista, 60 fps y accesibilidad ARIA/teclado.
   - Cierra siempre indicando qué hiciste, cómo verificarlo y qué queda pendiente.
