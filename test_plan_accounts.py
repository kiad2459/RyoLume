import os,unittest,tempfile,threading
from pathlib import Path
from urllib.parse import urlencode,urlsplit
import httpx
from chatgpt_plan import new_host_id,PlanSession,PlanError,SCOPES
from plan_accounts import LoginListener,Vault,PlanAccounts

class VaultTests(unittest.TestCase):
    @unittest.skipUnless(os.name=="nt","Windows DPAPI")
    def test_encrypted_profiles_roundtrip_and_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"protected.dat"
            v=Vault(p)
            host=v.host_id()
            fixture=PlanSession("client-a","subject-a","fixture@example.test","secret-fixture-access","secret-fixture-refresh","id-fixture",tuple(SCOPES.split()),10000)
            pid=v.save(fixture)
            v2=Vault(p)
            self.assertEqual(v2.host_id(),host)
            self.assertEqual(v2.get(pid)["session"].access_token,"secret-fixture-access")
            self.assertNotIn(b"secret-fixture-access",p.read_bytes())
            self.assertNotIn("secret-fixture-access",str(v2.registrations()))
            self.assertNotIn("fixture@example.test",str(v2.registrations()))
            self.assertTrue(v2.registrations()[0]["label"].startswith("Account "))
            other=PlanSession("client-b","subject-b","fixture@example.test","other-access","other-refresh","other-id",tuple(SCOPES.split()),10000)
            oid=v2.save(other)
            self.assertNotEqual(pid,oid)
            with self.assertRaises(PlanError):v2.save(other,pid)
            v2.clear_session(pid)
            self.assertIsNone(v2.get(pid)["session"])
            self.assertEqual(v2.get(oid)["session"].access_token,"other-access")

    def test_loopback_rejects_bad_state_then_accepts_exact_callback(self):
        with LoginListener(new_host_id()) as listener, httpx.Client(trust_env=False) as http:
            base=listener.attempt.redirect_uri
            self.assertEqual(http.get(base,params=dict(state="bad",code="fake",client_id="fixture")).status_code,400)
            query=urlencode(dict(state=listener.attempt.state,client_id="oaiapp_dummy",code="testcode"))
            self.assertEqual(http.get(base+"?"+query).status_code,200)
            actual=listener.wait(1)
            self.assertEqual(listener.attempt.accept(actual),("oaiapp_dummy","testcode"))
