# harness-propio v2

[![Verify](https://github.com/juanjo-zurich/harness-propio/actions/workflows/verify.yml/badge.svg)](https://github.com/juanjo-zurich/harness-propio/actions/workflows/verify.yml)

Harness portátil, seguro y listo para producción que replica la configuración de **Antigravity** para **6 agentes de programación con IA**: **Antigravity**, **Claude Code**, **Codex**, **Cursor**, **OpenCode** y **Freebuff**.

Centraliza la instalación, actualización, desinstalación y diagnóstico en [`scripts/harness_cli.py`](scripts/harness_cli.py) (Python 3.9+ solo librería estándar), con hooks deterministas compartidos (`hooks/_common.py`), memoria persistente **Engram** (SQLite + FTS5 vía MCP), **Google EGM** (*Elephant-Goldfish Model*) y un núcleo de skills y MCPs **100% portátil** desacoplado de packs personales.

## Glosario rápido

- **EGM (*Elephant-Goldfish Model*)**: flujo de Google (`google/elephant-goldfish-model`) donde el agente principal (*Elephant*) redacta la especificación y subagentes sin historial previo (*Goldfish*) la auditan antes de implementar cambios grandes.
- **Engram**: servidor MCP local respaldado por SQLite + FTS5 (`$ENGRAM_DATA_DIR/engram.db`, por defecto `$HOME/.engram/engram.db`).
- **`/gauntlet-loop`**: skill incluida (*bundled*) de evaluación ciega A/B (`blind_pair.py`) que puede dirigir una entrega sin crear `docs/designs/` cuando el usuario la invoca explícitamente.

## Prerrequisitos

- **macOS o Linux**
- **Python 3.9+** (obligatorio para `harness_cli.py`, hooks y tests)
- **Git** (obligatorio para hooks de repo, `diffHash` y `pre-commit`)
- **Node.js 20+ / npm / npx** (opcional; necesario para `skills-cli` y MCPs basados en `npx`)
- **Engram** (opcional en `--dry-run`, requerido para memoria MCP; `scripts/install-deps.sh` lo instala vía Homebrew, `go install` o GitHub Releases con verificación SHA-256)

## Arquitectura

```mermaid
flowchart LR
    U["Usuario / Repositorio"] --> W["install.sh / scripts/doctor.sh"]
    W --> CLI["scripts/harness_cli.py\n(AGENT_SPECS único)"]
    CLI --> D["scripts/install-deps.sh\n(deps + Engram SHA-256)"]
    CLI --> S["scripts/install-skills.sh\nbundled + EGM + catálogo único"]
    CLI --> CM["scripts/config_merge.py\nbackups .bak.<ts> y .bak.orig"]
    CLI --> LC["scripts/lifecycle.py\nestado v2 · drift · uninstall"]
    CLI --> AG["Tier 1: Antigravity · Claude Code · Codex"]
    CLI --> CU["Tier 2: Cursor · OpenCode"]
    CLI --> FB["Tier 3: Freebuff"]
    AG & CU --> H["hooks/ + hooks/_common.py"]
    AG & CU & FB --> E["Engram MCP (SQLite + FTS5)"]
    AG & CU & FB --> GP["git_pre_commit.py\n(secretos + EGM)"]
```

## Inicio rápido

Previsualiza sin modificar archivos ni crear directorios:

```bash
# Un solo agente (ej. Claude Code)
bash install.sh --agent claude --dry-run

# Todos los agentes con dependencias, EGM, skills núcleo y MCP Engram
bash install.sh --all --profile full --dry-run
```

Instala:

```bash
# 1. Solo un agente (Antigravity global por defecto)
bash install.sh --agent antigravity

# 2. Los 6 agentes + dependencias + EGM + catálogo núcleo + pre-commit global
bash install.sh --all --profile full --verify

# 3. En un proyecto concreto (coexisten sin colisiones; .githooks/pre-commit encadenado)
bash install.sh --agent all --project /ruta/a/tu-repo

# 4. Ampliar el núcleo portátil con packs o MCPs opcionales de ejemplo
bash install.sh --agent claude --manifest skills/packs.example.json --pack core,web-creative
bash install.sh --agent all --mcp-template mcp/optional_mcps.example.json --with-optional-mcps context7,codegraph,blender

# 5. Solo EGM sin instalar skills externas ni bundled
bash install.sh --agent claude --no-skills --with-egm

# 6. Actualizar agentes ya instalados (offline-safe) y diagnosticar en modo estricto
bash install.sh --update
bash scripts/doctor.sh --agent all --strict --json

# 7. Desinstalar (autodetecta instalados si omites --agent) y restaurar respaldos
bash install.sh --uninstall --dry-run
bash install.sh --uninstall --agent claude --restore-backup   # último .bak.<YYYYMMDD_HHMMSS_ffffff>
bash install.sh --uninstall --agent claude --restore-orig     # respaldo inicial .bak.orig (opt-in)
```

> [!WARNING]
> `--global-git-hooks` (activado por defecto con `--all` en modo global) configura `core.hooksPath` global en `~/.githooks`, encadenando el hook local de cada repositorio sin recursión. Para omitirlo usa `--no-git-hooks`. En modo proyecto se guarda `prevHooksPath` en el estado JSON y se restaura al desinstalar el último agente.

## Niveles de soporte (*Support Tiers*)

| Nivel | Agente | Ruta global | Ruta proyecto | Hooks / Integración | Reglas / Contexto | Skills | MCP Engram |
|---|---|---|---|---|---|---|---|
| **Tier 1** | **Antigravity** | `~/.gemini/config/` | `.agents/` | Nativo (`hooks.json`, merge no destructivo) | `rules/*.md` | `skills/` | `mcp_config.json` |
| **Tier 1** | **Claude Code** | `~/.claude/` | `.claude/` | Nativo (`hook_bridge.py` + `apply_patch`) | `rules/*.md` + `CLAUDE.md` | `skills/` | `~/.claude.json` / `.mcp.json` |
| **Tier 1** | **Codex** | `~/.codex/` | `.codex/` + `.agents/` | Nativo (`hook_bridge.py` + `hooks.json`) | `AGENTS.md` | `skills/` | `config.toml` (`env_vars` antes de subtablas) |
| **Tier 2** | **Cursor** | `~/.cursor/` | `.cursor/` | Nativo (`hook_bridge.py` + `hooks.json`) | `rules/*.mdc` (drift por `sourceSha256`) | `skills/` | `mcp.json` |
| **Tier 2** | **OpenCode** | `~/.config/opencode/` | raíz + `.opencode/` | Plugin JS (`plugins/harness-propio.js`, `{env:VAR}`) | `AGENTS.md` | `skills/` | `opencode.json` |
| **Tier 3** | **Freebuff** | `~/.agents/` | `.agents/` + raíz | Git pre-commit universal (sin hooks muertos) | `rules/*.md` + `AGENTS.md` | `skills/` | `.agents/mcp.json` |

> **Aislamiento Goldfish**: solo **Tier 1** (Antigravity, Claude Code y Codex) ejecuta revisiones Goldfish en subagentes con contexto fresco. En **Freebuff** (Tier 3) se enlazan las skills `egm-*` de forma relativa, pero `/egm-review` debe lanzarse desde un agente con subagentes aislados.

## Qué incluye

### 1. Hooks deterministas (`hooks/`)
- **`hooks/_common.py`**: librería compartida (sin `+x`) con detección de secretos y placeholders por token, `is_pure_doc_path` (con `normpath`), `has_approved_egm_design` (exige `docs/designs/*.md` no vacío), `run_git` (`-c core.quotepath=false`), `diffHash` canónico y utilidades de Engram.
- **`pre_tool_guard.py`**: bloquea `.env` reales (permite `.env.example`/`.sample`/`.template`/`.dist`), secretos, `rm -rf`, `curl/wget | sh`, `git push --force` a `main`/`master` y bypasses de shell (`env`, `sudo`, `command`, `bash -c`, `eval`); pide confirmación (`force_ask`) en `--no-verify`, `reset --hard`, `clean -f`, SQL destructivo, `git -c core.hooksPath`, overrides inline de `HARNESS_*` y el 4.º archivo de código sin `docs/designs/*.md`.
- **`session_context.py`**: contexto compacto (<3.800 bytes UTF-8), una sola conexión SQLite `?mode=ro` acotada al proyecto actual (sin fugas inter-proyecto).
- **`stop_verify_gate.py`**: soporta transcripts de Antigravity y Claude Code (con correlación `tool_use_id` → `tool_result.is_error` y fallback a `git status`), exige verificación y `mem_save` solo tras cambios de **código**, valida identidad Goldfish en el turno actual y acota Engram al proyecto actual.
- **`git_pre_commit.py`**: lee archivos staged con `-z` y contenido en bytes (fail-closed ante error, omite binarios reales, bloquea null-byte spoofing en `.py`/`.js`/`.env*`) y exige `docs/designs/*.md` no vacío para ≥ `HARNESS_EGM_MIN_FILES` archivos.
- **Variables de entorno heredadas**: `HARNESS_HOOKS_ENABLED=0` (kill-switch), `HARNESS_EGM_ENFORCE=0` (solo EGM), `HARNESS_EGM_MIN_FILES=4`, `HARNESS_OPENCODE_STRICT=1` (OpenCode bloquea también `force_ask`).

### 2. Manifiestos portátiles y extensiones opcionales
- **`skills/manifest.json`**: núcleo portátil (`gauntlet-loop`, `deep-research`, `egm-plugin`, `find-skills`, `skill-creator`, `mcp-builder`, `design-taste-frontend`, `tailwind-design-system`). `profiles.full` se mantiene como alias de `core` para compatibilidad con CI.
- **`skills/packs.example.json`**: packs opcionales (`web-creative`, `video-motion`, `automation`, `security-re`) que se fusionan por `id` con `--manifest`.
- **`mcp/mcp_config.template.json`**: `engram` por defecto + `_optionalServers` genéricos (`context7`, `codegraph`, `google-developer-knowledge`).
- **`mcp/optional_mcps.example.json`**: servidores opcionales de ejemplo (`home-assistant`, `blender`, `earshot`, `rea`) que se fusionan con `--mcp-template`.

## Seguridad e higiene

- **`scripts/check_hygiene.py`**: verifica cero secretos, cero rutas personales `/Users/<nombre>/` o `/home/<nombre>/`, JSON válidos (incluidos los `*.example.json`), permisos `+x`, frontmatter YAML y formato `owner/repo` en manifiestos.
- **`scripts/config_merge.py`**: escritura atómica preservando `st_mode`, respaldo inicial exclusivo `.bak.orig`, respaldos por cambio `.bak.<YYYYMMDD_HHMMSS_ffffff>`, comandos de hooks citados con `shlex.quote(sys.executable)` y limpieza selectiva de claves MCP creadas por el harness (`remove-mcp-keys`).

## Verificación

```bash
bash scripts/verify.sh
bash scripts/doctor.sh --agent all --strict --json
```

Para activar `verify.sh` en cualquier otro repositorio:

```bash
cp hooks/verify.template.sh /ruta/a/tu-repo/scripts/verify.sh
chmod +x /ruta/a/tu-repo/scripts/verify.sh
```

## Licencias y atribución

- Código original del harness (`hooks/`, `adapters/`, `scripts/`, `rules/`): **MIT** ([LICENSE](LICENSE)).
- `skills/bundled/gauntlet-loop`: **CC-BY-4.0** (técnica original de Matt Shumer; empaquetado Claude Code por RoboNuggets).
