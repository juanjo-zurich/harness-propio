#!/usr/bin/env python3
"""Antigravity PreToolUse hook: blocks secrets, .env edits, dangerous commands, and bypasses.

Inherited HARNESS_HOOKS_ENABLED=0 (or false/no/off) acts as the user's kill-switch.
Inline attempts inside shell commands (e.g. HARNESS_HOOKS_ENABLED=0 git commit) trigger force_ask.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import _common  # noqa: E402

WRITE_TOOL_NAMES = frozenset({
    "write_file",
    "write_to_file",
    "edit_file",
    "replace_file_content",
    "multi_replace_file_content",
})

# Re-export helpers kept for callers/tests importing pre_tool_guard directly.
DISABLED_VALUES = _common.DISABLED_VALUES
SAFE_ENV_NAMES = _common.SAFE_ENV_NAMES
SECRET_PATTERNS = _common.SECRET_PATTERNS
is_protected_env_path = _common.is_protected_env_path
scan_secrets = _common.scan_secrets

PROTECTED_BRANCHES = frozenset({"main", "master"})
_BYPASS_ENV_NAMES = frozenset({"HARNESS_HOOKS_ENABLED", "HARNESS_EGM_ENFORCE", "HARNESS_EGM_MIN_FILES"})
_ENV_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.DOTALL)
_FORK_BOMB_RE = re.compile(r":\s*\(\s*\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:")
_PROC_SUB_FETCH_RE = re.compile(
    r"\b(?:bash|sh|zsh|dash|ksh)\s+(?:-\w+\s+)*<\(\s*(?:curl|wget)\b",
    re.IGNORECASE,
)
_SQL_DESTRUCTIVE_RE = re.compile(r"\b(?:DROP\s+(?:TABLE|DATABASE|SCHEMA)|TRUNCATE\s+TABLE)\b", re.IGNORECASE)
_SHELL_NAMES = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
_BENIGN_TEXT_CMDS = frozenset({"echo", "printf", "grep", "egrep", "fgrep", "rg", "cat", "sed"})
_DOWNLOAD_CMDS = frozenset({"curl", "wget"})
_MAX_SHELL_DEPTH = 2


def hooks_disabled() -> bool:
    return _common.hooks_disabled()


def _extract_path(args: dict[str, Any]) -> str:
    for key in ("Path", "TargetFile", "path", "file_path"):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _extract_written_texts(args: dict[str, Any]) -> list[str]:
    texts: list[str] = []
    for key in ("Content", "CodeContent", "Replacement", "content", "new_string", "newString"):
        value = args.get(key)
        if isinstance(value, str) and value:
            texts.append(value)
    edits = args.get("Edits") or args.get("ReplacementChunks")
    if isinstance(edits, list):
        for item in edits:
            if not isinstance(item, dict):
                continue
            for key in ("Replacement", "ReplacementContent", "Content", "new_string"):
                value = item.get(key)
                if isinstance(value, str) and value:
                    texts.append(value)
    return texts


def _current_git_branch(cwd: str) -> str | None:
    if not cwd or not os.path.isdir(cwd):
        return None
    out = _common.run_git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    return out.strip() if isinstance(out, str) and out.strip() else None


def _split_shell_segments_with_ops(command: str) -> list[tuple[str, str]]:
    """Splits a shell command into (preceding_operator, segment) pairs ignoring quotes."""
    segments: list[tuple[str, str]] = []
    current: list[str] = []
    quote: str | None = None
    escaped = False
    prev_op = ""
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
        if ch in ("\n", "\r", ";", "|", "&"):
            seg = "".join(current).strip()
            if ch in ("|", "&") and i + 1 < length and command[i + 1] == ch:
                op = ch + ch
                i += 2
            elif ch in ("\n", "\r"):
                op = "\n"
                i += 1
            else:
                op = ch
                i += 1
            if seg:
                segments.append((prev_op, seg))
            current = []
            prev_op = op
            continue
        current.append(ch)
        i += 1

    seg = "".join(current).strip()
    if seg:
        segments.append((prev_op, seg))
    return segments


def _tokenize_segment(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def _is_disabling_override(name: str, value: str | None) -> bool:
    if name not in _BYPASS_ENV_NAMES:
        return False
    if value is None:
        return True  # unset
    cleaned = value.strip().lower()
    if name in ("HARNESS_HOOKS_ENABLED", "HARNESS_EGM_ENFORCE"):
        return cleaned in _common.DISABLED_VALUES
    # HARNESS_EGM_MIN_FILES: non-numeric or raised above default 4 weakens the gate
    try:
        num = int(cleaned)
    except ValueError:
        return True
    return num > 4


def _unwrap_command(tokens: list[str]) -> tuple[list[str], dict[str, str] | None]:
    """Strips interleaved VAR=val assignments, sudo, env, command, builtin, exec, nohup.

    Returns (remaining_tokens, force_ask_decision_if_bypass_env_detected).
    """
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        assign = _ENV_ASSIGN_RE.match(tok)
        if assign:
            if _is_disabling_override(assign.group(1), assign.group(2)):
                return [], {
                    "decision": "force_ask",
                    "reason": (
                        f"Confirmación requerida: el comando intenta desactivar o debilitar "
                        f"`{assign.group(1)}` inline."
                    ),
                }
            idx += 1
            continue

        exe = os.path.basename(tok)
        if exe == "export":
            for arg in tokens[idx + 1 :]:
                m = _ENV_ASSIGN_RE.match(arg)
                if m and _is_disabling_override(m.group(1), m.group(2)):
                    return [], {
                        "decision": "force_ask",
                        "reason": (
                            f"Confirmación requerida: `export` intenta desactivar o debilitar "
                            f"`{m.group(1)}`."
                        ),
                    }
            return tokens[idx:], None

        if exe == "unset":
            for arg in tokens[idx + 1 :]:
                if arg in _BYPASS_ENV_NAMES:
                    return [], {
                        "decision": "force_ask",
                        "reason": f"Confirmación requerida: `unset {arg}` debilita las guardas del harness.",
                    }
            return tokens[idx:], None

        if exe == "sudo":
            idx += 1
            while idx < len(tokens):
                opt = tokens[idx]
                if opt == "--":
                    idx += 1
                    break
                if opt in ("-u", "-g", "-h", "-p", "-C", "-U", "-T"):
                    idx += 2
                    continue
                if opt.startswith("-"):
                    idx += 1
                    continue
                break
            continue

        if exe == "env":
            idx += 1
            while idx < len(tokens):
                opt = tokens[idx]
                if opt == "--":
                    idx += 1
                    break
                if opt == "-S" and idx + 1 < len(tokens):
                    split_extra = _tokenize_segment(tokens[idx + 1])
                    tokens = split_extra + tokens[idx + 2 :]
                    idx = 0
                    break
                if opt == "-u" and idx + 1 < len(tokens):
                    if tokens[idx + 1] in _BYPASS_ENV_NAMES:
                        return [], {
                            "decision": "force_ask",
                            "reason": f"Confirmación requerida: `env -u {tokens[idx + 1]}` debilita las guardas.",
                        }
                    idx += 2
                    continue
                if opt.startswith("-u") and len(opt) > 2:
                    if opt[2:] in _BYPASS_ENV_NAMES:
                        return [], {
                            "decision": "force_ask",
                            "reason": f"Confirmación requerida: `env {opt}` debilita las guardas.",
                        }
                    idx += 1
                    continue
                if opt.startswith("--unset="):
                    var = opt.split("=", 1)[1]
                    if var in _BYPASS_ENV_NAMES:
                        return [], {
                            "decision": "force_ask",
                            "reason": f"Confirmación requerida: `env {opt}` debilita las guardas.",
                        }
                    idx += 1
                    continue
                if opt.startswith("-") and opt != "-":
                    idx += 1
                    continue
                break
            continue

        if exe in ("command", "builtin"):
            idx += 1
            while idx < len(tokens) and tokens[idx] in ("-p", "-v", "-V", "--"):
                opt = tokens[idx]
                idx += 1
                if opt == "--":
                    break
            continue

        if exe in ("exec", "nohup"):
            idx += 1
            continue

        break

    return tokens[idx:], None


def _is_destructive_rm(tokens: list[str]) -> bool:
    if not tokens or os.path.basename(tokens[0]) != "rm":
        return False

    recursive = False
    targets: list[str] = []
    after_double_dash = False

    for token in tokens[1:]:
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


def _has_force_flag(args: list[str]) -> bool:
    for arg in args:
        if arg in ("-f", "--force", "--force-with-lease", "--force-if-includes"):
            return True
        if arg.startswith("--force-with-lease=") or arg.startswith("--force-if-includes="):
            return True
        if arg.startswith("-") and not arg.startswith("--") and "f" in arg[1:]:
            return True
    for arg in args:
        if not arg.startswith("-") and ":" in arg:
            src = arg.split(":", 1)[0]
            if src.startswith("+"):
                return True
    return False


def _inspect_git_segment(tokens: list[str], cwd: str) -> dict[str, str] | None:
    if not tokens or os.path.basename(tokens[0]) != "git":
        return None

    idx = 1
    git_cwd = cwd
    pending_ask: dict[str, str] | None = None
    while idx < len(tokens):
        tok = tokens[idx]
        if tok == "-C" and idx + 1 < len(tokens):
            target = tokens[idx + 1]
            git_cwd = target if os.path.isabs(target) else os.path.join(git_cwd or os.getcwd(), target)
            idx += 2
            continue
        if tok == "-c" and idx + 1 < len(tokens):
            cfg = tokens[idx + 1].lower()
            if cfg.startswith("core.hookspath"):
                pending_ask = {
                    "decision": "force_ask",
                    "reason": "Confirmación requerida: `git -c core.hooksPath` puede omitir los hooks del harness.",
                }
            idx += 2
            continue
        if tok.startswith("--config-env=") and "core.hookspath" in tok.lower():
            pending_ask = {
                "decision": "force_ask",
                "reason": "Confirmación requerida: `--config-env` sobre `core.hooksPath` puede omitir hooks.",
            }
            idx += 1
            continue
        if tok in ("--git-dir", "--work-tree", "--namespace") and idx + 1 < len(tokens):
            idx += 2
            continue
        if tok.startswith("-"):
            idx += 1
            continue
        break

    if idx >= len(tokens):
        return pending_ask

    subcmd = tokens[idx]
    args = tokens[idx + 1 :]

    if subcmd == "push":
        branch = _current_git_branch(git_cwd)
        targets_protected = _targets_protected_branch(args) or branch in PROTECTED_BRANCHES
        if _has_force_flag(args):
            if targets_protected:
                return {
                    "decision": "deny",
                    "reason": "Bloqueado: `git push --force` directo sobre `main`/`master` no está permitido.",
                }
            return {
                "decision": "force_ask",
                "reason": "Confirmación requerida: `git push --force` reescribe historial remoto.",
            }
        if "--no-verify" in args:
            return {
                "decision": "force_ask",
                "reason": "Confirmación requerida: `git push --no-verify` omite los hooks de seguridad.",
            }
        if targets_protected:
            return {
                "decision": "force_ask",
                "reason": "Confirmación requerida: `git push` sobre rama protegida (`main`/`master`).",
            }
        return pending_ask

    if subcmd == "commit":
        if "--no-verify" in args or any(a.startswith("-") and not a.startswith("--") and "n" in a[1:] for a in args):
            return {
                "decision": "force_ask",
                "reason": "Confirmación requerida: `git commit --no-verify` omite los hooks de seguridad.",
            }
        if pending_ask is not None:
            return pending_ask
        branch = _current_git_branch(git_cwd)
        if branch in PROTECTED_BRANCHES:
            return {
                "decision": "force_ask",
                "reason": f"Confirmación requerida: `git commit` directo en la rama protegida `{branch}`.",
            }
        return None

    if subcmd == "reset" and "--hard" in args:
        return {
            "decision": "force_ask",
            "reason": "Confirmación requerida: `git reset --hard` descarta cambios sin guardar.",
        }

    if subcmd == "clean":
        has_force = any(
            a == "--force" or (a.startswith("-") and not a.startswith("--") and "f" in a[1:])
            for a in args
        )
        if has_force:
            return {
                "decision": "force_ask",
                "reason": "Confirmación requerida: `git clean -f` borra archivos no rastreados de forma irreversible.",
            }

    return pending_ask


def _inspect_shell_inner(command: str, cwd: str, depth: int) -> dict[str, str]:
    if not command or depth > _MAX_SHELL_DEPTH:
        return {}

    if _FORK_BOMB_RE.search(command):
        return {
            "decision": "deny",
            "reason": "Bloqueado: se detectó un patrón de fork bomb peligroso.",
        }
    if _PROC_SUB_FETCH_RE.search(command):
        return {
            "decision": "deny",
            "reason": "Bloqueado: ejecutar scripts remotos mediante sustitución de proceso no está permitido.",
        }

    pending_force_ask: dict[str, str] | None = None
    segments = _split_shell_segments_with_ops(command)
    prev_exe = ""

    for prev_op, segment in segments:
        raw_tokens = _tokenize_segment(segment)
        tokens, bypass_ask = _unwrap_command(raw_tokens)
        if bypass_ask is not None and pending_force_ask is None:
            pending_force_ask = bypass_ask
        if not tokens:
            prev_exe = ""
            continue

        exe = os.path.basename(tokens[0]).lower()

        # Pipe from curl/wget into shell interpreter
        if prev_op == "|" and prev_exe in _DOWNLOAD_CMDS and exe in _SHELL_NAMES:
            return {
                "decision": "deny",
                "reason": "Bloqueado: ejecutar scripts remotos directamente (`curl/wget | sh`) no está permitido.",
            }

        # Nested shell (-c) or eval
        if exe in _SHELL_NAMES:
            for i, arg in enumerate(tokens[1:], start=1):
                if arg in ("-c", "-lc", "-ic") and i + 1 < len(tokens):
                    inner = _inspect_shell_inner(tokens[i + 1], cwd, depth + 1)
                    if inner.get("decision") == "deny":
                        return inner
                    if inner.get("decision") == "force_ask" and pending_force_ask is None:
                        pending_force_ask = inner
                    break
        elif exe == "eval" and len(tokens) > 1:
            inner = _inspect_shell_inner(" ".join(tokens[1:]), cwd, depth + 1)
            if inner.get("decision") == "deny":
                return inner
            if inner.get("decision") == "force_ask" and pending_force_ask is None:
                pending_force_ask = inner

        # Destructive filesystem commands on real command tokens
        if _is_destructive_rm(tokens):
            return {
                "decision": "deny",
                "reason": "Bloqueado: `rm` recursivo sobre ruta crítica o relativa peligrosa no permitido.",
            }
        if exe == "xargs" and _is_destructive_rm(tokens[1:]):
            return {
                "decision": "deny",
                "reason": "Bloqueado: `xargs rm` recursivo peligroso no permitido.",
            }
        if exe == "find" and "-delete" in tokens[1:] and any(t == "/" for t in tokens[1:]):
            return {
                "decision": "deny",
                "reason": "Bloqueado: `find / -delete` no está permitido.",
            }
        if exe == "mkfs" or exe.startswith("mkfs."):
            return {
                "decision": "deny",
                "reason": "Bloqueado: comando de formateo `mkfs` no permitido.",
            }
        if exe == "dd" and any(t.startswith("of=/dev/") for t in tokens[1:]):
            return {
                "decision": "deny",
                "reason": "Bloqueado: escritura directa con `dd` sobre `/dev/` no permitida.",
            }

        # Git guard
        git_decision = _inspect_git_segment(tokens, cwd)
        if git_decision:
            if git_decision["decision"] == "deny":
                return git_decision
            if pending_force_ask is None:
                pending_force_ask = git_decision

        # SQL destructive check only on non-benign, non-git-commit segments
        is_git_commit = exe == "git" and "commit" in tokens[1:4]
        if not is_git_commit and exe not in _BENIGN_TEXT_CMDS and _SQL_DESTRUCTIVE_RE.search(segment):
            if pending_force_ask is None:
                pending_force_ask = {
                    "decision": "force_ask",
                    "reason": "Confirmación requerida: se detectó una sentencia SQL destructiva (DROP/TRUNCATE).",
                }

        prev_exe = exe

    return pending_force_ask or {}


def inspect_shell_command(command: str, cwd: str = "") -> dict[str, str]:
    """Inspects a shell command and returns a PreToolUse decision dict."""
    return _inspect_shell_inner(command, cwd, depth=0)


def _resolve_cwd_candidates(path: str, payload: dict[str, Any]) -> list[str]:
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
    return candidates


def _check_egm_write_gate(path: str, payload: dict[str, Any]) -> dict[str, str]:
    """Asks confirmation when editing the Nth code file without an approved docs/designs/*.md."""
    if _common.is_egm_enforce_disabled():
        return {}
    min_files = _common.get_egm_min_files()
    if min_files <= 0 or not path or _common.is_pure_doc_path(path):
        return {}

    repo_root: str | None = None
    for cand in _resolve_cwd_candidates(path, payload):
        found = _common.find_git_root(cand)
        if found:
            repo_root = found
            break
    if not repo_root or _common.has_approved_egm_design(repo_root):
        return {}

    raw_status = _common.run_git(repo_root, "status", "--porcelain", "-uall")
    if not isinstance(raw_status, str):
        return {}

    code_files: set[str] = set()
    for line in raw_status.splitlines():
        if len(line) < 4:
            continue
        part = line[3:].strip()
        if " -> " in part:
            part = part.split(" -> ", 1)[1].strip()
        part = part.strip('"')
        if part and not _common.is_pure_doc_path(part):
            code_files.add(part)

    base_cwd = str(payload.get("cwd") or "")
    if not base_cwd:
        ws_paths = payload.get("workspacePaths")
        if isinstance(ws_paths, list) and ws_paths and isinstance(ws_paths[0], str):
            base_cwd = ws_paths[0]
    abs_target = path if os.path.isabs(path) else os.path.join(base_cwd or repo_root, path)
    try:
        rel_target = os.path.relpath(os.path.realpath(abs_target), os.path.realpath(repo_root))
    except ValueError:
        rel_target = path
    rel_target = rel_target.replace("\\", "/")
    if not rel_target.startswith("..") and not _common.is_pure_doc_path(rel_target):
        code_files.add(rel_target)

    if len(code_files) >= min_files:
        return {
            "decision": "force_ask",
            "reason": (
                f"Confirmación EGM requerida: vas a editar {len(code_files)} archivos de código sin "
                "especificación aprobada en `docs/designs/*.md`. Lee "
                "`plugins/egm/skills/egm-brainstorm/SKILL.md` -> `egm-draft` -> `egm-review` "
                "(revisores Goldfish) antes de continuar, o aprueba si es `/gauntlet-loop` / excepción "
                "(`HARNESS_EGM_ENFORCE=0`)."
            ),
        }
    return {}


def evaluate_pre_tool_use(payload: dict[str, Any]) -> dict[str, str]:
    """Evaluates a PreToolUse stdin payload and returns the protojson output dict."""
    if _common.hooks_disabled():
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
        if _common.is_protected_env_path(path):
            return {
                "decision": "deny",
                "reason": (
                    "Bloqueado: no se permite editar directamente archivos `.env` "
                    "(solo plantillas como `.env.example`)."
                ),
            }
        for text in _extract_written_texts(args):
            category = _common.scan_secrets(text, path)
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
    except Exception as exc:
        _common.emit_hook_error("pre_tool_guard", exc)
        sys.stdout.write("{}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
