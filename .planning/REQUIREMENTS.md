# REQUIREMENTS.md — `harness-propio`

## Milestone v1.0 (Completado)

### Hooks y reglas (`HOOK-*`)
- [x] `HOOK-01`: `PreToolUse` (`hooks/pre_tool_guard.py`) bloquea `.env` reales, secretos de alta confianza, comandos destructivos y `git push --force` en `main`/`master`; pide confirmación en `--no-verify`, `reset --hard`, `clean -f`, commits/push en `main`/`master` y SQL `DROP`/`TRUNCATE`.
- [x] `HOOK-02`: `SessionStart` (`hooks/session_context.py`) inyecta contexto compacto (<3.800 bytes UTF-8) con estado Git, stack, verificación, memoria Engram (`?mode=ro`), detector de patrones repetidos y recordatorio condicional GSD si falta `.planning/`.
- [x] `HOOK-03`: `Stop` (`hooks/stop_verify_gate.py`) exige `scripts/verify.sh` (hash en `.git/.verify_last_run`) o verificación del stack y `mem_save` en Engram tras editar código, aislado por turno `USER_INPUT`.
- [x] `HOOK-04`: Interruptor en runtime `HARNESS_HOOKS_ENABLED=0` y puente `adapters/claude-code/hook_bridge.py` para Claude Code.
- [x] `HOOK-05`: Puerta GSD en `Stop` (`hooks/stop_verify_gate.py`) que exige actualizar `.planning/STATE.md` cuando existe y se ha editado código, y avisa al editar ≥ `HARNESS_GSD_MIN_FILES` (defecto `4`) sin `.planning/` (respetando `/gauntlet-loop`).
- [x] `HOOK-06`: Hook universal `hooks/git_pre_commit.py` (`.githooks/pre-commit`) + puentes nativos para Cursor (`hooks.json`), Codex (`hooks.json`) y OpenCode (`plugins/harness-propio.js`), forzando secretos + GSD en los 6 agentes (incluido Freebuff).
- [x] `HOOK-07`: GSD activado por defecto en `install.sh` (`--no-gsd` para omitir), reubicación automática de workflows GSD de Antigravity a `~/.gemini/config/skills/gsd-help/references/get-shit-done/` y regla de subagente verificador independiente por fase.

### Instalador, dependencias y agentes (`INST-*`)
- [x] `INST-01`: `install.sh` idempotente con `--global`, `--project`, `--all`, `--profile core|full`, `--dry-run`, `--verify`, re-exec POSIX `sh`→`bash` y resolución de symlinks.
- [x] `INST-02`: `scripts/install-deps.sh` gestiona `git`, `python3`, `node`/`npm`/`npx`, `sqlite3`, `jq`, Engram (con fallback GitHub Releases verificado por SHA-256 en macOS/Linux), CLI de Freebuff y extras de perfil `full` (`ffmpeg`, `yt-dlp`, `gh`).
- [x] `INST-03`: `scripts/install-skills.sh` + `skills/manifest.json` instalan skills bundled (`gauntlet-loop`, `deep-research`), GSD (`get-shit-done-cc@latest` + `--propagate-gsd` hacia los 6 agentes), catálogo externo `owner/repo` (`-g -y`) y `--from-local`.
- [x] `INST-04`: `scripts/config_merge.py` realiza fusiones atómicas JSON/TOML/Markdown con respaldo `.bak.<timestamp>` (incluyendo `--with-optional-mcps <csv|all>`).
- [x] `INST-05`: Adaptadores funcionales para Antigravity, Claude Code, Cursor, Codex, OpenCode y Freebuff (sin colisión entre `.agents/mcp_config.json` y `.agents/mcp.json`).
- [x] `INST-06`: Plantillas seguras `mcp/mcp_config.template.json` y `.env.example` usando solo `${VARIABLE}`.
- [x] `INST-07`: `--global-git-hooks` (activo en `--all` salvo `--no-git-hooks`) instala `~/.githooks/pre-commit` encadenando hooks locales y se limpia al desinstalar el último agente global.

### Calidad y documentación (`QUAL-*`)
- [x] `QUAL-01`: `scripts/verify.sh` ejecuta `typecheck`, `lint` (`scripts/check_hygiene.py`) y `test` (47/47 OK).
- [x] `QUAL-02`: `scripts/doctor.sh` diagnostica binarios y los 6 agentes con soporte `--json`.
- [x] `QUAL-03`: Evaluación `/gauntlet-loop` contra `affaan-m/everything-claude-code` (3/3 piezas ganadas en Ronda 1) con `README.md`, `AGENTS.md`, `LICENSE` y `.gitignore`.
- [x] `QUAL-04`: Regla de convivencia GSD + `/gauntlet-loop` (Opción B) documentada en `rules/gsd-auto.md` y sincronizada globalmente.
- [x] `QUAL-05`: Chequeo GSD `gsd-*` en `scripts/doctor.sh`, aviso en `install.sh` sin `--with-gsd` y checklist obligatorio al inicio de `AGENTS.md`.

## Milestone v1.1 (Pendiente)
- [x] `PUB-01`: Configurar remoto y subir el repositorio a GitHub (`main` → `https://github.com/juanjo-zurich/harness-propio`).
- [x] `CI-01`: Añadir workflow de GitHub Actions que ejecute `bash scripts/verify.sh` en macOS y Linux.
- [x] `LIFE-01`: Añadir modo `--uninstall` / limpieza segura con restauración de respaldos `.bak.<timestamp>`.
- [x] `LIFE-02`: Añadir modo `--update` y comprobación de *drift* en `scripts/doctor.sh` (comparando checksums frente al repo).
- [ ] `E2E-01`: Validación E2E en máquina/contenedor limpio con Freebuff, Claude Code y Codex reales (incluyendo `engram` MCP y GSD).
