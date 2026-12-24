import copy,hashlib,io,socket,tempfile,threading,time,unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request,urlopen
from unittest.mock import patch
from release_updates import UpdateService,UpdateError,fixture_release,fixture_channels,PAGE
from resumable_download import DownloadInterrupted

PAYLOAD=bytes(range(256))*1024
HALF=65536

def release(data=PAYLOAD,version="0.4.2.03beta",beta=True):
    r=copy.deepcopy(fixture_release()[0])
    tag="v"+version
    name="RyoLume-"+tag+"-Windows-x64.msi"
    r.update(tag_name=tag,prerelease=beta)
    r["assets"]=[{"name":name,"size":len(data),"state":"uploaded","digest":"sha256:"+hashlib.sha256(data).hexdigest(),"browser_download_url":PAGE+"/download/"+tag+"/"+name}]
    return r

class Response(io.BytesIO):
    def __init__(self,body,status=200,headers=None):super().__init__(body);self.status=status;self.headers=headers or {}

class ResumableUpdateTests(unittest.TestCase):
    def service(self,folder,opener): 
        s=UpdateService("0.4.2.02beta",folder,lambda:[release()],opener);s.check(channel="beta");return s

    def test_real_loopback_http_disconnect_recovers_via_exact_range(self):
        requests=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def do_GET(self):
                range_value=self.headers.get("Range");requests.append(range_value)
                if not range_value:
                    self.send_response(200);self.send_header("Content-Length",str(len(PAYLOAD)));self.end_headers()
                    self.wfile.write(PAYLOAD[:HALF]);self.wfile.flush();self.connection.shutdown(socket.SHUT_WR);self.close_connection=True
                else:
                    offset=int(range_value.removeprefix("bytes=").removesuffix("-"))
                    self.send_response(206);self.send_header("Content-Length",str(len(PAYLOAD)-offset));self.send_header("Content-Range",f"bytes {offset}-{len(PAYLOAD)-1}/{len(PAYLOAD)}");self.end_headers();self.wfile.write(PAYLOAD[offset:])
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        def opener(url,offset=0):
            return urlopen(Request(f"http://127.0.0.1:{server.server_port}/fixture",headers={"Range":f"bytes={offset}-"} if offset else {}),timeout=4)
        with tempfile.TemporaryDirectory() as d:
            s=self.service(d,opener);r=s.download("0.4.2.03beta","beta")
            self.assertEqual(requests,[None,f"bytes={HALF}-"])
            self.assertEqual((Path(d)/r["name"]).read_bytes(),PAYLOAD);self.assertEqual(s.progress()["received"],len(PAYLOAD))
            self.assertFalse(list(Path(d).glob("*.part")))

    def test_interrupted_download_survives_restart_and_resumes(self):
        calls=[]
        def failing(url,offset=0):
            calls.append(offset)
            if not offset:return Response(PAYLOAD[:HALF])
            raise OSError("fixture disconnected")
        with tempfile.TemporaryDirectory() as d:
            s=self.service(d,failing)
            with self.assertRaises(DownloadInterrupted):s.download("0.4.2.03beta","beta")
            part=next(Path(d).glob("*.part"));self.assertEqual(part.read_bytes(),PAYLOAD[:HALF]);self.assertIsNone(s.verified_folder())
            self.assertEqual(calls,[0,HALF,HALF])
            def recovered(url,offset=0):
                self.assertEqual(offset,HALF)
                return Response(PAYLOAD[offset:],206,{"Content-Range":f"bytes {offset}-{len(PAYLOAD)-1}/{len(PAYLOAD)}"})
            new=self.service(d,recovered)
            r=new.download("0.4.2.03beta","beta");self.assertEqual((Path(d)/r["name"]).read_bytes(),PAYLOAD)
            self.assertFalse(list(Path(d).glob("*.part")))

    def test_server_ignores_range_and_restarts_without_append(self):
        offsets=[]
        def opener(url,offset=0):
            offsets.append(offset)
            return Response(PAYLOAD if offset else PAYLOAD[:HALF])
        with tempfile.TemporaryDirectory() as d:
            s=self.service(d,opener);r=s.download("0.4.2.03beta","beta")
            self.assertEqual(offsets,[0,HALF]);self.assertEqual((Path(d)/r["name"]).read_bytes(),PAYLOAD)

    def test_wrong_range_and_corrupt_file_never_become_installer(self):
        def opener(url,offset=0):
            if not offset:return Response(PAYLOAD[:HALF])
            return Response(PAYLOAD[offset:],206,{"Content-Range":f"bytes {offset+1}-{len(PAYLOAD)-1}/{len(PAYLOAD)}"})
        with tempfile.TemporaryDirectory() as d:
            s=self.service(d,opener)
            with self.assertRaises(UpdateError):s.download("0.4.2.03beta","beta")
            self.assertFalse(list(Path(d).iterdir()));self.assertIsNone(s.verified_folder())
        with tempfile.TemporaryDirectory() as d:
            s=self.service(d,lambda url:Response(b"x"*len(PAYLOAD)))
            with self.assertRaises(UpdateError):s.download("0.4.2.03beta","beta")
            self.assertFalse(list(Path(d).iterdir()))

    def test_explicit_cancel_discards_partial(self):
        class CancelAfter(Response):
            def read1(self,n):
                result=super().read1(n)
                s.cancel()
                return result
        with tempfile.TemporaryDirectory() as d:
            s=self.service(d,lambda url:CancelAfter(PAYLOAD))
            with self.assertRaisesRegex(UpdateError,"cancelled"):s.download("0.4.2.03beta","beta")
            self.assertFalse(list(Path(d).iterdir()));self.assertFalse(s.progress()["active"])

    def test_ahead_beta_can_discover_and_download_stable_but_no_auto_downgrade(self):
        stable=release(b"safe stable","0.4.1",False)
        beta=release(b"future beta","0.4.2.04beta",True)
        with tempfile.TemporaryDirectory() as d:
            s=UpdateService("0.4.2.03beta",d,lambda:[stable,beta],lambda _:Response(b"safe stable"))
            stable_lane=s.check(channel="stable")
            self.assertEqual(stable_lane["status"],"switch_available")
            self.assertEqual(stable_lane["version"],"0.4.1")
            self.assertEqual(stable_lane["channels"]["beta"]["version"],"0.4.2.04beta")
            r=s.download("0.4.1","stable")
            self.assertTrue((Path(d)/r["name"]).exists())
            self.assertIsNone(s.verified_installer("0.4.1","stable"))
            self.assertEqual(s.check(channel="beta")["status"],"available")

if __name__=="__main__":unittest.main()
