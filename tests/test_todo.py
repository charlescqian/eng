"""Unit tests for optional eng.todo (domain open decisions, disabled no-op, configurable model/hosts)."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eng import todo
from eng.settings import Settings

CONFIG = json.loads((ROOT / "config.json").read_text())


def make_args(**overrides):
    base = {
        "vault": None,
        "quiet": True,
        "dry_run": False,
        "dump_sources": False,
        "check_queue": False,
        "open_cooldown_hours": todo.OPEN_COOLDOWN_HOURS,
        "unverifiable_cooldown_hours": todo.UNVERIFIABLE_COOLDOWN_HOURS,
        "all": False,
        "record_evidence": None,
        "now": None,
        "fixture": None,
        "force": False,
    }
    base.update(overrides)
    return argparse.Namespace(**base)


class TodoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.vault = self.tmp / "Vault"
        self.work = self.vault / "Work"
        (self.work / "Domains").mkdir(parents=True)
        (self.work / "Streams" / "Active").mkdir(parents=True)

    def test_todo_reads_domain_open_decisions(self):
        (self.work / "Domains" / "Platform.md").write_text(
            "---\ndomain: platform\nstatus: active\nupdated: 2030-01-10\n---\n\n"
            "## Open decisions\n\n"
            "1. Approve rollout PR [#4412](https://github.com/acme/repo/pull/4412) after staging check.\n"
            "- Confirm budget cap for batch worker.\n",
            encoding="utf-8",
        )
        tracker = {"streams": [], "needs_you": [], "domains": []}
        rendered = todo.render_tracker(tracker, work=self.work)
        self.assertIn("DOMAIN OPEN DECISIONS", rendered)
        self.assertIn("Platform | Approve rollout PR", rendered)
        self.assertIn("Platform | Confirm budget cap for batch worker.", rendered)

        note = todo.Note(todo.TEMPLATE)
        cfg = {"pr_hosts": [{"name": "github", "host": "github.com", "cli": "gh", "kind": "github"}]}
        targets = todo.collect_pr_targets(self.work, note, tracker, cfg)
        self.assertIn("4412", targets)
        self.assertEqual(targets["4412"][1], "acme/repo")
        missing = todo.uncovered(tracker, note, [], work=self.work)
        self.assertIn("#4412", missing)

    def test_todo_disabled_noop(self):
        settings_path = self.tmp / "settings.json"
        settings_path.write_text(json.dumps({"vault": str(self.vault), "runtime": "generic"}), encoding="utf-8")
        settings = Settings(json.loads(json.dumps(CONFIG)), {"vault": str(self.vault), "runtime": "generic"}, settings_path)

        rc = todo.run(settings, make_args(vault=str(self.vault)))
        self.assertEqual(rc, 0)
        self.assertFalse((self.work / "Todo.md").exists())

        env = {**os.environ, "ENG_SETTINGS": str(settings_path)}
        proc = subprocess.run(
            [sys.executable, str(ROOT / "bin" / "eng"), "todo", "--vault", str(self.vault)],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("disabled", proc.stdout.lower())
        self.assertFalse((self.work / "Todo.md").exists())

    def test_todo_configurable_model_and_hosts(self):
        custom_cfg = {
            "enabled": True,
            "model": "vendor/custom-fast-model",
            "thinking": "medium",
            "cli": "/opt/custom/agent-cli",
            "pr_hosts": [
                {"name": "forge", "host": "git.example.invalid", "cli": "forge-cli", "kind": "rest"},
            ],
            "bot_logins": ["review-bot-custom"],
        }
        settings = Settings(
            json.loads(json.dumps(CONFIG)),
            {"vault": str(self.vault), "runtime": "generic", "todo": custom_cfg},
            self.tmp / "settings.json",
        )
        merged = settings.todo_config
        cmd = todo.build_model_cmd("hello", merged)
        self.assertEqual(cmd[0], "/opt/custom/agent-cli")
        self.assertIn("vendor/custom-fast-model", cmd)
        self.assertIn("medium", cmd)

        (self.work / "Streams" / "Active" / "Migration.md").write_text(
            "---\nstatus: active\nnext: \"Merge #7890\"\nupdated: 2030-01-10\n---\n"
            "Link: https://git.example.invalid/team/service/pull/7890\n",
            encoding="utf-8",
        )
        repos = todo.scan_pr_repos(self.work, merged)
        self.assertIn("7890", repos)
        self.assertEqual(repos["7890"][0]["name"], "forge")
        self.assertEqual(repos["7890"][1], "team/service")

        self.assertTrue(todo._is_bot_reviewer("review-bot-custom", bot_logins=merged["bot_logins"]))
        self.assertFalse(todo._is_bot_reviewer("human-engineer", bot_logins=merged["bot_logins"]))

        pr_summary = todo.summarize_pr(
            "7890",
            "rest",
            "team/service",
            {
                "state": "open",
                "merged": False,
                "draft": False,
                "reviews": [
                    {"user": {"login": "review-bot-custom", "type": "User"}, "state": "APPROVED"},
                    {"user": {"login": "alice", "type": "User"}, "state": "APPROVED"},
                ],
            },
            bot_logins=merged["bot_logins"],
        )
        self.assertEqual(pr_summary["review"], "human approved by alice")

        custom_args_cfg = {
            "enabled": True,
            "model": "vendor/alt-model",
            "thinking": "high",
            "command": "/opt/custom/runner",
            "args": ["--model", "{model}", "--effort", "{thinking}", "--sys", "{system}", "{prompt}"],
            "redact_prefixes": ["acme_tok"],
        }
        custom_cmd = todo.build_model_cmd("user prompt", custom_args_cfg)
        self.assertEqual(custom_cmd[0], "/opt/custom/runner")
        self.assertEqual(custom_cmd[1:5], ["--model", "vendor/alt-model", "--effort", "high"])
        self.assertEqual(custom_cmd[-1], "user prompt")

        token_line = "token acme_tok_1234567890abcdef and ghp_1234567890abcdef"
        self.assertIn("acme_tok_1234567890abcdef", todo.redact(token_line))
        self.assertNotIn("ghp_1234567890abcdef", todo.redact(token_line))
        self.assertNotIn("acme_tok_1234567890abcdef", todo.redact(token_line, custom_args_cfg["redact_prefixes"]))

        note = todo.Note("## To do\n\n- [ ] Check `" + "thr_" + "nonbb001`\n\n## Done today\n")
        generic_settings = Settings(json.loads(json.dumps(CONFIG)), {"vault": str(self.vault), "runtime": "generic"}, self.tmp / "s.json")
        self.assertEqual(todo.fetch_thread_status(note, {"needs_you": []}, generic_settings, fixture=None), {})

    def test_note_filing_evidence_and_untick_protection(self):
        note_text = (
            "## To do\n\n"
            "- [ ] Keep unticked item\n"
            "\t- ticked by the refresh at 09:00: old guess\n"
            "- [ ] Post release notes\n"
            "- [x] User already checked\n\n"
            "## Done today\n"
        )
        (self.work / "Todo.md").write_text(note_text, encoding="utf-8")
        now = dt.datetime(2030, 1, 10, 12, 0)
        payload = [
            {"key": todo.key("Post release notes"), "text": "Post release notes", "status": "done", "evidence": "Posted at 11:30"},
            {"key": todo.key("Keep unticked item"), "text": "Keep unticked item", "status": "done", "evidence": "Must stay open"},
        ]
        count = todo.record_evidence(self.work, json.dumps(payload), now)
        self.assertEqual(count, 2)
        note = todo.Note((self.work / "Todo.md").read_text(encoding="utf-8"))
        note.file()
        ticked = todo.apply_evidence(note, todo.load_evidence(self.work), now, "at 12:00")
        self.assertEqual(ticked, 1)
        todo_sec, done_sec = note.text().split("## Done today")
        self.assertIn("- [ ] Keep unticked item", todo_sec)
        self.assertIn("- [x] Post release notes", done_sec)
        self.assertIn("- [x] User already checked", done_sec)


if __name__ == "__main__":
    unittest.main()
