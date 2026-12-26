import json
import os
from pathlib import Path
import tempfile
import unittest

from agent_governance import Governance
from core import Tools
from local_work import edit_text_file, outline_file, repo_map
from permission_policy import PLAN, STRICT, WORKSPACE, PermissionPolicy


class AciAndTailFixes04309Tests(unittest.TestCase):
    def test_edit_file_unique_match_crlf_bom_and_75pct_token_reduction(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lines = [f"def fn_{i}(x):\r\n    return x + {i}\r\n" for i in range(1, 251)]
            content = "\ufeff" + "".join(lines)  # 500 lines, UTF-8 BOM + CRLF
            target = root / "big_module.py"
            target.write_bytes(content.encode("utf-8"))

            t = Tools(root, lambda *_: True, lambda *_: None, permission=PermissionPolicy(WORKSPACE))
            old_snip = "def fn_120(x):\n    return x + 120"
            new_snip = "def fn_120(x):\n    return (x * 2) + 120"
            res = t.act({"action": "edit_file", "path": "big_module.py", "old_text": old_snip, "new_text": new_snip})
            self.assertTrue(res.startswith("已编辑 big_module.py"))

            raw_after = target.read_bytes()
            self.assertTrue(raw_after.startswith(b"\xef\xbb\xbf"))
            self.assertIn(b"return (x * 2) + 120\r\n", raw_after)
            # Token/char savings vs full-file write_file payload must be >= 75%
            full_write_chars = len(content)
            edit_payload_chars = len(old_snip) + len(new_snip)
            savings = 1.0 - (edit_payload_chars / full_write_chars)
            self.assertGreaterEqual(savings, 0.75)

    def test_edit_file_rejects_zero_and_ambiguous_matches_with_zero_corruption(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p = root / "app.py"
            orig = "x = 1\ny = 2\nx = 1\n"
            p.write_text(orig, encoding="utf-8")
            t = Tools(root, lambda *_: True, lambda *_: None, permission=PermissionPolicy(WORKSPACE))

            r0 = t.act({"action": "edit_file", "path": "app.py", "old_text": "z = 999", "new_text": "z = 1"})
            self.assertIn("操作失败", r0)
            self.assertEqual(p.read_text(encoding="utf-8"), orig)

            r2 = t.act({"action": "edit_file", "path": "app.py", "old_text": "x = 1", "new_text": "x = 2"})
            self.assertIn("操作失败", r2)
            self.assertIn('"actualOccurrences": 2', r2)
            self.assertEqual(p.read_text(encoding="utf-8"), orig)

    def test_edit_file_permission_plan_blocked_strict_denied_and_drift_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p = root / "cfg.py"
            p.write_text("VAL = 1\n", encoding="utf-8")

            self.assertTrue(PermissionPolicy(PLAN).blocked_reason({"action": "edit_file", "path": "cfg.py"}))
            self.assertTrue(PermissionPolicy(STRICT).needs_approval({"action": "edit_file", "path": "cfg.py"}))

            t_deny = Tools(root, lambda *_: False, lambda *_: None, permission=PermissionPolicy(STRICT))
            denied = t_deny.act({"action": "edit_file", "path": "cfg.py", "old_text": "VAL = 1", "new_text": "VAL = 2"})
            self.assertIn("用户拒绝", denied)
            self.assertEqual(p.read_text(encoding="utf-8"), "VAL = 1\n")

            # Simulate file drift during approval preview
            def approve_with_drift(*_):
                p.write_text("VAL = 99\n", encoding="utf-8")
                return True

            t_drift = Tools(root, approve_with_drift, lambda *_: None, permission=PermissionPolicy(STRICT))
            drift_res = t_drift.act({"action": "edit_file", "path": "cfg.py", "old_text": "VAL = 1", "new_text": "VAL = 2"})
            self.assertIn("预览后文件发生变化", drift_res)
            self.assertEqual(p.read_text(encoding="utf-8"), "VAL = 99\n")

            # Path traversal blocked
            with self.assertRaises(ValueError):
                edit_text_file(root, "../escape.py", "a", "b")

    def test_outline_file_ast_and_repo_map_pure_stdlib(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "mod.py").write_text(
                "class Engine:\n    def run(self, x, y=1):\n        return x + y\n\nasync def fetch(url):\n    return url\n",
                encoding="utf-8",
            )
            (root / "README.md").write_text("# Title\n## Setup\ntext\n", encoding="utf-8")
            (root / "data.json").write_text('{"alpha": 1, "beta": [2, 3]}', encoding="utf-8")

            py_out = json.loads(outline_file(root, "mod.py"))
            names = [s["name"] for s in py_out["symbols"]]
            self.assertEqual(names, ["Engine", "Engine.run", "fetch"])
            self.assertEqual(py_out["symbols"][1]["signature"], "(self, x, y)")

            md_out = json.loads(outline_file(root, "README.md"))
            self.assertEqual([s["name"] for s in md_out["symbols"]], ["Title", "Setup"])

            rm = json.loads(repo_map(root, "."))
            self.assertEqual(rm["fileCount"], 3)
            self.assertIn("mod.py", [f["path"] for f in rm["files"]])

    def test_governance_tail_fixes_long_line_u2028_and_memory_release(self):
        with tempfile.TemporaryDirectory() as td:
            g = Governance({"observeOnly": False, "toolResultMaxChars": 3200}, task_id="task-tail", artifact_dir=td)
            # 1. Long single line (10KB minified JSON) -> truncatedLine=True + offset fallback 100% faithful
            long_line = '{"items":[' + ",".join(f'{{"id":{i},"v":"{"A"*40}"}}' for i in range(180)) + "]}"
            self.assertGreater(len(long_line), 9000)
            out = g.after_tool("read_file", {"path": "min.json"}, long_line, read_only=True, revision="v1")
            ref = json.loads(out)["ref"]
            # In-memory content released after atomic disk offload!
            self.assertIsNone(g.evidence[ref]["content"])
            self.assertTrue(g.evidence[ref]["artifact_path"])

            p1 = json.loads(g.evidence_text(ref, start_line=1, max_lines=10))
            self.assertTrue(p1.get("truncatedLine"))
            self.assertEqual(p1["lineLength"], len(long_line))
            self.assertEqual(p1["returnedChars"], 6400)
            self.assertEqual(p1["lineOffset"], 0)
            # Continue reading via offset/length -> 100% byte-faithful
            rebuilt = p1["content"]
            off = p1["lineOffset"] + p1["returnedChars"]
            while off is not None:
                chunk = json.loads(g.evidence_text(ref, offset=off, length=3200))
                rebuilt += chunk["content"]
                off = chunk["nextOffset"]
            self.assertEqual(rebuilt, long_line)

            # 2. U+2028 and \x0c must NOT falsely split lines
            special = "row1\u2028still_row1\x0cstill_row1\nrow2\n" + ("B" * 3500)
            out2 = g.after_tool("read_file", {"path": "sp.txt"}, special, read_only=True, revision="v2")
            ref2 = json.loads(out2)["ref"]
            sp_page = json.loads(g.evidence_text(ref2, start_line=1, max_lines=1))
            self.assertEqual(sp_page["totalLines"], 3)
            self.assertEqual(sp_page["content"], "row1\u2028still_row1\x0cstill_row1")


if __name__ == "__main__":
    unittest.main()