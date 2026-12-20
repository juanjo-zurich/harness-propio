# harness-propio

[![Verify](https://github.com/juanjo-zurich/harness-propio/actions/workflows/verify.yml/badge.svg)](https://github.com/juanjo-zurich/harness-propio/actions/workflows/verify.yml)

Harness portátil, ligero y listo para GitHub que replica la configuración completa de Antigravity para **6 agentes de programación con IA**: **Antigravity**, **Claude Code**, **Cursor**, **Codex**, **OpenCode** y **Freebuff**.

Incluye hooks deterministas de seguridad y verificación en Python estándar (cero dependencias externas), memoria persistente **Engram** (SQLite + FTS5 vía MCP), **Google EGM** (*Elephant-Goldfish Model*, `google/elephant-goldfish-model`), catálogo completo de skills, plantillas MCP sin secretos, diagnóstico (`doctor.sh`), escáner de higiene y suite de pruebas automatizadas.

## Arquitectura

```mermaid
flowchart LR
    U["Usuario / Repositorio"] --> I["install.sh (idempotente)"]
    I --> D["scripts/install-deps.sh\ngit, python3, node, sqlite3, jq, Engram, Freebuff"]
    I --> S["scripts/install-skills.sh\nskills bundled + EGM plugin + catálogo manifest.json"]
    I --> A["Adapters (6 agentes)"]
    A --> AG["Antigravity\n~/.gemini/config | .agents/"]
    A --> CC["Claude Code\n~/.claude | .claude/"]
    A --> CU["Cursor\n~/.cursor | .cursor/"]
    A --> CX["Codex\n~/.codex | .codex/"]
    A --> OC["OpenCode\n~/.config/opencode | opencode.json"]
    A --> FB["Freebuff\n~/.agents | .agents/mcp.json"]
    AG & CC --> H["Hooks Python stdlib\nPreToolUse · SessionStart · Stop"]
    AG & CC & CU & CX & OC & FB --> E["Engram MCP\nSQLite + FTS5"]
```

## Inicio rápido (1 comando)

Previsualiza todo sin modificar ningún archivo:

```bash
bash install.sh --all --profile full --dry-run
```

Instala el harness completo en los **6 agentes** (dependencias, Engram, EGM, skills y MCPs):

```bash
bash install.sh --all --profile full --verify
```

Otros usos frecuentes:

```bash
# Solo Antigravity global (por defecto)
bash install.sh

# Solo Freebuff + dependencias + CLI freebuff + Engram + bundle EGM + skills
bash install.sh --agent freebuff --with-deps --with-egm

# Instalar los 6 agentes en un proyecto concreto (coexisten sin colisiones)
bash install.sh --agent all --project /ruta/a/tu-repo

# Activar además MCPs opcionales (sin secretos; usa variables de entorno ${VAR})
bash install.sh --agent all --with-optional-mcps context7,codegraph

# Activar pre-commit global (encadena hooks locales de cada repo; incluido en --all)
bash install.sh --agent freebuff --global --global-git-hooks

# Replicar también skills locales adicionales que ya tengas en tu máquina
bash install.sh --agent all --from-local ~/.agents/skills

# Solo un pack concreto de skills (p. ej. web-creative o automation)
bash install.sh --agent claude --pack core,web-creative

# Actualizar todos los agentes ya instalados (hooks, reglas, plugins y checksums; offline-safe)
bash install.sh --update

# Desinstalar limpiamente (solo archivos/bloques de harness-propio) y restaurar respaldos
bash install.sh --uninstall --agent all --dry-run
bash install.sh --uninstall --agent claude --restore-backup
```

## Compatibilidad por agente

| Agente | Ruta global (`--global`) | Ruta proyecto (`--project`) | Hooks automáticos | Reglas / Contexto | Skills | MCP Engram |
|---|---|---|---|---|---|---|
| **Antigravity** | `~/.gemini/config/` | `.agents/` | Nativo (`hooks.json`, rutas absolutas) | `rules/*.md` | `skills/` | `mcp_config.json` |
| **Claude Code** | `~/.claude/` | `.claude/` | Nativo (`hook_bridge.py` + `settings.json`) | `rules/*.md` + `CLAUDE.md` | `skills/` | `~/.claude.json` / `.mcp.json` |
| **Cursor** | `~/.cursor/` | `.cursor/` | Nativo (`hook_bridge.py` + `hooks.json` v1.7+) | `rules/*.mdc` (`alwaysApply: true`) | `skills/` | `mcp.json` |
| **Codex** | `~/.codex/` | `.codex/` + raíz | Nativo (`hook_bridge.py` + `hooks.json`) | `AGENTS.md` | `skills/` | `config.toml` (`[mcp_servers.engram]`) |
| **OpenCode** | `~/.config/opencode/` | raíz + `.opencode/` | Plugin JS (`plugins/harness-propio.js`) | `AGENTS.md` | `skills/` | `opencode.json` (`mcp.engram`) |
| **Freebuff** | `~/.agents/` | `.agents/` + raíz | Git pre-commit universal (`.githooks/pre-commit`) | `rules/*.md` + `AGENTS.md` | `skills/` (`/skill:<nombre>`) | `.agents/mcp.json` |

> **Cumplimiento universal de EGM y secretos**: En modo `--project`, `install.sh` activa además `.githooks/pre-commit` (`hooks/git_pre_commit.py`) mediante `core.hooksPath`, bloqueando `.env`/secretos y exigiendo especificación EGM (`docs/designs/`) al commitear ≥ `HARNESS_EGM_MIN_FILES` archivos de código (defecto `4`) sin importar qué agente haga el commit (incluido **Freebuff**). Excepción puntual de EGM: `HARNESS_EGM_ENFORCE=0 git commit ...`.
>
> **EGM por defecto (plugin completo)**: `install.sh` instala el plugin completo `google/elephant-goldfish-model` (`skills/` + `agents/` + `resources/`) por defecto (`--no-egm` para omitirlo). Las revisiones **Goldfish** requieren subagentes en contexto fresco (Antigravity, Claude Code y Codex); en Freebuff se enlazan las skills `egm-*` pero `/egm-review` debe lanzarse desde un agente con subagentes aislados.
>
> **Nota sobre Freebuff**: En modo proyecto, Freebuff lee `.agents/mcp.json` mientras que Antigravity lee `.agents/mcp_config.json`, así que ambos conviven sin colisiones. La primera vez que abras un repo con `.agents/mcp.json`, Freebuff mostrará un aviso de confianza (*trust prompt*) antes de arrancar servidores MCP. `AGENTS.md` tiene prioridad sobre `CLAUDE.md`.

## Qué incluye

### 1. Hooks deterministas (`hooks/`)
Escritos en **Python 3.9+ solo con librería estándar** y vinculados a rutas absolutas al instalarse (evita errores en subdirectorios y *shadowing* desde repos no confiables):
- **`pre_tool_guard.py` (`PreToolUse`)**:
  - Bloquea (`deny`) escritura directa en `.env` reales (permite `.env.example`/`.sample`/`.template`/`.dist`).
  - Bloquea secretos de alta confianza (claves PEM, tokens GitHub, AWS `AKIA`, Google `AIza`, OpenAI/Stripe live, Slack, JWT `HASS_TOKEN`) sin imprimir el secreto.
  - Bloquea comandos destructivos (`rm -rf /`, `~`, `.`, `..`, `mkfs`, `dd of=/dev/`, fork bombs, `curl/wget | sh`) y `git push --force` directo sobre `main`/`master`.
  - Pide confirmación (`force_ask`) en `git commit`/`push` a `main`/`master`, `--no-verify`, `git reset --hard`, `git clean -f`, SQL `DROP`/`TRUNCATE` y al editar el 4.º archivo de código (`HARNESS_EGM_MIN_FILES`) sin especificación EGM en `docs/designs/`.
- **`session_context.py` (`SessionStart`)**: Inyecta contexto compacto (<3.800 bytes UTF-8) con rama, `git status`, últimos commits, stack detectado, estado EGM (`docs/designs/`), observaciones recientes de Engram (solo lectura `?mode=ro`) y detector semi-automático de patrones repetidos (`revision_count >= 2` / `duplicate_count >= 2`).
- **`stop_verify_gate.py` (`Stop`)**: Exige ejecutar `scripts/verify.sh` (comprobando el hash del estado en `.git/.verify_last_run`) o los checks auto-detectados del stack (ignorando el script por defecto de `npm init`), exige `mem_save` en Engram tras editar código, y **verifica de forma determinista EGM**: bloquea diseños escritos en `docs/designs/` sin haber lanzado revisores **Goldfish** (`invoke_subagent`/`Agent`/`spawn_agent` con `egm-*`) y exige EGM/drift al editar ≥ `HARNESS_EGM_MIN_FILES` archivos de código, con aislamiento por turno `USER_INPUT`.
- **Control en tiempo de ejecución**: define `HARNESS_HOOKS_ENABLED=0` para desactivar temporalmente los hooks sin editar ninguna configuración.

### 2. Reglas (`rules/`)
- `engram-mandatory.md`: lectura previa (`mem_search`) y guardado obligatorio (`mem_save`) sin secretos.
- `egm-auto.md`: enrutado autónomo de EGM (*Elephant → Goldfish → Humano*) leyendo `plugins/egm/skills/egm-*/SKILL.md` directamente (pese a `disable-model-invocation: true`) y lanzando subagentes Goldfish, reforzado por `PreToolUse`, `Stop` y `git_pre_commit.py`.
- `engineering-standards.md`: seguridad, flujo en 3 fases, tipado estricto, idempotencia y los 4 estados UI + ARIA.

### 3. Dependencias, EGM, Skills y MCPs
- **`scripts/install-deps.sh`**: comprueba/instala `git`, `python3` (≥ 3.9), `node`/`npm`/`npx`, `sqlite3`, `jq`, **Engram** (`brew`, `go install` o binario oficial de GitHub Releases con verificación SHA-256 en macOS/Linux), CLI de **Freebuff** (`npm install -g freebuff`) y opcionales de perfil `full` (`ffmpeg`, `yt-dlp`, `gh`).
- **`scripts/install-skills.sh` + `skills/manifest.json`**:
  - **Bundled (offline)**: `gauntlet-loop` (`CC-BY-4.0`) y `deep-research` (`Apache-2.0`).
  - **EGM (`google/elephant-goldfish-model`)**: con `--with-egm` (por defecto) instala el plugin completo (`skills/` + `agents/` + `resources/`) vía `agy plugin install` (Antigravity), marketplace nativo (Claude Code / Codex) o bundle + symlinks `skills/egm-*` (Cursor / OpenCode / Freebuff).
  - **Packs del catálogo**: `core`, `web-creative`, `video-motion`, `automation`, `security-re` y `cloud-workspace` (todas las entradas `skills-cli` apuntan a `owner/repo` reales y se instalan de forma no interactiva con `-g -y`).
  - **Copia local opcional**: `--from-local <dir>` para replicar skills ya instaladas en tu máquina.
- **`mcp/mcp_config.template.json` + `.env.example`**: Engram activo por defecto y plantillas opcionales activables con `--with-optional-mcps <csv|all>` (`context7`, `codegraph`, `home-assistant`, `google-developer-knowledge`, `blender`, `earshot`, `rea`) usando únicamente `${VARIABLE}` de entorno.
- **Git pre-commit global opcional (`--global-git-hooks`, activo en `--all`)**: instala `~/.githooks/pre-commit` encadenando cualquier hook local `.git/hooks/pre-commit` antes de validar secretos y EGM (`--uninstall` lo limpia si era el último agente global).

## Seguridad e higiene

- **Cero secretos ni rutas personales**: `scripts/check_hygiene.py` analiza el repositorio y falla si detecta tokens, `.env` reales, rutas `/Users/<nombre>/` o `/home/<nombre>/`, JSON inválido, permisos `+x` faltantes o frontmatter YAML incompleto.
- **Fusiones atómicas con respaldo**: `scripts/config_merge.py` actualiza archivos JSON, TOML y bloques marcados en Markdown de forma idempotente creando respaldos `.bak.<timestamp>` antes de sobrescribir.
- **`.gitignore` estricto**: ignora `.env*` (salvo `.env.example`), `*.db`, `*.bak.*`, `mcp_config.json`, `.mcp.json`, `.blind-staging/`, `.gauntlet/`, cachés de Python/Node y archivos del sistema.

## Verificación y diagnóstico

```bash
# Puerta completa: sintaxis (Python + Bash), higiene y todos los tests unitarios e integración
bash scripts/verify.sh

# Diagnóstico de binarios y configuración instalada en los 6 agentes (añade --json para CI)
bash scripts/doctor.sh --agent all
bash scripts/doctor.sh --agent freebuff --project /ruta/a/tu-repo
```

Para activar la puerta de verificación en cualquier otro proyecto:

```bash
cp hooks/verify.template.sh /ruta/a/tu-repo/scripts/verify.sh
chmod +x /ruta/a/tu-repo/scripts/verify.sh
```

## Subir a GitHub

El repositorio se entrega inicializado con Git en la rama `main` y sin remoto configurado:

```bash
git remote add origin https://github.com/<tu-usuario>/<tu-repo>.git
git push -u origin main
```

## Solución de problemas

- **`engram` no encontrado**: instala con `brew install gentleman-programming/tap/engram` o `go install github.com/Gentleman-Programming/engram/cmd/engram@latest` y vuelve a lanzar `bash install.sh --agent all`.
- **Hooks bloqueando un comando legítimo puntual**: revisa el motivo devuelto; si necesitas omitirlos temporalmente en una sesión concreta usa `HARNESS_HOOKS_ENABLED=0`.
- **Freebuff no carga los MCP**: acepta el *trust prompt* al abrir el repositorio y comprueba `.agents/mcp.json` con `bash scripts/doctor.sh --agent freebuff --project .`.

## Licencias y atribución

- Código original del harness (`hooks/`, `adapters/`, `scripts/`, `rules/`): **MIT** ([LICENSE](LICENSE)).
- `skills/bundled/gauntlet-loop`: **CC-BY-4.0** (técnica original de Matt Shumer; empaquetado Claude Code por RoboNuggets).
- `skills/bundled/deep-research`: **Apache-2.0**.
- **Engram**: `Gentleman-Programming/engram`.
- **Google EGM (*Elephant-Goldfish Model*)**: `google/elephant-goldfish-model` (**Apache-2.0**).
- Referencia de evaluación `/gauntlet-loop`: `affaan-m/everything-claude-code`.
