---
trigger: always_on
description: Enrutado automático del Elephant-Goldfish Model (EGM) por tamaño de tarea y creación de verify.sh en proyectos nuevos.
---

# Enrutado automático de EGM (Elephant-Goldfish Model)

Elige el carril adecuado según el alcance real de la petición (no esperes a que el usuario nombre `egm-*`):

## 1. Consulta o análisis puro (sin editar archivos)
- Responde directamente sin activar EGM ni crear artefactos de diseño.

## 2. Cambio puntual (1–3 archivos, bug aislado, ajuste menor)
- Ejecuta directamente con el flujo normal de cambios mínimos y verificación (según la guía oficial de EGM, los arreglos pequeños no requieren sobrecoste de diseño).
- Los hooks de seguridad (`PreToolUse`), verificación (`Stop`) y memoria (`Engram`) siguen actuando solos.

## 3. Feature nueva, diseño de arquitectura o refactor multi-módulo (≥ 4 archivos)
Activa **EGM (`google/elephant-goldfish-model`)** siguiendo el ciclo **Elephant → Goldfish → Humano**:
1. **`/egm:egm-brainstorm`** (o `/egm-brainstorm`) → guarda acuerdos en `concepts_brief.md` y estresa la propuesta con revisores Goldfish en contexto limpio.
2. **`/egm:egm-draft`** → redacta la especificación en `design_draft.md` sin escribir código hasta aprobación.
3. **`/egm:egm-review`** → auditoría obligatoria por el enjambre **Goldfish** sin historial previo (`egm-zoom-out`, `egm-comprehension`, `egm-design`, `egm-codebase-details`, `egm-implementation-readiness`, coordinados por `egm-synthesizer`).
4. **`/egm:egm-resolve`** → resuelve hallazgos con el usuario y guarda el diseño aprobado en `docs/designs/`.
5. En proyectos nuevos, crea `scripts/verify.sh` adaptado desde `hooks/verify.template.sh`; tras implementar cambios grandes sobre código documentado, ejecuta **`/egm:egm-drift-report`** (o **`/egm:egm-bootstrap`** para documentar código existente).

## 4. Aislamiento Goldfish y degradación por agente
- Una revisión Goldfish exige subagentes con contexto limpio (`invoke_subagent` en Antigravity, `Agent` en Claude Code, `spawn_agent` en Codex).
- En agentes sin subagentes frescos (como Freebuff), **nunca** simules una revisión Goldfish en el mismo hilo: avisa al usuario, ejecuta auto-auditoría estructurada + `scripts/verify.sh` + `git_pre_commit.py`, o lanza `/egm-review` desde Antigravity, Claude Code o Codex.

## 5. Convivencia con `/gauntlet-loop`
- Si el usuario invoca `/gauntlet-loop` explícitamente sin `docs/designs/`, `/gauntlet-loop` dirige la entrega ciega sin exigir crear `docs/designs/`.
- Si ya existen diseños en `docs/designs/`, ambos conviven y EGM audita deriva con `/egm:egm-drift-report`.

## 6. Límites
- No abras el flujo EGM para preguntas rápidas o erratas de una línea.
- No dupliques diseños fuera de `docs/designs/`.
