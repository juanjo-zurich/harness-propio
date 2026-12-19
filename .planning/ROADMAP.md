# ROADMAP.md — `harness-propio`

## Milestone v1.0 — Base portátil multiagente (Completado)
- [x] **Phase 1: Hooks deterministas, puente Claude Code y reglas** (`60b4bcc`)
  - `hooks/pre_tool_guard.py`, `hooks/session_context.py`, `hooks/stop_verify_gate.py`, `hooks/verify.template.sh`, `hooks.json`, `adapters/claude-code/hook_bridge.py`, `rules/*.md`, `tests/test_hooks.py`.
- [x] **Phase 2: Instalador unificado, 6 adaptadores (incl. Freebuff), catálogo y doctor** (`60b4bcc`)
  - `install.sh`, `scripts/install-deps.sh`, `scripts/install-skills.sh`, `scripts/config_merge.py`, `scripts/doctor.sh`, `adapters/{antigravity,claude-code,cursor,codex,opencode,freebuff}/install.sh`, `skills/manifest.json`, `skills/bundled/*`, `mcp/mcp_config.template.json`, `.env.example`, `tests/test_installer.py`.
- [x] **Phase 3: Documentación, higiene Git, `/gauntlet-loop` y convivencia GSD** (`60b4bcc`, `2469b06`)
  - `README.md`, `AGENTS.md`, `LICENSE`, `.gitignore`, `scripts/check_hygiene.py`, `scripts/verify.sh`, Opción B en `rules/gsd-auto.md` y recordatorio condicional en `hooks/session_context.py`.

## Milestone v1.1 — Publicación, CI y ciclo de vida (Planificable)
- [x] **Phase 4: Publicación en GitHub y CI automatizada** (`PUB-01`, `CI-01`)
  - Configurar remoto `origin`, publicar `main`, crear `.github/workflows/verify.yml` (macOS + Linux).
- [x] **Phase 5: Ciclo de vida (`--uninstall`, `--update` y drift)** (`LIFE-01`, `LIFE-02`)
  - Implementar desinstalación limpia usando respaldos `.bak.<timestamp>`, actualización idempotente y detección de *drift* en `doctor.sh`.
- [ ] **Phase 6: Pruebas E2E multi-SO y mantenimiento de catálogo** (`E2E-01`)
  - Catálogo `owner/repo`, propagación GSD, `--global-git-hooks`, `--with-optional-mcps` y fallback binario de Engram completados; pendiente verificación E2E real con Freebuff, Claude Code y Codex en máquina limpia.
