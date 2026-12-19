---
trigger: always_on
description: Enrutado automático de GSD por tamaño de tarea y creación de verify.sh en proyectos nuevos, sin que el usuario tenga que recordar comandos.
---

# Enrutado automático de GSD

Elige el carril adecuado de forma autónoma según el alcance real de la petición (no esperes a que el usuario nombre `gsd-*`):

## 1. Consulta o análisis puro (sin editar archivos)
- Responde directamente sin activar GSD ni crear `.planning/`.

## 2. Cambio puntual (1–3 archivos, bug aislado, ajuste menor)
- Ejecuta directamente con el flujo normal de cambios mínimos y verificación.
- Si el repositorio ya tiene `.planning/`, puedes apoyarte en `gsd-quick` para mantener el estado coherente.
- Los hooks de seguridad (`PreToolUse`), verificación (`Stop`) y memoria (`Engram`) siguen actuando solos.

## 3. Proyecto nuevo, feature grande, refactor multi-módulo o repo con `.planning/`
Activa GSD automáticamente al empezar:
- **Repo que ya tiene `.planning/`**: consulta primero `gsd-progress` para seguir la fase y el contexto activo.
- **Proyecto desde cero**: inicia con `gsd-new-project` y crea `scripts/verify.sh` adaptado a partir de la plantilla `hooks/verify.template.sh`.
- **Repo existente sin `.planning/` ante un encargo grande**: inicia con `gsd-map-codebase` y `gsd-plan-phase` antes de editar código (presentando el plan al usuario si es grande, según las reglas globales).

## Convivencia con `/gauntlet-loop`
- **Sin `.planning/` y con `/gauntlet-loop` explícito**: `/gauntlet-loop` dirige la entrega (división en piezas, `scripts/verify.sh`, evaluación ciega y puerta de integración) sin crear `.planning/`.
- **Con `.planning/` existente o proyecto largo de varias sesiones**: ambos conviven; GSD mantiene el estado de las fases en `.planning/` y `/gauntlet-loop` valida la calidad de cada entrega.

## Límites
- No abras fases GSD ni `.planning/` para preguntas rápidas o erratas de una línea.
- No dupliques la planificación de GSD en carpetas paralelas como `02-DOCS/`.
