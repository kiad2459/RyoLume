import tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from permission_policy import STRICT
from task_routes import classify

class LocalDocumentTests(unittest.TestCase):
    def test_explicit_read_does_not_route_complex_requests(self):
        plan=classify('read document "report.pdf" pages 2 to 3',{})
        self.assertEqual((plan.operation,plan.start,plan.end),("read_document",2,3))
        zh=classify('读取文档 "report.pdf" 第2至3页',{})
        self.assertEqual((zh.operation,zh.start,zh.end),("read_document",2,3))
        self.assertIsNone(classify('read document "report.pdf" and rewrite it',{}))
        self.assertIsNone(classify('read document "report.exe"',{}))
    def test_real_docx_and_workbook_local_no_provider(self):
        from docx import Document
        from openpyxl import Workbook
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ws=root/"work";ws.mkdir()
            doc=Document();doc.add_paragraph("Quarter results");doc.add_paragraph("1357 items");doc.save(ws/"report.docx")
            book=Workbook();book.active.append(["Month","Count"]);book.active.append(["May",42]);book.save(ws/"table.xlsx")
            b=Bridge(data_dir=root/"profile",credential_backend=InMemoryCredentialStore())
            b.add_workspace(str(ws));cid=b.create_conversation(str(ws))["conversation"]["id"]
            with patch("desktop_shell.agent_run") as model,patch.object(b,"_ask",return_value=False) as ask:
                for prompt,expected in [('read document "report.docx"',"1357 items"),('read document "table.xlsx"',"May")]:
                    start=b.start_task(prompt,{"workspace":str(ws),"mode":STRICT},cid)
                    self.assertTrue(start.get("ok"),start)
                    end=time.monotonic()+15;events=[]
                    while time.monotonic()<end:
                        events.extend(b.poll())
                        if any(e["kind"]=="done" for e in events):break
                        time.sleep(.02)
                    self.assertEqual(next(e["state"] for e in events if e["kind"]=="done"),"complete")
                    self.assertIn(expected,next(e["value"] for e in events if e["kind"]=="reply"))
                    self.assertEqual(next(e["value"]["api_calls"] for e in events if e["kind"]=="metrics"),0)
                model.assert_not_called();ask.assert_not_called()
                self.assertTrue(all(m.get("local_only") for m in b._history.load(cid)["messages"]))

if __name__=="__main__":unittest.main()
