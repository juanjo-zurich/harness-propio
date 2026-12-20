# AGENTS.md — Instrucciones Multiagente (`harness-propio`)

Este repositorio replica un harness portátil para **Antigravity, Claude Code, Cursor, Codex, OpenCode y Freebuff** con:

> **Protocolo obligatorio al empezar (Cursor, Codex, OpenCode, Freebuff y todos los agentes):**
> - Si existe `docs/designs/`: lee los diseños relevantes antes de editar y ejecuta `/egm:egm-drift-report` tras cambios grandes.
> - Si NO existe `docs/designs/` y el encargo es grande/multi-módulo (≥ 4 archivos, salvo `/gauntlet-loop` explícito): activa **EGM (`google/elephant-goldfish-model`)** siguiendo **Elephant → Goldfish → Humano** (`/egm:egm-brainstorm` → `/egm:egm-draft` → `/egm:egm-review` → `/egm:egm-resolve` → `docs/designs/`).
> - **Arranque autónomo**: no esperes a que el usuario escriba `/egm:...`; lee `plugins/egm/skills/egm-*/SKILL.md` y lanza los subagentes Goldfish tú mismo. Lo hacen cumplir `PreToolUse`, `Stop` y `git_pre_commit.py`; solo el usuario puede autorizar `HARNESS_EGM_ENFORCE=0`.
> - En agentes sin subagentes frescos (Freebuff), **no** simules una revisión Goldfish en el mismo hilo: ejecuta auto-auditoría + `scripts/verify.sh` + `git_pre_commit.py` o lanza `/egm-review` desde Antigravity, Claude Code o Codex.

1. **Seguridad y secretos**: Prohibido escribir claves API, tokens, contraseñas o archivos `.env` reales en código o Git. Usa variables de entorno y plantillas `.env.example`.
2. **Memoria persistente (`engram` MCP)**:
   - Al iniciar tareas técnicas, consulta contexto previo con `mem_search` o `mem_context`.
   - Antes de cerrar cambios, decisiones o bugs resueltos, guarda un resumen conciso con `mem_save` (sin secretos).
3. **Flujo EGM automático (`google/elephant-goldfish-model`)**:
   - Preguntas o análisis sin edición: responde directamente sin crear artefactos de diseño.
   - Cambios puntuales (1–3 archivos): aplica cambios mínimos y verifica.
   - Features nuevas o refactors multi-módulo (≥ 4 archivos): sigue de forma autónoma `egm-brainstorm` → `egm-draft` → `egm-review` (revisores Goldfish sin historial previo) → `egm-resolve` → `docs/designs/` leyendo los `SKILL.md` del plugin, y crea `scripts/verify.sh` desde `hooks/verify.template.sh` en proyectos nuevos.
4. **Hooks y verificación**:
   - `PreToolUse`: bloquea secretos, `.env`, comandos destructivos y `git push --force` a `main`/`master`; pide confirmación en `--no-verify`, `reset --hard`, `clean -f` y SQL destructivo.
   - `SessionStart`: inyecta contexto compacto (<3.800 bytes) con estado git, estado EGM (`docs/designs/`), hints del stack y memoria Engram.
   - `Stop`: exige ejecutar `scripts/verify.sh` (o los checks del stack) y `mem_save` cuando hubo cambios de código.
   - Control en tiempo de ejecución: `HARNESS_HOOKS_ENABLED=0` desactiva los hooks temporalmente sin editar la configuración.
5. **Estándares de entrega**:
   - Código modular, tipado estricto, idempotente y con pruebas automatizadas.
   - En interfaces gráficas: 4 estados (carga con esqueleto fijo, vacío, error claro, datos), actualización optimista, 60 fps y accesibilidad ARIA/teclado.
   - Cierra siempre indicando qué hiciste, cómo verificarlo y qué queda pendiente.
