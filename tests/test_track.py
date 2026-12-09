"""Unit tests for eng.track (domains, streams, open decisions, and optional chat agent)."""

from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eng import track
from eng.adapters import GenericAdapter

NOW = dt.datetime(2030, 1, 10, 12, 0, 0)
NOW_MS = int(NOW.timestamp() * 1000)


def write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class StubAdapter(GenericAdapter):
    def __init__(self, threads: list[dict]):
        self._threads = threads

    def list_threads(self):
        return self._threads, []


class TrackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "Work"
        (self.work / "Streams" / "Active").mkdir(parents=True)
        (self.work / "Domains").mkdir(parents=True)

    def test_numbered_open_decisions(self):
        write_file(
            self.work / "Domains" / "Core.md",
            "---\ndomain: core\nstatus: active\nupdated: 2030-01-10\n---\n\n"
            "## Open decisions\n\n"
            "1. **Ship API v2** — decide rollout window.\n"
            "   Options: gradual or immediate.\n"
            "2) **Drop legacy flag** — confirm zero callers.\n"
            "- **Pick cache TTL** — 5m vs 15m.\n"
            "- (none)\n"
            "\n## Standing rules\n",
        )
        domains, problems = track.load_domains(self.work)
        self.assertEqual(problems, [])
        self.assertEqual(len(domains), 1)
        self.assertEqual(
            domains[0]["open_decisions"],
            [
                "**Ship API v2** — decide rollout window.",
                "**Drop legacy flag** — confirm zero callers.",
                "**Pick cache TTL** — 5m vs 15m.",
            ],
        )

    def test_lead_session_and_chief_thread_fallback(self):
        legacy_tid = "thr_" + "legacy01"
        lead_tid = "thr_" + "modern02"
        cos_tid = "thr_" + "cos00003"
        unfiled_tid = "thr_" + "loose004"
        write_file(
            self.work / "Chief of Staff.md",
            f"---\ncos_thread: \"{cos_tid}\"\nupdated: 2030-01-10\n---\n# CoS\n",
        )
        write_file(
            self.work / "Domains" / "Alpha.md",
            "---\ndomain: alpha\nstatus: active\nlead_session: \"sess-alpha-1\"\n"
            f"chief_thread: \"{legacy_tid}\"\nupdated: 2030-01-10\n---\n# Alpha\n",
        )
        write_file(
            self.work / "Domains" / "Beta.md",
            f"---\ndomain: beta\nstatus: active\nlead_thread: \"{lead_tid}\"\nupdated: 2030-01-10\n---\n# Beta\n",
        )
        write_file(
            self.work / "Domains" / "Gamma.md",
            f"---\ndomain: gamma\nstatus: active\nchief_thread: \"{legacy_tid}\"\nupdated: 2030-01-10\n---\n# Gamma\n",
        )
        threads = [
            {"id": cos_tid, "title": "CoS", "providerId": "pi", "createdAt": NOW_MS, "latestAttentionAt": NOW_MS},
            {"id": lead_tid, "title": "Beta Lead", "providerId": "pi", "createdAt": NOW_MS, "latestAttentionAt": NOW_MS},
            {"id": legacy_tid, "title": "Gamma Lead", "providerId": "pi", "createdAt": NOW_MS, "latestAttentionAt": NOW_MS},
            {"id": unfiled_tid, "title": "Stray task", "providerId": "pi", "createdAt": NOW_MS, "latestAttentionAt": NOW_MS},
        ]
        data = track.build(self.work, days=14, now=NOW, write=False, adapter=StubAdapter(threads))
        by_slug = {d["slug"]: d for d in data["domains"]}
        self.assertEqual(by_slug["alpha"]["lead_session"], "sess-alpha-1")
        self.assertEqual(by_slug["beta"]["lead_session"], lead_tid)
        self.assertEqual(by_slug["gamma"]["lead_session"], legacy_tid)
        self.assertEqual(by_slug["gamma"]["chief_thread"], legacy_tid)
        self.assertEqual([u["id"] for u in data["unfiled"]], [unfiled_tid])

    def test_domains_and_streams_combined(self):
        write_file(
            self.work / "Domains" / "Backend.md",
            "---\ndomain: backend\nstatus: active\nlead_session: \"sess-be\"\nupdated: 2030-01-10\n---\n"
            "## Open decisions\n1. Choose queue backend\n",
        )
        write_file(
            self.work / "Domains" / "Oncall.md",
            "---\ndomain: oncall\nstatus: paused\nupdated: 2030-01-08\n---\n## Open decisions\n",
        )
        write_file(
            self.work / "Streams" / "Active" / "Retry cleanup.md",
            "---\ndomain: backend\nstatus: active\nnext: \"Land retry patch\"\nwaiting_on: \"\"\nupdated: 2030-01-10\n---\n## Goal\nClean retries.\n",
        )
        write_file(
            self.work / "Streams" / "Active" / "Waiting review.md",
            "---\ndomain: backend\nstatus: waiting\nnext: \"\"\nwaiting_on: \"Team review\"\nupdated: 2030-01-09\n---\n## Goal\nWait.\n",
        )
        data = track.build(self.work, days=14, now=NOW, write=False, adapter=GenericAdapter())
        payload = json.loads(track.to_json(data))
        names = {d["name"] for d in payload["domains"]}
        self.assertEqual(names, {"Backend", "Oncall"})
        backend = [d for d in payload["domains"] if d["name"] == "Backend"][0]
        self.assertEqual(backend["active_streams"], 1)
        self.assertEqual(backend["waiting_streams"], 1)
        self.assertEqual(set(backend["streams"]), {"Retry cleanup", "Waiting review"})
        self.assertEqual(payload["top_decisions"][0]["domain_name"], "Backend")
        page = track.render(data)
        self.assertIn("### [[Backend]]", page)
        self.assertIn("#### [[Retry cleanup]]", page)
        self.assertIn("**[[Backend]]**: Choose queue backend", page)

    def test_no_hardcoded_chat_agent_unless_configured(self):
        write_file(
            self.work / "Streams" / "Active" / "Clean kit.md",
            "---\nstatus: active\nnext: \"Finish tests\"\nwaiting_on: \"\"\nupdated: 2030-01-10\n---\n",
        )
        data_default = track.build(self.work, days=14, now=NOW, write=False, adapter=GenericAdapter(), chat_agent_cfg=None)
        page_default = track.render(data_default)
        raw_json = track.to_json(data_default)
        self.assertIsNone(data_default["chat_agent"])
        bot_name = "Riv" + "er"
        self.assertNotIn(bot_name, page_default)
        self.assertNotIn(bot_name, raw_json)
        self.assertNotIn(": open (", page_default)

        write_file(
            self.work / "BotHelper.md",
            "---\nsynced_through: 2030-01-10\n---\n- [ ] Check nightly report\n- [x] Old done item\n",
        )
        data_configured = track.build(
            self.work, days=14, now=NOW, write=False, adapter=GenericAdapter(),
            chat_agent_cfg={"name": "BotHelper", "note": "BotHelper.md"},
        )
        page_configured = track.render(data_configured)
        self.assertEqual(data_configured["chat_agent"]["open"], ["Check nightly report"])
        self.assertEqual(data_configured["chat_agent"]["done"], 1)
        self.assertIn("## BotHelper: open (1)", page_configured)
        self.assertIn("- Check nightly report", page_configured)


if __name__ == "__main__":
    unittest.main()
