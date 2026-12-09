"""Contract, isolation, fail-closed, and end-to-end tests for runtime adapters."""

from __future__ import annotations

import ast
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from adapters.TEMPLATE.adapter import TemplateAdapter
from adapters.bb.adapter import BBAdapter
from eng import adapters, journal
from eng.adapters.base import SchemaChanged
from eng.settings import Settings

CONFIG = json.loads((ROOT / "config.json").read_text())


def ms(text: str) -> int:
    return int(datetime.fromisoformat(text).timestamp() * 1000)


def make_bb_fixture(path: Path) -> Path:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE threads (id, project_id, provider_id, title, title_fallback, parent_thread_id, source_thread_id, created_at)")
    conn.execute("CREATE TABLE events (thread_id, turn_id, sequence, type, item_kind, data, created_at)")
    conn.execute("INSERT INTO threads VALUES (?,?,?,?,?,?,?,?)", ("t1", "proj", "agent-a", "Build app", "", None, None, ms("2030-01-07T09:00")))
    events = [
        ("t1", "turn1", 1, "client/turn/requested", None, {"initiator": "user", "input": [{"type": "text", "text": "Plan the app"}]}, ms("2030-01-07T09:00")),
        ("t1", "turn1", 2, "turn/started", None, {}, ms("2030-01-07T09:00")),
        ("t1", "turn1", 3, "item/completed", "agentMessage", {"item": {"text": "Ready to edit src/app.py."}}, ms("2030-01-07T09:02")),
        ("t1", "turn1", 4, "turn/completed", None, {"status": "completed"}, ms("2030-01-07T09:02")),
        ("t1", "turn2", 5, "client/turn/requested", None, {"initiator": "user", "input": [{"type": "text", "text": "Go ahead"}]}, ms("2030-01-07T09:10")),
        ("t1", "turn2", 6, "turn/started", None, {}, ms("2030-01-07T09:10")),
        ("t1", "turn2", 7, "item/completed", "fileChange", {"item": {"changes": [{"path": "src/app.py"}]}}, ms("2030-01-07T09:12")),
        ("t1", "turn2", 8, "item/completed", "agentMessage", {"item": {"text": "Updated src/app.py."}}, ms("2030-01-07T09:13")),
        ("t1", "turn2", 9, "turn/completed", None, {"status": "completed"}, ms("2030-01-07T09:13")),
    ]
    for row in events:
        conn.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?)", (*row[:5], json.dumps(row[5]), row[6]))
    conn.commit()
    conn.close()
    return path


def make_mock_fixture(path: Path) -> Path:
    payload = {
        "threads": [
            {"id": "t1", "project": "proj", "provider": "agent-a", "title": "Build app",
             "parent": None, "source": None, "created_ms": ms("2030-01-07T09:00")},
        ],
        "prompts": [
            {"thread": "t1", "seq": 1, "ts": ms("2030-01-07T09:00"), "text": "Plan the app", "initiator": "user"},
            {"thread": "t1", "seq": 5, "ts": ms("2030-01-07T09:10"), "text": "Go ahead", "initiator": "user"},
        ],
        "messages": [
            {"thread": "t1", "seq": 3, "ts": ms("2030-01-07T09:02"), "turn": "turn1", "text": "Ready to edit src/app.py."},
            {"thread": "t1", "seq": 8, "ts": ms("2030-01-07T09:13"), "turn": "turn2", "text": "Updated src/app.py."},
        ],
        "turns": [
            {"thread": "t1", "turn": "turn1", "started": ms("2030-01-07T09:00"), "completed": ms("2030-01-07T09:02"), "status": "completed"},
            {"thread": "t1", "turn": "turn2", "started": ms("2030-01-07T09:10"), "completed": ms("2030-01-07T09:13"), "status": "completed"},
        ],
        "changes": [
            {"thread": "t1", "seq": 7, "ts": ms("2030-01-07T09:12"), "paths": ["src/app.py"]},
        ],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


class AdapterContractTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.window = (ms("2030-01-07T00:00"), ms("2030-01-08T00:00"))

    def _assert_contract(self, adapter):
        log = adapter.read(*self.window)
        self.assertEqual(len(log.threads), 1)
        self.assertEqual(len(log.prompts), 2)
        self.assertEqual(len(log.messages), 2)
        self.assertEqual(len(log.turns), 2)
        self.assertIn(["src/app.py"], [c.paths for c in log.changes])
        self.assertEqual(len(adapter.prompt_times(*self.window)), 2)
        self.assertEqual(adapter.agents_prompted(*self.window), {"agent-a"})
        ex = adapter.exchange("t1", 1)
        self.assertEqual(ex["he"], "Plan the app")
        self.assertEqual(ex["agent"], "Ready to edit src/app.py.")

    def test_bb_contract(self):
        db = make_bb_fixture(self.dir / "bb.db")
        self._assert_contract(BBAdapter(db))

    def test_mock_adapter_contract(self):
        log_file = make_mock_fixture(self.dir / "mock.json")
        self._assert_contract(TemplateAdapter(log_file))

    def test_core_has_no_direct_bb_import(self):
        for rel in ("eng/journal.py", "eng/metrics.py", "eng/retro.py"):
            tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name, ("bb", "eng.bb"), f"direct bb import in {rel}")
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    self.assertNotIn(mod, ("bb", "eng.bb"), f"direct bb import in {rel}")
                    for alias in node.names:
                        self.assertNotEqual(alias.name, "bb", f"direct bb import in {rel}")

    def test_readers_fail_closed(self):
        corrupt_db = self.dir / "corrupt.db"
        corrupt_db.write_text("not a sqlite database", encoding="utf-8")
        with self.assertRaises(SchemaChanged):
            BBAdapter(corrupt_db).read(*self.window)
        with self.assertRaises(FileNotFoundError):
            BBAdapter(self.dir / "missing.db").read(*self.window)

        corrupt_json = self.dir / "corrupt.json"
        corrupt_json.write_text("{broken json", encoding="utf-8")
        with self.assertRaises(SchemaChanged):
            TemplateAdapter(corrupt_json).read(*self.window)
        missing_keys = self.dir / "incomplete.json"
        missing_keys.write_text(json.dumps({"threads": []}), encoding="utf-8")
        with self.assertRaises(SchemaChanged):
            TemplateAdapter(missing_keys).read(*self.window)
        with self.assertRaises(FileNotFoundError):
            TemplateAdapter(self.dir / "missing.json").read(*self.window)

    def test_e2e_journal_collect_bb_and_mock(self):
        db = make_bb_fixture(self.dir / "bb.db")
        mock_file = make_mock_fixture(self.dir / "mock.json")

        bb_settings = Settings(
            json.loads(json.dumps(CONFIG)),
            {"runtime": "bb", "vault": str(self.dir / "vault-bb"), "bb_db": str(db)},
            self.dir / "settings-bb.json",
        )
        mock_settings = Settings(
            json.loads(json.dumps(CONFIG)),
            {"runtime": "adapters.TEMPLATE.adapter:from_settings",
             "vault": str(self.dir / "vault-mock"), "event_log": str(mock_file)},
            self.dir / "settings-mock.json",
        )

        for label, cfg in (("bb", bb_settings), ("mock", mock_settings)):
            collected = journal.collect(cfg, date(2030, 1, 7))
            self.assertEqual(len(collected["threads"]), 1, label)
            row = collected["threads"][0]
            self.assertEqual(len(row["exchanges"]), 2, label)
            self.assertEqual(row["files_changed"], 1, label)
            self.assertIn("src/app.py", row["changed_paths"], label)


if __name__ == "__main__":
    unittest.main()
