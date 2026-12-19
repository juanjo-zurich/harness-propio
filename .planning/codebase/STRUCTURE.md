# STRUCTURE.md

```text
harness-propio/
├── .env.example                 # Plantilla segura de variables de entorno (solo placeholders)
├── .gitignore                   # Ignora .env*, claves, DBs, respaldos, temporales y cachés
├── AGENTS.md                    # Punto de entrada multiagente (fusionado por adaptadores)
├── LICENSE                      # Licencia MIT (skills bundled conservan su licencia upstream)
├── README.md                    # Documentación completa en español de España
├── hooks.json                   # Registro nativo de hooks para Antigravity
├── install.sh                   # Instalador unificado idempotente (6 agentes)
├── adapters/
│   ├── antigravity/install.sh   # ~/.gemini/config | .agents/ (hooks con rutas absolutas)
│   ├── claude-code/
│   │   ├── hook_bridge.py       # Traductor de eventos Claude Code -> hooks/*.py
│   │   └── install.sh           # ~/.claude | .claude/
│   ├── codex/install.sh         # ~/.codex | .codex/ + AGENTS.md + config.toml
│   ├── cursor/install.sh        # ~/.cursor | .cursor/ (rules/*.mdc + mcp.json)
│   ├── freebuff/install.sh      # ~/.agents | .agents/mcp.json + AGENTS.md + skills/
│   └── opencode/install.sh      # ~/.config/opencode | opencode.json + AGENTS.md
├── hooks/
│   ├── pre_tool_guard.py        # Guardia PreToolUse
│   ├── session_context.py       # Inyector SessionStart (<3800 B)
│   ├── stop_verify_gate.py      # Puerta Stop (verify.sh + stack + Engram)
│   └── verify.template.sh       # Plantilla opt-in de verificación
├── mcp/
│   └── mcp_config.template.json # Engram activo + plantillas opcionales con ${ENV_VAR}
├── rules/
│   ├── engineering-standards.md # Seguridad, flujo 3 fases, UI 4 estados + ARIA
│   ├── engram-mandatory.md      # Protocolo obligatorio Engram MCP
│   └── gsd-auto.md              # Enrutado automático GSD + convivencia /gauntlet-loop
├── scripts/
│   ├── check_hygiene.py         # Escáner de secretos, rutas personales, JSON, +x y frontmatter
│   ├── config_merge.py          # Fusor atómico JSON/TOML/Markdown con respaldo
│   ├── doctor.sh                # Diagnóstico de binarios y 6 agentes (--json)
│   ├── install-deps.sh          # Dependencias base, Engram, Freebuff y extras full
│   ├── install-skills.sh        # Skills bundled, --from-local, GSD y catálogo
│   └── verify.sh                # Puerta oficial (typecheck, lint, test)
├── skills/
│   ├── manifest.json            # Catálogo completo por perfiles y packs
│   └── bundled/
│       ├── deep-research/       # Skill Apache-2.0
│       └── gauntlet-loop/       # Skill CC-BY-4.0 + scripts/blind_pair.py
└── tests/
    ├── test_hooks.py            # 26 tests unitarios (hooks + hook_bridge)
    └── test_installer.py        # 5 tests de integración (6 agentes, idempotencia, dry-run)
```
