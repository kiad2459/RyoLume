import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from core import Tools
from task_intent import requires_file,delivered,requires_move,moves_delivered,track_move
from task_files import record_receipt

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.files=[];self.moves=[]
        self.tools=Tools(self.root,lambda *a:True,lambda x:None)
        self.tools.receipt=lambda i:(track_move(self.moves,i),record_receipt(self.files,i))

    def test_exact_named_output_and_changed_bytes(self):
        self.assertTrue(requires_file("save note.md"))
        self.tools.act({"action":"write_file","path":"wrong.md","content":"hello"})
        self.assertFalse(delivered("save note.md",self.root,self.files))
        self.tools.act({"action":"write_file","path":"note.md","content":"hello"})
        self.assertTrue(delivered("save note.md",self.root,self.files))
        self.assertFalse(delivered("save other/note.md",self.root,self.files))
        (self.root/"note.md").write_text("changed",encoding="utf8")
        self.assertFalse(delivered("save note.md",self.root,self.files))

    def test_real_moves_chain_and_destination_verification(self):
        (self.root/"item.txt").write_text("sample",encoding="utf8")
        self.assertTrue(requires_move("organize files"));self.assertFalse(requires_move("how to organize files?"))
        self.assertFalse(moves_delivered(self.root,self.moves))
        self.tools.act({"action":"organize_files","moves":[{"source":"item.txt","destination":"first/item.txt"}]})
        self.assertTrue(moves_delivered(self.root,self.moves))
        self.tools.act({"action":"organize_files","moves":[{"source":"first/item.txt","destination":"final/item.txt"}]})
        self.assertEqual(len(self.moves),1)
        self.assertTrue(moves_delivered(self.root,self.moves))
        # A user or another action can recreate the source; completion must
        # not pretend the requested final location is the only current copy.
        (self.root/"item.txt").write_text("new copy",encoding="utf8")
        self.assertFalse(moves_delivered(self.root,self.moves))

    def test_model_claim_without_move_is_not_completion(self):
        import time
        from desktop_shell import Bridge
        from permission_policy import STRICT
        from credential_store import InMemoryCredentialStore
        ws=self.root/"ws";ws.mkdir();(ws/"a.txt").write_text("source",encoding="utf8")
        bridge=Bridge(data_dir=self.root/"data",credential_backend=InMemoryCredentialStore())
        bridge.add_workspace(str(ws));bridge.save_provider({"id":"fixture","kind":"custom","name":"Fixture","base_url":"http://127.0.0.1:12345/v1","credential_mode":"none","selected_model":"fixture"})
        cid=bridge.create_conversation(str(ws))["conversation"]["id"]
        with patch("desktop_shell.agent_run",return_value="I moved everything successfully."):
            r=bridge.start_task("organize files",{"workspace":str(ws),"mode":STRICT,"provider_id":"fixture","model":"fixture","use_mcp":False},cid)
            self.assertTrue(r.get("ok"),r)
            end=time.monotonic()+10
            while time.monotonic()<end:
                for event in bridge.poll():
                    if event.get("kind")=="done":
                        self.assertEqual(event.get("state"),"paused");self.assertTrue((ws/"a.txt").exists());return
                time.sleep(.03)
        self.fail("Task never finished")

if __name__=="__main__":unittest.main()
