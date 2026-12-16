"""python -m unittest tests.test_team"""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["TEAM_DB"] = os.path.join(tempfile.mkdtemp(), "team.db")
from team import backends, store  # noqa: E402


class Team(unittest.TestCase):
    def test_topic_talk_and_direct_messages(self):
        conn = store.connect()
        store.add_agent(conn, "A", "haiku", "claude", "t1", "task a", ".")
        store.add_agent(conn, "B", "sonnet", "claude", "t1", "task b", ".")
        store.add_agent(conn, "C", "opus", "claude", "t2", "task c", ".")
        store.post(conn, "A", "#t1", "found it")
        store.post(conn, store.BOSS, "C", "hurry")
        store.post(conn, "B", store.BOSS, "question")
        self.assertEqual([m["text"] for m in store.unread(conn, "B")], ["found it"])
        self.assertEqual(store.unread(conn, "B"), [])
        self.assertEqual(store.unread(conn, "A"), [])
        self.assertEqual([m["text"] for m in store.unread(conn, "C")], ["hurry"])
        self.assertEqual([m["text"] for m in store.boss_unread(conn)], ["question"])
        self.assertEqual(store.boss_unread(conn), [])

    def test_exhaustion(self):
        now = time.time()
        self.assertIsNone(backends.exhaustion("all fine in 3 files"))
        reason, back = backends.exhaustion("You've hit your usage limit. Your limit resets in 2h 15m.", now)
        self.assertAlmostEqual(back - now, 8100, delta=1)
        self.assertIsNone(backends.exhaustion("Error: monthly quota exceeded for this model.")[1])
        self.assertIsNone(backends.exhaustion("error_max_budget_usd: budget")[1])
        self.assertEqual(backends.exhaustion("Claude AI usage limit reached|1794300000")[1], 1794300000.0)

    def test_backend_and_family(self):
        self.assertEqual(backends.backend_of("opencode:ollama/gemma4:31b-cloud"), "opencode")
        self.assertEqual(backends.family("opencode:ollama/gemma4:31b-cloud"), "gemma")
        self.assertEqual(backends.backend_of("claude-fable-5-2"), "claude")
        self.assertEqual(backends.family("claude-fable-5-2"), "fable")
        self.assertEqual(backends.family("codex:gpt-6-astra"), "codex")

    def test_connect_recreates_schema_for_a_new_file(self):
        old = store.DB
        store.DB = os.path.join(tempfile.mkdtemp(), "fresh.db")
        try:
            store.connect().close()
            conn = store.connect()  # second connect skips the schema work
            self.assertEqual(store.agents(conn), [])
            conn.close()
            os.remove(store.DB)
            conn = store.connect()  # file gone: the schema is created again
            self.assertEqual(store.agents(conn), [])
            conn.close()
        finally:
            store.DB = old

    def test_state_writes_ui_seen_at_most_every_few_seconds(self):
        from team import server
        conn = store.connect()
        seen = lambda: conn.execute("SELECT value FROM meta WHERE key='ui_seen'").fetchone()
        server._seen[0] = 0.0
        server.state()
        first = seen()[0]
        server.state()
        self.assertEqual(seen()[0], first)
        server._seen[0] = 0.0
        server.state()
        self.assertNotEqual(seen()[0], first)
        conn.close()


if __name__ == "__main__":
    unittest.main()
