# CONCERNS.md

## Riesgos y carencias conocidas
1. **Sin comando `--uninstall` ni `--update` con detección de *drift*** (planificado en Phase 5: `LIFE-01`, `LIFE-02`): hoy la desinstalación requiere borrar archivos o restaurar `.bak.<timestamp>` manualmente.
2. **Sin CI en GitHub Actions todavía** (planificado en Phase 4: `CI-01`): las pruebas solo se han verificado en macOS local; falta matriz macOS + Linux.
3. **Dependencia de red para skills externas y GSD**: `npx get-shit-done-cc@latest` y `npx skills add ...` dependen de disponibilidad upstream y versiones flotantes (`@latest`).
4. **Plugins nativos de Antigravity no automatizables por CLI**: `chrome-devtools-plugin`, `video-motion-studio`, `google-cloud-developer`, `context7` y `gdrive` deben activarse desde el Plugins Manager.
5. **Hooks automáticos solo en Antigravity y Claude Code**: Cursor, Codex, OpenCode y Freebuff reciben reglas, `AGENTS.md`, skills y MCP de Engram, pero no ejecutan `PreToolUse`/`Stop` nativamente desde este harness.
6. **Validación E2E con clientes reales pendiente** (`E2E-01`): las instalaciones en los 6 agentes se verificaron con `HOME` temporal y `doctor.sh`, no arrancando aún una sesión interactiva completa de Freebuff/Codex/OpenCode desde cero.
