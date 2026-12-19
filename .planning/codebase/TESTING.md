# TESTING.md

## Puerta de verificación oficial
Ejecutar siempre desde la raíz del repositorio:

```bash
bash scripts/verify.sh
```

Comprueba 3 etapas obligatorias y graba el hash SHA-256 del árbol en `.git/.verify_last_run`:
1. **`typecheck`**: `python3 -m py_compile` sobre todos los `.py` y `bash -n` sobre todos los `.sh`.
2. **`lint`**: `python3 scripts/check_hygiene.py` (secretos, rutas personales, JSON válido, `+x`, frontmatter YAML y coherencia de `skills/manifest.json`).
3. **`test`**: `python3 -m unittest discover -s tests -v`.

## Cobertura actual (31 tests)
- **`tests/test_hooks.py` (26 tests)**:
  - `TestPreToolGuard`: escritura segura, bloqueo `.env`, detección de secretos sin eco, placeholders, `Edits`, comandos destructivos, `force_ask` (`--no-verify`, `reset --hard`, `clean -f`, SQL), commit en `main` vs rama de feature, toggle `HARNESS_HOOKS_ENABLED=0`, fail-open ante JSON malformado.
  - `TestSessionContext`: fuera de repo Git, contexto compacto con marcadores y Engram, truncado UTF-8 seguro (≤ 3.800 B), hints `pnpm`/Python, detector de patrones repetidos (`revision_count >= 2`), recordatorio condicional GSD sin `.planning/` y toggle runtime.
  - `TestStopVerifyAndEngramGate`: chat solo lectura, anti-bucle y toggle runtime, puerta Engram (`mem_save` con args comillados), `verify.sh` + hash obsoleto, placeholder de `npm init`, plantilla sin configurar (`exit 2`, `NOT_RUN`).
  - `TestClaudeCodeHookBridge`: bloqueo `rm`/`.env`, `ask` en `--no-verify`, `SessionStart`, `Stop` y anti-bucle `stop_hook_active`.
  - `TestHooksSchema`: esquema `hooks.json` y existencia de las 3 reglas.
- **`tests/test_installer.py` (5 tests)**:
  - `--all --profile full --dry-run` sin efectos secundarios.
  - Instalación global en los 6 agentes (incl. Freebuff) en `HOME` temporal, respaldos, fusión de configuraciones previas, idempotencia en segunda pasada y `doctor.sh --agent all --json` con `errors=0` y `missing=0`.
  - Instalación por proyecto verificando coexistencia de Antigravity (`.agents/mcp_config.json`) y Freebuff (`.agents/mcp.json`) más skills bundled.
  - `--from-local` para Freebuff.
  - `scripts/check_hygiene.py`.
