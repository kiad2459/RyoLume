import tempfile, unittest
from pathlib import Path
from account_access import AccountTools
from permission_policy import FULL,PermissionPolicy
from core import Endpoint
from config_store import normalize_config

class AccountAccessTests(unittest.TestCase):
    def test_full_scope_separates_disclosure_and_write(self):
        with tempfile.TemporaryDirectory(dir=Path.home()) as tmp:
            folder=Path(tmp);w=folder/"workspace";w.mkdir();external=folder/"outside.txt";external.write_text("selected outside file",encoding="utf8")
            approvals=[];allow=[False]
            def approve(title,detail):
                approvals.append(title);return allow[0]
            def tools():return AccountTools(w,approve,lambda x:None,permission=PermissionPolicy(FULL),endpoint=Endpoint("https://example.com/v1","fixture","x",True))
            t=tools()
            self.assertNotIn("selected outside file",t.act({"action":"read_file","path":str(external)}))
            self.assertIn("全机访问 · 单独发送授权",approvals)
            allow[0]=True;t=tools()
            self.assertEqual(t.act({"action":"read_file","path":str(external)}),"selected outside file")
            allow[0]=False
            self.assertIn("拒绝",t.act({"action":"write_file","path":str(external),"content":"new"}))
            self.assertEqual(external.read_text(encoding="utf8"),"selected outside file")
            self.assertIn("拒绝",t.act({"action":"read_file","path":str(folder/".env")}))
            approvals.clear();allow[0]=False
            self.assertIn("未执行",t.act({"action":"run_command","command":"Write-Output test"}))
            self.assertEqual(approvals,["全机访问 · 命令结果发送授权"])
            self.assertFalse(PermissionPolicy(FULL).needs_approval({"action":"run_command","command":"Get-Location"}))
            self.assertTrue(PermissionPolicy(FULL).needs_approval({"action":"run_command","command":"Get-Location; whoami"}))
            self.assertNotEqual(normalize_config({"permissions":{"default_mode":FULL}})["permissions"]["default_mode"],FULL)
