#!/usr/bin/env python3
"""Antigravity SessionStart hook: injects compact git/EGM + project-scoped Engram context (<4 KB).

Set HARNESS_HOOKS_ENABLED=0 (or false/no/off) to disable at runtime.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import urllib.parse
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import _common  # noqa: E402

MAX_BYTES = 3800
MAX_ENGRAM_BYTES = 1400
MAX_STATUS_LINES = 25
ENGRAM_LIMIT = 6

PROJECT_MARKERS = (
    "package.json",
    "pnpm-lock.yaml",
    "pyproject.toml",
    "requirements.txt",
    "go.mod",
    "Cargo.toml",
    "Makefile",
    "docker-compose.yml",
    "configuration.yaml",
)


def hooks_disabled() -> bool:
    return _common.hooks_disabled()


def resolve_engram_db_path() -> Path:
    return _common.resolve_engram_db_path()


def find_engram_bin() -> str | None:
    return _common.find_engram_bin()


def detect_verification_hints(repo_root: str) -> list[str]:
    return _common.detect_stack_verify_commands(repo_root)


def run_git(cwd: str, *args: str) -> str | None:
    out = _common.run_git(cwd, *args)
    return out.strip() if isinstance(out, str) and out.strip() else None


def find_git_root(candidate: str) -> str | None:
    return _common.find_git_root(candidate)


def truncate_utf8(text: str, max_bytes: int) -> str:
    """Truncates text strictly to max_bytes without splitting UTF-8 codepoints."""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    suffix = "\n... (truncado)"
    suffix_bytes = len(suffix.encode("utf-8"))
    budget = max(0, max_bytes - suffix_bytes)
    clipped = encoded[:budget].decode("utf-8", errors="ignore").rstrip()
    return clipped + suffix


def _format_obs_snippet(value: Any, max_chars: int = 140) -> str:
    if not isinstance(value, str):
        return ""
    flat = " ".join(value.split())
    if len(flat) <= max_chars:
        return flat
    return flat[: max_chars - 1].rstrip() + "…"


def _query_engram_sqlite_single(
    db_path: Path, project_candidates: list[str]
) -> tuple[str, list[str]]:
    """Reads recent observations and recurring patterns for current project ONLY (no cross-project leak)."""
    if not project_candidates:
        return "", []

    uri = "file:" + urllib.parse.quote(str(db_path.resolve())) + "?mode=ro"
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=0.5)
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(observations)")
        cols = {str(row[1]) for row in cur.fetchall()}
        if not cols or "project" not in cols:
            return "", []

        obs_type_col = "type" if "type" in cols else "NULL"
        title_col = "title" if "title" in cols else "NULL"
        body_col = next(
            (name for name in ("content", "summary", "text", "observation") if name in cols),
            "NULL",
        )
        placeholders = ", ".join("?" for _ in project_candidates)
        where_parts = [f"project IN ({placeholders})"]
        params: list[Any] = list(project_candidates)
        if "deleted_at" in cols:
            where_parts.append("(deleted_at IS NULL OR deleted_at = '')")
        where_sql = " WHERE " + " AND ".join(where_parts)

        order_parts: list[str] = []
        if "updated_at" in cols:
            order_parts.append("updated_at DESC")
        if "created_at" in cols:
            order_parts.append("created_at DESC")
        order_parts.append("rowid DESC")
        order_sql = ", ".join(order_parts)

        cur.execute(
            f"SELECT {obs_type_col}, {title_col}, {body_col} FROM observations"
            f"{where_sql} ORDER BY {order_sql} LIMIT ?",
            [*params, ENGRAM_LIMIT],
        )
        rows = cur.fetchall()
        lines: list[str] = []
        for obs_type, title, body in rows:
            label = str(obs_type or "obs").strip() or "obs"
            head = _format_obs_snippet(title, 80) if title else ""
            snippet = _format_obs_snippet(body, 140) if body else ""
            if head and snippet:
                lines.append(f"- [{label}] {head}: {snippet}")
            elif head or snippet:
                lines.append(f"- [{label}] {head or snippet}")
        engram_text = "\n".join(lines)

        # Reuse the same single SQLite connection for recurring-pattern hints (strictly project-scoped).
        patterns: list[str] = []
        seen: set[str] = set()

        def _add_unique(label: str) -> None:
            clean = _format_obs_snippet(label, 90)
            if clean and clean not in seen and len(patterns) < 3:
                seen.add(clean)
                patterns.append(clean)

        if "revision_count" in cols or "duplicate_count" in cols:
            clauses: list[str] = []
            if "revision_count" in cols:
                clauses.append("COALESCE(revision_count, 0) >= 2")
            if "duplicate_count" in cols:
                clauses.append("COALESCE(duplicate_count, 0) >= 2")
            rev_sql = "revision_count" if "revision_count" in cols else "0"
            dup_sql = "duplicate_count" if "duplicate_count" in cols else "0"
            cur.execute(
                f"SELECT {title_col}, {rev_sql}, {dup_sql} FROM observations"
                f"{where_sql} AND ({' OR '.join(clauses)}) "
                f"ORDER BY {rev_sql} DESC, {dup_sql} DESC LIMIT 3",
                params,
            )
            for title, rev_cnt, dup_cnt in cur.fetchall():
                label = str(title or "patrón sin título").strip()
                parts_cnt: list[str] = []
                if int(rev_cnt or 0) >= 2:
                    parts_cnt.append(f"{int(rev_cnt)} rev.")
                if int(dup_cnt or 0) >= 2:
                    parts_cnt.append(f"{int(dup_cnt)} dup.")
                suffix = f" ({', '.join(parts_cnt)})" if parts_cnt else ""
                _add_unique(f"{label}{suffix}")

        if "type" in cols:
            cur.execute(
                f"SELECT COUNT(*) FROM observations{where_sql} AND type = 'bugfix'",
                params,
            )
            row = cur.fetchone()
            count = int(row[0]) if row else 0
            if count >= 3:
                _add_unique(f"{count} bugfixes repetidos en {project_candidates[0]}")

        return engram_text, patterns
    except (sqlite3.Error, OSError, ValueError):
        return "", []
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def fetch_engram_bundle(
    repo_root: str, max_bytes: int = MAX_ENGRAM_BYTES
) -> tuple[str, list[str]]:
    db_path = _common.resolve_engram_db_path()
    if not db_path.is_file():
        return "", []
    candidates = _common.resolve_project_candidates(repo_root)
    text, patterns = _query_engram_sqlite_single(db_path, candidates)
    return (truncate_utf8(text, max_bytes) if text else ""), patterns


def _resolve_candidate_dir(payload: dict[str, Any]) -> str:
    ws_paths = payload.get("workspacePaths")
    if isinstance(ws_paths, list):
        for path in ws_paths:
            if isinstance(path, str) and os.path.isdir(path):
                return path
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and os.path.isdir(cwd):
        return cwd
    return ""


def build_context_summary(repo_root: str) -> str:
    """Builds a compact markdown summary of git state, EGM status, and Engram context."""
    project_name = os.path.basename(repo_root)
    branch = run_git(repo_root, "rev-parse", "--abbrev-ref", "HEAD") or "desconocida"
    status_raw = run_git(repo_root, "status", "--short") or ""
    commits_raw = run_git(repo_root, "log", "-n", "5", "--oneline") or ""

    markers: list[str] = []
    for name in PROJECT_MARKERS:
        if os.path.exists(os.path.join(repo_root, name)):
            markers.append(name)

    verify_rel = ""
    if os.path.exists(os.path.join(repo_root, "scripts", "verify.sh")):
        verify_rel = "scripts/verify.sh"
    elif os.path.exists(os.path.join(repo_root, "verify.sh")):
        verify_rel = "verify.sh"

    designs_dir = Path(repo_root) / "docs" / "designs"
    design_files = sorted(designs_dir.glob("*.md")) if designs_dir.is_dir() else []
    active_drafts = [
        name for name in ("concepts_brief.md", "design_draft.md") if os.path.isfile(os.path.join(repo_root, name))
    ]

    parts: list[str] = [f"[SessionStart Context] Repo: {project_name} | Rama: {branch}"]
    if markers:
        parts.append("Stack detectado: " + ", ".join(markers))
    if verify_rel:
        parts.append(f"Puerta de verificación: `{verify_rel}` (activa)")
    else:
        hints = detect_verification_hints(repo_root)
        if hints:
            formatted = ", ".join(f"`{cmd}`" for cmd in hints)
            parts.append(f"Verificación auto-detectada (obligatoria tras editar código): {formatted}")
    if design_files:
        parts.append(
            f"EGM: `docs/designs/` presente ({len(design_files)} diseño(s); usa `/egm:egm-review` antes de implementar cambios grandes y `/egm:egm-drift-report` tras cambios)"
        )
    elif active_drafts:
        parts.append(
            f"EGM: borrador activo ({', '.join(active_drafts)}); continúa con `/egm:egm-draft` -> `/egm:egm-review`"
        )
    else:
        parts.append(
            "EGM: sin `docs/designs/` (usa `/egm:egm-brainstorm` -> `/egm:egm-draft` -> `/egm:egm-review` solo en tareas grandes; omite en preguntas o cambios puntuales)"
        )

    status_lines = [line for line in status_raw.splitlines() if line.strip()]
    if status_lines:
        shown = status_lines[:MAX_STATUS_LINES]
        extra = len(status_lines) - len(shown)
        parts.append("Estado git (`git status --short`):")
        parts.extend(shown)
        if extra > 0:
            parts.append(f"... (+{extra} más)")
    else:
        parts.append("Estado git: limpio")

    commit_lines = [line for line in commits_raw.splitlines() if line.strip()]
    if commit_lines:
        parts.append("Últimos commits:")
        parts.extend(commit_lines)

    engram_ctx, repeated = fetch_engram_bundle(repo_root, MAX_ENGRAM_BYTES)
    if engram_ctx:
        parts.append("Memoria reciente Engram:")
        parts.append(engram_ctx)

    if repeated:
        parts.append(
            "[Sugerencia harness] Patrón repetido en Engram ("
            + "; ".join(repeated)
            + "): propón al usuario promocionarlo a regla (.agents/rules/) o check en verify.sh "
            "(nunca lo apliques sin confirmación)."
        )

    parts.append(
        "Engram MCP obligatorio: consulta mem_search si falta contexto y guarda "
        "cambios/decisiones con mem_save antes de cerrar."
    )

    summary = "\n".join(parts)
    return truncate_utf8(summary, MAX_BYTES)


def evaluate_session_start(payload: dict[str, Any]) -> dict[str, Any]:
    if _common.hooks_disabled():
        return {}
    candidate = _resolve_candidate_dir(payload)
    repo_root = _common.find_git_root(candidate)
    if not repo_root:
        return {}
    summary = build_context_summary(repo_root)
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": summary,
                }
            }
        ]
    }


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            sys.stdout.write("{}\n")
            return 0
        result = evaluate_session_start(payload)
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    except Exception as exc:
        _common.emit_hook_error("session_context", exc)
        sys.stdout.write("{}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
