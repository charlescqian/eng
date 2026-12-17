"""Tests on invented data. Run with: python3 -m unittest discover -s tests

Every identifier, path and prompt here is made up. Examples that the
confidentiality check must reject are assembled at run time so that this file
itself stays clean.
"""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eng import bb, budget, confidential, gates, install, journal, learning, metrics, records, research, verify, visual
from eng.settings import Settings

CONFIG = json.loads((ROOT / "config.json").read_text())


def ms(text: str) -> int:
    return int(datetime.fromisoformat(text).timestamp() * 1000)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.db = self.dir / "events.db"
        conn = sqlite3.connect(self.db)
        conn.execute("CREATE TABLE threads (id, project_id, provider_id, title, title_fallback, parent_thread_id, source_thread_id, created_at)")
        conn.execute("CREATE TABLE events (thread_id, turn_id, sequence, type, item_kind, data, created_at)")
        conn.commit()
        self.conn = conn
        self.seq = 0
        terms = self.dir / "terms.txt"
        terms.write_text("# invented employer\nacme-internal.example\nre:\\bProject Walrus\\b\n")
        self.settings = Settings(json.loads(json.dumps(CONFIG)), {
            "vault": str(self.dir / "vault"), "bb_db": str(self.db), "forbidden_terms": str(terms),
            "skills_dir": str(self.dir / "skills"), "scratch_paths": ["/notes/"]}, self.dir / "settings.json")

    def tearDown(self):
        self.conn.close()

    def thread(self, key, provider="agent-a", parent=None, source=None, created="2030-01-07T09:00"):
        self.conn.execute("INSERT INTO threads VALUES (?,?,?,?,?,?,?,?)", (key, "p", provider, key, "", parent, source, ms(created)))

    def event(self, thread, when, kind, data, item_kind=None, turn="t1"):
        self.seq += 1
        self.conn.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?)", (thread, turn, self.seq, kind, item_kind, json.dumps(data), ms(when)))
        self.conn.commit()

    def prompt(self, thread, when, text, initiator="user"):
        self.event(thread, when, "client/turn/requested", {"initiator": initiator, "input": [{"type": "text", "text": text}]})

    def change(self, thread, when, path):
        self.event(thread, when, "item/completed", {"item": {"changes": [{"path": path}]}}, "fileChange")

    def reply(self, thread, when, text):
        self.event(thread, when, "item/completed", {"item": {"text": text}}, "agentMessage")

    def log(self):
        return bb.read(self.db, ms("2030-01-01T00:00"), ms("2030-02-01T00:00"))


class Metrics(Fixture):
    def test_go_ahead_is_the_last_prompt_before_the_first_real_change(self):
        self.thread("root")
        self.thread("child", parent="root")
        self.prompt("root", "2030-01-07T09:00", "Look at the retry logic with me")
        self.change("root", "2030-01-07T09:05", "/tmp/plan.md")              # scratch: not implementation
        self.prompt("root", "2030-01-07T09:40", "Good, go ahead")
        self.change("child", "2030-01-07T09:45", "/src/app/retry.py")        # implementation starts in a child
        self.prompt("root", "2030-01-07T10:30", "Why is the backoff capped here?")
        self.prompt("root", "2030-01-07T10:40", "Can you rebase this?")
        (task,) = metrics.tasks(self.log(), self.settings.scratch)
        self.assertEqual(task.minutes, 40)
        self.assertEqual(task.implementation_thread, "child")
        self.assertEqual([p.text for p in task.late_questions], ["Why is the backoff capped here?"])

    def test_a_task_that_began_before_the_window_keeps_its_real_start(self):
        self.thread("root")
        self.prompt("root", "2030-01-07T09:00", "Plan the cleanup")
        self.prompt("root", "2030-01-07T09:30", "Go")
        self.change("root", "2030-01-07T09:35", "/src/app/cleanup.py")
        self.prompt("root", "2030-01-15T10:00", "Why does this delete the row?")   # the following week
        self.change("root", "2030-01-15T10:05", "/src/app/cleanup.py")
        week = metrics.summary(self.log(), self.settings.scratch, report_from=ms("2030-01-14T00:00"))
        self.assertEqual(week["delegation"]["tasks"], 0)                  # no go-ahead was given this week
        self.assertEqual(week["delegation"]["late_questions_total"], 1)   # but a question arrived late
        self.assertEqual(week["prompts"], 1)

    def test_chores_are_short_instructions_not_long_prompts_that_mention_a_deploy(self):
        self.assertTrue(metrics.is_chore("Trigger the CIs again"))
        self.assertTrue(metrics.is_chore("amend and push, then update the PR description"))
        self.assertFalse(metrics.is_chore("Why do we see such a big drop near the deploy?"))
        self.assertFalse(metrics.is_chore("starting the cleanup now. " + "the deploy lock moved so there is time to ship more of it " * 4))

    def test_a_fork_does_not_count_its_copied_history_twice(self):
        self.thread("root")
        self.thread("fork", source="root", created="2030-01-07T12:00")
        self.prompt("root", "2030-01-07T09:00", "First question")
        self.prompt("fork", "2030-01-07T09:00", "First question")            # copied into the fork
        self.prompt("fork", "2030-01-07T12:30", "A new question in the fork")
        self.assertEqual(len(self.log().prompts), 2)

    def test_a_thread_started_by_a_schedule_is_not_counted_as_his(self):
        self.thread("mine")
        self.thread("nightly", provider="agent-b")
        self.prompt("mine", "2030-01-07T09:00", "Look at the retry logic with me")
        self.prompt("nightly", "2030-01-07T17:30", "Write the journal. This is a scheduled run with nobody at the keyboard.")
        self.reply("nightly", "2030-01-07T17:32", "Journal written.")
        log = self.log()
        self.assertEqual({p.thread for p in log.prompts}, {"mine"})
        self.assertEqual(log.messages, [])
        window = (self.db, ms("2030-01-07T00:00"), ms("2030-01-08T00:00"))
        self.assertEqual(len(bb.prompt_times(*window)), 1)
        self.assertEqual(bb.agents_prompted(*window), {"agent-a"})

    def test_questions_are_told_apart_from_chores_and_instructions(self):
        yes = ["Why can't we route these automatically?", "I thought the cache was per user", "So the override doesn't apply to snapshots?"]
        no = ["Trigger all the CI runs", "Can you rebase this?", "Yes do exactly that", "# Task: review the stack\nIs it right?"]
        self.assertTrue(all(metrics.is_question(t) for t in yes))
        self.assertFalse(any(metrics.is_question(t) for t in no))

    def test_a_changed_event_log_schema_is_reported_not_guessed_around(self):
        self.conn.execute("ALTER TABLE events RENAME COLUMN sequence TO seq_no")
        self.conn.commit()
        with self.assertRaises(bb.SchemaChanged):
            self.log()


class Journal(Fixture):
    def test_a_missed_working_day_is_visible_until_the_run_is_stamped(self):
        self.thread("a", provider="agent-a")
        self.thread("b", provider="agent-b")
        self.prompt("a", "2030-01-07T10:00", "Start the migration")          # a Monday
        self.reply("a", "2030-01-07T10:05", "Done, three files changed")
        self.prompt("b", "2030-01-07T11:00", "Review the stack")
        now = datetime.fromisoformat("2030-01-08T09:00")
        self.assertEqual(journal.health(self.settings, now)["missed"], ["2030-01-07"])
        self.assertIn("JOURNAL MISSED", journal.warning(journal.health(self.settings, now)))
        day = journal.collect(self.settings, date(2030, 1, 7))
        self.assertEqual(day["threads_by_agent"], {"agent-a": 1, "agent-b": 1})  # every agent, not one
        with self.assertRaises(journal.Refused):                                 # no note, no stamp
            journal.stamp(self.settings, date(2030, 1, 7), ["bb-event-log"])
        journal.write(self.settings, date(2030, 1, 7), "Migration started.")
        stamped = journal.stamp(self.settings, date(2030, 1, 7), ["bb-event-log"])
        self.assertEqual(stamped["not_read"], ["chat-agent-channel", "work-tracker-streams"])
        self.assertIsNone(journal.warning(journal.health(self.settings, now)))

    def test_an_answer_in_the_middle_of_a_thread_can_be_sourced(self):
        self.thread("a", provider="agent-a")
        self.thread("old", provider="agent-c", created="2030-01-03T09:00")
        self.prompt("old", "2030-01-03T09:00", "Something last week")
        self.prompt("a", "2030-01-07T10:00", "Which order should the two writes go in?")
        self.reply("a", "2030-01-07T10:02", "Looking.")
        self.reply("a", "2030-01-07T10:05", "Marker first, then the lock.")
        self.prompt("a", "2030-01-07T10:10", "Go")
        self.reply("a", "2030-01-07T10:30", "Pushed.")
        day = journal.collect(self.settings, date(2030, 1, 7))
        first, second = day["threads"][0]["exchanges"]
        self.assertEqual((first["agent"], second["agent"]), ("Marker first, then the lock.", "Pushed."))
        self.assertTrue(first["link"].startswith("@thread:a#msg="))
        self.assertEqual(day["agents_used_recently_but_not_this_day"], ["agent-c"])
        long_answer = "Checked. " * 60 + "Verdict: ship it."
        self.prompt("a", "2030-01-07T11:00", "And the review?")
        self.reply("a", "2030-01-07T11:05", long_answer)
        cut = journal.collect(self.settings, date(2030, 1, 7))["threads"][0]["exchanges"][2]
        self.assertNotIn("Verdict", cut["agent"])                                # the excerpt stops early
        self.assertTrue(journal.exchange(self.settings, cut["link"])["agent"].endswith("Verdict: ship it."))
        with self.assertRaises(journal.Refused):
            journal.exchange(self.settings, "@thread:a#msg=9999")

    def test_writing_replaces_only_the_generated_section_and_refuses_an_over_long_one(self):
        note = journal.note_path(self.settings, date(2030, 1, 7))
        note.parent.mkdir(parents=True)
        note.write_text("# Monday\n\nHis own line.\n")
        journal.write(self.settings, date(2030, 1, 7), "First version.")
        journal.write(self.settings, date(2030, 1, 7), "Second version.")
        text = note.read_text()
        self.assertIn("His own line.", text)
        self.assertEqual(journal.section(text).strip(), "Second version.")
        with self.assertRaises(journal.Refused):
            journal.write(self.settings, date(2030, 1, 7), "word " * 251)
        self.assertEqual(journal.section(note.read_text()).strip(), "Second version.")

    def test_today_is_not_expected_before_the_end_of_the_working_day(self):
        self.thread("a")
        self.prompt("a", "2030-01-07T10:00", "Start")
        self.assertEqual(journal.health(self.settings, datetime.fromisoformat("2030-01-07T15:00"))["missed"], [])
        self.assertEqual(journal.health(self.settings, datetime.fromisoformat("2030-01-07T19:30"))["missed"], ["2030-01-07"])

    def test_journal_keeps_readonly_child_workers(self):
        self.thread("lead", provider="agent-a")
        self.thread("audit", provider="agent-b", parent="lead")
        self.thread("orphan", provider="agent-c")
        self.prompt("lead", "2030-01-07T09:00", "Audit the config")
        self.prompt("audit", "2030-01-07T09:05", "Run read-only audit", initiator="agent")
        self.reply("audit", "2030-01-07T09:10", "Verified 3 flags; zero issues found.")
        self.reply("orphan", "2030-01-07T09:15", "Stray top-level message with no user prompt")
        day = journal.collect(self.settings, date(2030, 1, 7))
        by_id = {row["thread"]: row for row in day["threads"]}
        self.assertIn("audit", by_id)
        self.assertEqual(by_id["audit"]["files_changed"], 0)
        self.assertEqual(by_id["audit"]["prompt_count"], 0)
        self.assertIn("Verified 3 flags", by_id["audit"]["last_reply"])
        self.assertNotIn("orphan", by_id)

    def test_journal_maps_domain_leads(self):
        lead_id = "thr_" + "lead0001"
        child_id = "thr_" + "work0002"
        domains_dir = Path(self.settings.vault) / "Work" / "Domains"
        domains_dir.mkdir(parents=True, exist_ok=True)
        (domains_dir / "Productivity.md").write_text(
            f"---\ndomain: productivity\nstatus: active\nchief_thread: \"{lead_id}\"\n---\n# Productivity\n",
            encoding="utf-8",
        )
        self.thread(lead_id, provider="agent-a")
        self.thread(child_id, provider="agent-b", parent=lead_id)
        self.prompt(lead_id, "2030-01-07T10:00", "Check kit status")
        self.reply(lead_id, "2030-01-07T10:02", "All green.")
        self.reply(child_id, "2030-01-07T10:05", "Read-only check passed.")
        day = journal.collect(self.settings, date(2030, 1, 7))
        by_id = {row["thread"]: row for row in day["threads"]}
        self.assertEqual(by_id[lead_id]["domain"], "Productivity")
        self.assertEqual(by_id[lead_id]["stream"], "Productivity")
        self.assertEqual(by_id[child_id]["domain"], "Productivity")
        self.assertEqual(by_id[child_id]["stream"], "Productivity")


class Confidentiality(Fixture):
    def repo(self, files):
        repo = self.dir / "repo"
        repo.mkdir()
        for name, text in files.items():
            (repo / name).write_text(text)
        return repo

    def test_passes_on_clean_content(self):
        repo = self.repo({"a.md": "A map has five to ten facts.\n", "b.py": "x = 'https://example.org'\n"})
        self.assertEqual(confidential.check(repo, self.settings.forbidden_terms), [])

    def test_fails_on_each_kind_of_planted_example(self):
        planted = {
            "term.md": "see wiki.acme-" + "internal.example for details\n",
            "pattern.md": "this belongs to Project " + "Walrus\n",
            "thread.md": "as discussed in thr_" + "k3x9q2m7ab\n",
            "chat.md": "posted in C0" + "9ZQ4TR7XK\n",
            "path.md": "saved under /Users/" + "somebody/Notes/Vault/x.md\n",
        }
        repo = self.repo(planted)
        failed = {f.path for f in confidential.check(repo, self.settings.forbidden_terms)}
        self.assertEqual(failed, set(planted))

    def test_refuses_to_pass_without_the_list(self):
        with self.assertRaises(confidential.CannotCheck):
            confidential.check(self.repo({"a.md": "fine\n"}), self.dir / "missing.txt")

    def test_the_commit_hook_blocks_a_planted_commit(self):
        repo = self.dir / "clone"
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / "note.md").write_text("ask in thr_" + "k3x9q2m7ab\n")
        subprocess.run(["git", "-C", str(repo), "add", "note.md"], check=True)
        findings = confidential.check(repo, self.settings.forbidden_terms, staged=True)
        self.assertEqual([f.path for f in findings], ["note.md"])


class Research(Fixture):
    def test_a_recent_modest_success_outranks_an_old_large_one(self):
        recent = research.score(2000, 30, 30)
        old = research.score(30000, 180, 30)
        self.assertAlmostEqual(recent, 1000)
        self.assertAlmostEqual(old, 468.75)
        self.assertGreater(recent, old)

    def test_nothing_is_surfaced_twice(self):
        today = date(2030, 1, 14)
        items = [{"source": "hn", "url": "https://example.org/a", "title": "A", "reactions": 300, "created": "2030-01-10", "friction": "rework", "query": "q"},
                 {"source": "hn", "url": "https://example.org/b", "title": "B", "reactions": 900, "created": "2029-09-01", "friction": "rework", "query": "q"}]
        ranked = research.rank(self.settings, items, today)
        self.assertEqual([i["title"] for i in ranked], ["A", "B"])
        research.log_run(self.settings, ranked, shown=["https://example.org/a"])
        self.assertEqual(research.rank(self.settings, items, today), [])

    def test_fit_is_decided_before_rank_and_at_most_three_are_shown(self):
        today = date(2030, 1, 14)
        items = [{"source": "hn", "url": f"https://example.org/{n}", "title": n, "reactions": 100 * (i + 1),
                  "created": "2030-01-10", "friction": "rework", "query": "q"} for i, n in enumerate("abcde")]
        ranked = research.rank(self.settings, items, today, fit=["https://example.org/a", "https://example.org/c"])
        self.assertEqual([i["title"] for i in ranked], ["c", "a"])   # the popular misfit "e" never appears
        with self.assertRaises(ValueError):
            research.log_run(self.settings, ranked, shown=[i["url"] for i in items[:4]])


class Learning(Fixture):
    def test_each_mode_is_one_line_in_the_config_file(self):
        lines = (ROOT / "config.json").read_text().splitlines()
        for mode in CONFIG["learning"]:
            matching = [line for line in lines if f'"{mode}"' in line]
            self.assertEqual(len(matching), 1, mode)
            self.assertRegex(matching[0].strip(), rf'^"{mode}": (true|false),?$')
            self.settings.config["learning"][mode] = False
            self.assertFalse(learning.modes(self.settings)[mode])

    def test_skips_are_logged_and_unknown_modes_rejected(self):
        learning.skip(self.settings, "teach_back", "in a hurry")
        self.assertEqual(records.read(self.settings, learning.SKIPS)[0]["mode"], "teach_back")
        with self.assertRaises(ValueError):
            learning.skip(self.settings, "homework", "")

    def test_review_is_capped_and_predictions_are_scored_per_domain(self):
        for n in range(8):
            learning.add_card(self.settings, f"Question {n}?", "Answer", "a map")
        due = learning.due_cards(self.settings, date.today() + timedelta(days=2))
        self.assertEqual(len(due), CONFIG["budgets"]["review_cards_per_day"])
        made = learning.predict(self.settings, "caching", "The cache is per user", 80)
        learning.score_prediction(self.settings, made["id"], False, "It is per shop")
        self.assertEqual(learning.calibration(self.settings)["caching"], {"scored": 1, "right": 0.0, "mean_confidence": 0.8})


class Gates(Fixture):
    def test_the_gate_opens_only_on_a_track_record(self):
        for n in range(9):
            gates.record_verdict(self.settings, f"task-{n}", 2, "pass")
        self.assertFalse(gates.evaluate(self.settings)[0]["met"])
        gates.record_verdict(self.settings, "task-9", 2, "pass")
        gates.record_sent_back(self.settings, "task-3", check_gap=True)
        self.assertTrue(gates.evaluate(self.settings)[0]["met"])
        gates.record_sent_back(self.settings, "task-4", check_gap=True)
        self.assertFalse(gates.evaluate(self.settings)[0]["met"])


class Verifier(Fixture):
    BRIEF = "# Brief\n## Goal\nRetries stop after five attempts.\n## Tier\n2\n## Plan\nSECRET PLAN\n## Checks\n1. Run the retry test.\n## Implementer notes\nI already ran it and it passes.\n"

    def test_the_verifier_sees_the_checks_and_not_the_implementers_account(self):
        text = verify.prompt(self.BRIEF, "after", change="diff --git a/retry.py b/retry.py\n+limit = 5\n")
        self.assertIn("Run the retry test", text)
        self.assertIn("limit = 5", text)
        self.assertNotIn("already ran it", text)
        self.assertNotIn("SECRET PLAN", text)

    def test_the_challenger_sees_the_goal_and_not_the_plan(self):
        text = verify.challenge(self.BRIEF)
        self.assertIn("Retries stop after five attempts", text)
        self.assertNotIn("SECRET PLAN", text)
        self.assertNotIn("Run the retry test", text)

    def test_the_challenger_prompts_layer_up_deletion_and_10x_coupling_without_plan(self):
        brief = (
            "# Brief\n"
            "## Goal\nKeep retries bounded.\n"
            "## Assumptions\n1. Jobs are idempotent.\n"
            "## Plan\nSECRET PLAN DETAILS\n"
            "## Checks\n1. Run tests.\n"
        )
        text = verify.challenge(brief, where="/tmp/repo")
        self.assertIn("under 200 words", text)
        self.assertIn("Layer-up deletion", text)
        self.assertIn("one layer up", text)
        self.assertIn("10× scale", text)
        self.assertIn("coupling decision", text)
        self.assertIn("Keep retries bounded.", text)
        self.assertIn("Jobs are idempotent.", text)
        self.assertIn("Working location: /tmp/repo", text)
        self.assertNotIn("SECRET PLAN DETAILS", text)
        self.assertNotIn("Run tests.", text)

    def test_the_after_phase_needs_a_change(self):
        with self.assertRaises(ValueError):
            verify.prompt(self.BRIEF, "after")
        self.assertIn("Run the retry test", verify.prompt(self.BRIEF, "precheck"))

    def test_verify_preserves_subheadings(self):
        brief = (
            "# Brief\n"
            "## Goal\nKeep subheadings.\n"
            "## Tier\n2\n"
            "## Plan\nSECRET PLAN\n"
            "### Secret step\nHidden.\n"
            "## Checks\n"
            "### Plumbing\n1. Run unit tests.\n"
            "#### Deep detail\nCheck exit code 0.\n"
            "### Data accuracy\n2. Check exact counts.\n"
            "## Out of scope\n"
            "### Excluded item\nDo not include this.\n"
        )
        extracted = verify.brief_for_verifier(brief)
        self.assertIn("### Plumbing", extracted)
        self.assertIn("1. Run unit tests.", extracted)
        self.assertIn("#### Deep detail", extracted)
        self.assertIn("### Data accuracy", extracted)
        self.assertIn("2. Check exact counts.", extracted)
        self.assertNotIn("SECRET PLAN", extracted)
        self.assertNotIn("Secret step", extracted)
        self.assertNotIn("Excluded item", extracted)


class Visuals(Fixture):
    SPEC = {"title": "Retry flow", "nodes": [
        {"id": "job", "label": "Retry job", "group": "Jobs", "detail": "Runs hourly", "ref": "jobs/retry.py:10"},
        {"id": "queue", "label": "Queue", "group": "Storage", "detail": "Holds failed work"},
        {"id": "store", "label": "Result store", "group": "Storage", "detail": "Keeps outcomes"}],
        "edges": [{"from": "job", "to": "queue", "label": "reads"}, {"from": "queue", "to": "store"}, {"from": "store", "to": "job"}]}

    def test_one_description_gives_a_page_and_a_mermaid_block(self):
        page = visual.map_page(self.SPEC)
        for label in ("Retry job", "Queue", "Result store", "jobs/retry.py:10"):
            self.assertIn(label, page)
        self.assertNotIn("src=", page)                      # self-contained: nothing fetched
        self.assertNotIn("background:#", page.split("<svg")[0])
        mermaid = visual.map_mermaid(self.SPEC)
        self.assertIn('job -->|"reads"| queue', mermaid)

    def test_layout_puts_downstream_boxes_to_the_right_even_with_a_cycle(self):
        positions, _, _ = visual.layout(self.SPEC["nodes"], self.SPEC["edges"])
        self.assertLess(positions["job"][0], positions["queue"][0])
        self.assertLess(positions["queue"][0], positions["store"][0])


class Install(Fixture):
    def test_install_reports_new_then_same_then_drift(self):
        self.assertTrue(all(row["state"] == "new" for row in install.plan(self.settings)))
        self.assertTrue(all(row["state"] == "same" for row in install.apply(self.settings)))
        self.assertTrue((self.dir / "skills" / "eng" / "run").exists())
        (self.dir / "skills" / "eng" / "SKILL.md").write_text("edited by hand\n")
        states = {row["skill"]: row["state"] for row in install.plan(self.settings)}
        self.assertTrue(states["eng"].startswith("differs"))


class Budget(Fixture):
    BRIEF = "---\nstatus: draft\n---\n# Brief: x\n\n**Go, or change what?** " + "word " * 70 + "\n\n## Goal\nShort.\n\n## Tier\n{tier}: because.\n\n## Assumptions\n" + "table " * 900 + "\n"

    def test_a_brief_is_measured_on_what_he_reads_before_the_go_ahead(self):
        rows = budget.measure(self.settings, "brief", self.BRIEF.format(tier=2))
        self.assertFalse(budget.over(rows))                      # the long table below is for the agents
        rows = budget.measure(self.settings, "brief", self.BRIEF.format(tier=1))
        self.assertTrue(budget.over(rows))                       # the same text is too much for tier 1

    def test_code_blocks_and_link_targets_are_not_reading(self):
        self.assertEqual(budget.words("one [two](https://example.org/a/very/long/path)\n```\nmany words of code here\n```\n"), 2)

    def test_a_retro_with_six_proposals_or_four_research_items_is_over(self):
        note = "# Retro\n\n## Proposals\n" + "".join(f"{n}. p\n" for n in range(1, 7)) + "\n## Research\n" + "".join(f"{n}. r\n" for n in range(1, 5))
        self.assertEqual([row["what"] for row in budget.over(budget.measure(self.settings, "retro", note))], ["proposals", "research items"])


if __name__ == "__main__":
    unittest.main()
