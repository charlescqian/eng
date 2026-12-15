"""Unit tests for eng.init (idempotent setup, AGENTS.md/CLAUDE.md symlinks, clean HOME isolation)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eng import init


class InitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._old_home = os.environ.get("HOME")
        self._old_settings = os.environ.get("ENG_SETTINGS")
        os.environ["HOME"] = str(self.tmp)
        os.environ["ENG_SETTINGS"] = str(self.tmp / ".config" / "eng" / "settings.json")

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old_home
        if self._old_settings is None:
            os.environ.pop("ENG_SETTINGS", None)
        else:
            os.environ["ENG_SETTINGS"] = self._old_settings

    def test_init_creates_agents_md_and_cross_agent_symlinks(self):
        result = init.run(runtime="generic", agents="claude-code,codex,pi", non_interactive=True)
        agents_md = self.tmp / ".agents" / "AGENTS.md"
        self.assertTrue(agents_md.is_file())
        self.assertEqual(result["agents_md"], str(agents_md))
        self.assertIn("## Engineering loop", agents_md.read_text(encoding="utf-8"))

        expected_links = [
            self.tmp / ".claude" / "CLAUDE.md",
            self.tmp / ".codex" / "AGENTS.md",
            self.tmp / ".pi" / "agent" / "AGENTS.md",
        ]
        for link in expected_links:
            self.assertTrue(link.is_symlink(), f"{link} should be a symlink")
            self.assertEqual(link.resolve(), agents_md.resolve())

    def test_init_never_overwrites_existing_agents_md_or_claude_md(self):
        agents_md = self.tmp / ".agents" / "AGENTS.md"
        agents_md.parent.mkdir(parents=True, exist_ok=True)
        agents_md.write_text("# Custom user instructions\n", encoding="utf-8")

        claude_md = self.tmp / ".claude" / "CLAUDE.md"
        claude_md.parent.mkdir(parents=True, exist_ok=True)
        claude_md.write_text("# Existing Claude file\n", encoding="utf-8")

        init.run(runtime="bb", agents="claude-code,codex,pi", non_interactive=True)
        init.run(runtime="bb", agents="claude-code,codex,pi", non_interactive=True)

        self.assertEqual(agents_md.read_text(encoding="utf-8"), "# Custom user instructions\n")
        self.assertFalse(claude_md.is_symlink())
        self.assertEqual(claude_md.read_text(encoding="utf-8"), "# Existing Claude file\n")
        self.assertTrue((self.tmp / ".codex" / "AGENTS.md").is_symlink())
        self.assertTrue((self.tmp / ".pi" / "agent" / "AGENTS.md").is_symlink())

    def test_init_installs_eng_ready_across_all_agent_skill_paths(self):
        init.run(runtime="generic", agents="claude-code,codex,pi", non_interactive=True)

        installed_dir = self.tmp / ".agents" / "skills" / "eng-ready"
        skill_md = installed_dir / "SKILL.md"
        self.assertTrue(skill_md.is_file(), f"{skill_md} should exist")

        content = skill_md.read_text(encoding="utf-8")
        self.assertIn("Bucket 1", content)
        self.assertIn("Bucket 2", content)
        self.assertIn("2-Minute", content)

        expected_links = [
            self.tmp / ".claude" / "skills" / "eng-ready",
            self.tmp / ".codex" / "skills" / "eng-ready",
            self.tmp / ".pi" / "agent" / "skills" / "eng-ready",
        ]
        for link in expected_links:
            self.assertTrue(link.is_symlink(), f"{link} should be a symlink")
            self.assertEqual(link.resolve(), installed_dir.resolve())
            self.assertTrue((link / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()
