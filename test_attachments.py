import base64, io, tempfile, time, unittest, zipfile
from pathlib import Path
from unittest.mock import patch
from attachments import parse_attachment, attachment_prompt
from desktop_shell import Bridge
from credential_store import InMemoryCredentialStore

def enc(data):return base64.b64encode(data).decode('ascii')

class AttachmentTests(unittest.TestCase):
    def test_text_and_bounds(self):
        a=parse_attachment("note.txt",enc("内容".encode()))
        self.assertEqual(a["text"],"内容")
        b=parse_attachment("big.md",enc(b"x"*13000))
        self.assertTrue(b["truncated"]);self.assertEqual(len(b["text"]),12000)
        with self.assertRaises(ValueError):attachment_prompt([b,b,b])
        with self.assertRaises(ValueError):parse_attachment("photo.png",enc(b"abc"))
        with self.assertRaises(ValueError):parse_attachment("binary.txt",enc(bytes([97,0,98])))
        with self.assertRaises(ValueError):parse_attachment("note.txt","not base64*")
        with self.assertRaises(ValueError):parse_attachment("note.txt",enc(b"x"*(5*1024*1024+1)))
    def test_docx(self):
        s=io.BytesIO()
        with zipfile.ZipFile(s,"w") as z:z.writestr("word/document.xml",'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Hello DOCX</w:t></w:r></w:p></w:body></w:document>')
        self.assertEqual(parse_attachment("sample.docx",enc(s.getvalue()))["text"],"Hello DOCX")
    def test_pdf(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject,DictionaryObject,NameObject
        w=PdfWriter();page=w.add_blank_page(200,200)
        stream=DecodedStreamObject();stream.set_data(b"BT /F1 12 Tf 10 30 Td (Hello PDF) Tj ET")
        page[NameObject("/Contents")]=w._add_object(stream)
        page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})})})
        s=io.BytesIO();w.write(s);self.assertIn("Hello PDF",parse_attachment("sample.pdf",enc(s.getvalue()))["text"])
    def test_bridge_attachment_scope_and_rejection(self):
        with tempfile.TemporaryDirectory() as d:
            bridge=Bridge(data_dir=Path(d)/"data",credential_backend=InMemoryCredentialStore())
            a=bridge.add_attachment("one","note.txt",enc(b"ONLY_SELECTED_ATTACHMENT"))
            self.assertNotIn("text",a["attachment"])
            id=a["attachment"]["id"]
            cfg={"workspace":d,"mode":"只读规划","base":"https://example.com/v1","model":"fake","key":"fake","remote":True,"attachment_ids":[id]}
            self.assertIn("error",bridge.start_task("summarize",cfg,"two"))
            with patch.object(bridge,"_ask",return_value=False),patch("desktop_shell.agent_run") as run:
                self.assertTrue(bridge.start_task("summarize",cfg,"one")["ok"])
                until=time.monotonic()+5
                while bridge._running and time.monotonic()<until:time.sleep(.03)
                run.assert_not_called()
                self.assertFalse(bridge._running)
            self.assertIn("error",bridge.start_task("summarize",cfg,"one"))
            conv=bridge._history.load("one")
            self.assertNotIn("ONLY_SELECTED_ATTACHMENT",str(conv))
    def test_bridge_approved_attachment_reaches_model_only_once(self):
        with tempfile.TemporaryDirectory() as d:
            bridge=Bridge(data_dir=Path(d)/"data",credential_backend=InMemoryCredentialStore())
            a=bridge.add_attachment("one","note.txt",enc(b"ONLY_SELECTED_ATTACHMENT"))["attachment"]
            cfg={"workspace":d,"mode":"只读规划","base":"https://example.com/v1","model":"fake","key":"fake","remote":True,"attachment_ids":[a["id"]]}
            with patch.object(bridge,"_ask",return_value=True),patch("desktop_shell.agent_run",return_value="result") as run:
                self.assertTrue(bridge.start_task("summarize",cfg,"one")["ok"])
                until=time.monotonic()+5
                while bridge._running and time.monotonic()<until:time.sleep(.03)
                self.assertFalse(bridge._running)
                self.assertIn("ONLY_SELECTED_ATTACHMENT",run.call_args.args[0])
                self.assertNotIn("ONLY_SELECTED_ATTACHMENT",str(bridge._history.load("one")))
                self.assertTrue(bridge._history.load("one")["messages"][-1]["local_only"])


class DirectSendTests(unittest.TestCase):
    def setUp(self):
        from permission_policy import FULL
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.bridge=Bridge(data_dir=Path(temp.name)/"data",credential_backend=InMemoryCredentialStore())
        self.bridge.save_provider(dict(id="demo",kind="custom",name="Demo",base_url="https://example.com/v1",
            credential_mode="windows",selected_model="fake"),"not-a-real-key")
        aid=self.bridge.add_attachment("doc","test.txt",enc(b"LOCAL_FIXTURE"))["attachment"]["id"]
        self.to=dict(mode=FULL,provider="demo",base="https://example.com/v1",workspace=temp.name,
            model="fake",cid="doc",ids=[aid])
        self.opts=dict(workspace=temp.name,mode=FULL,provider_id="demo",model="fake",
            attachment_ids=[aid],attachment_send=self.to)

    def run_task(self,response):
        with patch.object(self.bridge,"_ask",return_value=False) as ask,patch("desktop_shell.agent_run",return_value=response) as run:
            r=self.bridge.start_task("解析这个",self.opts,"doc")
            self.assertTrue(r.get("ok"),r)
            until=time.monotonic()+5
            while self.bridge._running and time.monotonic()<until:time.sleep(.03)
            self.assertFalse(self.bridge._running)
            ask.assert_not_called()
            self.assertIn("LOCAL_FIXTURE",run.call_args.args[0])
            self.assertTrue(run.call_args.args[2].chat_only)
            return next(e for e in self.bridge.poll() if e["kind"]=="done")["state"]

    def test_explicit_send_is_single_use(self):
        self.assertEqual(self.run_task("文档分析结果"),"complete")
        self.assertIn("error",self.bridge.start_task("再来",self.opts,"doc"))
        self.assertNotIn("LOCAL_FIXTURE",str(self.bridge._history.load("doc")))

    def test_changed_scope_cannot_send(self):
        for k in self.to:
            cfg=dict(self.opts,attachment_send={**self.to,k:"changed"})
            self.assertIn("error",self.bridge.start_task("解析这个",cfg,"doc"))
        self.assertIn("error",self.bridge.start_task("解析这个",dict(self.opts,mode="严格确认"),"doc"))

    def test_empty_is_not_complete(self):
        self.assertEqual(self.run_task(" "),"failed")

    def test_incomplete_and_private_blocks(self):
        from agent_engine import final_answer,IncompleteAnswer
        from langchain_core.messages import AIMessage
        self.assertEqual(final_answer(AIMessage(content=[dict(type="reasoning",text="private"),dict(type="text",text="public")])),"public")
        with self.assertRaisesRegex(IncompleteAnswer,"上限"):
            final_answer(AIMessage(content="partial",response_metadata={"finish_reason":"length"}))
        with self.assertRaisesRegex(IncompleteAnswer,"正文"):
            final_answer(AIMessage(content="",additional_kwargs={"reasoning_content":"private"}))

if __name__=="__main__":unittest.main()
