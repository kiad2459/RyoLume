"""0.4.3.05 memory & context isolation, relevance, lifecycle and low-token governance tests."""
import tempfile
import time
import unittest
from pathlib import Path

from context_pack import Context, assemble_context
from local_memory import Memory


class MemoryGovernanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.mem = Memory(self.root / "mem.sqlite3")
        self.scope = "app/provider/model/strict"
        self.w1 = str(self.root / "ws_alpha")
        self.w2 = str(self.root / "ws_beta")
        self.mem.manage("settings", self.scope, "c1", {"enabled": True})

    def test_task_workspace_preference_session_strict_isolation(self):
        self.mem.manage("save", self.scope, "c1", {
            "kind": "task", "task_id": "t-1-aaaaaa", "workspace": self.w1,
            "tags": "deploy,构建", "body": "任务1临时构建目录在 out_a", "source": "Task:t-1-aaaaaa",
        })
        self.mem.manage("save", self.scope, "c1", {
            "kind": "task", "task_id": "t-2-bbbbbb", "workspace": self.w1,
            "tags": "deploy,构建", "body": "任务2临时构建目录在 out_b", "source": "Task:t-2-bbbbbb",
        })
        self.mem.manage("save", self.scope, "c1", {
            "kind": "workspace", "workspace": self.w1,
            "tags": "deploy,构建", "body": "Alpha 工作区使用 pytest -q", "source": "User",
        })
        self.mem.manage("save", self.scope, "c1", {
            "kind": "workspace", "workspace": self.w2,
            "tags": "deploy,构建", "body": "Beta 工作区使用 make test", "source": "User",
        })
        self.mem.manage("save", self.scope, "c1", {
            "kind": "preference",
            "tags": "deploy,构建", "body": "偏好简洁中文输出", "source": "User",
        })

        # Task 1 in ws_alpha sees task 1 + ws_alpha + preference, NEVER task 2 or ws_beta
        hits = self.mem.retrieve(
            self.scope, "c1", "请检查构建和 deploy 流程",
            task_id="t-1-aaaaaa", workspace=self.w1, max_items=5, include_meta=True,
        )
        bodies = [h["body"] for h in hits]
        self.assertIn("任务1临时构建目录在 out_a", bodies)
        self.assertIn("Alpha 工作区使用 pytest -q", bodies)
        self.assertIn("偏好简洁中文输出", bodies)
        self.assertNotIn("任务2临时构建目录在 out_b", bodies)
        self.assertNotIn("Beta 工作区使用 make test", bodies)
        # Task-scoped evidence ranks ahead of general preference
        self.assertEqual(hits[0]["kind"], "task")

        # Without task_id, task memories are never leaked
        no_task = self.mem.retrieve(
            self.scope, "c1", "构建 deploy", workspace=self.w1, max_items=5, include_meta=True,
        )
        self.assertTrue(all(h["kind"] != "task" for h in no_task))

        # Restricted subagent allowed_kinds=("task",) never sees user preferences or workspace notes
        subagent_hits = self.mem.retrieve(
            self.scope, "c1", "构建 deploy",
            task_id="t-1-aaaaaa", workspace=self.w1, allowed_kinds=("task",), include_meta=True,
        )
        self.assertEqual([h["body"] for h in subagent_hits], ["任务1临时构建目录在 out_a"])

        # Purging task 1 removes only task 1
        removed = self.mem.purge_task("t-1-aaaaaa", scope=self.scope)
        self.assertEqual(removed, 1)
        after_purge = self.mem.retrieve(
            self.scope, "c1", "构建 deploy",
            task_id="t-1-aaaaaa", workspace=self.w1, max_items=5, include_meta=True,
        )
        self.assertNotIn("任务1临时构建目录在 out_a", [h["body"] for h in after_purge])
        self.assertIn("Alpha 工作区使用 pytest -q", [h["body"] for h in after_purge])

    def test_version_provenance_dedup_and_expiry_pruning(self):
        saved = self.mem.manage("save", self.scope, "c1", {
            "kind": "preference", "tags": "style,缩进", "body": "使用 2 空格缩进", "source": "User:chat-1",
        })["entries"][0]
        self.assertEqual(saved["version"], 1)
        self.assertGreater(saved["created"], 0)

        # Normalized whitespace duplicate does not create a second row
        dup = self.mem.manage("save", self.scope, "c1", {
            "kind": "preference", "tags": "style,缩进", "body": "使用  2  空格缩进", "source": "User:chat-1",
        })["entries"]
        self.assertEqual(len(dup), 1)

        # Editing increments version while preserving created timestamp
        edited = self.mem.manage("save", self.scope, "c1", {
            **saved, "body": "改为 4 空格缩进", "source": "User:chat-2",
        })["entries"][0]
        self.assertEqual(edited["version"], 2)
        self.assertEqual(edited["created"], saved["created"])
        self.assertEqual(edited["source"], "User:chat-2")

        # Expired entry is skipped on retrieve and physically purged by prune_expired
        self.mem.manage("save", self.scope, "c1", {
            "kind": "workspace", "workspace": self.w1, "tags": "temp,缩进",
            "body": "即将过期的临时规则", "source": "User", "expires": time.time() - 5,
        })
        hits = self.mem.retrieve(self.scope, "c1", "缩进规则", workspace=self.w1, include_meta=True)
        self.assertEqual([h["body"] for h in hits], ["改为 4 空格缩进"])
        self.assertEqual(hits[0]["version"], 2)

        pruned = self.mem.prune_expired(scope=self.scope)
        self.assertEqual(pruned, 1)
        self.assertNotIn("即将过期的临时规则".encode("utf-8"), self.mem.path.read_bytes())

    def test_low_token_char_budget_cap_on_retrieve(self):
        for i in range(4):
            self.mem.manage("save", self.scope, "c1", {
                "kind": "preference", "tags": "format,规则",
                "body": f"规则{i}：" + ("细节" * 40), "source": "User",
            })
        hits = self.mem.retrieve(self.scope, "c1", "遵循 format 规则", max_items=4, max_chars=180)
        self.assertGreaterEqual(len(hits), 1)
        self.assertLessEqual(sum(len(h["body"]) for h in hits), 180)

    def test_task_kind_requires_task_id_and_blocks_secrets(self):
        with self.assertRaises(ValueError):
            self.mem.manage("save", self.scope, "c1", {
                "kind": "task", "tags": "build", "body": "missing task id", "source": "User",
            })
        with self.assertRaises(ValueError):
            self.mem.manage("save", self.scope, "c1", {
                "kind": "task", "task_id": "t-1-aaaaaa", "tags": "build",
                "body": "API_KEY=sk-secret-value-12345", "source": "User",
            })

    def test_context_assembly_priority_latest_intent_overrides_memory_and_scrubs_secrets(self):
        bundle = assemble_context(
            intent="本轮最新指令：改用 4 空格缩进，不要修改 ACL",
            evidence=["Evidence · EXIT 0 · calc.py sha256=abc"],
            memories=[
                {"id": 1, "kind": "preference", "version": 1, "source": "User", "body": "旧偏好：使用 2 空格缩进"},
                {"id": 2, "kind": "task", "version": 1, "source": "Task", "body": "leak Bearer secret_token_xyz"},
            ],
            history="历史背景：" + ("无关旧记录 " * 200),
            char_budget=420,
        )
        text = bundle["text"]
        # Latest intent is first and always preserved
        self.assertIn("本轮最新指令：改用 4 空格缩进，不要修改 ACL", text)
        self.assertIn("Evidence · EXIT 0 · calc.py", text)
        self.assertIn("旧偏好：使用 2 空格缩进", text)
        self.assertIn("不构成授权", text)
        self.assertNotIn("secret_token_xyz", text)
        # Intent precedes evidence, which precedes memory
        self.assertLess(text.index("本轮最新指令"), text.index("Evidence · EXIT 0"))
        self.assertLess(text.index("Evidence · EXIT 0"), text.index("旧偏好：使用 2 空格缩进"))
        # Strict budget respected by trimming/dropping low-priority history first
        self.assertLessEqual(len(text), 420)
        self.assertIn("history", bundle["dropped_sections"])
        self.assertEqual(bundle["included_memory_ids"], [1])


    def test_unverified_or_failed_step_cannot_pollute_long_term_memory(self):
        with self.assertRaises(ValueError):
            self.mem.manage("save", self.scope, "c1", {
                "kind": "preference", "tags": "style", "body": "unverified preference",
                "source": "Step:s1", "verified": False,
            })
        with self.assertRaises(ValueError):
            self.mem.manage("save", self.scope, "c1", {
                "kind": "project", "tags": "build", "body": "failed step artifact",
                "source": "Step:s2", "step_state": "failed",
            })
        self.assertEqual(self.mem.manage("list", self.scope, "c1", {})["entries"], [])

    def test_normalized_dedup_merges_tags_and_updates_terms(self):
        self.mem.manage("save", self.scope, "c1", {
            "kind": "preference", "tags": "format", "body": "保持轻盈设计", "source": "User:1",
        })
        entries = self.mem.manage("save", self.scope, "c1", {
            "kind": "preference", "tags": "轻盈", "body": " 保持轻盈设计 ", "source": "User:2",
        })["entries"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["version"], 2)
        self.assertIn("format", entries[0]["tags"])
        self.assertIn("轻盈", entries[0]["tags"])
        hits = self.mem.retrieve(self.scope, "c1", "请保持轻盈", include_meta=True)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["source"], "User:2")

    def test_legacy_sqlite_schema_migrates_cleanly(self):
        import sqlite3
        legacy_db = self.root / "legacy.sqlite3"
        conn = sqlite3.connect(legacy_db)
        try:
            with conn:
                conn.executescript("""
              CREATE TABLE options(scope TEXT PRIMARY KEY, data TEXT NOT NULL);
              CREATE TABLE notes(
                id INTEGER PRIMARY KEY AUTOINCREMENT,scope TEXT NOT NULL,cid TEXT NOT NULL,
                kind TEXT NOT NULL,body TEXT NOT NULL,tags TEXT NOT NULL,source TEXT NOT NULL,
                updated REAL NOT NULL,expires REAL NOT NULL,active INTEGER NOT NULL);
              CREATE TABLE terms(
                word TEXT NOT NULL,nid INTEGER REFERENCES notes(id) ON DELETE CASCADE,
                PRIMARY KEY(word,nid));
              INSERT INTO options VALUES('s1', '{"enabled": true, "threshold": 12000, "vector": false, "price_in": null, "price_out": null, "max_usd": 0}');
              INSERT INTO notes VALUES(1, 's1', '', 'project', 'legacy note', 'legacy', 'User', 100.0, 0, 1);
              INSERT INTO terms VALUES('legacy', 1);
            """)
        finally:
            conn.close()
        migrated = Memory(legacy_db)
        hits = migrated.retrieve("s1", "c1", "check legacy", include_meta=True)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["body"], "legacy note")
        self.assertEqual(hits[0]["version"], 1)


    def test_task_memory_is_strictly_bound_to_conversation_id(self):
        self.mem.manage("save", self.scope, "c1", {
            "kind": "task", "task_id": "shared-tid", "workspace": self.w1,
            "tags": "deploy", "body": "c1 private task note", "source": "Task:shared-tid",
        })
        c1_hits = self.mem.retrieve(self.scope, "c1", "deploy check", task_id="shared-tid", workspace=self.w1)
        c2_hits = self.mem.retrieve(self.scope, "c2", "deploy check", task_id="shared-tid", workspace=self.w1)
        self.assertEqual([h["body"] for h in c1_hits], ["c1 private task note"])
        self.assertEqual(c2_hits, [])

    def test_sql_where_pushdown_prevents_cross_workspace_limit64_starvation(self):
        self.mem.manage("save", self.scope, "c1", {
            "kind": "workspace", "workspace": self.w1,
            "tags": "build", "body": "w1 target build rule", "source": "User:w1",
        })
        for i in range(80):
            self.mem.manage("save", self.scope, "c2", {
                "kind": "workspace", "workspace": self.w2,
                "tags": "build", "body": f"w2 noisy build entry {i}", "source": "User:w2",
            })
        hits = self.mem.retrieve(self.scope, "c1", "build rule", workspace=self.w1)
        self.assertEqual([h["body"] for h in hits], ["w1 target build rule"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
