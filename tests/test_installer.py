#!/usr/bin/env python3
"""Integration tests for install.sh, all 6 agent adapters (incl. Freebuff), doctor.sh, and check_hygiene.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
INSTALL_SH = ROOT_DIR / "install.sh"
DOCTOR_SH = ROOT_DIR / "scripts" / "doctor.sh"
HYGIENE_PY = ROOT_DIR / "scripts" / "check_hygiene.py"


class TestInstallerAndAdapters(unittest.TestCase):
    def _run_install(
        self,
        args: list[str],
        fake_home: Path,
        extra_env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["HOME"] = str(fake_home)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            ["bash", str(INSTALL_SH), *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

    def test_dry_run_all_full_has_no_side_effects(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            proc = self._run_install(["--all", "--profile", "full", "--dry-run"], fake_home)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("[dry-run]", proc.stdout)
            self.assertIn("[freebuff]", proc.stdout)
            self.assertIn("get-shit-done-cc@latest", proc.stdout)
            self.assertIn("freebuff", proc.stdout)
            # Zero files written under fake_home in dry-run mode
            self.assertEqual(list(fake_home.iterdir()), [])

    def test_default_dry_run_includes_gsd(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            proc = self._run_install(["--dry-run"], fake_home)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("get-shit-done-cc@latest", proc.stdout)
            self.assertEqual(list(fake_home.iterdir()), [])

    def test_global_install_all_6_agents_idempotent_and_doctor_passes(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            # Seed pre-existing configs to verify backup + merge preservation
            (fake_home / ".gemini" / "config").mkdir(parents=True)
            (fake_home / ".gemini" / "config" / "mcp_config.json").write_text(
                json.dumps({"mcpServers": {"custom": {"command": "echo", "args": []}}}) + "\n",
                encoding="utf-8",
            )
            (fake_home / ".agents").mkdir(parents=True)
            (fake_home / ".agents" / "mcp.json").write_text(
                json.dumps({"mcpServers": {"existing": {"command": "echo", "args": []}}}) + "\n",
                encoding="utf-8",
            )
            (fake_home / ".claude").mkdir(parents=True)
            (fake_home / ".claude" / "settings.json").write_text(
                json.dumps({"theme": "dark"}) + "\n",
                encoding="utf-8",
            )

            # Use --no-skills to keep offline test fast and verify bundled/config flow separately,
            # then run again with --pack none to verify idempotency + bundled skills.
            args = ["--agent", "all", "--global", "--no-skills", "--with-mcp"]
            r1 = self._run_install(args, fake_home)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)

            # Antigravity: absolute hook path + MCP merge + backup
            ag_hooks = json.loads((fake_home / ".gemini" / "config" / "hooks.json").read_text(encoding="utf-8"))
            ag_cmd = ag_hooks["pre-tool-guard"]["PreToolUse"][0]["hooks"][0]["command"]
            self.assertNotIn("./hooks/", ag_cmd)
            self.assertIn("pre_tool_guard.py", ag_cmd)
            ag_mcp = json.loads((fake_home / ".gemini" / "config" / "mcp_config.json").read_text(encoding="utf-8"))
            self.assertIn("custom", ag_mcp["mcpServers"])
            self.assertIn("engram", ag_mcp["mcpServers"])
            self.assertTrue(list((fake_home / ".gemini" / "config").glob("mcp_config.json.bak.*")))

            # Claude Code: settings.json merged preserving theme + hook_bridge.py
            cc_settings = json.loads((fake_home / ".claude" / "settings.json").read_text(encoding="utf-8"))
            self.assertEqual(cc_settings.get("theme"), "dark")
            self.assertEqual(len(cc_settings["hooks"]["PreToolUse"]), 1)
            self.assertTrue((fake_home / ".claude" / "hooks" / "hook_bridge.py").is_file())
            self.assertTrue((fake_home / ".claude" / "CLAUDE.md").is_file())

            # Cursor: .mdc rules with alwaysApply + hooks.json + mcp.json
            cursor_mdc = list((fake_home / ".cursor" / "rules").glob("*.mdc"))
            self.assertGreaterEqual(len(cursor_mdc), 3)
            self.assertIn("alwaysApply: true", cursor_mdc[0].read_text(encoding="utf-8"))
            self.assertIn("engram", json.loads((fake_home / ".cursor" / "mcp.json").read_text(encoding="utf-8"))["mcpServers"])
            cur_hooks = json.loads((fake_home / ".cursor" / "hooks.json").read_text(encoding="utf-8"))
            self.assertEqual(cur_hooks["version"], 1)
            self.assertEqual(len(cur_hooks["hooks"]["beforeShellExecution"]), 1)

            # Codex: AGENTS.md + hooks.json + config.toml
            codex_toml = (fake_home / ".codex" / "config.toml").read_text(encoding="utf-8")
            self.assertIn("[mcp_servers.engram]", codex_toml)
            self.assertTrue((fake_home / ".codex" / "AGENTS.md").is_file())
            codex_hooks = json.loads((fake_home / ".codex" / "hooks.json").read_text(encoding="utf-8"))
            self.assertEqual(len(codex_hooks["hooks"]["PreToolUse"]), 1)

            # OpenCode: AGENTS.md + opencode.json + plugin
            oc = json.loads((fake_home / ".config" / "opencode" / "opencode.json").read_text(encoding="utf-8"))
            self.assertEqual(oc["mcp"]["engram"]["type"], "local")
            self.assertTrue((fake_home / ".config" / "opencode" / "AGENTS.md").is_file())
            self.assertTrue((fake_home / ".config" / "opencode" / "plugins" / "harness-propio.js").is_file())

            # Freebuff: ~/.agents/mcp.json (merged preserving existing) + rules + AGENTS.md + skills dir
            fb_mcp = json.loads((fake_home / ".agents" / "mcp.json").read_text(encoding="utf-8"))
            self.assertIn("existing", fb_mcp["mcpServers"])
            self.assertIn("engram", fb_mcp["mcpServers"])
            self.assertTrue(list((fake_home / ".agents").glob("mcp.json.bak.*")))
            self.assertTrue((fake_home / ".agents" / "AGENTS.md").is_file())
            self.assertTrue((fake_home / ".agents" / "rules" / "engram-mandatory.md").is_file())

            # Run a second time to verify idempotency (no duplicate blocks or hooks)
            r2 = self._run_install(args, fake_home)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            cc_settings2 = json.loads((fake_home / ".claude" / "settings.json").read_text(encoding="utf-8"))
            self.assertEqual(len(cc_settings2["hooks"]["PreToolUse"]), 1)
            codex_toml2 = (fake_home / ".codex" / "config.toml").read_text(encoding="utf-8")
            self.assertEqual(codex_toml2.count("[mcp_servers.engram]"), 1)
            fb_agents_md = (fake_home / ".agents" / "AGENTS.md").read_text(encoding="utf-8")
            self.assertEqual(fb_agents_md.count("<!-- harness-propio:start -->"), 1)

            # Doctor passes across all 6 agents with 0 errors and 0 missing
            env = os.environ.copy()
            env["HOME"] = str(fake_home)
            doc = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "all", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(doc.returncode, 0, doc.stdout + doc.stderr)
            report = json.loads(doc.stdout)
            self.assertEqual(report["summary"]["errors"], 0)
            self.assertEqual(report["summary"]["missing"], 0)

    def test_project_install_coexists_antigravity_and_freebuff_plus_bundled_skills(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp, tempfile.TemporaryDirectory() as proj_tmp:
            fake_home = Path(home_tmp)
            proj = Path(proj_tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            r = self._run_install(
                ["--agent", "all", "--project", str(proj), "--pack", "none", "--no-gsd", "--with-mcp"],
                fake_home,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            # Antigravity uses .agents/mcp_config.json while Freebuff uses .agents/mcp.json (no collision)
            self.assertTrue((proj / ".agents" / "mcp_config.json").is_file())
            self.assertTrue((proj / ".agents" / "mcp.json").is_file())
            self.assertTrue((proj / "AGENTS.md").is_file())
            self.assertTrue((proj / ".agents" / "skills" / "gauntlet-loop" / "SKILL.md").is_file())
            self.assertTrue((proj / ".agents" / "skills" / "deep-research" / "SKILL.md").is_file())
            self.assertTrue((proj / ".githooks" / "pre-commit").is_file())
            hp = subprocess.run(
                ["git", "-C", str(proj), "config", "--get", "core.hooksPath"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(hp.stdout.strip(), ".githooks")

    def test_local_mirror_skills_for_freebuff(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp, tempfile.TemporaryDirectory() as src_tmp:
            fake_home = Path(home_tmp)
            local_skills = Path(src_tmp)
            demo = local_skills / "mi-skill-local"
            demo.mkdir()
            (demo / "SKILL.md").write_text("---\nname: mi-skill-local\ndescription: Demo\n---\n# Demo\n", encoding="utf-8")

            r = self._run_install(
                ["--agent", "freebuff", "--global", "--pack", "none", "--no-gsd", "--from-local", str(local_skills)],
                fake_home,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue((fake_home / ".agents" / "skills" / "mi-skill-local" / "SKILL.md").is_file())

    def test_doctor_reports_gsd_warning_then_ok_when_gsd_skill_present(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            inst = self._run_install(["--agent", "freebuff", "--global", "--no-skills", "--with-mcp"], fake_home)
            self.assertEqual(inst.returncode, 0, inst.stdout + inst.stderr)
            self.assertIn("[install] AVISO GSD:", inst.stdout)

            env = os.environ.copy()
            env["HOME"] = str(fake_home)
            doc1 = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "freebuff", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(doc1.returncode, 0, doc1.stdout + doc1.stderr)
            checks1 = json.loads(doc1.stdout)["checks"]
            gsd1 = next(c for c in checks1 if c["category"] == "freebuff" and c["name"] == "gsd")
            self.assertEqual(gsd1["status"], "warning")
            self.assertIn("--with-gsd", gsd1["detail"])

            gsd_skill = fake_home / ".agents" / "skills" / "gsd-progress"
            gsd_skill.mkdir(parents=True)
            (gsd_skill / "SKILL.md").write_text("---\nname: gsd-progress\ndescription: Progress\n---\n", encoding="utf-8")

            doc2 = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "freebuff", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(doc2.returncode, 0, doc2.stdout + doc2.stderr)
            checks2 = json.loads(doc2.stdout)["checks"]
            gsd2 = next(c for c in checks2 if c["category"] == "freebuff" and c["name"] == "gsd")
            self.assertEqual(gsd2["status"], "ok")

    def test_drift_detection_and_update_restores_sync(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            r = self._run_install(["--agent", "freebuff", "--global", "--no-skills", "--with-mcp"], fake_home)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

            env = os.environ.copy()
            env["HOME"] = str(fake_home)
            doc_ok = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "freebuff", "--json"],
                env=env, capture_output=True, text=True, check=False,
            )
            self.assertEqual(doc_ok.returncode, 0, doc_ok.stdout + doc_ok.stderr)
            drift_ok = next(
                c for c in json.loads(doc_ok.stdout)["checks"]
                if c["category"] == "freebuff" and c["name"] == "drift"
            )
            self.assertEqual(drift_ok["status"], "ok")

            # Tamper with an installed managed file -> doctor reports drift warning
            hook_file = fake_home / ".agents" / "hooks" / "pre_tool_guard.py"
            hook_file.write_text("# modified locally\n", encoding="utf-8")
            doc_drift = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "freebuff", "--json"],
                env=env, capture_output=True, text=True, check=False,
            )
            drift_warn = next(
                c for c in json.loads(doc_drift.stdout)["checks"]
                if c["category"] == "freebuff" and c["name"] == "drift"
            )
            self.assertEqual(drift_warn["status"], "warning")
            self.assertIn("modified=1", drift_warn["detail"])

            # --update detects installed freebuff automatically and restores clean state
            upd = self._run_install(["--update"], fake_home)
            self.assertEqual(upd.returncode, 0, upd.stdout + upd.stderr)
            doc_fixed = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "freebuff", "--json"],
                env=env, capture_output=True, text=True, check=False,
            )
            drift_fixed = next(
                c for c in json.loads(doc_fixed.stdout)["checks"]
                if c["category"] == "freebuff" and c["name"] == "drift"
            )
            self.assertEqual(drift_fixed["status"], "ok")

    def test_uninstall_preserves_user_files_and_restores_backups(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            claude_dir = fake_home / ".claude"
            claude_dir.mkdir(parents=True)
            orig_settings = json.dumps({"theme": "solarized", "customKey": True}) + "\n"
            (claude_dir / "settings.json").write_text(orig_settings, encoding="utf-8")
            (claude_dir / "CLAUDE.md").write_text("# Mis notas personales\n", encoding="utf-8")
            (claude_dir / "user_rule.md").write_text("# No borrar\n", encoding="utf-8")

            r = self._run_install(["--agent", "claude", "--global", "--no-skills", "--with-mcp"], fake_home)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

            # Dry-run uninstall leaves everything untouched
            dry = self._run_install(["--uninstall", "--agent", "claude", "--global", "--dry-run"], fake_home)
            self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
            self.assertIn("[dry-run]", dry.stdout)
            self.assertTrue((claude_dir / "hooks" / "hook_bridge.py").is_file())

            # Real uninstall with --restore-backup removes managed files and restores settings.json
            un = self._run_install(["--uninstall", "--agent", "claude", "--global", "--restore-backup"], fake_home)
            self.assertEqual(un.returncode, 0, un.stdout + un.stderr)
            self.assertFalse((claude_dir / "hooks" / "hook_bridge.py").exists())
            self.assertFalse((claude_dir / ".harness-propio-state.claude.json").exists())
            self.assertTrue((claude_dir / "user_rule.md").is_file())
            claude_md = (claude_dir / "CLAUDE.md").read_text(encoding="utf-8")
            self.assertIn("Mis notas personales", claude_md)
            self.assertNotIn("harness-propio:start", claude_md)
            self.assertEqual((claude_dir / "settings.json").read_text(encoding="utf-8"), orig_settings)

    def test_project_uninstall_isolates_freebuff_and_antigravity_and_cleans_githooks(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp, tempfile.TemporaryDirectory() as proj_tmp:
            fake_home = Path(home_tmp)
            proj = Path(proj_tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)

            r = self._run_install(
                ["--agent", "antigravity", "--project", str(proj), "--no-skills", "--with-mcp"],
                fake_home,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r2 = self._run_install(
                ["--agent", "freebuff", "--project", str(proj), "--no-skills", "--with-mcp"],
                fake_home,
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)

            # Removing only freebuff must keep shared .agents/hooks/* and .githooks/pre-commit alive for antigravity
            un_fb = self._run_install(["--uninstall", "--agent", "freebuff", "--project", str(proj)], fake_home)
            self.assertEqual(un_fb.returncode, 0, un_fb.stdout + un_fb.stderr)
            self.assertFalse((proj / ".agents" / ".harness-propio-state.freebuff.json").exists())
            self.assertTrue((proj / ".agents" / ".harness-propio-state.antigravity.json").is_file())
            self.assertTrue((proj / ".agents" / "hooks" / "pre_tool_guard.py").is_file())
            self.assertTrue((proj / ".githooks" / "pre-commit").is_file())

            # Removing antigravity (the last agent) removes shared hooks and .githooks/pre-commit
            un_ag = self._run_install(["--uninstall", "--agent", "antigravity", "--project", str(proj)], fake_home)
            self.assertEqual(un_ag.returncode, 0, un_ag.stdout + un_ag.stderr)
            self.assertFalse((proj / ".agents" / "hooks" / "pre_tool_guard.py").exists())
            self.assertFalse((proj / ".githooks" / "pre-commit").exists())
            hp = subprocess.run(
                ["git", "-C", str(proj), "config", "--get", "core.hooksPath"],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(hp.returncode, 0)

    def test_manifest_skills_cli_entries_have_owner_repo(self) -> None:
        manifest = json.loads((ROOT_DIR / "skills" / "manifest.json").read_text(encoding="utf-8"))
        skills = manifest.get("skills", [])
        self.assertTrue(skills)
        local_mirrors = [s.get("id") for s in skills if s.get("kind") == "local-mirror"]
        self.assertEqual(local_mirrors, [], f"Unexpected local-mirror entries: {local_mirrors}")
        cli_entries = [s for s in skills if s.get("kind") == "skills-cli"]
        self.assertGreaterEqual(len(cli_entries), 10)
        for entry in cli_entries:
            src = str(entry.get("source", ""))
            parts = src.split("/")
            self.assertEqual(len(parts), 2, f"Expected owner/repo for {entry.get('id')}: {src}")
            self.assertTrue(parts[0] and parts[1], f"Empty owner or repo in {src}")

    def test_gsd_propagation_copies_gsd_skills_to_freebuff(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            src_gsd = fake_home / ".gemini" / "config" / "skills" / "gsd-progress"
            src_gsd.mkdir(parents=True)
            (src_gsd / "SKILL.md").write_text("---\nname: gsd-progress\ndescription: Progress\n---\n", encoding="utf-8")

            inst = self._run_install(["--agent", "freebuff", "--global", "--no-skills", "--with-mcp"], fake_home)
            self.assertEqual(inst.returncode, 0, inst.stdout + inst.stderr)

            fb_skills = fake_home / ".agents" / "skills"
            env = os.environ.copy()
            env["HOME"] = str(fake_home)
            prop = subprocess.run(
                [
                    "bash",
                    str(ROOT_DIR / "scripts" / "install-skills.sh"),
                    "--dest",
                    str(fb_skills),
                    "--agent",
                    "freebuff",
                    "--pack",
                    "none",
                    "--propagate-gsd",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(prop.returncode, 0, prop.stdout + prop.stderr)
            self.assertTrue((fb_skills / "gsd-progress" / "SKILL.md").is_file())

            doc = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "freebuff", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(doc.returncode, 0, doc.stdout + doc.stderr)
            gsd_check = next(
                c for c in json.loads(doc.stdout)["checks"]
                if c["category"] == "freebuff" and c["name"] == "gsd"
            )
            self.assertEqual(gsd_check["status"], "ok")

    def test_global_git_hooks_install_chain_and_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp, tempfile.TemporaryDirectory() as repo_tmp:
            fake_home = Path(home_tmp)
            gitconfig = fake_home / ".gitconfig"
            gitconfig.write_text("", encoding="utf-8")
            extra_env = {
                "GIT_CONFIG_GLOBAL": str(gitconfig),
                "GIT_AUTHOR_NAME": "Test",
                "GIT_AUTHOR_EMAIL": "test@example.com",
                "GIT_COMMITTER_NAME": "Test",
                "GIT_COMMITTER_EMAIL": "test@example.com",
            }
            env = os.environ.copy()
            env["HOME"] = str(fake_home)
            env.update(extra_env)

            inst = self._run_install(
                ["--agent", "freebuff", "--global", "--no-skills", "--global-git-hooks"],
                fake_home,
                extra_env=extra_env,
            )
            self.assertEqual(inst.returncode, 0, inst.stdout + inst.stderr)
            gh_hook = fake_home / ".githooks" / "pre-commit"
            self.assertTrue(gh_hook.is_file())
            self.assertTrue((fake_home / ".githooks" / "harness" / "git_pre_commit.py").is_file())
            self.assertTrue((fake_home / ".githooks" / "harness" / "pre_tool_guard.py").is_file())

            hp = subprocess.run(
                ["git", "config", "--global", "--get", "core.hooksPath"],
                env=env, capture_output=True, text=True, check=False,
            )
            self.assertEqual(hp.returncode, 0)
            self.assertEqual(Path(hp.stdout.strip()).resolve(), (fake_home / ".githooks").resolve())

            doc = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "freebuff", "--json"],
                env=env, capture_output=True, text=True, check=False,
            )
            self.assertEqual(doc.returncode, 0, doc.stdout + doc.stderr)
            gh_check = next(
                c for c in json.loads(doc.stdout)["checks"]
                if c["category"] == "git" and c["name"] == "global-pre-commit"
            )
            self.assertEqual(gh_check["status"], "ok")

            # Verify repo-local pre-commit hook is chained and global hook still enforces .env blocking
            repo = Path(repo_tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, env=env, check=True, capture_output=True)
            marker = repo / ".local_hook_ran"
            local_hook = repo / ".git" / "hooks" / "pre-commit"
            local_hook.parent.mkdir(parents=True, exist_ok=True)
            local_hook.write_text(f"#!/usr/bin/env bash\ntouch '{marker}'\n", encoding="utf-8")
            local_hook.chmod(0o755)

            (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
            subprocess.run(["git", "add", "README.md"], cwd=repo, env=env, check=True, capture_output=True)
            ok_commit = subprocess.run(
                ["git", "commit", "-m", "chore: demo"],
                cwd=repo, env=env, capture_output=True, text=True, check=False,
            )
            self.assertEqual(ok_commit.returncode, 0, ok_commit.stdout + ok_commit.stderr)
            self.assertTrue(marker.is_file(), "Expected repo-local pre-commit hook to be chained")

            (repo / ".env").write_text("SECRET_VAL=placeholder\n", encoding="utf-8")
            subprocess.run(["git", "add", "-f", ".env"], cwd=repo, env=env, check=True, capture_output=True)
            bad_commit = subprocess.run(
                ["git", "commit", "-m", "bad: env"],
                cwd=repo, env=env, capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(bad_commit.returncode, 0, "Expected global pre-commit to block .env")

            # Uninstall removes global pre-commit hook, harness dir, and core.hooksPath
            un = self._run_install(
                ["--uninstall", "--agent", "freebuff", "--global"],
                fake_home,
                extra_env=extra_env,
            )
            self.assertEqual(un.returncode, 0, un.stdout + un.stderr)
            self.assertFalse(gh_hook.exists())
            self.assertFalse((fake_home / ".githooks" / "harness").exists())
            hp_after = subprocess.run(
                ["git", "config", "--global", "--get", "core.hooksPath"],
                env=env, capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(hp_after.returncode, 0)

    def test_with_optional_mcps_merges_across_formats(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            args = [
                "--agent", "all", "--global", "--no-skills",
                "--with-optional-mcps", "context7,codegraph",
            ]
            r1 = self._run_install(args, fake_home)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            self.assertIn("CONTEXT7_API_KEY", r1.stdout)

            ag_mcp = json.loads((fake_home / ".gemini" / "config" / "mcp_config.json").read_text(encoding="utf-8"))
            self.assertIn("engram", ag_mcp["mcpServers"])
            self.assertIn("context7", ag_mcp["mcpServers"])
            self.assertIn("codegraph", ag_mcp["mcpServers"])
            self.assertEqual(ag_mcp["mcpServers"]["context7"]["env"]["CONTEXT7_API_KEY"], "${CONTEXT7_API_KEY}")

            fb_mcp = json.loads((fake_home / ".agents" / "mcp.json").read_text(encoding="utf-8"))
            self.assertIn("context7", fb_mcp["mcpServers"])
            self.assertIn("codegraph", fb_mcp["mcpServers"])

            oc_cfg = json.loads((fake_home / ".config" / "opencode" / "opencode.json").read_text(encoding="utf-8"))
            self.assertEqual(oc_cfg["mcp"]["context7"]["type"], "local")
            self.assertEqual(oc_cfg["mcp"]["context7"]["environment"]["CONTEXT7_API_KEY"], "${CONTEXT7_API_KEY}")
            self.assertEqual(oc_cfg["mcp"]["codegraph"]["command"], ["codegraph", "serve"])

            codex_toml = (fake_home / ".codex" / "config.toml").read_text(encoding="utf-8")
            self.assertIn("[mcp_servers.context7]", codex_toml)
            self.assertIn("[mcp_servers.codegraph]", codex_toml)
            self.assertIn('CONTEXT7_API_KEY = "${CONTEXT7_API_KEY}"', codex_toml)

            # Re-run to verify idempotency
            r2 = self._run_install(args, fake_home)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            codex_toml2 = (fake_home / ".codex" / "config.toml").read_text(encoding="utf-8")
            self.assertEqual(codex_toml2.count("[mcp_servers.context7]"), 1)
            self.assertEqual(codex_toml2.count("[mcp_servers.codegraph]"), 1)

    def test_antigravity_gsd_relocation_moves_workflows_into_skills_references(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            wf_src = fake_home / ".gemini" / "antigravity" / "get-shit-done" / "workflows"
            wf_src.mkdir(parents=True)
            (wf_src / "execute-phase.md").write_text(
                "Load @~/.gemini/antigravity/get-shit-done/references/ui.md\n"
                "Run node $HOME/.gemini/antigravity/get-shit-done/bin/gsd-tools.cjs\n",
                encoding="utf-8",
            )
            skill_dir = fake_home / ".gemini" / "config" / "skills" / "gsd-execute-phase"
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text(
                "---\nname: gsd-execute-phase\ndescription: Execute\n---\n"
                "@~/.gemini/antigravity/get-shit-done/workflows/execute-phase.md\n",
                encoding="utf-8",
            )

            env = os.environ.copy()
            env["HOME"] = str(fake_home)
            dest = fake_home / ".gemini" / "config" / "skills"
            proc = subprocess.run(
                [
                    "bash",
                    str(ROOT_DIR / "scripts" / "install-skills.sh"),
                    "--dest",
                    str(dest),
                    "--agent",
                    "antigravity",
                    "--pack",
                    "none",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

            moved_wf = dest / "gsd-help" / "references" / "get-shit-done" / "workflows" / "execute-phase.md"
            self.assertTrue(moved_wf.is_file(), f"Expected relocated workflow at {moved_wf}")
            wf_text = moved_wf.read_text(encoding="utf-8")
            self.assertIn("@~/.gemini/config/skills/gsd-help/references/get-shit-done/references/ui.md", wf_text)
            self.assertIn("$HOME/.gemini/config/skills/gsd-help/references/get-shit-done/bin/gsd-tools.cjs", wf_text)
            self.assertNotIn("antigravity/get-shit-done", wf_text)

            skill_text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("@~/.gemini/config/skills/gsd-help/references/get-shit-done/workflows/execute-phase.md", skill_text)
            self.assertNotIn("antigravity/get-shit-done", skill_text)

            # Re-run to verify idempotency (no double-nesting)
            proc2 = subprocess.run(
                [
                    "bash",
                    str(ROOT_DIR / "scripts" / "install-skills.sh"),
                    "--dest",
                    str(dest),
                    "--agent",
                    "antigravity",
                    "--pack",
                    "none",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc2.returncode, 0, proc2.stdout + proc2.stderr)
            self.assertEqual(moved_wf.read_text(encoding="utf-8"), wf_text)

            doc = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "antigravity", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(doc.returncode, 0, doc.stdout + doc.stderr)
            wf_check = next(
                c for c in json.loads(doc.stdout)["checks"]
                if c["category"] == "antigravity" and c["name"] == "gsd-workflows"
            )
            self.assertEqual(wf_check["status"], "ok")

    def test_github_actions_ci_workflow_valid(self) -> None:
        wf = ROOT_DIR / ".github" / "workflows" / "verify.yml"
        self.assertTrue(wf.is_file(), f"Missing CI workflow: {wf}")
        text = wf.read_text(encoding="utf-8")
        for token in ("contents: read", "ubuntu-latest", "macos-latest", "bash scripts/verify.sh"):
            self.assertIn(token, text)

    def test_repo_hygiene_passes(self) -> None:
        proc = subprocess.run([sys.executable, str(HYGIENE_PY)], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
