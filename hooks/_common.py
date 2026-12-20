"""Shared Python 3.9+ stdlib helpers for harness-propio hooks and hygiene checks.

Library module (not directly executable). Must stay zero-dependency and importable
both from the repository and when copied into per-agent hooks/ directories.
"""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
from pathlib import Path

DISABLED_VALUES = frozenset({"0", "false", "no", "off"})

SAFE_ENV_NAMES = frozenset({
    ".env.example",
    ".env.sample",
    ".env.template",
    ".env.dist",
})

DOC_BASENAMES = frozenset({"license", "license.md", "license.txt", ".gitignore"})

PLACEHOLDER_MARKERS = (
    "EXAMPLE",
    "YOUR_",
    "REPLACE_ME",
    "DUMMY",
    "PLACEHOLDER",
)

TEXT_CODE_SUFFIXES = frozenset({
    ".py", ".pyi", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts",
    ".sh", ".bash", ".zsh", ".json", ".jsonc", ".toml", ".yaml", ".yml", ".ini",
    ".cfg", ".conf", ".env", ".txt", ".md", ".mdc", ".html", ".htm", ".css",
    ".scss", ".xml", ".svg", ".sql", ".go", ".rs", ".java", ".kt", ".rb", ".php",
    ".c", ".h", ".cpp", ".hpp", ".swift", ".tf", ".tfvars", ".properties",
})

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

_REMOTE_REPO_RE = re.compile(r"[:/]([A-Za-z0-9._-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?$")


def emit_hook_error(hook_name: str, exc: Exception) -> None:
    """Logs a concise one-line diagnostic to stderr without leaking secrets."""
    sys.stderr.write(f"[harness {hook_name}] error interno ({type(exc).__name__}): {exc}\n")


def hooks_disabled() -> bool:
    return os.environ.get("HARNESS_HOOKS_ENABLED", "1").strip().lower() in DISABLED_VALUES


def is_egm_enforce_disabled() -> bool:
    return os.environ.get("HARNESS_EGM_ENFORCE", "1").strip().lower() in DISABLED_VALUES


def get_egm_min_files() -> int:
    """Returns min distinct edited code files to trigger EGM gates (0 disables)."""
    raw = os.environ.get("HARNESS_EGM_MIN_FILES", "4").strip()
    try:
        val = int(raw)
        return val if val >= 0 else 4
    except ValueError:
        return 4


def has_placeholder_in_match(match_text: str) -> bool:
    """Returns True only when a placeholder marker appears inside the matched token."""
    upper = match_text.upper()
    return any(marker in upper for marker in PLACEHOLDER_MARKERS)


def is_protected_env_path(path: str) -> bool:
    """Returns True for real .env files (.env, .env.local, .env.production, ...)."""
    if not path:
        return False
    basename = os.path.basename(path.strip().strip('"').strip("'")).lower()
    if basename in SAFE_ENV_NAMES:
        return False
    return basename == ".env" or basename.startswith(".env.")


def scan_secrets(text: str, path: str = "") -> str | None:
    """Returns secret category if a high-confidence non-placeholder secret is found."""
    del path  # reserved for future path-scoped rules
    if not text:
        return None
    for category, pattern in SECRET_PATTERNS:
        for match in pattern.finditer(text):
            if not has_placeholder_in_match(match.group(0)):
                return category
    return None


def _normalize_path(raw_path: str) -> str:
    norm = raw_path.strip().replace("\\", "/")
    if not norm:
        return ""
    is_abs = norm.startswith("/")
    norm = posixpath.normpath(norm)
    if norm == ".":
        return ""
    while norm.startswith("./"):
        norm = norm[2:]
    if is_abs and not norm.startswith("/"):
        norm = "/" + norm
    return norm


def is_pure_doc_path(rel_path: str) -> bool:
    """Returns True for Markdown docs, docs/designs/*, or license/.gitignore."""
    norm = _normalize_path(rel_path)
    if not norm:
        return False
    low = norm.lower()
    if low.startswith("docs/designs/") or "/docs/designs/" in low:
        return True
    basename = os.path.basename(low)
    return basename.endswith(".md") or basename in DOC_BASENAMES


def is_final_design_path(path: str) -> bool:
    """Returns True for normalized markdown paths under docs/designs/."""
    norm = _normalize_path(path)
    if not norm:
        return False
    low = norm.lower()
    in_designs = low.startswith("docs/designs/") or "/docs/designs/" in low
    return in_designs and low.endswith(".md")


def has_approved_egm_design(repo_root: str) -> bool:
    """Returns True ONLY if docs/designs/ contains at least one non-empty .md file."""
    designs_dir = Path(repo_root) / "docs" / "designs"
    if not designs_dir.is_dir():
        return False
    for md_file in designs_dir.rglob("*.md"):
        if not md_file.is_file():
            continue
        try:
            if md_file.read_text(encoding="utf-8", errors="replace").strip():
                return True
        except OSError:
            continue
    return False


def run_git(
    cwd: str,
    *args: str,
    timeout: float = 1.5,
    text: bool = True,
) -> str | bytes | None:
    """Executes git with core.quotepath=false so non-ASCII paths stay unescaped."""
    try:
        res = subprocess.run(
            ["git", "-c", "core.quotepath=false", *args],
            cwd=cwd,
            capture_output=True,
            text=text,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    return res.stdout


def find_git_root(candidate: str) -> str | None:
    if not candidate or not os.path.isdir(candidate):
        return None
    out = run_git(candidate, "rev-parse", "--show-toplevel")
    return out.strip() if isinstance(out, str) and out.strip() else None


def resolve_git_dir(repo_root: str) -> str | None:
    out = run_git(repo_root, "rev-parse", "--absolute-git-dir")
    if isinstance(out, str) and out.strip():
        return out.strip()
    out_rel = run_git(repo_root, "rev-parse", "--git-dir")
    if isinstance(out_rel, str) and out_rel.strip():
        gd = out_rel.strip()
        return gd if os.path.isabs(gd) else os.path.join(repo_root, gd)
    return None


def compute_workspace_diff_hash(repo_root: str) -> str:
    """Computes canonical SHA-256 fingerprint of working tree state (quotepath-safe)."""
    status_raw = run_git(repo_root, "status", "--porcelain", "-uall")
    status_str = status_raw if isinstance(status_raw, str) else ""
    status_lines = "\n".join(sorted(line for line in status_str.splitlines() if line))

    diff_raw = run_git(repo_root, "diff", "HEAD")
    if not isinstance(diff_raw, str):
        fallback = run_git(repo_root, "diff")
        diff_str = fallback if isinstance(fallback, str) else ""
    else:
        diff_str = diff_raw

    untracked_raw = run_git(repo_root, "ls-files", "-z", "--others", "--exclude-standard")
    untracked_str = untracked_raw if isinstance(untracked_raw, str) else ""
    untracked_meta: list[str] = []
    for rel in sorted(item for item in untracked_str.split("\0") if item):
        full_path = os.path.join(repo_root, rel)
        try:
            st = os.stat(full_path)
            untracked_meta.append(f"{rel}:{st.st_size}:{st.st_mtime_ns}")
        except OSError:
            untracked_meta.append(f"{rel}:missing")

    payload = "\n---\n".join([status_lines, diff_str, "\n".join(untracked_meta)])
    return hashlib.sha256(payload.encode("utf-8", errors="replace")).hexdigest()


def detect_stack_verify_commands(repo_root: str) -> list[str]:
    """Detects stack verification commands from project manifests when verify.sh is absent."""
    cmds: list[str] = []

    def _add(cmd: str) -> None:
        if cmd and cmd not in cmds:
            cmds.append(cmd)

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

    return cmds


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


def resolve_project_candidates(repo_root: str) -> list[str]:
    """Returns candidate Engram project names for repo_root (basename + optional owner/repo)."""
    candidates: list[str] = []
    base = os.path.basename(os.path.abspath(repo_root)).strip()
    if base:
        candidates.append(base)
    remote = run_git(repo_root, "config", "--get", "remote.origin.url")
    if isinstance(remote, str) and remote.strip():
        match = _REMOTE_REPO_RE.search(remote.strip())
        if match:
            owner_repo = match.group(1)
            if owner_repo not in candidates:
                candidates.append(owner_repo)
            short = owner_repo.split("/")[-1]
            if short and short not in candidates:
                candidates.append(short)
    return candidates
