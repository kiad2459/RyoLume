import unittest,time,tempfile
from pathlib import Path
from desktop_shell import Bridge
from credential_store import InMemoryCredentialStore

class TestBridge(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.backend=InMemoryCredentialStore()
        self.bridge=Bridge(data_dir=self.root/"data",credential_backend=self.backend);self.backlog=[]
        self.cfg={"workspace":str(self.root),"mode":"严格确认","base":"https://example.com/v1","model":"fake","key":"fake","remote":True,"remember":False}
    def wait_for(self,kind,timeout=5):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            self.backlog+=self.bridge.poll()
            for i,e in enumerate(self.backlog):
                if e["kind"]==kind:return self.backlog.pop(i)
            time.sleep(.04)
        self.fail(f"Missing {kind}: {self.backlog}")
    def test_command_actual_approval(self):
        r=self.bridge.start_task("Write-Output 'HELLO PLUME'",self.cfg,"a",True)
        self.assertTrue(r["ok"])
        e=self.wait_for("approval")
        self.assertIn("HELLO PLUME",e["value"])
        self.assertFalse(self.bridge.answer("bad-id",True)["ok"])
        self.assertTrue(self.bridge.answer(e["id"],True)["ok"])
        self.assertIn("HELLO PLUME",self.wait_for("reply")["value"])
        self.wait_for("done")
    def test_reject_remote(self):
        self.assertTrue(self.bridge.start_task("test",self.cfg,"a",False)["ok"])
        e=self.wait_for("approval");self.assertIn("远程 API",e["value"])
        self.bridge.answer(e["id"],False)
        self.assertIn("取消",self.wait_for("reply")["value"])
        self.wait_for("done")
    def test_stop_approval(self):
        self.bridge.start_task("Write-Output 'x'",self.cfg,"b",True)
        e=self.wait_for("approval");self.bridge.stop()
        self.assertFalse(self.bridge.answer(e["id"],True)["ok"])
        self.wait_for("done")
    def test_default_no_remote_access(self):
        cfg={**self.cfg,"remote":False}
        res=self.bridge.start_task("test",cfg,"a")
        self.assertIn("error",res)
if __name__=="__main__":unittest.main()
