# CONVENTIONS.md

- **Idioma**: documentación, mensajes de usuario y razones de bloqueo en **español de España**; nombres de archivos, símbolos de código y claves JSON en inglés.
- **Sin dependencias innecesarias**: no añadir paquetes externos a `hooks/`, `scripts/` ni `skills/bundled/gauntlet-loop/scripts/`.
- **Seguridad e higiene**:
  - Prohibido guardar secretos reales o rutas absolutas personales en archivos rastreados.
  - Los placeholders permitidos en pruebas/plantillas usan marcadores explícitos (`YOUR_`, `EXAMPLE`, `REPLACE_ME`, `DUMMY`, `PLACEHOLDER`).
  - `hooks/*.py` fallan en abierto (*fail-open*) ante JSON corrupto para no bloquear herramientas legítimas por un fallo del propio hook.
- **Verificación honesta**: un check sin configurar en `verify.template.sh` devuelve `NOT_RUN` (exit `2`), nunca `PASSED`.
- **Frontmatter YAML obligatorio**: `trigger` + `description` en `rules/*.md`; `name` + `description` en `skills/bundled/*/SKILL.md`.
- **Permisos**: todos los scripts en `install.sh`, `scripts/*.sh`, `scripts/check_hygiene.py`, `hooks/*.py`, `hooks/verify.template.sh`, `adapters/*/install.sh` y `adapters/claude-code/hook_bridge.py` llevan bit `+x`.
- **Interruptor en runtime**: `HARNESS_HOOKS_ENABLED=0` (o `false`/`no`/`off`) desactiva temporalmente los hooks sin editar configuración.
