#!/usr/bin/env python3
"""Antigravity SessionStart hook: injects compact git/GSD + Engram context (<4 KB).

Set HARNESS_HOOKS_ENABLED=0 (or false/no/off) to disable at runtime.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any

DISABLED_VALUES = frozenset({"0", "false", "no", "off"})

MAX_BYTES = 3800
MAX_ENGRAM_BYTES = 1200
MAX_STATUS_LINES = 25
MAX_STATE_LINES = 15
MAX_STATE_BYTES = 800
GIT_TIMEOUT_S = 1.5
ENGRAM_CLI_TIMEOUT_S = 1.0
ENGRAM_LIMIT = 6
PROJECT_MARKERS = ("package.json", "pyproject.toml", "Cargo.toml", "go.mod")


def hooks_disabled() -> bool:
    return os.environ.get("HARNESS_HOOKS_ENABLED", "1").strip().lower() in DISABLED_VALUES


def resolve_engram_db_path() -> Path:
    """Resolves Engram SQLite DB path honoring ENGRAM_DATA_DIR."""
    data_dir = os.environ.get("ENGRAM_DATA_DIR", "").strip()
    base = Path(data_dir).expanduser() if data_dir else Path.home() / ".engram"
    return base / "engram.db"


def find_engram_bin() -> str | None:
    """Locates the Engram binary across PATH and standard macOS/Linux prefixes."""
    found = shutil.which("engram")
    if found:
        return found
    candidates = (
        Path("/opt/homebrew/bin/engram"),
        Path("/usr/local/bin/engram"),
        Path.home() / ".local" / "bin" / "engram",
        Path.home() / "go" / "bin" / "engram",
    )
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def run_git(repo_dir: str, *args: str) -> str | None:
    """Runs a read-only git command with a tight timeout."""
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.rstrip("\n")


def find_git_root(candidate: str) -> str | None:
    """Returns git top-level directory for candidate, or None."""
    if not candidate or not os.path.isdir(candidate):
        return None
    return run_git(candidate, "rev-parse", "--show-toplevel")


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


def _query_engram_sqlite(db_path: Path, project_name: str) -> str:
    uri = "file:" + urllib.parse.quote(str(db_path.resolve())) + "?mode=ro"
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=0.5)
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(observations)")
        cols = {str(row[1]) for row in cur.fetchall()}
        if not cols:
            return ""

        obs_type_col = "type" if "type" in cols else "NULL"
        title_col = "title" if "title" in cols else "NULL"
        body_col = next(
            (name for name in ("content", "summary", "text", "observation") if name in cols),
            "NULL",
        )
        where_parts: list[str] = []
        if "deleted_at" in cols:
            where_parts.append("(deleted_at IS NULL OR deleted_at = '')")

        order_parts: list[str] = []
        if "updated_at" in cols:
            order_parts.append("updated_at DESC")
        if "created_at" in cols:
            order_parts.append("created_at DESC")
        order_parts.append("rowid DESC")
        order_sql = ", ".join(order_parts)

        rows: list[tuple[Any, Any, Any]] = []
        if project_name and "project" in cols:
            proj_where = " AND ".join([*where_parts, "project = ?"])
            sql = (
                f"SELECT {obs_type_col}, {title_col}, {body_col} FROM observations "
                f"WHERE {proj_where} ORDER BY {order_sql} LIMIT ?"
            )
            cur.execute(sql, (project_name, ENGRAM_LIMIT))
            rows = cur.fetchall()

        if not rows:
            base_where = " WHERE " + " AND ".join(where_parts) if where_parts else ""
            sql = (
                f"SELECT {obs_type_col}, {title_col}, {body_col} FROM observations"
                f"{base_where} ORDER BY {order_sql} LIMIT ?"
            )
            cur.execute(sql, (ENGRAM_LIMIT,))
            rows = cur.fetchall()

        if not rows:
            return ""

        lines: list[str] = []
        for obs_type, title, body in rows:
            label = str(obs_type or "obs").strip() or "obs"
            head = _format_obs_snippet(title, 80) if title else ""
            snippet = _format_obs_snippet(body, 140)
            if head and snippet:
                lines.append(f"- [{label}] {head}: {snippet}")
            elif head:
                lines.append(f"- [{label}] {head}")
            elif snippet:
                lines.append(f"- [{label}] {snippet}")
        return "\n".join(lines)
    except (sqlite3.Error, OSError):
        return ""
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def fetch_engram_context(project_name: str, max_bytes: int = MAX_ENGRAM_BYTES) -> str:
    """Returns compact recent observations from Engram (read-only), or empty string."""
    db_path = resolve_engram_db_path()
    if not db_path.is_file():
        return ""

    text = _query_engram_sqlite(db_path, project_name)
    if not text:
        engram_bin = find_engram_bin()
        if engram_bin:
            env = os.environ.copy()
            env["ENGRAM_NO_UPDATE_CHECK"] = "1"
            cmd = [engram_bin, "context"]
            if project_name:
                cmd.extend(["--project", project_name])
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=ENGRAM_CLI_TIMEOUT_S,
                    env=env,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    text = proc.stdout.strip()
            except (OSError, subprocess.SubprocessError):
                pass

    if not text:
        return ""
    return truncate_utf8(text, max_bytes)


def _read_state_preview(state_path: str) -> str:
    try:
        with open(state_path, "r", encoding="utf-8", errors="replace") as fh:
            lines: list[str] = []
            for _ in range(MAX_STATE_LINES):
                line = fh.readline()
                if not line:
                    break
                lines.append(line.rstrip("\n"))
    except OSError:
        return ""
    preview = "\n".join(lines).strip()
    if not preview:
        return ""
    return truncate_utf8(preview, MAX_STATE_BYTES)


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


def detect_verification_hints(repo_root: str) -> list[str]:
    """Detects stack verification commands from project manifests (capped at 4)."""
    hints: list[str] = []

    def _add(cmd: str) -> None:
        if cmd and cmd not in hints:
            hints.append(cmd)

    pkg_path = os.path.join(repo_root, "package.json")
    if os.path.isfile(pkg_path):
        try:
            with open(pkg_path, "r", encoding="utf-8") as fh:
                pkg = json.load(fh)
        except (OSError, json.JSONDecodeError):
            pkg = {}
        scripts = pkg.get("scripts") if isinstance(pkg, dict) else None
        if isinstance(scripts, dict):
            if os.path.isfile(os.path.join(repo_root, "pnpm-lock.yaml")):
                runner = "pnpm"
            elif os.path.isfile(os.path.join(repo_root, "yarn.lock")):
                runner = "yarn"
            elif os.path.isfile(os.path.join(repo_root, "bun.lock")) or os.path.isfile(
                os.path.join(repo_root, "bun.lockb")
            ):
                runner = "bun"
            else:
                runner = "npm"
            for name in ("typecheck", "check-types", "lint", "test", "check"):
                script_val = scripts.get(name)
                if not isinstance(script_val, str) or not script_val.strip():
                    continue
                if "Error: no test specified" in script_val:
                    continue
                _add(f"{runner} test" if name == "test" else f"{runner} run {name}")

    pyproject_path = os.path.join(repo_root, "pyproject.toml")
    pytest_ini_path = os.path.join(repo_root, "pytest.ini")
    if os.path.isfile(pyproject_path) or os.path.isfile(pytest_ini_path):
        _add("pytest")
        if os.path.isfile(pyproject_path):
            try:
                content = Path(pyproject_path).read_text(encoding="utf-8", errors="replace").lower()
            except OSError:
                content = ""
            if "ruff" in content:
                _add("ruff check .")
            if "mypy" in content:
                _add("mypy .")

    if os.path.isfile(os.path.join(repo_root, "go.mod")):
        _add("go vet ./...")
        _add("go test ./...")

    if os.path.isfile(os.path.join(repo_root, "Cargo.toml")):
        _add("cargo check")
        _add("cargo test")

    return hints[:4]


def detect_repeated_engram_patterns(project_name: str) -> list[str]:
    """Detects recurring bugfix/learning patterns in Engram (read-only). Returns up to 2 hints."""
    db_path = resolve_engram_db_path()
    if not db_path.is_file():
        return []

    uri = "file:" + urllib.parse.quote(str(db_path.resolve())) + "?mode=ro"
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=0.5)
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(observations)")
        cols = {str(row[1]) for row in cur.fetchall()}
        if not cols:
            return []

        where_parts: list[str] = []
        params: list[Any] = []
        if "deleted_at" in cols:
            where_parts.append("(deleted_at IS NULL OR deleted_at = '')")
        if "type" in cols:
            where_parts.append("type IN ('bugfix', 'learning')")
        if project_name and "project" in cols:
            where_parts.append("project = ?")
            params.append(project_name)

        order_parts: list[str] = []
        if "updated_at" in cols:
            order_parts.append("updated_at DESC")
        if "created_at" in cols:
            order_parts.append("created_at DESC")
        order_parts.append("rowid DESC")
        order_sql = ", ".join(order_parts)

        base_where = " AND ".join(where_parts)
        results: list[str] = []

        def _add_unique(raw: Any) -> None:
            cleaned = _format_obs_snippet(raw, 70)
            if cleaned and cleaned not in results and len(results) < 2:
                results.append(cleaned)

        # Check 1: revision_count >= 2 or duplicate_count >= 2 (Engram v3.8.0 starts both at 1)
        dup_conds: list[str] = []
        if "revision_count" in cols:
            dup_conds.append("COALESCE(revision_count, 0) >= 2")
        if "duplicate_count" in cols:
            dup_conds.append("COALESCE(duplicate_count, 0) >= 2")
        if dup_conds and "title" in cols:
            cond = "(" + " OR ".join(dup_conds) + ")"
            where_sql = f"{base_where} AND {cond}" if base_where else cond
            cur.execute(
                f"SELECT title FROM observations WHERE {where_sql} ORDER BY {order_sql} LIMIT 2",
                tuple(params),
            )
            for (title,) in cur.fetchall():
                _add_unique(title)

        # Check 2: repeated topic_key (>= 2 rows)
        if not results and "topic_key" in cols:
            tk_cond = "(topic_key IS NOT NULL AND topic_key != '')"
            where_sql = f"{base_where} AND {tk_cond}" if base_where else tk_cond
            label_expr = "MAX(title)" if "title" in cols else "topic_key"
            cur.execute(
                f"SELECT {label_expr}, topic_key FROM observations WHERE {where_sql} "
                "GROUP BY topic_key HAVING COUNT(*) >= 2 ORDER BY MAX(rowid) DESC LIMIT 2",
                tuple(params),
            )
            for title, topic_key in cur.fetchall():
                _add_unique(title or topic_key)

        # Check 3: >= 3 distinct bugfixes in this project
        if not results and "type" in cols:
            bf_parts = [p for p in where_parts if "type IN" not in p]
            bf_parts.append("type = 'bugfix'")
            cur.execute(
                f"SELECT COUNT(*) FROM observations WHERE {' AND '.join(bf_parts)}",
                tuple(params),
            )
            row = cur.fetchone()
            count = int(row[0]) if row else 0
            if count >= 3:
                scope_label = project_name or "el proyecto"
                _add_unique(f"{count} bugfixes repetidos en {scope_label}")

        return results
    except (sqlite3.Error, OSError, ValueError):
        return []
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def build_context_summary(repo_root: str) -> str:
    """Builds a compact markdown summary of git state, markers, and Engram context."""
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

    planning_dir = os.path.join(repo_root, ".planning")
    state_path = os.path.join(planning_dir, "STATE.md")
    has_gsd_state = os.path.isfile(state_path)
    has_planning_dir = os.path.isdir(planning_dir)

    parts: list[str] = [
        f"[SessionStart Context] Repo: {project_name} | Rama: {branch}"
    ]
    if markers:
        parts.append("Stack detectado: " + ", ".join(markers))
    if verify_rel:
        parts.append(f"Puerta de verificación: `{verify_rel}` (activa)")
    else:
        hints = detect_verification_hints(repo_root)
        if hints:
            formatted = ", ".join(f"`{cmd}`" for cmd in hints)
            parts.append(f"Verificación auto-detectada (obligatoria tras editar código): {formatted}")
    if has_gsd_state:
        parts.append("GSD: `.planning/STATE.md` presente (sigue flujo GSD / `gsd-progress`)")
    elif has_planning_dir:
        parts.append("GSD: `.planning/` presente (usa `gsd-progress`)")
    else:
        parts.append(
            "GSD: sin .planning/ (activa gsd-new-project/gsd-map-codebase solo en tareas grandes; omite en preguntas o cambios puntuales)"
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

    engram_ctx = fetch_engram_context(project_name, MAX_ENGRAM_BYTES)
    if engram_ctx:
        parts.append("Memoria reciente Engram:")
        parts.append(engram_ctx)

    repeated = detect_repeated_engram_patterns(project_name)
    if repeated:
        parts.append(
            "[Sugerencia harness] Patrón repetido en Engram ("
            + "; ".join(repeated)
            + "): propón al usuario promocionarlo a regla (.agents/rules/) o check en verify.sh "
            "(nunca lo apliques sin confirmación)."
        )

    if has_gsd_state:
        state_preview = _read_state_preview(state_path)
        if state_preview:
            parts.append("Resumen `.planning/STATE.md`:")
            parts.append(state_preview)

    parts.append(
        "Engram MCP obligatorio: consulta mem_search si falta contexto y guarda "
        "cambios/decisiones con mem_save antes de cerrar."
    )

    summary = "\n".join(parts)
    return truncate_utf8(summary, MAX_BYTES)


def evaluate_session_start(payload: dict[str, Any]) -> dict[str, Any]:
    """Evaluates a SessionStart payload and returns the protojson output dict."""
    if hooks_disabled():
        return {}
    candidate = _resolve_candidate_dir(payload)
    repo_root = find_git_root(candidate)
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
    except Exception:
        sys.stdout.write("{}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
