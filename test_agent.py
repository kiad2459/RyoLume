import unittest, tempfile, json, sys
from pathlib import Path
from core import Tools, Endpoint, resolve

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.log=[]
        self.tools=Tools(self.root,lambda title,detail:True,self.log.append)
    def test_boundary(self):
        for path in ("../outside","C:\\Windows\\system.ini",".env","sub/.git/config","file.txt:secret"):
            with self.subTest(path=path),self.assertRaises(ValueError):
                resolve(self.root,path)
    def test_list_and_read(self):
        (self.root/"main.py").write_text("print(1)",encoding="utf-8")
        (self.root/".env").write_text("secret")
        result=self.tools.act({"action":"list_files","path":"."})
        self.assertIn("main.py",result);self.assertNotIn(".env",result)
        self.assertEqual(self.tools.act({"action":"read_file","path":"main.py"}),"print(1)")
    def test_rejected_write(self):
        t=Tools(self.root,lambda *a:False,self.log.append)
        self.assertIn("拒绝",t.act({"action":"write_file","path":"new.py","content":"1"}))
        self.assertFalse((self.root/"new.py").exists())
    def test_rejected_command(self):
        t=Tools(self.root,lambda *a:False,self.log.append)
        self.assertIn("拒绝",t.act({"action":"run_command","command":"Set-Content test.txt bad"}))
        self.assertFalse((self.root/"test.txt").exists())
    def test_edit_conflict(self):
        p=self.root/"a.py";p.write_text("old")
        def approve(*a):
            p.write_text("changed");return True
        t=Tools(self.root,approve,self.log.append)
        self.assertIn("拒绝",t.act({"action":"write_file","path":"a.py","content":"new"}))
        self.assertEqual(p.read_text(),"changed")
    def test_write_and_preview(self):
        p=self.root/"a.py";p.write_text("old")
        previews=[];t=Tools(self.root,lambda title,detail:previews.append(detail) or True,self.log.append)
        t.act({"action":"write_file","path":"a.py","content":"new"})
        self.assertEqual(p.read_text(),"new");self.assertIn("-old",previews[0]);self.assertIn("+new",previews[0])
    def test_model_validation(self):
        for addr in ("https://example.com/v1","http://example.com/v1","file:///tmp"):
            with self.subTest(addr=addr),self.assertRaises(ValueError):
                Endpoint(addr,"model")
        self.assertTrue(Endpoint("http://127.0.0.1:11434/v1","test").local)
        self.assertFalse(Endpoint("https://example.com/v1","test",remote_ok=True).local)
    def test_discover_models(self):
        from http.server import HTTPServer, BaseHTTPRequestHandler
        import threading
        requests=[]
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append((self.path,self.headers.get("Authorization")))
                payload={"data":[{"id":"deepseek-flash"},{"id":"deepseek-v4-pro"},{"id":"deepseek-flash"},{"id":"image-only","output_modalities":["image"]}]}
                body=json.dumps(payload).encode()
                self.send_response(200);self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
            def log_message(self,*a):pass
        srv=HTTPServer(("127.0.0.1",0),Handler)
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        try:
            self.assertEqual(Endpoint.list_models("http://127.0.0.1:"+str(srv.server_port)+"/v1","fake-test-key"),["deepseek-flash","deepseek-v4-pro"])
            self.assertEqual(requests,[("/v1/models","Bearer fake-test-key")])
        finally:srv.shutdown();srv.server_close()
    def test_discovery_requires_key_and_https(self):
        with self.assertRaises(ValueError): Endpoint.list_models("https://example.com/v1")
        with self.assertRaises(ValueError): Endpoint.list_models("http://example.com/v1","fake")
    def test_failed_command_exit(self):
        result=self.tools.act({"action":"run_command","command":"Write-Output 'FAIL'; exit 7"})
        self.assertIn("EXIT 7",result);self.assertIn("FAIL",result)
if __name__=="__main__":unittest.main(verbosity=2)

