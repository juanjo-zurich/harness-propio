---
trigger: always_on
description: Enrutado automático del Elephant-Goldfish Model (EGM) por tamaño de tarea y creación de verify.sh en proyectos nuevos.
---

# Enrutado automático de EGM (Elephant-Goldfish Model)

Elige el carril adecuado según el alcance real de la petición (no esperes a que el usuario nombre `egm-*`):

## 1. Consulta o análisis puro (sin editar archivos)
- Responde directamente sin activar EGM ni crear artefactos de diseño.

## 2. Cambio puntual (1–3 archivos, bug aislado, ajuste menor)
- Ejecuta directamente con el flujo normal de cambios mínimos y verificación.
- Los hooks de seguridad (`PreToolUse`), verificación (`Stop`) y memoria (`Engram`) siguen actuando solos.

## 3. Feature nueva, diseño de arquitectura o refactor multi-módulo (≥ `HARNESS_EGM_MIN_FILES`, defecto `4`)
Activa **EGM (`google/elephant-goldfish-model`)** siguiendo el ciclo **Elephant → Goldfish → Humano**:
1. **`/egm:egm-brainstorm`** → guarda acuerdos en `concepts_brief.md` y estresa la propuesta con revisores Goldfish en contexto limpio.
2. **`/egm:egm-draft`** → redacta la especificación en `design_draft.md` sin escribir código de producción hasta aprobación.
3. **`/egm:egm-review`** → auditoría obligatoria por el enjambre **Goldfish** sin historial previo (`egm-zoom-out`, `egm-comprehension`, `egm-design`, `egm-codebase-details`, `egm-implementation-readiness`, coordinados por `egm-synthesizer`).
4. **`/egm:egm-resolve`** → resuelve hallazgos con el usuario y guarda el diseño aprobado en `docs/designs/*.md`.
5. En proyectos nuevos, crea `scripts/verify.sh` adaptado desde `hooks/verify.template.sh`; tras cambios grandes sobre código documentado, ejecuta **`/egm:egm-drift-report`**.

### Arranque autónomo y puerta estricta
- Las skills oficiales de EGM declaran `disable-model-invocation: true`, así que en tareas de ≥ 4 archivos de código (salvo `/gauntlet-loop` explícito) **debes leer tú mismo** los `SKILL.md` del plugin instalado (`plugins/egm/skills/egm-{brainstorm,draft,review,resolve,drift-report}/SKILL.md`) y lanzar los subagentes Goldfish registrados.
- **Cumplimiento determinista**:
  - Solo un diseño aprobado y **no vacío** en `docs/designs/*.md` desbloquea editar o commitear ≥ `HARNESS_EGM_MIN_FILES` archivos de código (`concepts_brief.md` y `design_draft.md` no bastan).
  - `PreToolUse` pide confirmación al editar el 4.º archivo de código sin `docs/designs/*.md` y también ante overrides inline (`HARNESS_HOOKS_ENABLED=0 ...`, `HARNESS_EGM_ENFORCE=0 ...`).
  - `Stop` bloquea diseños en `docs/designs/*.md` escritos sin revisores Goldfish (comprobados por campo de identidad en el turno actual) y exige EGM/drift al editar ≥ `HARNESS_EGM_MIN_FILES` archivos de código.
  - `git_pre_commit.py` bloquea commits de ≥ `HARNESS_EGM_MIN_FILES` archivos de código sin `docs/designs/*.md`.
  - Única excepción legítima: `HARNESS_EGM_ENFORCE=0` heredada del entorno del usuario (los controles de `.env` y secretos siguen activos).

## 4. Aislamiento Goldfish y degradación por agente
- Una revisión Goldfish exige subagentes con contexto limpio (`invoke_subagent` en Antigravity, `Agent` en Claude Code, `spawn_agent` en Codex).
- En agentes sin subagentes frescos (Freebuff), **no** simules una revisión Goldfish en el mismo hilo: ejecuta auto-auditoría + `scripts/verify.sh` + `git_pre_commit.py`, o lanza `/egm-review` desde Antigravity, Claude Code o Codex.

## 5. Convivencia con `/gauntlet-loop`
- Si el usuario invoca explícitamente `/gauntlet-loop` sin `docs/designs/`, `/gauntlet-loop` dirige la entrega ciega sin exigir crear `docs/designs/`.
- Si ya existen diseños en `docs/designs/`, ambos conviven y EGM audita deriva con `/egm:egm-drift-report`.

## 6. Límites
- No abras el flujo EGM para preguntas rápidas o erratas de una línea.
- No dupliques diseños fuera de `docs/designs/`.
