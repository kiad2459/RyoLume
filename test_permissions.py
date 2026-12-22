import unittest,tempfile
from pathlib import Path
from permission_policy import PermissionPolicy,SessionConsent,STRICT,WORKSPACE,LOW,FULL
from core import Tools

class PermissionTests(unittest.TestCase):
    def test_strict(self):
        p=PermissionPolicy()
        self.assertTrue(p.needs_approval({"action":"write_file"}))
        self.assertTrue(p.needs_approval({"action":"run_command","command":"Get-Location"}))
    def test_workspace_mode(self):
        p=PermissionPolicy(WORKSPACE)
        self.assertFalse(p.needs_approval({"action":"write_file"}))
        self.assertTrue(p.needs_approval({"action":"run_command","command":"Get-Location"}))
    def test_read_allowlist(self):
        p=PermissionPolicy(LOW)
        for c in ["Get-Location","Get-ChildItem","get-childitem -name"]:
            self.assertFalse(p.needs_approval({"action":"run_command","command":c}))
        for c in ["Get-Location; Remove-Item x","Get-ChildItem | Out-File x","Get-ChildItem ..","Get-Location\nwhoami","python test.py","Remove-Item x","Get-ChildItem -Path C:\\"]:
            self.assertTrue(p.needs_approval({"action":"run_command","command":c}))
    def test_remote_bound_scope(self):
        s=SessionConsent();self.assertFalse(s.remote_allowed("a","root",True))
        s.grant_remote("a","root",True)
        self.assertTrue(s.remote_allowed("a","root",True))
        self.assertFalse(s.remote_allowed("b","root",True))
        self.assertFalse(s.remote_allowed("a","other",True))
        self.assertFalse(s.remote_allowed("a","root",False))
        s.clear();self.assertFalse(s.remote_allowed("a","root",True))
    def test_execution_scope(self):
        s=SessionConsent();self.assertTrue(s.execution_allowed("a",STRICT))
        self.assertFalse(s.execution_allowed("a",WORKSPACE))
        s.grant_execution("a",WORKSPACE)
        self.assertTrue(s.execution_allowed("a",WORKSPACE));self.assertFalse(s.execution_allowed("b",WORKSPACE));self.assertFalse(s.execution_allowed("a",LOW))
    def test_full_session_scope_and_revoke(self):
        s=SessionConsent();s.grant_full("endpoint-a","root-a")
        self.assertTrue(s.full_allowed("endpoint-a","root-a"));self.assertFalse(s.full_allowed("endpoint-b","root-a"));self.assertFalse(s.full_allowed("endpoint-a","root-b"))
        s.revoke("execution",("root-a",FULL));self.assertFalse(s.full_allowed("endpoint-a","root-a"))
    def test_auto_write_cannot_escape(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();calls=[]
            t=Tools(root,lambda *a:calls.append(a) or False,lambda x:None,permission=PermissionPolicy(WORKSPACE))
            t.act({"action":"write_file","path":"ok.txt","content":"hello"})
            self.assertEqual((root/"ok.txt").read_text(),"hello");self.assertEqual(calls,[])
            for path in ["../outside.txt",".env"]:
                with self.assertRaises(ValueError):t.act({"action":"write_file","path":path,"content":"bad"})
            self.assertIn("拒绝",t.act({"action":"run_command","command":"Write-Output 'test'"}))
            self.assertEqual(len(calls),1)
if __name__=="__main__":unittest.main()

