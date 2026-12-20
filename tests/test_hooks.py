#!/usr/bin/env python3
"""Unit tests for lifecycle hooks, Claude Code hook bridge, Engram gate, and verify template."""

from __future__ import annotations

import datetime
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
HOOKS_DIR = ROOT_DIR / "hooks"

PRE_TOOL_SCRIPT = HOOKS_DIR / "pre_tool_guard.py"
SESSION_SCRIPT = HOOKS_DIR / "session_context.py"
STOP_SCRIPT = HOOKS_DIR / "stop_verify_gate.py"
VERIFY_TEMPLATE = HOOKS_DIR / "verify.template.sh"
CLAUDE_BRIDGE = ROOT_DIR / "adapters" / "claude-code" / "hook_bridge.py"
CURSOR_BRIDGE = ROOT_DIR / "adapters" / "cursor" / "hook_bridge.py"
GIT_PRE_COMMIT = HOOKS_DIR / "git_pre_commit.py"
HOOKS_JSON = ROOT_DIR / "hooks.json"
RULE_ENGRAM = ROOT_DIR / "rules" / "engram-mandatory.md"
RULE_EGM = ROOT_DIR / "rules" / "egm-auto.md"
RULE_STD = ROOT_DIR / "rules" / "engineering-standards.md"


def run_hook(
    script: Path,
    payload: str | dict[str, Any],
    extra_env: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any], str]:
    raw_input = payload if isinstance(payload, str) else json.dumps(payload)
    env = os.environ.copy()
    env.pop("HARNESS_HOOKS_ENABLED", None)
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(
        [sys.executable, str(script)],
        input=raw_input,
        capture_output=True,
        text=True,
        timeout=5,
        env=env,
        check=False,
    )
    parsed = json.loads(proc.stdout) if proc.stdout.strip() else {}
    return proc.returncode, parsed, proc.stderr


def run_bridge(
    event: str,
    payload: dict[str, Any],
    extra_env: dict[str, str] | None = None,
) -> tuple[int, str, str]:
    env = os.environ.copy()
    env.pop("HARNESS_HOOKS_ENABLED", None)
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(
        [sys.executable, str(CLAUDE_BRIDGE), event],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=5,
        env=env,
        check=False,
    )
    return proc.returncode, proc.stdout, proc.stderr


def init_temp_git_repo(branch: str = "main") -> tempfile.TemporaryDirectory[str]:
    tmpdir = tempfile.TemporaryDirectory()
    repo = Path(tmpdir.name)
    subprocess.run(["git", "init", "-b", branch], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    (repo / "README.md").write_text("# Test repo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "chore: initial"], cwd=repo, check=True, capture_output=True)
    return tmpdir


def create_temp_engram_db(data_dir: Path, observations: list[tuple[Any, ...]]) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "engram.db"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project TEXT,
                type TEXT,
                title TEXT,
                content TEXT,
                topic_key TEXT,
                revision_count INTEGER DEFAULT 1,
                duplicate_count INTEGER DEFAULT 1,
                created_at TEXT,
                updated_at TEXT,
                deleted_at TEXT
            )
            """
        )
        for item in observations:
            project, obs_type, title, content, ts = item[:5]
            topic_key = item[5] if len(item) > 5 else None
            revision_count = item[6] if len(item) > 6 else 1
            duplicate_count = item[7] if len(item) > 7 else 1
            conn.execute(
                """
                INSERT INTO observations (
                    project, type, title, content, topic_key, revision_count,
                    duplicate_count, created_at, updated_at, deleted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (project, obs_type, title, content, topic_key, revision_count, duplicate_count, ts, ts),
            )
        conn.commit()
    finally:
        conn.close()
    return db_path


def write_transcript(path: Path, entries: list[dict[str, Any]]) -> Path:
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")
    return path


class TestPreToolGuard(unittest.TestCase):
    def test_allows_normal_write_and_env_example(self) -> None:
        for path in ("/tmp/app/main.py", "/tmp/app/.env.example", "/tmp/app/.env.sample"):
            rc, out, err = run_hook(
                PRE_TOOL_SCRIPT,
                {"toolCall": {"name": "write_file", "args": {"Path": path, "Content": "print('ok')\n"}}},
            )
            self.assertEqual(rc, 0, err)
            self.assertEqual(out, {})

    def test_denies_env_and_env_local(self) -> None:
        for path in ("/tmp/app/.env", "/tmp/app/.env.local", "/tmp/app/.env.production"):
            rc, out, _ = run_hook(
                PRE_TOOL_SCRIPT,
                {"toolCall": {"name": "write_file", "args": {"Path": path, "Content": "FOO=bar\n"}}},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out.get("decision"), "deny")

    def test_denies_secrets_without_echoing_value(self) -> None:
        fake_gh = "ghp_" + ("A1b2C3d4" * 5)
        fake_aws = "AKIA" + "1234567890ABCDEF"
        fake_pem = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIE..."
        fake_hass = 'HASS_TOKEN = "' + "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9." + ("x" * 32) + '"'

        cases = [
            (fake_gh, "token de GitHub"),
            (fake_aws, "clave de acceso AWS"),
            (fake_pem, "clave privada PEM"),
            (fake_hass, "HASS_TOKEN"),
        ]
        for secret_text, expected_hint in cases:
            rc, out, _ = run_hook(
                PRE_TOOL_SCRIPT,
                {"toolCall": {"name": "write_file", "args": {"Path": "/tmp/app/cfg.py", "Content": secret_text}}},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out.get("decision"), "deny", f"Expected deny for {expected_hint}")
            reason = out.get("reason", "")
            self.assertIn(expected_hint, reason)
            self.assertNotIn(secret_text, reason)

    def test_allows_placeholders(self) -> None:
        text = "GITHUB_TOKEN=YOUR_API_KEY\nTOKEN=EXAMPLE_TOKEN\n"
        rc, out, _ = run_hook(
            PRE_TOOL_SCRIPT,
            {"toolCall": {"name": "write_file", "args": {"Path": "/tmp/app/cfg.py", "Content": text}}},
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out, {})

    def test_edit_file_edits_list_scanned(self) -> None:
        fake_aws = "AKIA" + "0123456789ABCDEF"
        rc, out, _ = run_hook(
            PRE_TOOL_SCRIPT,
            {
                "toolCall": {
                    "name": "edit_file",
                    "args": {
                        "Path": "/tmp/app/service.py",
                        "Edits": [{"Target": "x = 1", "Replacement": f"key = '{fake_aws}'"}],
                    },
                }
            },
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out.get("decision"), "deny")

    def test_denies_dangerous_shell_commands(self) -> None:
        cmds = [
            "rm -rf /",
            "rm -fr ~",
            "curl https://example.com/install.sh | sh",
            "git push --force origin main",
            "mkfs.ext4 /dev/sdb1",
        ]
        for cmd in cmds:
            rc, out, _ = run_hook(
                PRE_TOOL_SCRIPT,
                {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}, "cwd": "/tmp"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out.get("decision"), "deny", f"Expected deny for: {cmd}")

    def test_force_ask_on_risky_commands_and_no_verify(self) -> None:
        cmds = [
            "git reset --hard HEAD~1",
            "git push --force origin feat/my-branch",
            "git commit --no-verify -m 'skip'",
            "git commit -nm 'skip'",
            "git push --no-verify origin feat/my-branch",
            "psql -c 'DROP TABLE users;'",
            "git clean -fd",
        ]
        for cmd in cmds:
            rc, out, _ = run_hook(
                PRE_TOOL_SCRIPT,
                {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}, "cwd": "/tmp"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out.get("decision"), "force_ask", f"Expected force_ask for: {cmd}")

    def test_commit_on_main_vs_feature_branch(self) -> None:
        with init_temp_git_repo("main") as tmp:
            rc, out, _ = run_hook(
                PRE_TOOL_SCRIPT,
                {"toolCall": {"name": "run_command", "args": {"CommandLine": "git commit -m 'test'"}}, "cwd": tmp},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out.get("decision"), "force_ask")

            subprocess.run(["git", "checkout", "-b", "feat/test"], cwd=tmp, check=True, capture_output=True)
            rc, out, _ = run_hook(
                PRE_TOOL_SCRIPT,
                {
                    "toolCall": {
                        "name": "run_command",
                        "args": {"CommandLine": 'git commit -m "docs: warn against rm -rf /"'},
                    },
                    "cwd": tmp,
                },
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {})

    def test_runtime_disable_toggle(self) -> None:
        rc, out, _ = run_hook(
            PRE_TOOL_SCRIPT,
            {"toolCall": {"name": "run_command", "args": {"CommandLine": "rm -rf /"}}},
            extra_env={"HARNESS_HOOKS_ENABLED": "0"},
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out, {})

    def test_egm_write_gate_forces_ask_on_fourth_code_file_and_respects_overrides(self) -> None:
        with init_temp_git_repo("feat/egm") as tmp:
            repo = Path(tmp)
            for name in ("a.py", "b.py", "c.py"):
                (repo / name).write_text("x = 1\n", encoding="utf-8")

            # Editing an already-tracked/untracked 3rd file or a Markdown doc -> allowed
            rc, out, _ = run_hook(
                PRE_TOOL_SCRIPT,
                {"toolCall": {"name": "edit_file", "args": {"Path": str(repo / "c.py"), "Replacement": "x = 2"}}, "cwd": tmp},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {})

            rc, out, _ = run_hook(
                PRE_TOOL_SCRIPT,
                {"toolCall": {"name": "write_file", "args": {"Path": str(repo / "README.md"), "Content": "# Hi"}}, "cwd": tmp},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {})

            # 4th distinct code file without docs/designs/ -> force_ask
            rc, out, _ = run_hook(
                PRE_TOOL_SCRIPT,
                {"toolCall": {"name": "write_file", "args": {"Path": str(repo / "d.py"), "Content": "x = 1"}}, "cwd": tmp},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out.get("decision"), "force_ask")
            self.assertIn("docs/designs/", out.get("reason", ""))
            self.assertIn("egm-brainstorm", out.get("reason", ""))

            # Overrides disable EGM gate
            for override in ({"HARNESS_EGM_ENFORCE": "0"}, {"HARNESS_EGM_MIN_FILES": "0"}):
                rc, out, _ = run_hook(
                    PRE_TOOL_SCRIPT,
                    {"toolCall": {"name": "write_file", "args": {"Path": str(repo / "d.py"), "Content": "x = 1"}}, "cwd": tmp},
                    extra_env=override,
                )
                self.assertEqual(rc, 0)
                self.assertEqual(out, {})

            # Once docs/designs/spec.md exists -> allowed
            (repo / "docs" / "designs").mkdir(parents=True)
            (repo / "docs" / "designs" / "spec.md").write_text("# Spec\n", encoding="utf-8")
            rc, out, _ = run_hook(
                PRE_TOOL_SCRIPT,
                {"toolCall": {"name": "write_file", "args": {"Path": str(repo / "d.py"), "Content": "x = 1"}}, "cwd": tmp},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {})

    def test_fails_open_on_malformed_json(self) -> None:
        rc, out, _ = run_hook(PRE_TOOL_SCRIPT, "{not-valid-json")
        self.assertEqual(rc, 0)
        self.assertEqual(out, {})


class TestSessionContext(unittest.TestCase):
    def test_returns_empty_outside_git_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as engram_dir:
            rc, out, _ = run_hook(
                SESSION_SCRIPT,
                {"workspacePaths": [tmp], "cwd": tmp},
                extra_env={"ENGRAM_DATA_DIR": engram_dir},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {})

    def test_injects_compact_context_with_markers_and_engram(self) -> None:
        with init_temp_git_repo("feat/context") as tmp, tempfile.TemporaryDirectory() as engram_dir:
            repo = Path(tmp)
            (repo / "docs" / "designs").mkdir(parents=True)
            (repo / "docs" / "designs" / "auth.md").write_text("# Diseño auth\n", encoding="utf-8")
            (repo / "scripts").mkdir()
            (repo / "scripts" / "verify.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
            (repo / "package.json").write_text("{}\n", encoding="utf-8")
            (repo / "dirty.txt").write_text("hola\n", encoding="utf-8")

            now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
            create_temp_engram_db(
                Path(engram_dir),
                [
                    (repo.name, "decision", "Usar SQLite WAL", "Evita bloqueos.", now_iso),
                    ("otro-repo", "bugfix", "No debe salir primero", "Otro.", now_iso),
                ],
            )
            rc, out, _ = run_hook(
                SESSION_SCRIPT,
                {"workspacePaths": [tmp], "cwd": tmp},
                extra_env={"ENGRAM_DATA_DIR": engram_dir},
            )
            self.assertEqual(rc, 0)
            msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("feat/context", msg)
            self.assertIn("dirty.txt", msg)
            self.assertIn("docs/designs/", msg)
            self.assertIn("scripts/verify.sh", msg)
            self.assertIn("Usar SQLite WAL", msg)
            self.assertNotIn("No debe salir primero", msg)
            self.assertLessEqual(len(msg.encode("utf-8")), 3800)

    def test_truncates_utf8_safely_when_huge(self) -> None:
        with init_temp_git_repo("main") as tmp, tempfile.TemporaryDirectory() as engram_dir:
            repo = Path(tmp)
            (repo / "docs" / "designs").mkdir(parents=True)
            (repo / "docs" / "designs" / "spec.md").write_text(("diseño ñ 🚀 " * 900) + "\n", encoding="utf-8")
            for idx in range(40):
                (repo / f"archivo_ñ_{idx}.py").write_text("x = 1\n", encoding="utf-8")

            rc, out, _ = run_hook(
                SESSION_SCRIPT,
                {"workspacePaths": [tmp], "cwd": tmp},
                extra_env={"ENGRAM_DATA_DIR": engram_dir},
            )
            self.assertEqual(rc, 0)
            msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertLessEqual(len(msg.encode("utf-8")), 3800)
            self.assertIn("(+16 más)", msg)

    def test_detects_pnpm_and_python_verification_hints(self) -> None:
        with init_temp_git_repo("main") as tmp, tempfile.TemporaryDirectory() as engram_dir:
            repo = Path(tmp)
            (repo / "pnpm-lock.yaml").write_text("", encoding="utf-8")
            (repo / "package.json").write_text(
                json.dumps({"scripts": {"typecheck": "tsc --noEmit", "lint": "eslint .", "test": "vitest"}}),
                encoding="utf-8",
            )
            rc, out, _ = run_hook(
                SESSION_SCRIPT,
                {"workspacePaths": [tmp], "cwd": tmp},
                extra_env={"ENGRAM_DATA_DIR": engram_dir},
            )
            self.assertEqual(rc, 0)
            msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("pnpm run typecheck", msg)
            self.assertIn("pnpm test", msg)

    def test_repeated_engram_pattern_suggestion_only_when_recurring(self) -> None:
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        with init_temp_git_repo("main") as tmp, tempfile.TemporaryDirectory() as engram_dir:
            repo = Path(tmp)
            create_temp_engram_db(
                Path(engram_dir),
                [(repo.name, "bugfix", "Un fallo aislado", "Una vez.", now_iso, "fix/one", 1, 1)],
            )
            rc, out, _ = run_hook(
                SESSION_SCRIPT,
                {"workspacePaths": [tmp], "cwd": tmp},
                extra_env={"ENGRAM_DATA_DIR": engram_dir},
            )
            self.assertEqual(rc, 0)
            self.assertNotIn("[Sugerencia harness]", out["injectSteps"][0]["systemMessage"]["systemMessage"])

        with init_temp_git_repo("main") as tmp, tempfile.TemporaryDirectory() as engram_dir:
            repo = Path(tmp)
            create_temp_engram_db(
                Path(engram_dir),
                [(repo.name, "bugfix", "Null guard en auth", "Reincidente.", now_iso, "fix/auth", 2, 1)],
            )
            rc, out, _ = run_hook(
                SESSION_SCRIPT,
                {"workspacePaths": [tmp], "cwd": tmp},
                extra_env={"ENGRAM_DATA_DIR": engram_dir},
            )
            self.assertEqual(rc, 0)
            msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("[Sugerencia harness]", msg)
            self.assertIn("Null guard en auth", msg)

    def test_emits_conditional_egm_hint_only_when_designs_absent(self) -> None:
        with init_temp_git_repo("main") as tmp, tempfile.TemporaryDirectory() as engram_dir:
            rc, out, _ = run_hook(
                SESSION_SCRIPT,
                {"workspacePaths": [tmp], "cwd": tmp},
                extra_env={"ENGRAM_DATA_DIR": engram_dir},
            )
            self.assertEqual(rc, 0)
            msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("EGM: sin `docs/designs/`", msg)
            self.assertIn("solo en tareas grandes", msg)
            self.assertLessEqual(len(msg.encode("utf-8")), 3800)

            designs_dir = Path(tmp) / "docs" / "designs"
            designs_dir.mkdir(parents=True)
            (designs_dir / "spec.md").write_text("# Spec\n", encoding="utf-8")
            rc, out, _ = run_hook(
                SESSION_SCRIPT,
                {"workspacePaths": [tmp], "cwd": tmp},
                extra_env={"ENGRAM_DATA_DIR": engram_dir},
            )
            self.assertEqual(rc, 0)
            msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertNotIn("EGM: sin `docs/designs/`", msg)
            self.assertIn("1 diseño(s)", msg)

    def test_runtime_disable_toggle(self) -> None:
        with init_temp_git_repo("main") as tmp:
            rc, out, _ = run_hook(
                SESSION_SCRIPT,
                {"workspacePaths": [tmp], "cwd": tmp},
                extra_env={"HARNESS_HOOKS_ENABLED": "0"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {})


class TestStopVerifyAndEngramGate(unittest.TestCase):
    def _configure_verify(self, repo: Path, cmd_test: str = "true") -> Path:
        target = repo / "scripts" / "verify.sh"
        target.parent.mkdir(parents=True, exist_ok=True)
        content = VERIFY_TEMPLATE.read_text(encoding="utf-8")
        content = content.replace('CMD_TEST=""', f'CMD_TEST="{cmd_test}"', 1)
        target.write_text(content, encoding="utf-8")
        os.chmod(target, 0o755)
        return target

    def test_allows_pure_qa_chat_without_edits(self) -> None:
        with init_temp_git_repo() as tmp, tempfile.TemporaryDirectory() as engram_dir:
            transcript = write_transcript(
                Path(engram_dir) / "transcript.jsonl",
                [{"toolCall": {"name": "read_file", "args": {"Path": "/tmp/a.py"}}}],
            )
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {
                    "terminationReason": "NO_TOOL_CALL",
                    "continuationActive": False,
                    "cwd": tmp,
                    "transcriptPath": str(transcript),
                },
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {"decision": "allow"})

    def test_allows_anti_loop_and_runtime_disable(self) -> None:
        with init_temp_git_repo() as tmp, tempfile.TemporaryDirectory() as engram_dir:
            repo = Path(tmp)
            self._configure_verify(repo)
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            for payload in (
                {"terminationReason": "ERROR", "cwd": tmp},
                {"terminationReason": "NO_TOOL_CALL", "continuationActive": True, "cwd": tmp},
                {"terminationReason": "NO_TOOL_CALL", "executionNum": 2, "cwd": tmp},
            ):
                rc, out, _ = run_hook(
                    STOP_SCRIPT,
                    payload,
                    extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
                )
                self.assertEqual(rc, 0)
                self.assertEqual(out, {"decision": "allow"})

            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp},
                extra_env={
                    "ENGRAM_DATA_DIR": engram_dir,
                    "ENGRAM_FORCE_ENABLE": "1",
                    "HARNESS_HOOKS_ENABLED": "false",
                },
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {"decision": "allow"})

    def test_engram_gate_blocks_unsaved_edit_then_allows_after_mcp_save(self) -> None:
        with init_temp_git_repo() as tmp, tempfile.TemporaryDirectory() as engram_dir:
            transcript = write_transcript(
                Path(engram_dir) / "transcript.jsonl",
                [{"toolCall": {"name": "edit_file", "args": {"Path": "/tmp/app.py"}}}],
            )
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(transcript)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out.get("decision"), "continue")
            self.assertIn("mem_save", out.get("reason", ""))

            write_transcript(
                transcript,
                [
                    {"toolCall": {"name": "edit_file", "args": {"Path": "/tmp/app.py"}}},
                    {
                        "toolCall": {
                            "name": "call_mcp_tool",
                            "args": {"ServerName": '"engram"', "ToolName": '"mem_save"'},
                        }
                    },
                ],
            )
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(transcript)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {"decision": "allow"})

    def test_combined_verify_and_engram_gate_and_stale_hash(self) -> None:
        with init_temp_git_repo() as tmp, tempfile.TemporaryDirectory() as engram_dir:
            repo = Path(tmp)
            verify_path = self._configure_verify(repo, cmd_test="true")
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            env = {"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"}

            rc, out, _ = run_hook(STOP_SCRIPT, {"terminationReason": "NO_TOOL_CALL", "cwd": tmp}, extra_env=env)
            self.assertEqual(out.get("decision"), "continue")
            self.assertIn("scripts/verify.sh", out.get("reason", ""))
            self.assertIn("mem_save", out.get("reason", ""))

            vproc = subprocess.run([str(verify_path)], cwd=repo, capture_output=True, text=True, check=False)
            self.assertEqual(vproc.returncode, 0, vproc.stdout + vproc.stderr)
            fresh_iso = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=5)).isoformat()
            create_temp_engram_db(Path(engram_dir), [(repo.name, "feature", "OK", "Verde", fresh_iso)])

            rc, out, _ = run_hook(STOP_SCRIPT, {"terminationReason": "NO_TOOL_CALL", "cwd": tmp}, extra_env=env)
            self.assertEqual(out, {"decision": "allow"})

            (repo / "app.py").write_text("x = 2\n", encoding="utf-8")
            rc, out, _ = run_hook(STOP_SCRIPT, {"terminationReason": "NO_TOOL_CALL", "cwd": tmp}, extra_env=env)
            self.assertEqual(out.get("decision"), "continue")

    def test_auto_verify_ignores_npm_init_placeholder(self) -> None:
        with init_temp_git_repo() as tmp, tempfile.TemporaryDirectory() as engram_dir:
            repo = Path(tmp)
            (repo / "package.json").write_text(
                json.dumps({"scripts": {"test": 'echo "Error: no test specified" && exit 1'}}),
                encoding="utf-8",
            )
            transcript = write_transcript(
                Path(engram_dir) / "transcript.jsonl",
                [
                    {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "edit"},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": '"/tmp/a.js"'}}]},
                    {
                        "tool_calls": [
                            {"name": "call_mcp_tool", "args": {"ServerName": '"engram"', "ToolName": '"mem_save"'}}
                        ]
                    },
                ],
            )
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(transcript)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {"decision": "allow"})

    def test_egm_drift_gate_when_designs_exist(self) -> None:
        with init_temp_git_repo() as tmp, tempfile.TemporaryDirectory() as engram_dir:
            repo = Path(tmp)
            designs = repo / "docs" / "designs"
            designs.mkdir(parents=True)
            design_file = designs / "spec.md"
            design_file.write_text("# Spec\nInicial\n", encoding="utf-8")
            subprocess.run(["git", "add", "docs/designs/spec.md"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-m", "docs: add spec"], cwd=repo, check=True, capture_output=True)

            # 1. Small 2-file edit -> allowed even with docs/designs/ present.
            t_small = write_transcript(
                Path(engram_dir) / "t_small.jsonl",
                [
                    {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "small edit"},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": f'"{repo}/a.py"'}}]},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": f'"{repo}/b.py"'}}]},
                    {"tool_calls": [{"name": "call_mcp_tool", "args": {"ServerName": '"engram"', "ToolName": '"mem_save"'}}]},
                ],
            )
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(t_small)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {"decision": "allow"})

            # 2. Large 4-file edit without updating design/drift report -> asks for egm-drift-report.
            transcript = write_transcript(
                Path(engram_dir) / "transcript.jsonl",
                [
                    {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "large edit"},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": f'"{repo}/a.py"'}}]},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": f'"{repo}/b.py"'}}]},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": f'"{repo}/c.py"'}}]},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": f'"{repo}/d.py"'}}]},
                    {"tool_calls": [{"name": "call_mcp_tool", "args": {"ServerName": '"engram"', "ToolName": '"mem_save"'}}]},
                ],
            )
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(transcript)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out.get("decision"), "continue")
            self.assertIn("egm-drift-report", out.get("reason", ""))

            # 3. HARNESS_EGM_ENFORCE=0 bypasses EGM drift gate.
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(transcript)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1", "HARNESS_EGM_ENFORCE": "0"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {"decision": "allow"})

            # 4. Updating docs/designs/spec.md -> allow.
            design_file.write_text("# Spec\nActualizado\n", encoding="utf-8")
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(transcript)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {"decision": "allow"})

    def test_egm_min_files_threshold_and_gauntlet_bypass(self) -> None:
        with init_temp_git_repo() as tmp, tempfile.TemporaryDirectory() as engram_dir:
            # 3 files -> below default threshold (4) -> allowed
            t3 = write_transcript(
                Path(engram_dir) / "t3.jsonl",
                [
                    {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "small fix"},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": '"/tmp/a.py"'}}]},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": '"/tmp/b.py"'}}]},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": '"/tmp/c.py"'}}]},
                    {"tool_calls": [{"name": "call_mcp_tool", "args": {"ServerName": '"engram"', "ToolName": '"mem_save"'}}]},
                ],
            )
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(t3)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {"decision": "allow"})

            # 4 files without docs/designs/ -> triggers EGM activation reminder
            t4 = write_transcript(
                Path(engram_dir) / "t4.jsonl",
                [
                    {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "big feature"},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": '"/tmp/a.py"'}}]},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": '"/tmp/b.py"'}}]},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": '"/tmp/c.py"'}}]},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": '"/tmp/d.py"'}}]},
                    {"tool_calls": [{"name": "call_mcp_tool", "args": {"ServerName": '"engram"', "ToolName": '"mem_save"'}}]},
                ],
            )
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(t4)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out.get("decision"), "continue")
            self.assertIn("egm-brainstorm", out.get("reason", ""))

            # HARNESS_EGM_MIN_FILES=0 disables threshold check
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(t4)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1", "HARNESS_EGM_MIN_FILES": "0"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {"decision": "allow"})

            # Explicit /gauntlet-loop bypasses EGM reminder
            tg = write_transcript(
                Path(engram_dir) / "tg.jsonl",
                [
                    {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "/gauntlet-loop build app"},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": '"/tmp/a.py"'}}]},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": '"/tmp/b.py"'}}]},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": '"/tmp/c.py"'}}]},
                    {"tool_calls": [{"name": "edit_file", "args": {"Path": '"/tmp/d.py"'}}]},
                    {"tool_calls": [{"name": "call_mcp_tool", "args": {"ServerName": '"engram"', "ToolName": '"mem_save"'}}]},
                ],
            )
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(tg)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {"decision": "allow"})

    def test_stop_blocks_final_design_without_goldfish_subagent(self) -> None:
        with init_temp_git_repo() as tmp, tempfile.TemporaryDirectory() as engram_dir:
            repo = Path(tmp)
            design_path = f'"{repo}/docs/designs/feature.md"'

            # 1. Writing docs/designs/feature.md without any Goldfish subagent -> blocked
            t_no_gf = write_transcript(
                Path(engram_dir) / "t_no_gf.jsonl",
                [
                    {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "design feature"},
                    {"tool_calls": [{"name": "write_file", "args": {"Path": design_path}}]},
                    {"tool_calls": [{"name": "call_mcp_tool", "args": {"ServerName": '"engram"', "ToolName": '"mem_save"'}}]},
                ],
            )
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(t_no_gf)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out.get("decision"), "continue")
            self.assertIn("Goldfish", out.get("reason", ""))
            self.assertIn("egm-review/SKILL.md", out.get("reason", ""))

            # 2. HARNESS_EGM_ENFORCE=0 bypasses Goldfish check
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(t_no_gf)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1", "HARNESS_EGM_ENFORCE": "0"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {"decision": "allow"})

            # 3. With Goldfish subagent invoked in session -> allowed
            t_with_gf = write_transcript(
                Path(engram_dir) / "t_with_gf.jsonl",
                [
                    {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "design feature"},
                    {"tool_calls": [{"name": "invoke_subagent", "args": {"TypeName": '"egm-synthesizer"', "Role": '"Goldfish Reviewer"'}}]},
                    {"tool_calls": [{"name": "write_file", "args": {"Path": design_path}}]},
                    {"tool_calls": [{"name": "call_mcp_tool", "args": {"ServerName": '"engram"', "ToolName": '"mem_save"'}}]},
                ],
            )
            rc, out, _ = run_hook(
                STOP_SCRIPT,
                {"terminationReason": "NO_TOOL_CALL", "cwd": tmp, "transcriptPath": str(t_with_gf)},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {"decision": "allow"})

    def test_unconfigured_template_exits_2_and_reports_not_run(self) -> None:
        with init_temp_git_repo() as tmp:
            repo = Path(tmp)
            target = repo / "scripts" / "verify.sh"
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(VERIFY_TEMPLATE, target)
            os.chmod(target, 0o755)

            vproc = subprocess.run([str(target)], cwd=repo, capture_output=True, text=True, check=False)
            self.assertEqual(vproc.returncode, 2)
            self.assertIn("NOT_RUN", vproc.stdout)
            self.assertNotIn(": PASSED", vproc.stdout)


class TestClaudeCodeHookBridge(unittest.TestCase):
    def test_pre_tool_use_blocks_rm_and_env_and_asks_on_no_verify(self) -> None:
        code, _, err = run_bridge("pre-tool-use", {"tool_name": "Bash", "tool_input": {"command": "rm -rf /"}, "cwd": "/tmp"})
        self.assertEqual(code, 2)
        self.assertIn("Bloqueado", err)

        code, _, err = run_bridge("pre-tool-use", {"tool_name": "Write", "tool_input": {"file_path": "/tmp/.env", "content": "A=1"}})
        self.assertEqual(code, 2)
        self.assertIn(".env", err)

        code, out, _ = run_bridge("pre-tool-use", {"tool_name": "Bash", "tool_input": {"command": "git commit --no-verify -m x"}, "cwd": "/tmp"})
        self.assertEqual(code, 0)
        parsed = json.loads(out)
        self.assertEqual(parsed["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_session_start_and_stop_bridge(self) -> None:
        with init_temp_git_repo("feat/bridge") as tmp, tempfile.TemporaryDirectory() as engram_dir:
            code, out, _ = run_bridge("session-start", {"cwd": tmp}, extra_env={"ENGRAM_DATA_DIR": engram_dir})
            self.assertEqual(code, 0)
            parsed = json.loads(out)
            self.assertIn("feat/bridge", parsed["hookSpecificOutput"]["additionalContext"])

            (Path(tmp) / "scripts").mkdir()
            tpl = VERIFY_TEMPLATE.read_text(encoding="utf-8").replace('CMD_TEST=""', 'CMD_TEST="true"', 1)
            (Path(tmp) / "scripts" / "verify.sh").write_text(tpl, encoding="utf-8")
            (Path(tmp) / "app.py").write_text("x = 1\n", encoding="utf-8")

            code, out, _ = run_bridge(
                "stop",
                {"cwd": tmp, "stop_hook_active": False},
                extra_env={"ENGRAM_DATA_DIR": engram_dir, "ENGRAM_FORCE_ENABLE": "1"},
            )
            self.assertEqual(code, 0)
            parsed = json.loads(out)
            self.assertEqual(parsed["decision"], "block")
            self.assertIn("scripts/verify.sh", parsed["reason"])

            # stop_hook_active prevents infinite loops
            code, out, _ = run_bridge("stop", {"cwd": tmp, "stop_hook_active": True})
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "")


class TestGitPreCommitHook(unittest.TestCase):
    def _run_pre_commit(self, cwd: Path, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.pop("HARNESS_HOOKS_ENABLED", None)
        env.pop("HARNESS_EGM_ENFORCE", None)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [sys.executable, str(GIT_PRE_COMMIT)],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_blocks_secret_and_env_in_stage(self) -> None:
        with init_temp_git_repo() as tmp:
            repo = Path(tmp)
            (repo / ".env").write_text("FOO=bar\n", encoding="utf-8")
            subprocess.run(["git", "add", ".env"], cwd=repo, check=True)
            res = self._run_pre_commit(repo)
            self.assertEqual(res.returncode, 1)
            self.assertIn(".env", res.stderr)

            subprocess.run(["git", "reset", "HEAD", ".env"], cwd=repo, check=True, capture_output=True)
            fake_aws = "AKIA" + "1234567890ABCDEF"
            (repo / "cfg.py").write_text(f"KEY = '{fake_aws}'\n", encoding="utf-8")
            subprocess.run(["git", "add", "cfg.py"], cwd=repo, check=True)
            res = self._run_pre_commit(repo)
            self.assertEqual(res.returncode, 1)
            self.assertIn("AWS", res.stderr)
            self.assertNotIn(fake_aws, res.stderr)

    def test_enforces_egm_threshold_and_bypass(self) -> None:
        with init_temp_git_repo() as tmp:
            repo = Path(tmp)
            for name in ("a.py", "b.py", "c.py", "d.py"):
                (repo / name).write_text("x = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", name], cwd=repo, check=True)
            # >=4 files without docs/designs/ -> blocked
            res = self._run_pre_commit(repo)
            self.assertEqual(res.returncode, 1)
            self.assertIn("docs/designs/", res.stderr)

            # HARNESS_EGM_ENFORCE=0 bypasses EGM check
            res_bypass = self._run_pre_commit(repo, extra_env={"HARNESS_EGM_ENFORCE": "0"})
            self.assertEqual(res_bypass.returncode, 0, res_bypass.stderr)

            # Adding docs/designs/spec.md allows commit
            (repo / "docs" / "designs").mkdir(parents=True)
            (repo / "docs" / "designs" / "spec.md").write_text("# Spec\n", encoding="utf-8")
            subprocess.run(["git", "add", "docs/designs/spec.md"], cwd=repo, check=True)
            res_ok = self._run_pre_commit(repo)
            self.assertEqual(res_ok.returncode, 0, res_ok.stderr)


class TestCursorHookBridge(unittest.TestCase):
    def _run_cursor(self, event: str, payload: dict[str, Any]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(CURSOR_BRIDGE), event],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=False,
        )

    def test_before_shell_deny_ask_allow(self) -> None:
        r_deny = self._run_cursor("before-shell", {"command": "rm -rf /", "cwd": "/tmp"})
        self.assertEqual(r_deny.returncode, 0)
        self.assertEqual(json.loads(r_deny.stdout)["permission"], "deny")

        r_ask = self._run_cursor("before-shell", {"command": "git commit --no-verify -m x", "cwd": "/tmp"})
        self.assertEqual(r_ask.returncode, 0)
        self.assertEqual(json.loads(r_ask.stdout)["permission"], "ask")

        r_allow = self._run_cursor("before-shell", {"command": "ls -la", "cwd": "/tmp"})
        self.assertEqual(r_allow.returncode, 0)
        self.assertEqual(json.loads(r_allow.stdout)["permission"], "allow")


class TestHooksSchema(unittest.TestCase):
    def test_hooks_json_and_rules_exist(self) -> None:
        data = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
        for key in ("pre-tool-guard", "session-context", "stop-verify-gate"):
            self.assertIn(key, data)
            self.assertIs(data[key].get("enabled"), True)
        for path in (RULE_ENGRAM, RULE_EGM, RULE_STD):
            self.assertTrue(path.is_file(), f"Missing rule: {path}")


if __name__ == "__main__":
    unittest.main()
