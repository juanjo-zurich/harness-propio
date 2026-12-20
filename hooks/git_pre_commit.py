#!/usr/bin/env python3
"""Universal Git pre-commit hook enforcing secrets protection and EGM discipline for ALL 6 agents.

Works identically regardless of whether commits are made by Antigravity, Claude Code,
Cursor, Codex, OpenCode, Freebuff, or a human developer.

Controls (inherited from the process environment):
  HARNESS_HOOKS_ENABLED=0  Disable all checks temporarily
  HARNESS_EGM_ENFORCE=0    Skip EGM checks for a single commit (secrets check stays active)
  HARNESS_EGM_MIN_FILES=4  Minimum staged code files without docs/designs/*.md to block (0 disables)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import _common  # noqa: E402

_MAX_SCAN_BYTES = 2 * 1024 * 1024
_GIT_TIMEOUT_S = 5.0


def _is_text_like(rel_path: str) -> bool:
    p = Path(rel_path)
    base = p.name.lower()
    if base == ".env" or base.startswith(".env."):
        return True
    return p.suffix.lower() in _common.TEXT_CODE_SUFFIXES


def _staged_blob_is_non_empty(repo_root: str, rel_path: str) -> bool:
    raw = _common.run_git(repo_root, "show", f":{rel_path}", timeout=_GIT_TIMEOUT_S, text=False)
    if not isinstance(raw, bytes):
        return False
    return bool(raw[:65536].decode("utf-8", errors="replace").strip())


def _repo_has_approved_egm_design(repo_root: str, staged: list[str]) -> bool:
    if _common.has_approved_egm_design(repo_root):
        return True
    for rel in staged:
        if _common.is_final_design_path(rel) and _staged_blob_is_non_empty(repo_root, rel):
            return True
    return False


def main() -> int:
    try:
        if _common.hooks_disabled():
            return 0

        repo_root = _common.find_git_root(os.getcwd())
        if not repo_root:
            return 0

        raw_files = _common.run_git(
            repo_root,
            "diff",
            "--cached",
            "--name-only",
            "-z",
            "--diff-filter=ACMR",
            timeout=_GIT_TIMEOUT_S,
            text=True,
        )
        if not isinstance(raw_files, str):
            sys.stderr.write("[harness pre-commit] Error: no se pudo listar los archivos en stage.\n")
            return 1

        staged = [item for item in raw_files.split("\0") if item]
        if not staged:
            return 0

        # Check A: Secrets & protected .env files (fail-closed on unreadable staged blobs)
        for rel in staged:
            if _common.is_protected_env_path(rel):
                sys.stderr.write(
                    f"[harness pre-commit] Bloqueado: archivo de entorno real en stage ({rel}). "
                    "Usa .env.example y variables de entorno.\n"
                )
                return 1

            raw_blob = _common.run_git(repo_root, "show", f":{rel}", timeout=_GIT_TIMEOUT_S, text=False)
            if not isinstance(raw_blob, bytes):
                sys.stderr.write(
                    f"[harness pre-commit] Bloqueado: no se pudo leer el contenido staged de '{rel}' "
                    "(error o timeout de git).\n"
                )
                return 1

            # Skip genuine binary blobs (non-text extension with NUL byte in header),
            # but ALWAYS scan text/code/.env extensions even if they contain NUL bytes.
            if not _is_text_like(rel) and b"\x00" in raw_blob[:8192]:
                continue

            if len(raw_blob) > _MAX_SCAN_BYTES:
                sys.stderr.write(
                    f"[harness pre-commit] AVISO: '{rel}' excede {_MAX_SCAN_BYTES} bytes; "
                    "escaneando solo los primeros 2 MiB.\n"
                )
            text = raw_blob[:_MAX_SCAN_BYTES].decode("utf-8", errors="replace")
            category = _common.scan_secrets(text, rel)
            if category is not None:
                sys.stderr.write(
                    f"[harness pre-commit] Bloqueado: posible secreto ({category}) detectado en {rel}. "
                    "Retíralo antes de commitear.\n"
                )
                return 1

        # Check B: Deterministic EGM gate across ALL agents (4A: non-empty docs/designs/*.md only)
        if not _common.is_egm_enforce_disabled():
            code_files = [rel for rel in staged if not _common.is_pure_doc_path(rel)]
            min_files = _common.get_egm_min_files()
            if (
                min_files > 0
                and len(code_files) >= min_files
                and not _repo_has_approved_egm_design(repo_root, staged)
            ):
                sys.stderr.write(
                    f"[harness pre-commit] Bloqueado: vas a commitear {len(code_files)} archivos "
                    "de código sin especificación EGM aprobada (`docs/designs/*.md`). Inicia "
                    "`/egm:egm-brainstorm` -> `/egm:egm-draft` -> `/egm:egm-review` -> `/egm:egm-resolve` "
                    "o usa `HARNESS_EGM_ENFORCE=0` si es un flujo `/gauntlet-loop` o excepción autorizada.\n"
                )
                return 1

        return 0
    except Exception as exc:
        _common.emit_hook_error("pre-commit", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
