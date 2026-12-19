---
trigger: always_on
description: Estándares base de arquitectura, seguridad, UI/UX, flujo en 3 fases y verificación antes de cerrar cambios.
---

# Estándares de Ingeniería

## 1. Seguridad y secretos
- Nunca escribas claves API, tokens, contraseñas ni archivos `.env` reales dentro del código ni en Git. Usa variables de entorno o plantillas `.env.example`.
- Sanea entradas, aplica mínimo privilegio y evita comandos destructivos o `--no-verify` sin confirmación explícita.
- Prohibido guardar rutas personales absolutas en repositorios compartidos.

## 2. Flujo de trabajo en 3 fases
1. **Plan**: Antes de cambios grandes o multi-módulo, revisa dependencias (versiones LTS verificadas en proyectos nuevos), contratos y riesgos; presenta el plan y espera aprobación.
2. **Implementación**: Aplica cambios quirúrgicos, modulares, con responsabilidad única, tipado estricto y operaciones idempotentes.
3. **Verificación**: Ejecuta pruebas automatizadas (camino feliz y casos límite), tipos y linters (`scripts/verify.sh` o los checks del stack) antes de cerrar.

## 3. Interfaz gráfica (UI/UX)
- Contempla siempre los 4 estados visuales: carga (esqueletos de tamaño fijo), vacío, error claro y datos.
- Aplica actualización optimista cuando proceda, microinteracciones fluidas (60 fps) y accesibilidad completa (ARIA y teclado).

## 4. Cierre de tarea
- Informa qué se hizo, cómo comprobarlo y qué queda pendiente, en lenguaje claro.
