# Arquitectura `harness-propio` v2 — Seguridad de hooks, paridad multiagente y núcleo portátil

- **Estado**: Aprobado (tras revisión Goldfish de 5 lentes y resolución EGM con el autor)
- **Fecha**: 2026-12-20
- **Decisiones cerradas**: **1B** (copias locales por agente + `hooks/_common.py`), **2A** (2 bloques/commits separados), **3A** (`.bak.<ts>` con microsegundos por defecto, `.bak.orig` opt-in `--restore-orig`, `--manifest` fusiona por `id`), **4A** (solo `docs/designs/*.md` con contenido real desbloquea ≥ 4 archivos de código).
- **Alcance de despliegue**: Solo este repositorio (`harness-propio`). No se modifica `~/.gemini/config/` ni instalaciones globales existentes hasta orden explícita del usuario.

---

## 1. Glosario y contratos base

- **EGM (*Elephant-Goldfish Model*)**: flujo de Google (`google/elephant-goldfish-model`) donde el agente principal (*Elephant*) redacta el diseño y subagentes sin historial previo (*Goldfish*) lo auditan antes de implementar.
- **Engram**: servidor MCP local respaldado por SQLite + FTS5 (`~/.engram/engram.db` o `$ENGRAM_DATA_DIR/engram.db`).
- **`/gauntlet-loop` / `blind_pair.py`**: flujo de evaluación ciega A/B que puede dirigir una entrega sin crear `docs/designs/` cuando el usuario lo invoca explícitamente.
- **`diffHash`**: SHA-256 canónico del estado del árbol de trabajo (`git -c core.quotepath=false status --porcelain -uall` ordenado + `diff HEAD` + metadatos de archivos untracked con `-z`) guardado en `<git_dir>/.verify_last_run`.
- **Las 5 puertas de `stop_verify_gate.py`**:
  - `1A`: `scripts/verify.sh` (o `verify.sh`) actualizado y `PASSED` tras el último cambio de **código**.
  - `1B`: verificación auto-detectada del stack (`pytest`, `npm test`, etc.) cuando no existe `verify.sh`.
  - `2`: observación `mem_save` en Engram tras cambios de **código**.
  - `3A`: verificación anti-trampa Goldfish (escribir un diseño en `docs/designs/*.md` exige haber lanzado subagentes Goldfish por campo de identidad en el ciclo actual).
  - `3B`: umbral EGM (`HARNESS_EGM_MIN_FILES=4`) cuando no existe `docs/designs/*.md` no vacío, o solicitud de `/egm:egm-drift-report` si ya existen diseños.
- **Variables de control (contrato exacto)**:
  - **Heredada del entorno del proceso**: kill-switch legítimo del usuario (`HARNESS_HOOKS_ENABLED=0` devuelve `allow` / `{}` en los hooks y puentes).
  - **Inline en comando shell emitido por el agente** (`HARNESS_HOOKS_ENABLED=0 git commit`, `env HARNESS_HOOKS_ENABLED=0 ...`, `export`/`unset`, `HARNESS_EGM_ENFORCE=0`, `HARNESS_EGM_MIN_FILES=999` o no numérico): intento de bypass → `pre_tool_guard.py` responde `force_ask`.
  - `HARNESS_EGM_MIN_FILES`: entero `>= 0` (defecto `4`; `0` desactiva la puerta de umbral cuando viene heredada del entorno).
  - `HARNESS_EGM_ENFORCE`: booleano (`1` por defecto; `0`/`false`/`no`/`off` desactiva solo EGM heredada del entorno; los checks de `.env` y secretos siguen activos).
  - `HARNESS_OPENCODE_STRICT=1`: hace que el plugin de OpenCode bloquee también `force_ask` (por defecto emite aviso claro en `stderr`).

---

## 2. Decisiones arquitectónicas aprobadas

### D1 — Desacoplamiento del núcleo portátil
- `skills/manifest.json` y `mcp/mcp_config.template.json` quedan 100% portátiles y genéricos:
  - `skills/manifest.json`: `gauntlet-loop` (bundled), `deep-research` (bundled), `egm-plugin` (`google/elephant-goldfish-model`), `find-skills`, `skill-creator`, `mcp-builder`, `design-taste-frontend`, `tailwind-design-system`. Mantiene `profiles.full = ["core"]` como alias retrocompatible para CI (`--profile full`).
  - `mcp/mcp_config.template.json`: `engram` (default) + `_optionalServers` genéricos (`context7`, `codegraph`, `google-developer-knowledge`).
- Los packs y MCPs personales del autor viven en:
  - `skills/packs.example.json`: `10k-websites`, `scroll-world`, `hyperframes-suite`, `n8n-suite`, `home-assistant-suite`, `omni-suite`, `reverse-engineer-anything`.
  - `mcp/optional_mcps.example.json`: `home-assistant`, `blender`, `earshot`, `rea`.
- `--manifest <ruta>` **fusiona por `id`** sobre `skills/manifest.json` (validando `owner/repo` estricto). `--mcp-template <ruta>` **fusiona por clave** en `_optionalServers` (validando nombres `[A-Za-z0-9_-]+`).

### D2 (Decisión 1B) — Copias locales por agente + `hooks/_common.py`
- Cada agente con hooks conserva su propia carpeta local `hooks/` (preservando la resolución relativa nativa `../hooks` de OpenCode y los puentes Claude/Cursor, sin migración v1→v2 ni riesgo de rotura silenciosa).
- En **Freebuff** (Tier 3) no se copian hooks de ciclo de vida muertos (solo `git_pre_commit.py`, `_common.py` y `pre_tool_guard.py` si procede para `pre-commit` en proyecto).
- Toda la lógica compartida (secretos, placeholder token-scoped, `run_git` con `-c core.quotepath=false`, `diffHash`, detección de stack, EGM y Engram) se centraliza en `hooks/_common.py` (librería sin requisito `+x`, copiada junto a los hooks y junto a `~/.githooks/harness/`).

### D3 (Decisión 2A) — Entrega en 2 bloques verificados
- **Bloque 1 (este diseño + seguridad y paridad en runtime)**:
  - `docs/designs/harness-v2-architecture.md` (este documento).
  - `hooks/_common.py`, `hooks/git_pre_commit.py`, `hooks/pre_tool_guard.py`, `hooks/stop_verify_gate.py`, `hooks/session_context.py`, `hooks/verify.template.sh` (autónomo/standalone).
  - `adapters/claude-code/hook_bridge.py` (`apply_patch`), `adapters/cursor/hook_bridge.py` (fix `argv`), `adapters/opencode/harness-plugin.js` (`new_string`, `HARNESS_OPENCODE_STRICT`).
  - `scripts/verify.sh` (quitar `|| true` de `node --check`, `diffHash` alineado) y `scripts/check_hygiene.py` (`.js`/`.ts`, `.env.dist`, `EXECUTABLE_GLOBS` excluyendo `hooks/_common.py`).
  - Suite completa de tests unitarios en `tests/test_hooks.py`.
- **Bloque 2 (CLI unificado, portabilidad y docs)**:
  - `scripts/harness_cli.py` con tabla única `AGENT_SPECS` (reemplaza los 6 `adapters/*/install.sh` y concentra `install`, `update`, `uninstall`, `doctor`, `list-installed`; `install.sh` y `scripts/doctor.sh` pasan a ser wrappers finos).
  - `scripts/config_merge.py` (`shlex.quote(sys.executable)`, merge no destructivo de Antigravity `hooks.json`, matcher Codex con `apply_patch`, `_convert_env_ref` para OpenCode `{env:VAR}` y Codex `env_vars` antes de subtablas `[mcp_servers.<name>.env]`, `lambda _: block` en `re.sub`, preservación de `st_mode`, backups con microsegundos `.bak.<YYYYMMDD_HHMMSS_ffffff>` + `.bak.orig` opt-in `--restore-orig`, `remove-mcp-keys`).
  - `scripts/lifecycle.py` (esquema `schemaVersion: 2`, `mcpKeys` creados por el harness, fuente única `prevHooksPath` en estado JSON, `shared_md` solo en modo proyecto para Codex/OpenCode/Freebuff, fix `Path.home()` en `_other_project_states`, drift real de `.mdc` en Cursor).
  - `scripts/install-deps.sh` (opcionales no fatales, `timeout=30`, `User-Agent`, validación de dominio oficial GitHub, límite de tamaño, reemplazo atómico `os.replace`) y `scripts/install-skills.sh` (guarda `dst` no igual ni ancestro de `src`, symlinks relativos en `--project`, sin `-g` en `--project`, una sola ejecución fuera del bucle de agentes, `--no-skills --with-egm` funcional, fallback de bundle en Claude/Codex).
  - `skills/manifest.json`, `skills/packs.example.json`, `mcp/mcp_config.template.json`, `mcp/optional_mcps.example.json`.
  - Actualización de `rules/egm-auto.md`, `AGENTS.md`, `README.md`, `.env.example`, `scripts/verify.sh` (`adapters/*/install.sh`), `scripts/check_hygiene.py` (ejemplos JSON) y `tests/test_installer.py`.

### D4 (Decisión 3A) — Backups seguros y `--manifest` aditivo
- `--restore-backup` restaura el `.bak.<YYYYMMDD_HHMMSS_ffffff>` más reciente para no sobrescribir cambios manuales hechos meses después.
- `--restore-orig` (opt-in explícito) restaura `<config>.bak.orig`, creado de forma exclusiva (`O_CREAT | O_EXCL`) la primera vez que el harness toca el archivo.
- `--manifest <ruta>` fusiona por `id` sobre `skills/manifest.json`.

### D5 (Decisión 4A) — Puerta EGM estricta
- Solo un diseño en `docs/designs/*.md` con contenido real (no vacío tras `strip()`) desbloquea editar o commitear ≥ `HARNESS_EGM_MIN_FILES` archivos de código.
- `concepts_brief.md` y `design_draft.md` son borradores de trabajo y no desbloquean código de producción.

---

## 3. Tabla declarativa `AGENT_SPECS` (Bloque 2)

| Agente | Tier | `global_base` | `project_base` | `hooks_mode` | `mcp_format` | `mcp_global_target` / `mcp_project_target` | `skills_global_dir` / `skills_project_dir` | `egm_mode` | `egm_global_dir` / `egm_project_dir` | `agents_md` (shared solo en `project`) |
|---|---|---|---|---|---|---|---|---|---|---|
| `antigravity` | 1 | `.gemini/config` | `.agents` | `antigravity` | `mcpServers` | `.gemini/config/mcp_config.json` / `.agents/mcp_config.json` | `.gemini/config/skills` / `.agents/skills` | `antigravity-plugin` | `.gemini/config/plugins/egm` / `.agents/plugins/egm` | — |
| `claude` | 1 | `.claude` | `.claude` | `claude` | `mcpServers` | `.claude.json` / `.mcp.json` | `.claude/skills` / `.claude/skills` | `claude-marketplace` | `.claude/plugins/egm` / `.claude/plugins/egm` | `.claude/CLAUDE.md` / `CLAUDE.md` (no) |
| `codex` | 1 | `.codex` | `.codex` | `codex` | `codex` | `.codex/config.toml` / `.codex/config.toml` | `.codex/skills` / `.agents/skills` | `codex-marketplace` | `.codex/plugins/egm` / `.agents/plugins/egm` | `.codex/AGENTS.md` / `AGENTS.md` (sí) |
| `cursor` | 2 | `.cursor` | `.cursor` | `cursor` | `mcpServers` | `.cursor/mcp.json` / `.cursor/mcp.json` | `.cursor/skills` / `.cursor/skills` | `bundle-symlink` | `.cursor/plugins/egm` / `.cursor/plugins/egm` | — |
| `opencode` | 2 | `.config/opencode` | `.opencode` | `opencode` | `opencode` | `.config/opencode/opencode.json` / `opencode.json` | `.config/opencode/skills` / `.opencode/skills` | `bundle-symlink` | `.config/opencode/plugins/egm` / `.opencode/plugins/egm` | `.config/opencode/AGENTS.md` / `AGENTS.md` (sí) |
| `freebuff` | 3 | `.agents` | `.agents` | `none` | `mcpServers` | `.agents/mcp.json` / `.agents/mcp.json` | `.agents/skills` / `.agents/skills` | `bundle-symlink` | `.agents/plugins/egm` / `.agents/plugins/egm` | `.agents/AGENTS.md` / `AGENTS.md` (sí) |

---

## 4. Criterios de verificación

### Bloque 1
- `hooks/_common.py`: `has_placeholder_in_match`, `is_pure_doc_path` (`docs/designs/../../app.py`), `run_git` (`core.quotepath=false`), `compute_workspace_diff_hash` consistente desde subdirectorios.
- `hooks/git_pre_commit.py`: binario `.png` sin `UnicodeDecodeError`, ruta no-ASCII `diseño.py` escaneada, null-byte spoofing en `.py` bloqueado, `.env` binario bloqueado, fail-closed ante error de lectura staged, `design_draft.md` no desbloquea ≥ 4 archivos.
- `hooks/pre_tool_guard.py`: bloqueo/`force_ask` en `HARNESS_HOOKS_ENABLED=0 git commit`, `env HARNESS_HOOKS_ENABLED=0`, `export HARNESS_HOOKS_ENABLED=0;`, `git -c core.hooksPath=/dev/null`, `FOO=1 git push --force main`, `env rm -rf /`, `/bin/rm -rf ~`, `echo ok\nrm -rf /`, `bash -c "rm -rf /"`; `git commit -m "avoid DROP TABLE"` permitido; secreto junto a `# example` denegado; `file_path` y rutas relativas deduplicadas.
- `hooks/stop_verify_gate.py`: transcript Claude Code (`tool_use_id` → `tool_result.is_error`), fallback a `git status` ante JSONL desconocido, edición solo-`.md` permitida en `1A`/`1B`/`2`, `cat scripts/verify.sh` rechazado vs `cd repo && bash scripts/verify.sh` aceptado, verificación Goldfish por identidad + orden temporal, `"no uses /gauntlet-loop"` no desactiva EGM, Engram filtrado por `project`.
- `hooks/session_context.py`: cero fugas inter-proyecto y conexión SQLite única.
- Puentes y verificación: Claude `apply_patch`, Cursor `HARNESS_HOOKS_ENABLED=0` CLI → `{"permission": "allow"}`, OpenCode `new_string` y `HARNESS_OPENCODE_STRICT=1`, `verify.template.sh` desde subdirectorio, `scripts/verify.sh` sin `|| true` en `node --check`, `scripts/check_hygiene.py` con `.js`/`.ts` y `.env.dist`.

### Bloque 2
- `scripts/harness_cli.py`, wrappers `install.sh` y `scripts/doctor.sh`, `ENGRAM_BIN` post-deps, `--no-skills --with-egm`, `npx skills add` único (sin `-g` en `--project`), `--dry-run` sin `mkdir -p`, rutas con espacios (`shlex.quote(sys.executable)`), merge no destructivo de Antigravity `hooks.json`, `core.hooksPath` encadenado idempotente (sin recursión y soportando worktrees), OpenCode `{env:VAR}`, Codex `env_vars` antes de subtablas, `re.sub` con `lambda _: block`, `st_mode` preservado, `--uninstall` completo sin `--agent`, `doctor --strict`, packs portátiles y docs actualizadas.
