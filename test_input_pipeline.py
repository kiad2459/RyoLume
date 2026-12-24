"""Bounded parsing, revocation and tool/attachment content-version invariants."""
import base64
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

import attachments as att
from core import ScopedFileCache,Tools
from tool_plugins import ToolRegistry


class CacheTests(unittest.TestCase):
    def test_same_content_concurrent_single_extraction_independent_attachment_ids(self):
        entered=Event()
        done=Event()
        def parse(*_):
            entered.set()
            if not done.wait(2):raise AssertionError("blocked")
            return "one\ntwo\nthree"
        cache=att.ParseCache()
        data=base64.b64encode(b"raw").decode()
        def submit(n):
            return att.parse_attachment(f"n{n}.md",data,cache=cache,complete=True)
        with ThreadPoolExecutor(4) as pool,patch("attachments._extract",side_effect=parse) as extract:
            futures=[pool.submit(submit,i) for i in range(4)]
            self.assertTrue(entered.wait(1))
            done.set()
            items=[f.result(3) for f in futures]
        self.assertEqual(extract.call_count,1)
        self.assertEqual(sum(r["cache_hit"] for r in items),3)
        self.assertEqual(len({r["id"] for r in items}),4)
        self.assertEqual(att.selected_prompt(items,5000).count("one"),1)
        self.assertFalse(cache._pending)

    def test_cancel_waiter_and_purge_during_decode(self):
        entered,release,cancel=Event(),Event(),Event()
        cache=att.ParseCache()
        def slow(*_):
            entered.set()
            if not release.wait(2):raise AssertionError("blocked")
            return "private result"
        with patch("attachments._extract",side_effect=slow),ThreadPoolExecutor(3) as pool:
            owner=pool.submit(cache.extract,".md",b"unique")
            self.assertTrue(entered.wait(1))
            waiter=pool.submit(cache.extract,".md",b"unique",cancel.is_set)
            cancel.set()
            with self.assertRaisesRegex(ValueError,"取消"):waiter.result(1)
            cache.clear()
            release.set()
            with self.assertRaisesRegex(ValueError,"取消"):owner.result(2)
        self.assertFalse(cache.rows)
        self.assertEqual(cache.extract(".md",b"unique"),("unique",False))

    def test_changed_document_is_never_skipped_even_after_same_length_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            p=root/"reader.txt"
            p.write_bytes(b"A9\nhello\n")
            tools=Tools(root,lambda *_:False,lambda *_:None,read_cache=ScopedFileCache())
            tools.document_cache=att.ParseCache()
            tools.user_text="分析 reader.txt 文件"
            reg=ToolRegistry(tools,tools.log,tools.stopped)
            op=dict(action="read_document",path=p.name)
            self.assertIn("A9", reg.execute(op))
            self.assertIn("跳过",reg.execute(dict(op,path="./reader.txt",start=1,end=0)))
            self.assertEqual(tools.read_cache.hits,1)
            p.write_bytes(b"B9\nhello\n")
            self.assertIn("B9",reg.execute(op))
            p.write_bytes(b"C9\npassword=sensitive-data\n")
            refused=reg.execute(dict(op,end=1))
            self.assertIn("拒绝",refused)
            self.assertNotIn("C9",refused)
            self.assertNotIn("sensitive-data",refused)

    def test_ranges_are_exact_and_drafts_remain_immutable(self):
        for unit,sep in [("line","\n"),("page","\f"),("row","\n")]:
            values=["a","", "b","c","尾部",""]
            text=sep.join(values)
            item=dict(id="draft",start=1,end=len(values),count=len(values),text=text,unit=unit)
            for first in range(1,len(values)+1):
                for last in range(first,len(values)+1):
                    edited=att.with_range(item,first,last)
                    self.assertEqual(att.selection(edited),sep.join(values[first-1:last]))
                    self.assertNotEqual(item["id"],edited["id"])
                    self.assertEqual(att.selection(item),text)

    def test_category_and_corrupt_media(self):
        for suffix,category in [(".csv","sheet"),(".docx","document"),(".ts","code"),(".md","text"),(".webp","image")]:
            self.assertEqual(att.category(suffix),category)
        for name in ("corrupt.pdf","corrupt.xlsx","corrupt.jpg","corrupt.docx","movie.mp4"):
            with self.assertRaises(ValueError):
                att.parse_attachment(name,base64.b64encode(b"corrupt").decode())
