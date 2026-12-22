import os, unittest, uuid
from credential_store import (CredentialError, CredentialManager, InMemoryCredentialStore,
                              WindowsCredentialStore)

class CredentialTests(unittest.TestCase):
    def test_memory_store_crud_and_modes(self):
        backend=InMemoryCredentialStore();mgr=CredentialManager(backend)
        self.assertFalse(mgr.has_secret("acme","windows"))
        mgr.put("acme","windows","sk-window-1");self.assertEqual(mgr.get("acme","windows"),"sk-window-1")
        mgr.put("acme","session","sk-session-2")
        self.assertIsNone(backend.get("acme"));self.assertEqual(mgr.get("acme","session"),"sk-session-2")
        mgr.put("acme","windows","sk-window-3")
        self.assertEqual(mgr.get("acme","windows"),"sk-window-3");self.assertEqual(mgr.get("acme","session"),"")
        mgr.delete("acme");self.assertEqual(mgr.get("acme","windows"),"")
        self.assertFalse(mgr.status("acme","windows")["stored"])
    def test_invalid_provider_id_rejected(self):
        mgr=CredentialManager(InMemoryCredentialStore())
        for bad in ("", "../escape", "a/b", "a b", "x"*65):
            with self.subTest(bad=bad),self.assertRaises(CredentialError):mgr.put(bad,"session","s")
    @unittest.skipUnless(os.name=="nt","Windows Credential Manager is Windows-only")
    def test_windows_credential_manager_real_roundtrip_cleans_up(self):
        prefix="PlumeTest/"+uuid.uuid4().hex+"/"
        backend=WindowsCredentialStore(prefix=prefix);mgr=CredentialManager(backend)
        secret="sk-plume-test-"+uuid.uuid4().hex
        try:
            mgr.put("unit-provider","windows",secret)
            self.assertEqual(mgr.get("unit-provider","windows"),secret)
            self.assertTrue(mgr.status("unit-provider","windows")["stored"])
        finally:
            mgr.delete("unit-provider")
        self.assertIsNone(backend.get("unit-provider"))

if __name__=="__main__":unittest.main(verbosity=2)
