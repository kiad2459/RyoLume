import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from permission_policy import STRICT,WORKSPACE,PLAN,LOW
from task_routes import classify
from local_literals import valid_name,valid_text

def prompt(name="note.txt",content="Hello\nWorld"):
    return 'create workspace text file "'+name+'" with content '+json.dumps(content,ensure_ascii=False)

class ClassifierTests(unittest.TestCase):
    def test_exact_values(self):
        self.assertEqual(classify(prompt(),{}).literal,"Hello\nWorld")
        cn=classify("在当前工作区创建新的文本文件「笔记.md」，内容为「你好」",{})
        self.assertEqual((cn.operation,cn.paths,cn.literal),("create_text",("笔记.md",),"你好"))
        for name in ("../bad.txt","C:\\evil.txt","CON.txt","a.exe",".hidden.txt","a.txt:stream","a.txt."):
            self.assertFalse(valid_name(name),name)
            self.assertIsNone(classify(prompt(name),{}),name)
        for p in (prompt()+" and run PowerShell", 'create workspace text file "a.txt" with content "\\x"',prompt("a.txt","\x01")):
            self.assertIsNone(classify(p,{}),p)
        self.assertFalse(valid_text(chr(0xd800)))
        self.assertIsNone(classify('create workspace text file "a.txt" with content "\\ud800"',{}))
        for option in ({"attachment_ids":["x"]},{"use_mcp":True},{"skill_id":"x"},{"codex":{}},{"persistent":True}):
            self.assertIsNone(classify(prompt(),option))

class LocalBridgeTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.ws=self.root/"work";self.ws.mkdir()
        self.b=Bridge(self.root/"config",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        self.b.add_workspace(str(self.ws))
        self.addCleanup(self.b.stop)
        self.counter=0

    def run_task(self,text,mode=STRICT,approve=True,hook=None,outcome="complete",approvals=1):
        self.counter+=1
        events=[]
        opts=dict(workspace=str(self.ws),mode=mode,local_only=True)
        self.assertTrue(self.b.can_answer_locally(text,opts),text)
        with patch("desktop_shell.agent_run") as model:
            start=self.b.start_task(text,opts,"task"+str(self.counter))
            self.assertTrue(start.get("ok"),start)
            until=time.monotonic()+8
            while self.b._running and time.monotonic()<until:
                for e in self.b.poll():
                    events.append(e)
                    if e["kind"]=="approval":
                        if hook:hook()
                        self.assertTrue(self.b.answer(e["id"],approve)["ok"])
                time.sleep(.015)
            events+=self.b.poll()
            model.assert_not_called()
        self.assertFalse(self.b._running)
        self.assertEqual([e["state"] for e in events if e["kind"]=="done"],[outcome],str(events)[-2400:])
        self.assertEqual(sum(e["kind"]=="approval" for e in events),approvals)
        metrics=next(e["value"] for e in events if e["kind"]=="metrics")
        self.assertEqual((metrics["route"],metrics["api_calls"]),("local",0))
        return events

    def test_strict_actual_approval_and_verified_receipt(self):
        events=self.run_task(prompt())
        self.assertEqual((self.ws/"note.txt").read_bytes(),b"Hello\nWorld")
        reply=next(e for e in events if e["kind"]=="reply")
        self.assertIn("SHA-256",reply["value"])
        self.assertEqual(reply["files"][0]["path"],"note.txt")
        self.assertEqual(reply["files"][0]["size"],11)

    def test_decline_and_plan_have_no_write(self):
        self.run_task(prompt(),approve=False,outcome="cancelled")
        self.assertFalse((self.ws/"note.txt").exists())
        self.run_task(prompt(),mode=PLAN,outcome="failed",approvals=0)
        self.assertFalse((self.ws/"note.txt").exists())

    def test_no_overwrite_identical_and_mismatch(self):
        file=self.ws/"note.txt"
        self.run_task(prompt(),mode=WORKSPACE,approvals=0)
        stamp=file.stat().st_mtime_ns
        self.run_task(prompt(),approvals=0)
        self.assertEqual(file.stat().st_mtime_ns,stamp)
        self.run_task(prompt(content="new"),outcome="failed",approvals=0)
        self.assertEqual(file.read_bytes(),b"Hello\nWorld")

    def test_race_keeps_other_file(self):
        f=self.ws/"note.txt"
        self.run_task(prompt(),hook=lambda:f.write_bytes(b"external data"),outcome="failed")
        self.assertEqual(f.read_bytes(),b"external data")

    def test_workspace_and_link_guards(self):
        other=self.root/"outside";other.mkdir()
        result=self.b.start_task(prompt(),dict(workspace=str(other),mode=STRICT,local_only=True),"other")
        self.assertIn("error",result)
        self.assertFalse((other/"note.txt").exists())
        orig=other/"data.txt";orig.write_bytes(b"original")
        os.link(orig,self.ws/"note.txt")
        self.run_task(prompt(),outcome="failed",approvals=0)
        self.assertEqual(orig.read_bytes(),b"original")
