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
    def _run_install(self, args: list[str], fake_home: Path) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["HOME"] = str(fake_home)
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
