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
            self.assertIn("elephant-goldfish-model", proc.stdout)
            self.assertIn("freebuff", proc.stdout)
            # Zero files written under fake_home in dry-run mode
            self.assertEqual(list(fake_home.iterdir()), [])

    def test_default_dry_run_includes_egm(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            proc = self._run_install(["--dry-run"], fake_home)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("elephant-goldfish-model", proc.stdout)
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
                ["--agent", "all", "--project", str(proj), "--pack", "none", "--no-egm", "--with-mcp"],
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
                ["--agent", "freebuff", "--global", "--pack", "none", "--no-egm", "--from-local", str(local_skills)],
                fake_home,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue((fake_home / ".agents" / "skills" / "mi-skill-local" / "SKILL.md").is_file())

    def test_doctor_reports_egm_warning_then_ok_when_egm_plugin_present(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            inst = self._run_install(["--agent", "freebuff", "--global", "--no-skills", "--with-mcp"], fake_home)
            self.assertEqual(inst.returncode, 0, inst.stdout + inst.stderr)
            self.assertIn("[install] AVISO EGM:", inst.stdout)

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
            egm1 = next(c for c in checks1 if c["category"] == "freebuff" and c["name"] == "egm")
            self.assertEqual(egm1["status"], "warning")
            self.assertIn("--with-egm", egm1["detail"])

            egm_dir = fake_home / ".agents" / "plugins" / "egm"
            (egm_dir / "agents").mkdir(parents=True)
            (egm_dir / "skills" / "egm-review").mkdir(parents=True)
            (egm_dir / "plugin.json").write_text('{"name":"egm"}\n', encoding="utf-8")
            (egm_dir / "agents" / "design_critic.md").write_text("---\nname: egm-design\n---\n", encoding="utf-8")
            (egm_dir / "skills" / "egm-review" / "SKILL.md").write_text("---\nname: egm-review\ndescription: Review\n---\n", encoding="utf-8")

            doc2 = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "freebuff", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(doc2.returncode, 0, doc2.stdout + doc2.stderr)
            checks2 = json.loads(doc2.stdout)["checks"]
            egm2 = next(c for c in checks2 if c["category"] == "freebuff" and c["name"] == "egm")
            self.assertEqual(egm2["status"], "ok")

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
            # (Freebuff does not install dead lifecycle hooks; check rule file instead)
            self.assertFalse((fake_home / ".agents" / "hooks" / "stop_verify_gate.py").exists())
            self.assertFalse((fake_home / ".agents" / "hooks" / "session_context.py").exists())
            rule_file = fake_home / ".agents" / "rules" / "engram-mandatory.md"
            rule_file.write_text("# modified locally\n", encoding="utf-8")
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
        self.assertEqual(manifest.get("profiles", {}).get("full"), ["core"])
        self.assertNotIn("dependencies", manifest)
        bad_kinds = [s.get("id") for s in skills if s.get("kind") in ("local-mirror", "antigravity-plugin")]
        self.assertEqual(bad_kinds, [], f"Unexpected non-portable entries: {bad_kinds}")
        cli_entries = [s for s in skills if s.get("kind") == "skills-cli"]
        self.assertGreaterEqual(len(cli_entries), 5)
        for entry in cli_entries:
            src = str(entry.get("source", ""))
            parts = src.split("/")
            self.assertEqual(len(parts), 2, f"Expected owner/repo for {entry.get('id')}: {src}")
            self.assertTrue(parts[0] and parts[1], f"Empty owner or repo in {src}")

        packs_example = json.loads((ROOT_DIR / "skills" / "packs.example.json").read_text(encoding="utf-8"))
        for entry in packs_example.get("skills", []):
            if entry.get("kind") == "skills-cli":
                src = str(entry.get("source", ""))
                parts = src.split("/")
                self.assertEqual(len(parts), 2, f"Expected owner/repo in packs.example.json: {entry.get('id')}: {src}")

    def test_egm_full_plugin_install_and_symlinks_for_antigravity_and_freebuff(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp, tempfile.TemporaryDirectory() as egm_src_tmp:
            fake_home = Path(home_tmp)
            egm_src = Path(egm_src_tmp)
            (egm_src / "agents").mkdir(parents=True)
            (egm_src / "resources" / "document_standards").mkdir(parents=True)
            (egm_src / "skills" / "egm-review").mkdir(parents=True)
            (egm_src / "plugin.json").write_text('{"name":"egm","version":"0.1.1"}\n', encoding="utf-8")
            (egm_src / "agents" / "design_critic.md").write_text("---\nname: egm-design\n---\n", encoding="utf-8")
            (egm_src / "resources" / "document_standards" / "std.md").write_text("# Standard\n", encoding="utf-8")
            (egm_src / "skills" / "egm-review" / "SKILL.md").write_text(
                "---\nname: egm-review\ndescription: Review\n---\n",
                encoding="utf-8",
            )

            env = os.environ.copy()
            env["HOME"] = str(fake_home)

            # Antigravity installs full bundle into ~/.gemini/config/plugins/egm
            ag_skills = fake_home / ".gemini" / "config" / "skills"
            r_ag = subprocess.run(
                [
                    "bash",
                    str(ROOT_DIR / "scripts" / "install-skills.sh"),
                    "--dest",
                    str(ag_skills),
                    "--agent",
                    "antigravity",
                    "--pack",
                    "none",
                    "--with-egm",
                    "--egm-source",
                    str(egm_src),
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r_ag.returncode, 0, r_ag.stdout + r_ag.stderr)
            self.assertTrue((fake_home / ".gemini" / "config" / "plugins" / "egm" / "plugin.json").is_file())
            self.assertTrue((fake_home / ".gemini" / "config" / "plugins" / "egm" / "agents" / "design_critic.md").is_file())

            # Freebuff installs full bundle into ~/.agents/plugins/egm and symlinks skills/egm-*
            fb_skills = fake_home / ".agents" / "skills"
            r_fb = subprocess.run(
                [
                    "bash",
                    str(ROOT_DIR / "scripts" / "install-skills.sh"),
                    "--dest",
                    str(fb_skills),
                    "--agent",
                    "freebuff",
                    "--pack",
                    "none",
                    "--with-egm",
                    "--egm-source",
                    str(egm_src),
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r_fb.returncode, 0, r_fb.stdout + r_fb.stderr)
            self.assertIn("Nota Freebuff", r_fb.stdout)
            link = fb_skills / "egm-review"
            self.assertTrue(link.is_symlink(), f"Expected symlink at {link}")
            self.assertTrue((link / ".." / ".." / "agents" / "design_critic.md").resolve().is_file())

            doc = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "antigravity", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            ag_egm = next(c for c in json.loads(doc.stdout)["checks"] if c["category"] == "antigravity" and c["name"] == "egm")
            self.assertEqual(ag_egm["status"], "ok")

            doc_fb = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "freebuff", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            fb_egm = next(c for c in json.loads(doc_fb.stdout)["checks"] if c["category"] == "freebuff" and c["name"] == "egm")
            self.assertEqual(fb_egm["status"], "ok")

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
            self.assertEqual(oc_cfg["mcp"]["context7"]["environment"]["CONTEXT7_API_KEY"], "{env:CONTEXT7_API_KEY}")
            self.assertEqual(oc_cfg["mcp"]["codegraph"]["command"], ["codegraph", "serve"])

            codex_toml = (fake_home / ".codex" / "config.toml").read_text(encoding="utf-8")
            self.assertIn("[mcp_servers.context7]", codex_toml)
            self.assertIn("[mcp_servers.codegraph]", codex_toml)
            self.assertIn('env_vars = ["CONTEXT7_API_KEY"]', codex_toml)
            self.assertNotIn("[mcp_servers.context7.env]", codex_toml)

            # Re-run to verify idempotency
            r2 = self._run_install(args, fake_home)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            codex_toml2 = (fake_home / ".codex" / "config.toml").read_text(encoding="utf-8")
            self.assertEqual(codex_toml2.count("[mcp_servers.context7]"), 1)
            self.assertEqual(codex_toml2.count("[mcp_servers.codegraph]"), 1)

    def test_zero_gsd_references_remain_in_repo(self) -> None:
        banned = (
            "get-shit-" + "done",
            "g" + "sd-auto",
            ".plan" + "ning/STATE.md",
            "--with-" + "gsd",
        )
        for path in ROOT_DIR.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(ROOT_DIR).as_posix()
            if rel.startswith(".git/") or "__pycache__" in rel or rel == "tests/test_installer.py":
                continue
            if path.suffix.lower() not in {".py", ".sh", ".md", ".mdc", ".json", ".toml", ".yaml", ".yml", ".js"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for token in banned:
                self.assertNotIn(token, text, f"Found stale token '{token}' in {rel}")

    def test_github_actions_ci_workflow_valid(self) -> None:
        wf = ROOT_DIR / ".github" / "workflows" / "verify.yml"
        self.assertTrue(wf.is_file(), f"Missing CI workflow: {wf}")
        text = wf.read_text(encoding="utf-8")
        for token in ("contents: read", "ubuntu-latest", "macos-latest", "bash scripts/verify.sh"):
            self.assertIn(token, text)

    def test_repo_hygiene_passes(self) -> None:
        proc = subprocess.run([sys.executable, str(HYGIENE_PY)], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_dry_run_nonexistent_project_creates_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            proj = Path(tmp) / "does-not-exist" / "repo"
            r = self._run_install(["--agent", "all", "--project", str(proj), "--dry-run"], fake_home)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertFalse(proj.exists())
            self.assertFalse(fake_home.exists())

    def test_paths_with_spaces_quoted_and_doctor_strict_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home with spaces"
            fake_home.mkdir(parents=True)
            proj = Path(tmp) / "my repo project"
            proj.mkdir(parents=True)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            r = self._run_install(
                ["--agent", "antigravity", "--project", str(proj), "--no-skills", "--with-mcp"],
                fake_home,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            hooks_json = json.loads((proj / ".agents" / "hooks.json").read_text(encoding="utf-8"))
            cmd = hooks_json["pre-tool-guard"]["PreToolUse"][0]["hooks"][0]["command"]
            self.assertIn("'", cmd)
            env = os.environ.copy()
            env["HOME"] = str(fake_home)
            doc = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "antigravity", "--project", str(proj), "--strict", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(doc.returncode, 0, doc.stdout + doc.stderr)
            summary = json.loads(doc.stdout)["summary"]
            self.assertEqual(summary["errors"], 0)
            self.assertEqual(summary["missing"], 0)

    def test_antigravity_hooks_merge_preserves_custom_keys(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            ag_dir = fake_home / ".gemini" / "config"
            ag_dir.mkdir(parents=True)
            (ag_dir / "hooks.json").write_text(
                json.dumps({"my-custom-hook": {"enabled": True, "Stop": []}}) + "\n",
                encoding="utf-8",
            )
            r = self._run_install(["--agent", "antigravity", "--global", "--no-skills"], fake_home)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            merged = json.loads((ag_dir / "hooks.json").read_text(encoding="utf-8"))
            self.assertIn("my-custom-hook", merged)
            self.assertIn("pre-tool-guard", merged)
            self.assertIn("session-context", merged)
            self.assertIn("stop-verify-gate", merged)

    def test_no_skills_with_egm_installs_egm_only(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp, tempfile.TemporaryDirectory() as egm_src_tmp:
            fake_home = Path(home_tmp)
            egm_src = Path(egm_src_tmp)
            (egm_src / "agents").mkdir(parents=True)
            (egm_src / "skills" / "egm-review").mkdir(parents=True)
            (egm_src / "plugin.json").write_text('{"name":"egm"}\n', encoding="utf-8")
            (egm_src / "agents" / "design_critic.md").write_text("---\nname: egm-design\n---\n", encoding="utf-8")
            (egm_src / "skills" / "egm-review" / "SKILL.md").write_text(
                "---\nname: egm-review\ndescription: Review\n---\n", encoding="utf-8"
            )
            r = self._run_install(
                ["--agent", "freebuff", "--global", "--no-skills", "--with-egm", "--egm-source", str(egm_src)],
                fake_home,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertFalse((fake_home / ".agents" / "skills" / "gauntlet-loop").exists())
            link = fake_home / ".agents" / "skills" / "egm-review"
            self.assertTrue(link.is_symlink())
            self.assertFalse(Path(os.readlink(link)).is_absolute(), "Expected relative symlink")
            self.assertTrue((fake_home / ".agents" / "plugins" / "egm" / "plugin.json").is_file())

    def test_codex_project_install_and_doctor_strict(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp, tempfile.TemporaryDirectory() as proj_tmp:
            fake_home = Path(home_tmp)
            proj = Path(proj_tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            r = self._run_install(
                ["--agent", "codex", "--project", str(proj), "--no-skills", "--with-mcp"],
                fake_home,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            env = os.environ.copy()
            env["HOME"] = str(fake_home)
            doc = subprocess.run(
                ["bash", str(DOCTOR_SH), "--agent", "codex", "--project", str(proj), "--strict", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(doc.returncode, 0, doc.stdout + doc.stderr)
            summary = json.loads(doc.stdout)["summary"]
            self.assertEqual(summary["errors"], 0)
            self.assertEqual(summary["missing"], 0)

    def test_copy_egm_bundle_rejects_ancestor_and_self_destination(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp) / "root"
            src = parent / "egm"
            (src / "agents").mkdir(parents=True)
            (src / "skills" / "egm-review").mkdir(parents=True)
            (src / "plugin.json").write_text('{"name":"egm"}\n', encoding="utf-8")
            (src / "skills" / "egm-review" / "SKILL.md").write_text("---\nname: egm-review\n---\n", encoding="utf-8")

            env = os.environ.copy()
            env["HOME"] = tmp
            for bad_dst in (src, parent):
                proc = subprocess.run(
                    [
                        "bash",
                        str(ROOT_DIR / "scripts" / "install-skills.sh"),
                        "--dest",
                        str(Path(tmp) / "skills"),
                        "--egm-dest",
                        str(bad_dst),
                        "--agent",
                        "freebuff",
                        "--egm-only",
                        "--egm-source",
                        str(src),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(proc.returncode, 0, f"Expected failure for dst={bad_dst}")
                self.assertTrue((src / "plugin.json").is_file(), "Source bundle must never be deleted")

    def test_extra_manifest_and_mcp_template_merge(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            dry = self._run_install(
                [
                    "--agent",
                    "all",
                    "--manifest",
                    str(ROOT_DIR / "skills" / "packs.example.json"),
                    "--pack",
                    "core,web-creative",
                    "--dry-run",
                ],
                fake_home,
            )
            self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
            self.assertEqual(dry.stdout.count("dutraroberto/10k-websites-skill"), 1)
            self.assertIn("oso95/scroll-world", dry.stdout)

            r = self._run_install(
                [
                    "--agent",
                    "freebuff",
                    "--global",
                    "--no-skills",
                    "--mcp-template",
                    str(ROOT_DIR / "mcp" / "optional_mcps.example.json"),
                    "--with-optional-mcps",
                    "context7,blender",
                ],
                fake_home,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            fb_mcp = json.loads((fake_home / ".agents" / "mcp.json").read_text(encoding="utf-8"))
            self.assertIn("context7", fb_mcp["mcpServers"])
            self.assertIn("blender", fb_mcp["mcpServers"])

    def test_restore_backup_vs_restore_orig(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            fb_dir = fake_home / ".agents"
            fb_dir.mkdir(parents=True)
            mcp_file = fb_dir / "mcp.json"
            v0 = json.dumps({"mcpServers": {"v0": {"command": "echo", "args": []}}}) + "\n"
            v1 = json.dumps({"mcpServers": {"v1": {"command": "echo", "args": []}}}) + "\n"
            mcp_file.write_text(v0, encoding="utf-8")

            r1 = self._run_install(["--agent", "freebuff", "--global", "--no-skills", "--with-mcp"], fake_home)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            self.assertTrue((fb_dir / "mcp.json.bak.orig").is_file())
            self.assertEqual((fb_dir / "mcp.json.bak.orig").read_text(encoding="utf-8"), v0)

            # Simulate user edit after install, then re-install
            mcp_file.write_text(v1, encoding="utf-8")
            r2 = self._run_install(["--agent", "freebuff", "--global", "--no-skills", "--with-mcp"], fake_home)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)

            # --restore-backup restores v1 (newest .bak.<ts>), NOT v0 (.bak.orig)
            un_ts = self._run_install(["--uninstall", "--agent", "freebuff", "--global", "--restore-backup"], fake_home)
            self.assertEqual(un_ts.returncode, 0, un_ts.stdout + un_ts.stderr)
            self.assertIn("v1", mcp_file.read_text(encoding="utf-8"))

            # --restore-orig explicitly restores v0 (.bak.orig)
            un_orig = self._run_install(["--uninstall", "--agent", "freebuff", "--global", "--restore-orig"], fake_home)
            self.assertEqual(un_orig.returncode, 0, un_orig.stdout + un_orig.stderr)
            self.assertEqual(mcp_file.read_text(encoding="utf-8"), v0)

    def test_uninstall_autodetects_and_removes_only_harness_mcp_keys(self) -> None:
        with tempfile.TemporaryDirectory() as home_tmp:
            fake_home = Path(home_tmp)
            fb_dir = fake_home / ".agents"
            fb_dir.mkdir(parents=True)
            mcp_file = fb_dir / "mcp.json"
            mcp_file.write_text(
                json.dumps({"mcpServers": {"existing": {"command": "echo", "args": []}}}) + "\n",
                encoding="utf-8",
            )
            r = self._run_install(["--agent", "freebuff", "--global", "--no-skills", "--with-mcp"], fake_home)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            # Omit --agent on uninstall -> must auto-detect freebuff
            un = self._run_install(["--uninstall", "--global"], fake_home)
            self.assertEqual(un.returncode, 0, un.stdout + un.stderr)
            self.assertFalse((fb_dir / ".harness-propio-state.freebuff.json").exists())
            after = json.loads(mcp_file.read_text(encoding="utf-8"))
            self.assertIn("existing", after["mcpServers"])
            self.assertNotIn("engram", after["mcpServers"])

    def test_git_hooks_chain_idempotent_worktree_and_restore_prev_hooks_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_home.mkdir()
            main_repo = Path(tmp) / "main-repo"
            wt_repo = Path(tmp) / "wt-repo"
            env = os.environ.copy()
            env.update({
                "HOME": str(fake_home),
                "GIT_AUTHOR_NAME": "Test",
                "GIT_AUTHOR_EMAIL": "test@example.com",
                "GIT_COMMITTER_NAME": "Test",
                "GIT_COMMITTER_EMAIL": "test@example.com",
            })
            subprocess.run(["git", "init", "-b", "main", str(main_repo)], env=env, check=True, capture_output=True)
            (main_repo / "README.md").write_text("# init\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(main_repo), "add", "README.md"], env=env, check=True, capture_output=True)
            subprocess.run(["git", "-C", str(main_repo), "commit", "-m", "init"], env=env, check=True, capture_output=True)
            subprocess.run(
                ["git", "-C", str(main_repo), "worktree", "add", "-b", "feat/wt", str(wt_repo)],
                env=env, check=True, capture_output=True,
            )
            self.assertTrue((wt_repo / ".git").is_file(), "Worktree .git should be a file")

            custom_hooks = wt_repo / ".custom-hooks"
            custom_hooks.mkdir()
            marker = wt_repo / ".custom_ran"
            ch = custom_hooks / "pre-commit"
            ch.write_text(f"#!/usr/bin/env bash\ntouch '{marker}'\n", encoding="utf-8")
            ch.chmod(0o755)
            subprocess.run(["git", "-C", str(wt_repo), "config", "core.hooksPath", ".custom-hooks"], env=env, check=True)

            # Install twice on worktree (idempotent, no recursion)
            for _ in range(2):
                r = self._run_install(
                    ["--agent", "freebuff", "--project", str(wt_repo), "--no-skills", "--with-mcp"],
                    fake_home,
                )
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

            (wt_repo / "note.md").write_text("ok\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(wt_repo), "add", "note.md"], env=env, check=True, capture_output=True)
            ok = subprocess.run(
                ["git", "-C", str(wt_repo), "commit", "-m", "feat: note"],
                env=env, capture_output=True, text=True, check=False, timeout=15,
            )
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertTrue(marker.is_file(), "Previous core.hooksPath hook must run")

            # Uninstall restores .custom-hooks
            un = self._run_install(["--uninstall", "--agent", "freebuff", "--project", str(wt_repo)], fake_home)
            self.assertEqual(un.returncode, 0, un.stdout + un.stderr)
            hp = subprocess.run(
                ["git", "-C", str(wt_repo), "config", "--get", "core.hooksPath"],
                env=env, capture_output=True, text=True, check=False,
            )
            self.assertEqual(hp.stdout.strip(), ".custom-hooks")

    def test_config_merge_backslash_safe_and_preserves_mode(self) -> None:
        sys.path.insert(0, str(ROOT_DIR / "scripts"))
        import config_merge  # noqa: E402
        import stat as stat_mod

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "mcp.json"
            p.write_text('{"mcpServers": {}}\n', encoding="utf-8")
            p.chmod(0o600)
            config_merge.merge_mcp_json(p, "mcpServers", "engram", {"command": "engram", "args": ["mcp"]})
            self.assertEqual(stat_mod.S_IMODE(p.stat().st_mode), 0o600)

            md = Path(tmp) / "AGENTS.md"
            src = Path(tmp) / "src.md"
            src.write_text(r"Regex literal \1 and \n stay literal." + "\n", encoding="utf-8")
            config_merge.merge_markdown_section(md, src)
            config_merge.merge_markdown_section(md, src)
            self.assertIn(r"\1 and \n", md.read_text(encoding="utf-8"))

    def test_cursor_mdc_drift_detects_source_change(self) -> None:
        sys.path.insert(0, str(ROOT_DIR / "scripts"))
        import lifecycle  # noqa: E402

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            (repo / "rules").mkdir(parents=True)
            src = repo / "rules" / "demo.md"
            src.write_text("v1\n", encoding="utf-8")
            dest = Path(tmp) / "cursor" / "rules" / "demo.mdc"
            dest.parent.mkdir(parents=True)
            dest.write_text("rendered v1\n", encoding="utf-8")
            state = Path(tmp) / "state.json"
            lifecycle.record_state(
                repo,
                "cursor",
                "global",
                state,
                [],
                managed_files_extra={
                    "generated:rules/demo.mdc": {
                        "dest": str(dest.resolve()),
                        "sha256": lifecycle.sha256_file(dest),
                        "source": "rules/demo.md",
                        "sourceSha256": lifecycle.sha256_file(src),
                    }
                },
            )
            self.assertEqual(lifecycle.check_drift(repo, state)["status"], "ok")
            src.write_text("v2\n", encoding="utf-8")
            drift = lifecycle.check_drift(repo, state)
            self.assertEqual(drift["status"], "drift")
            self.assertIn("generated:rules/demo.mdc", drift["outdated"])


if __name__ == "__main__":
    unittest.main()
