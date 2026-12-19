#!/usr/bin/env python3
"""Universal Git pre-commit hook enforcing secrets protection and EGM discipline for ALL 6 agents.

Works identically regardless of whether commits are made by Antigravity, Claude Code,
Cursor, Codex, OpenCode, Freebuff, or a human developer.

Controls:
  HARNESS_HOOKS_ENABLED=0  Disable all checks temporarily
  HARNESS_EGM_ENFORCE=0    Skip EGM checks for a single commit (secrets check stays active)
  HARNESS_EGM_MIN_FILES=4  Minimum staged code files without docs/designs/ to block (0 disables)
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
if (_THIS_DIR / "pre_tool_guard.py").is_file():
    sys.path.insert(0, str(_THIS_DIR))

import pre_tool_guard  # noqa: E402

_DISABLED_VALUES = frozenset({"0", "false", "no", "off"})
_DOC_BASENAMES = frozenset({"license", "license.md", "license.txt", ".gitignore"})


def _is_disabled(env_name: str, default: str = "1") -> bool:
    return os.environ.get(env_name, default).strip().lower() in _DISABLED_VALUES


def _get_egm_min_files() -> int:
    raw = os.environ.get("HARNESS_EGM_MIN_FILES", "4").strip()
    try:
        val = int(raw)
        return val if val >= 0 else 4
    except ValueError:
        return 4


def _run_git(*args: str, cwd: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    return res.stdout if res.returncode == 0 else ""


def _is_doc_file(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    if norm.lower().startswith("docs/designs/"):
        return True
    base = os.path.basename(norm).lower()
    return base.endswith(".md") or base in _DOC_BASENAMES


def _is_egm_artifact(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    low = norm.lower()
    base = os.path.basename(low)
    return low.startswith("docs/designs/") or base in ("concepts_brief.md", "design_draft.md")


def _repo_has_egm_artifacts(repo_root: str, staged: list[str]) -> bool:
    if any(_is_egm_artifact(rel) for rel in staged):
        return True
    designs_dir = Path(repo_root) / "docs" / "designs"
    if designs_dir.is_dir() and any(designs_dir.glob("*.md")):
        return True
    return any(
        (Path(repo_root) / name).is_file()
        for name in ("concepts_brief.md", "design_draft.md")
    )


def main() -> int:
    if _is_disabled("HARNESS_HOOKS_ENABLED"):
        return 0

    repo_root = _run_git("rev-parse", "--show-toplevel", cwd=os.getcwd()).strip()
    if not repo_root:
        return 0

    raw_files = _run_git("diff", "--cached", "--name-only", "--diff-filter=ACMR", cwd=repo_root)
    staged = [line.strip() for line in raw_files.splitlines() if line.strip()]
    if not staged:
        return 0

    # Check A: Secrets & protected .env files (always active unless HARNESS_HOOKS_ENABLED=0)
    for rel in staged:
        if pre_tool_guard.is_protected_env_path(rel):
            sys.stderr.write(
                f"[harness pre-commit] Bloqueado: archivo de entorno real en stage ({rel}). "
                "Usa .env.example y variables de entorno.\n"
            )
            return 1
        staged_content = _run_git("show", f":{rel}", cwd=repo_root)
        category = pre_tool_guard.scan_secrets(staged_content, rel)
        if category is not None:
            sys.stderr.write(
                f"[harness pre-commit] Bloqueado: posible secreto ({category}) detectado en {rel}. "
                "Retíralo antes de commitear.\n"
            )
            return 1

    # Check B: Deterministic EGM gate across ALL agents
    if not _is_disabled("HARNESS_EGM_ENFORCE"):
        code_files = [rel for rel in staged if not _is_doc_file(rel)]
        min_files = _get_egm_min_files()
        if min_files > 0 and len(code_files) >= min_files and not _repo_has_egm_artifacts(repo_root, staged):
            sys.stderr.write(
                f"[harness pre-commit] Bloqueado: vas a commitear {len(code_files)} archivos "
                "de código sin especificación EGM (`docs/designs/`). Inicia "
                "`/egm:egm-brainstorm` -> `/egm:egm-draft` -> `/egm:egm-review` "
                "o usa `HARNESS_EGM_ENFORCE=0` si es un flujo `/gauntlet-loop` o excepción.\n"
            )
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
