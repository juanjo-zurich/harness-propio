#!/usr/bin/env python3
"""Antigravity PreToolUse hook: blocks secrets, .env edits, and dangerous commands.

Set HARNESS_HOOKS_ENABLED=0 (or false/no/off) to bypass at runtime without editing config.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

DISABLED_VALUES = frozenset({"0", "false", "no", "off"})

SAFE_ENV_NAMES = frozenset({
    ".env.example",
    ".env.sample",
    ".env.template",
    ".env.dist",
})

WRITE_TOOL_NAMES = frozenset({
    "write_file",
    "write_to_file",
    "edit_file",
    "replace_file_content",
    "multi_replace_file_content",
})

PLACEHOLDER_MARKERS = (
    "EXAMPLE",
    "YOUR_",
    "REPLACE_ME",
    "DUMMY",
    "PLACEHOLDER",
)

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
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

PROTECTED_BRANCHES = frozenset({"main", "master"})

MKFS_RE = re.compile(r"(?:^|[;&|]\s*)(?:sudo\s+)?mkfs(?:\.[A-Za-z0-9_-]+)?\b")
DD_DEV_RE = re.compile(r"(?:^|[;&|]\s*)(?:sudo\s+)?dd\b[^;&|]*\bof=/dev/")
FORK_BOMB_RE = re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:")
PIPE_SHELL_RE = re.compile(r"\b(?:curl|wget)\b[^;&|]*\|\s*(?:sudo\s+)?(?:ba|z)?sh\b")
SQL_DESTRUCTIVE_RE = re.compile(
    r"\b(?:DROP\s+(?:TABLE|DATABASE)|TRUNCATE\s+TABLE)\b",
    re.IGNORECASE,
)


def hooks_disabled() -> bool:
    return os.environ.get("HARNESS_HOOKS_ENABLED", "1").strip().lower() in DISABLED_VALUES


def _extract_path(args: dict[str, Any]) -> str:
    for key in ("Path", "TargetFile", "path"):
        value = args.get(key)
        if isinstance(value, str):
            return value
    return ""


def _extract_written_texts(args: dict[str, Any]) -> list[str]:
    texts: list[str] = []
    for key in ("Content", "CodeContent", "Replacement", "ReplacementContent"):
        value = args.get(key)
        if isinstance(value, str):
            texts.append(value)

    for list_key in ("Edits", "ReplacementChunks"):
        items = args.get(list_key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    for key in ("Replacement", "ReplacementContent"):
                        value = item.get(key)
                        if isinstance(value, str):
                            texts.append(value)
    return texts


def is_protected_env_path(path: str) -> bool:
    """Returns True if path targets a real .env file rather than a safe template."""
    if not path:
        return False
    basename = os.path.basename(path).lower()
    if basename in SAFE_ENV_NAMES:
        return False
    return basename == ".env" or basename.startswith(".env.")


def _is_test_fixture_path(path: str) -> bool:
    normalized = path.replace("\\", "/")
    return (
        "/hooks/tests/" in normalized
        or normalized.endswith("/tests/test_hooks.py")
        or normalized.endswith("tests/test_hooks.py")
    )


def _is_placeholder_match(text: str, match: re.Match[str]) -> bool:
    line_start = text.rfind("\n", 0, match.start()) + 1
    line_end = text.find("\n", match.end())
    if line_end == -1:
        line_end = len(text)
    line_upper = text[line_start:line_end].upper()
    return any(marker in line_upper for marker in PLACEHOLDER_MARKERS)


def scan_secrets(text: str, path: str = "") -> str | None:
    """Scans content for high-confidence secrets; returns category name or None."""
    if not text or _is_test_fixture_path(path):
        return None
    for category, pattern in SECRET_PATTERNS:
        for match in pattern.finditer(text):
            if not _is_placeholder_match(text, match):
                return category
    return None


def get_current_git_branch(cwd: str) -> str | None:
    """Returns current git branch name for cwd, or None if unavailable."""
    if not cwd or not os.path.isdir(cwd):
        return None
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    branch = result.stdout.strip()
    return branch or None


def _split_shell_segments(command: str) -> list[str]:
    """Splits a shell command line into top-level segments ignoring quotes."""
    segments: list[str] = []
    current: list[str] = []
    quote: str | None = None
    escaped = False
    i = 0
    length = len(command)

    while i < length:
        ch = command[i]
        if escaped:
            current.append(ch)
            escaped = False
            i += 1
            continue
        if ch == "\\" and quote != "'":
            current.append(ch)
            escaped = True
            i += 1
            continue
        if quote is not None:
            current.append(ch)
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            current.append(ch)
            i += 1
            continue
        if ch in (";", "|", "&"):
            seg = "".join(current).strip()
            if seg:
                segments.append(seg)
            current = []
            if i + 1 < length and command[i + 1] == ch and ch in ("|", "&"):
                i += 2
            else:
                i += 1
            continue
        current.append(ch)
        i += 1

    seg = "".join(current).strip()
    if seg:
        segments.append(seg)
    return segments


def _tokenize_segment(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def _is_destructive_rm(tokens: list[str]) -> bool:
    if not tokens:
        return False
    idx = 1 if tokens[0] == "sudo" and len(tokens) > 1 else 0
    if tokens[idx] != "rm":
        return False

    recursive = False
    targets: list[str] = []
    after_double_dash = False

    for token in tokens[idx + 1 :]:
        if after_double_dash:
            targets.append(token)
            continue
        if token == "--":
            after_double_dash = True
            continue
        if token.startswith("--"):
            if token == "--recursive":
                recursive = True
            continue
        if token.startswith("-") and len(token) > 1:
            if "r" in token or "R" in token:
                recursive = True
            continue
        targets.append(token)

    if not recursive:
        return False

    dangerous_targets = frozenset({
        "/",
        "/*",
        "~",
        "~/",
        "~/*",
        "$HOME",
        "$HOME/",
        "$HOME/*",
        "${HOME}",
        "${HOME}/",
        "${HOME}/*",
        ".",
        "./",
        "..",
        "../",
        "../*",
    })
    for target in targets:
        cleaned = target.strip()
        if cleaned in dangerous_targets:
            return True
        if cleaned.startswith("/") and cleaned.rstrip("/") == "":
            return True
    return False


def _targets_protected_branch(args: list[str]) -> bool:
    positional: list[str] = []
    skip_next = False
    for arg in args:
        if skip_next:
            skip_next = False
            continue
        if arg in ("-o", "--push-option", "--repo", "--exec", "--receive-pack"):
            skip_next = True
            continue
        if arg.startswith("-"):
            continue
        positional.append(arg)

    for refspec in positional[1:]:
        dest = refspec.split(":")[-1]
        if dest.startswith("refs/heads/"):
            dest = dest[len("refs/heads/") :]
        if dest.lstrip("+") in PROTECTED_BRANCHES:
            return True
    return False


def _has_no_verify_flag(subcmd: str, subargs: list[str]) -> bool:
    for arg in subargs:
        if arg == "--":
            break
        if arg == "--no-verify":
            return True
        if subcmd == "commit" and arg.startswith("-") and not arg.startswith("--") and "n" in arg[1:]:
            return True
    return False


def _inspect_git_segment(tokens: list[str], cwd: str) -> dict[str, str] | None:
    if not tokens:
        return None
    idx = 0
    if tokens[idx] == "sudo":
        idx += 1
    if idx >= len(tokens) or tokens[idx] != "git":
        return None
    idx += 1

    git_cwd = cwd
    while idx < len(tokens) and tokens[idx].startswith("-"):
        flag = tokens[idx]
        if flag == "-C" and idx + 1 < len(tokens):
            candidate = tokens[idx + 1]
            git_cwd = candidate if os.path.isabs(candidate) else os.path.join(cwd, candidate)
            idx += 2
        elif flag in ("-c", "--git-dir", "--work-tree") and idx + 1 < len(tokens):
            idx += 2
        else:
            idx += 1

    if idx >= len(tokens):
        return None

    subcmd = tokens[idx]
    subargs = tokens[idx + 1 :]

    if subcmd == "push":
        has_force_hard = any(
            arg in ("-f", "--force") or (arg.startswith("-") and not arg.startswith("--") and "f" in arg[1:])
            for arg in subargs
        )
        has_force_lease = any(arg.startswith("--force-with-lease") for arg in subargs)
        targets_protected = _targets_protected_branch(subargs)
        current_branch = get_current_git_branch(git_cwd)
        on_protected = current_branch in PROTECTED_BRANCHES

        if has_force_hard and (targets_protected or on_protected):
            return {
                "decision": "deny",
                "reason": "Bloqueado: `git push --force` directo sobre `main`/`master` está prohibido.",
            }
        if has_force_hard or has_force_lease:
            return {
                "decision": "force_ask",
                "reason": "Confirmación requerida: vas a ejecutar un `git push` forzado.",
            }
        if _has_no_verify_flag(subcmd, subargs):
            return {
                "decision": "force_ask",
                "reason": "Confirmación requerida: `git push --no-verify` omite los hooks de seguridad.",
            }
        if targets_protected or on_protected:
            branch_label = current_branch if on_protected else "main/master"
            return {
                "decision": "force_ask",
                "reason": f"Confirmación requerida: vas a ejecutar `git push` directo a `{branch_label}`.",
            }

    elif subcmd == "commit":
        if _has_no_verify_flag(subcmd, subargs):
            return {
                "decision": "force_ask",
                "reason": "Confirmación requerida: `git commit --no-verify` omite las comprobaciones previas.",
            }
        current_branch = get_current_git_branch(git_cwd)
        if current_branch in PROTECTED_BRANCHES:
            return {
                "decision": "force_ask",
                "reason": f"Confirmación requerida: vas a hacer `git commit` directo en `{current_branch}`.",
            }

    elif subcmd == "reset" and "--hard" in subargs:
        return {
            "decision": "force_ask",
            "reason": "Confirmación requerida: `git reset --hard` descarta cambios sin guardar.",
        }

    elif subcmd == "clean":
        has_force = any(
            arg == "--force" or (arg.startswith("-") and not arg.startswith("--") and "f" in arg[1:])
            for arg in subargs
        )
        if has_force:
            return {
                "decision": "force_ask",
                "reason": "Confirmación requerida: `git clean -f` borra archivos no rastreados de forma irreversible.",
            }

    return None


def inspect_shell_command(command: str, cwd: str) -> dict[str, str]:
    """Inspects a shell command and returns a PreToolUse decision dict."""
    if not command:
        return {}

    if FORK_BOMB_RE.search(command):
        return {
            "decision": "deny",
            "reason": "Bloqueado: se detectó un patrón de fork bomb peligroso.",
        }
    if MKFS_RE.search(command):
        return {
            "decision": "deny",
            "reason": "Bloqueado: comando de formateo `mkfs` no permitido.",
        }
    if DD_DEV_RE.search(command):
        return {
            "decision": "deny",
            "reason": "Bloqueado: escritura directa con `dd` sobre `/dev/` no permitida.",
        }
    if PIPE_SHELL_RE.search(command):
        return {
            "decision": "deny",
            "reason": "Bloqueado: ejecutar scripts remotos directamente (`curl/wget | sh`) no está permitido.",
        }

    pending_force_ask: dict[str, str] | None = None
    segments = _split_shell_segments(command)
    for segment in segments:
        tokens = _tokenize_segment(segment)
        if _is_destructive_rm(tokens):
            return {
                "decision": "deny",
                "reason": "Bloqueado: `rm` recursivo sobre ruta crítica o relativa peligrosa no permitido.",
            }
        git_decision = _inspect_git_segment(tokens, cwd)
        if git_decision:
            if git_decision["decision"] == "deny":
                return git_decision
            if pending_force_ask is None:
                pending_force_ask = git_decision

    if pending_force_ask is not None:
        return pending_force_ask

    if SQL_DESTRUCTIVE_RE.search(command):
        return {
            "decision": "force_ask",
            "reason": "Confirmación requerida: se detectó una sentencia SQL destructiva (DROP/TRUNCATE).",
        }

    return {}


_EGM_DOC_BASENAMES = frozenset({"license", "license.md", "license.txt", ".gitignore"})


def _egm_enforce_disabled() -> bool:
    return os.environ.get("HARNESS_EGM_ENFORCE", "1").strip().lower() in DISABLED_VALUES


def _get_egm_min_files() -> int:
    raw = os.environ.get("HARNESS_EGM_MIN_FILES", "4").strip()
    try:
        val = int(raw)
        return val if val >= 0 else 4
    except ValueError:
        return 4


def _is_pure_doc_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    low = norm.lower()
    if low.startswith("docs/designs/") or "/docs/designs/" in low:
        return True
    base = os.path.basename(low)
    return base.endswith(".md") or base in _EGM_DOC_BASENAMES


def _find_git_root_for_path(path: str, payload: dict[str, Any]) -> str | None:
    candidates: list[str] = []
    if path and os.path.isabs(path):
        probe = Path(path).parent
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        if probe.is_dir():
            candidates.append(str(probe))
    raw_cwd = payload.get("cwd")
    if isinstance(raw_cwd, str) and raw_cwd:
        candidates.append(raw_cwd)
    ws_paths = payload.get("workspacePaths")
    if isinstance(ws_paths, list) and ws_paths and isinstance(ws_paths[0], str):
        candidates.append(ws_paths[0])
    for cand in candidates:
        if not os.path.isdir(cand):
            continue
        try:
            res = subprocess.run(
                ["git", "rev-parse", "--show-toplevel"],
                cwd=cand,
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    return None


def _repo_has_egm_artifacts(repo_root: str) -> bool:
    designs = Path(repo_root) / "docs" / "designs"
    if designs.is_dir() and any(designs.glob("*.md")):
        return True
    return any((Path(repo_root) / n).is_file() for n in ("concepts_brief.md", "design_draft.md"))


def _check_egm_write_gate(path: str, payload: dict[str, Any]) -> dict[str, str]:
    """Asks for confirmation when the Nth code file is edited without an EGM spec."""
    if _egm_enforce_disabled():
        return {}
    min_files = _get_egm_min_files()
    if min_files <= 0 or not path or _is_pure_doc_path(path):
        return {}
    repo_root = _find_git_root_for_path(path, payload)
    if not repo_root or _repo_has_egm_artifacts(repo_root):
        return {}
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain", "-uall"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    code_files: set[str] = set()
    for line in res.stdout.splitlines():
        if len(line) < 4:
            continue
        part = line[3:].strip()
        if " -> " in part:
            part = part.split(" -> ", 1)[1].strip()
        part = part.strip('"')
        if part and not _is_pure_doc_path(part):
            code_files.add(part)
    target = path
    if os.path.isabs(path):
        try:
            target = os.path.relpath(os.path.realpath(path), os.path.realpath(repo_root))
        except ValueError:
            target = path
    if not target.startswith(".."):
        code_files.add(target.replace("\\", "/"))
    if len(code_files) >= min_files:
        return {
            "decision": "force_ask",
            "reason": (
                f"Confirmación EGM requerida: vas a editar {len(code_files)} archivos de código sin "
                "especificación en `docs/designs/`. Lee `plugins/egm/skills/egm-brainstorm/SKILL.md` -> "
                "`egm-draft` -> `egm-review` (revisores Goldfish) antes de continuar, o aprueba si es "
                "`/gauntlet-loop` / excepción (`HARNESS_EGM_ENFORCE=0`)."
            ),
        }
    return {}


def evaluate_pre_tool_use(payload: dict[str, Any]) -> dict[str, str]:
    """Evaluates a PreToolUse stdin payload and returns the protojson output dict."""
    if hooks_disabled():
        return {}

    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return {}

    tool_name = str(tool_call.get("name") or "").lower()
    args = tool_call.get("args")
    if not isinstance(args, dict):
        return {}

    if tool_name in WRITE_TOOL_NAMES:
        path = _extract_path(args)
        if is_protected_env_path(path):
            return {
                "decision": "deny",
                "reason": (
                    "Bloqueado: no se permite editar directamente archivos `.env` "
                    "(solo plantillas como `.env.example`)."
                ),
            }
        for text in _extract_written_texts(args):
            category = scan_secrets(text, path)
            if category is not None:
                return {
                    "decision": "deny",
                    "reason": (
                        f"Bloqueado: se detectó un posible secreto ({category}) en el contenido. "
                        "Usa variables de entorno o !secret."
                    ),
                }
        return _check_egm_write_gate(path, payload)

    if tool_name == "run_command":
        command = ""
        for key in ("CommandLine", "commandLine", "command"):
            value = args.get(key)
            if isinstance(value, str):
                command = value
                break
        cwd = ""
        raw_cwd = payload.get("cwd")
        if isinstance(raw_cwd, str) and raw_cwd:
            cwd = raw_cwd
        else:
            ws_paths = payload.get("workspacePaths")
            if isinstance(ws_paths, list) and ws_paths and isinstance(ws_paths[0], str):
                cwd = ws_paths[0]
        return inspect_shell_command(command, cwd)

    return {}


def main() -> int:
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            sys.stdout.write("{}\n")
            return 0
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            sys.stdout.write("{}\n")
            return 0
        result = evaluate_pre_tool_use(payload)
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    except Exception:
        # Fail open: never break tool calls due to an unexpected hook error.
        sys.stdout.write("{}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
