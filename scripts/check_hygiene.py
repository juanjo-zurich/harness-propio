#!/usr/bin/env python3
"""Repository hygiene checker: enforces zero secrets, zero personal paths, valid JSON,
executable script permissions, and valid YAML frontmatter on rules and bundled skills.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = frozenset({
    ".git",
    ".blind-staging",
    ".gauntlet",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
})

TEXT_SUFFIXES = frozenset({
    ".py",
    ".sh",
    ".md",
    ".mdc",
    ".json",
    ".toml",
    ".yaml",
    ".yml",
    ".txt",
    ".example",
})

REQUIRED_JSON_FILES = (
    "hooks.json",
    "skills/manifest.json",
    "mcp/mcp_config.template.json",
)

EXECUTABLE_GLOBS = (
    "install.sh",
    "scripts/*.sh",
    "scripts/check_hygiene.py",
    "scripts/lifecycle.py",
    "hooks/*.py",
    "hooks/verify.template.sh",
    "adapters/*/install.sh",
    "adapters/*/hook_bridge.py",
)

# Avoid embedding the literal username pattern directly in code by matching generic home dirs
# against the current user's username or hardcoded /Users/<name>/ / /home/<name>/ paths.
_HARDCODED_HOME_RE = re.compile(r"/(?:Users|home)/([A-Za-z0-9._-]+)/")
_ALLOWED_HOME_NAMES = frozenset({"user", "username", "tu-usuario", "your-user", "runner", "root"})

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "clave privada PEM",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"),
    ),
    (
        "token de GitHub",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{30,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    ),
    (
        "clave de acceso AWS",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    ),
    (
        "clave de API de Google",
        re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ),
    (
        "clave live de OpenAI/Stripe",
        re.compile(r"\b(?:sk-(?:live|proj)-[A-Za-z0-9_-]{20,}|sk_live_[0-9a-zA-Z]{24,})\b"),
    ),
    (
        "token de Slack",
        re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"),
    ),
    (
        "token JWT HASS_TOKEN literal",
        re.compile(r"HASS_TOKEN\s*[:=]\s*[\"']?eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}"),
    ),
)

_PLACEHOLDER_MARKERS = ("EXAMPLE", "YOUR_", "REPLACE_ME", "DUMMY", "PLACEHOLDER")


def _iter_repo_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            files.append(Path(dirpath) / name)
    return files


def _is_test_fixture(rel: str) -> bool:
    return rel.startswith("tests/") or rel == "scripts/check_hygiene.py"


def _has_placeholder(text: str, match: re.Match[str]) -> bool:
    start = text.rfind("\n", 0, match.start()) + 1
    end = text.find("\n", match.end())
    if end == -1:
        end = len(text)
    line_upper = text[start:end].upper()
    return any(marker in line_upper for marker in _PLACEHOLDER_MARKERS)


def _check_frontmatter(path: Path, required_keys: tuple[str, ...]) -> str | None:
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---\n"):
        return "falta frontmatter YAML inicial ('---')"
    end_idx = text.find("\n---", 4)
    if end_idx == -1:
        return "frontmatter YAML sin cierre ('---')"
    block = text[4:end_idx]
    for key in required_keys:
        if not re.search(rf"(?m)^{re.escape(key)}\s*:", block):
            return f"falta clave '{key}' en frontmatter YAML"
    return None


def main() -> int:
    errors: list[str] = []
    files = _iter_repo_files(ROOT)

    # 1. Secret & hardcoded personal path scan
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        basename = path.name.lower()
        if (basename == ".env" or basename.startswith(".env.")) and basename not in {
            ".env.example",
            ".env.sample",
            ".env.template",
        }:
            errors.append(f"[secreto] archivo de entorno real detectado: {rel}")
            continue

        if path.suffix.lower() not in TEXT_SUFFIXES and path.name not in {".gitignore", "LICENSE"}:
            continue

        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue

        if not _is_test_fixture(rel):
            for category, pattern in _SECRET_PATTERNS:
                for match in pattern.finditer(text):
                    if not _has_placeholder(text, match):
                        errors.append(f"[secreto] posible {category} en {rel}")
                        break

        for match in _HARDCODED_HOME_RE.finditer(text):
            user_seg = match.group(1)
            if user_seg.lower() not in _ALLOWED_HOME_NAMES and not user_seg.startswith("<"):
                errors.append(f"[ruta-personal] ruta local '/.../ {user_seg}/' en {rel}")
                break

    # 2. Required JSON validity
    for rel_json in REQUIRED_JSON_FILES:
        json_path = ROOT / rel_json
        if not json_path.is_file():
            errors.append(f"[json] falta archivo requerido: {rel_json}")
            continue
        try:
            parsed = json.loads(json_path.read_text(encoding="utf-8"))
            if not isinstance(parsed, dict):
                errors.append(f"[json] {rel_json} debe ser un objeto JSON")
        except json.JSONDecodeError as exc:
            errors.append(f"[json] sintaxis inválida en {rel_json}: {exc.msg}")

    # 3. Executable bits on shell/python entrypoints
    for pattern in EXECUTABLE_GLOBS:
        matches = sorted(ROOT.glob(pattern))
        for script in matches:
            if script.is_file() and not os.access(script, os.X_OK):
                rel = script.relative_to(ROOT).as_posix()
                errors.append(f"[permisos] falta +x en {rel}")

    # 4. YAML frontmatter on rules and bundled skills
    for rule in sorted((ROOT / "rules").glob("*.md")):
        issue = _check_frontmatter(rule, ("trigger", "description"))
        if issue:
            errors.append(f"[frontmatter] {rule.relative_to(ROOT).as_posix()}: {issue}")

    for skill_md in sorted((ROOT / "skills" / "bundled").glob("*/SKILL.md")):
        issue = _check_frontmatter(skill_md, ("name", "description"))
        if issue:
            errors.append(f"[frontmatter] {skill_md.relative_to(ROOT).as_posix()}: {issue}")

    # 5. Cross-check skills/manifest.json bundled entries exist and skills-cli entries use owner/repo
    manifest_path = ROOT / "skills" / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            skills = manifest.get("skills", []) if isinstance(manifest, dict) else []
            for entry in skills:
                if not isinstance(entry, dict):
                    continue
                kind = entry.get("kind")
                src = str(entry.get("source", "")).strip()
                if kind == "bundled":
                    if not src or not (ROOT / src / "SKILL.md").is_file():
                        errors.append(f"[manifest] skill bundled inexistente: {entry.get('id')} -> {src}")
                elif kind == "skills-cli":
                    parts = src.split("/")
                    if len(parts) != 2 or not parts[0] or not parts[1] or any(ch.isspace() for ch in src):
                        errors.append(f"[manifest] entrada skills-cli debe usar 'owner/repo': {entry.get('id')} -> {src}")
        except (OSError, json.JSONDecodeError):
            pass

    if errors:
        print("check_hygiene: FAILED")
        for err in errors:
            print(f"  - {err}")
        return 1

    print(f"check_hygiene: PASSED ({len(files)} archivos analizados, 0 secretos, 0 rutas personales)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
