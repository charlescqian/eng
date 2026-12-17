"""Unit tests for eng.init (idempotent setup, AGENTS.md/CLAUDE.md symlinks, clean HOME isolation)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eng import init, install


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

    def test_init_installs_all_17_skills_across_all_agent_skill_paths(self):
        result = init.run(runtime="generic", agents="claude-code,codex,pi", non_interactive=True)
        expected_skills = [
            "arena",
            "brief",
            "challenge",
            "chief-of-staff",
            "domain-lead",
            "eng",
            "journal",
            "map",
            "quiz",
            "ready",
            "reframe",
            "retro",
            "return",
            "sharpen",
            "shepherd",
            "verify",
            "work-tracker",
        ]
        self.assertEqual(result["skills_installed"], 17)

        agents_skills = self.tmp / ".agents" / "skills"
        for name in expected_skills:
            installed_dir = agents_skills / name
            skill_md = installed_dir / "SKILL.md"
            self.assertTrue(skill_md.is_file(), f"{skill_md} should exist")
            for extra_root in (
                self.tmp / ".claude" / "skills",
                self.tmp / ".codex" / "skills",
                self.tmp / ".pi" / "agent" / "skills",
            ):
                link = extra_root / name
                self.assertTrue(link.is_symlink(), f"{link} should be a symlink")
                self.assertEqual(link.resolve(), installed_dir.resolve())
                self.assertTrue((link / "SKILL.md").is_file())

        ready_content = (agents_skills / "ready" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Bucket 1", ready_content)
        self.assertIn("Bucket 2", ready_content)
        self.assertIn("2-Minute", ready_content)
        self.assertIn("Review incomplete", ready_content)

        arena_content = (agents_skills / "arena" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("disable-model-invocation: true", arena_content)
        self.assertIn("## 1. Frame", arena_content)
        self.assertIn("## 4. Graft and verify", arena_content)

    def test_install_apply_prunes_legacy_skills_and_preserves_unrelated_dirs(self):
        skills_dir = self.tmp / ".agents" / "skills"
        extra_dirs = [
            self.tmp / ".claude" / "skills",
            self.tmp / ".codex" / "skills",
            self.tmp / ".pi" / "agent" / "skills",
        ]
        skills_dir.mkdir(parents=True, exist_ok=True)
        for extra in extra_dirs:
            extra.mkdir(parents=True, exist_ok=True)

        # Create installed legacy skill dirs (with SKILL.md) and symlinks across extra_skill_dirs.
        for legacy in install.LEGACY_SKILL_NAMES:
            legacy_dir = skills_dir / legacy
            legacy_dir.mkdir(parents=True, exist_ok=True)
            (legacy_dir / "SKILL.md").write_text(f"---\nname: {legacy}\n---\n", encoding="utf-8")
            for extra in extra_dirs:
                (extra / legacy).symlink_to(legacy_dir)

        # Also plant an unrelated user directory (no SKILL.md) in skills_dir and a real dir in codex.
        unrelated_skills_dir = skills_dir / "custom-user-dir"
        unrelated_skills_dir.mkdir(parents=True, exist_ok=True)
        (unrelated_skills_dir / "notes.txt").write_text("keep me\n", encoding="utf-8")

        real_extra_legacy = install.LEGACY_SKILL_NAMES[1]
        real_extra_dir = self.tmp / ".codex" / "skills" / real_extra_legacy
        real_extra_dir.unlink()
        real_extra_dir.mkdir(parents=True, exist_ok=True)
        (real_extra_dir / "notes.txt").write_text("keep user dir\n", encoding="utf-8")

        # Also replace one legacy dir in skills_dir with an unrelated dir lacking SKILL.md.
        non_skill_legacy_name = install.LEGACY_SKILL_NAMES[0]
        non_skill_legacy = skills_dir / non_skill_legacy_name
        (non_skill_legacy / "SKILL.md").unlink()
        (non_skill_legacy / "notes.txt").write_text("not a skill\n", encoding="utf-8")

        init.run(runtime="generic", agents="claude-code,codex,pi", non_interactive=True)

        # All legacy dirs that had SKILL.md are removed; non-skill dirs are preserved.
        for legacy in install.LEGACY_SKILL_NAMES:
            target = skills_dir / legacy
            if legacy == non_skill_legacy_name:
                self.assertTrue((target / "notes.txt").is_file())
            else:
                self.assertFalse(target.exists(), f"legacy {target} should be pruned")
                self.assertFalse(target.is_symlink(), f"legacy symlink {target} should be pruned")

        # All legacy symlinks in extra dirs are removed; real user dir is preserved.
        for extra in extra_dirs:
            for legacy in install.LEGACY_SKILL_NAMES:
                link = extra / legacy
                if extra == self.tmp / ".codex" / "skills" and legacy == real_extra_legacy:
                    self.assertTrue((link / "notes.txt").is_file())
                else:
                    self.assertFalse(link.exists(), f"legacy {link} should be pruned")
                    self.assertFalse(link.is_symlink(), f"legacy symlink {link} should be pruned")

        self.assertTrue((unrelated_skills_dir / "notes.txt").is_file())


if __name__ == "__main__":
    unittest.main()
