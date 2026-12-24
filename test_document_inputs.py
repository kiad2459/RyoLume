"""Real OOXML and image fixtures. No external requests or service keys."""
import base64
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zipfile

from attachments import parse_attachment, selected_prompt, with_range
from config_store import _meta
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from model_capabilities import capabilities_for
from permission_policy import STRICT


def encoded(value):
    return base64.b64encode(value).decode("ascii")


def picture():
    from PIL import Image, PngImagePlugin
    stream=io.BytesIO()
    info=PngImagePlugin.PngInfo()
    info.add_text("comment", "PRIVATE_METADATA_TEST")
    Image.new("RGB",(64,24),"#6B5BA8").save(stream,format="PNG",pnginfo=info)
    return stream.getvalue()


def workbook():
    from openpyxl import Workbook
    stream=io.BytesIO()
    w=Workbook()
    s=w.active
    s.title="计划"
    s.append(["城市","金额"])
    s.append(["上海",15])
    s.append(["北京",27])
    s["B4"]="=SUM(B2:B3)"
    s["D6"]="终点"
    w.create_sheet("第二张")["A1"]="END_OK"
    secret=w.create_sheet("内部")
    secret.sheet_state="hidden"
    secret["A1"]="HIDDEN_RESULT"
    s.row_dimensions[3].hidden=True
    s.column_dimensions["E"].hidden=True
    s["E4"]="HIDDEN_COLUMN"
    w.save(stream)
    return stream.getvalue()


class FileExtraction(unittest.TestCase):
    def test_xlsx_origin_hidden_rows_columns_and_no_formula_execution(self):
        a=parse_attachment("q.xlsx",encoded(workbook()),complete=True)
        self.assertEqual(a["unit"],"row")
        self.assertIn("计划!2",a["text"])
        self.assertIn("B=15",a["text"])
        self.assertIn("第二张!1",a["text"])
        self.assertIn("=SUM(B2:B3)",a["text"])
        self.assertNotIn("HIDDEN",a["text"])
        self.assertNotIn("北京",a["text"])
        self.assertIn("D=终点",a["text"])
        q=selected_prompt([with_range(a,2,2)],None)
        self.assertNotIn("END_OK",q)
        self.assertIn("上海",q)

    def test_no_external_xml_or_mislabeled_binary(self):
        for name in ("x.docx","y.xlsx"):
            b=io.BytesIO()
            with zipfile.ZipFile(b,"w") as z:
                z.writestr("word/document.xml" if name.endswith("docx") else "xl/workbook.xml",
                           '<!DOCTYPE a [<!ENTITY input "do not read">]><a>&input;</a>')
            with self.assertRaises(ValueError):parse_attachment(name,encoded(b.getvalue()))
        with self.assertRaises(ValueError):parse_attachment("oops.jpg",encoded(picture()))

    def test_reader_stops_and_never_caches_aborted_values(self):
        from attachments import ParseCache
        cache=ParseCache()
        with self.assertRaisesRegex(ValueError,"取消"):
            parse_attachment("q.xlsx",encoded(workbook()),cache=cache,stopped=lambda:True)
        self.assertFalse(cache.rows)

    def test_oversize_pdf_and_text_keep_explicit_selected_range(self):
        # Unbounded single lines are not silently cropped, even for a local provider.
        a=parse_attachment("a.md",encoded(("aa\n"*140000+"FINAL").encode()),complete=True)
        self.assertEqual(a["count"],140001)
        self.assertIn("FINAL",selected_prompt([with_range(a,140001,140001)],None))
        with self.assertRaises(ValueError):selected_prompt([a],None)

    def test_metadata_whitelist_and_explicit_negative_capability(self):
        meta=_meta({"input_modalities":["text","image","unknown"],"key":"private","context_length":True,
                    "capabilities":{"other":"value"},"max_output_tokens":6543})
        self.assertEqual(meta["input_modalities"],["text","image"])
        self.assertNotIn("key",meta)
        self.assertNotIn("context_length",meta)
        self.assertEqual(meta["max_output_tokens"],6543)
        self.assertTrue(capabilities_for("custom","vision",meta,"https://example.org")["vision"]["supported"])
        self.assertFalse(capabilities_for("deepseek","deepseek-flash",{},"https://example.org")["vision"]["supported"])
        self.assertTrue(capabilities_for("deepseek","deepseek-flash",{},"https://api.deepseek.com")["vision"]["supported"])
        self.assertFalse(capabilities_for("deepseek","deepseek-flash",{"input_modalities":["text"]},"https://api.deepseek.com")["vision"]["supported"])
        self.assertFalse(capabilities_for("custom","bad",{"supported_parameters":None,"effort":{"supported_levels":None}})["reasoning"]["adjustable"])

    def test_explicit_cancellation_drops_late_result(self):
        with tempfile.TemporaryDirectory() as d:
            b=Bridge(data_dir=Path(d)/"data",credential_backend=InMemoryCredentialStore())
            entered=threading.Event(); release=threading.Event()
            def parse(*args,**kwargs):
                entered.set()
                release.wait(4)
                return parse_attachment(*args,**kwargs)
            results=[]
            with patch("attachments.parse_attachment",side_effect=parse):
                worker=threading.Thread(target=lambda:results.append(b.add_attachment("chat","a.txt",encoded(b"fixture"),"read-123")))
                worker.start()
                try:
                    self.assertTrue(entered.wait(2))
                    self.assertFalse(b.cancel_attachment("other","read-123")["ok"])
                    self.assertTrue(b.cancel_attachment("chat","read-123")["ok"])
                finally:
                    release.set()
                    worker.join(4)
            self.assertTrue(results[0]["cancelled"])
            self.assertFalse(b._attachments)

    def test_real_image_wire_scope_and_no_leak(self):
        for vision in (False,True):
            with self.subTest(vision=vision),tempfile.TemporaryDirectory() as d:
                b=Bridge(data_dir=Path(d)/"data",credential_backend=InMemoryCredentialStore())
                b.save_provider(dict(id="local",kind="custom",name="Local",base_url="http://127.0.0.1:3378/v1",
                    selected_model="fixture",models=["fixture"],credential_mode="none"),"")
                p=next(r for r in b._config["providers"] if r["id"]=="local")
                p["model_metadata"]={"fixture":{"input_modalities":["text","image"] if vision else ["text"]}}
                items=[b.add_attachment("scope",key,encoded(picture())) for key in ("one.png","two.png")]
                self.assertNotIn("error",items[0])
                self.assertEqual(items[0]["attachment"]["width"],64)
                self.assertTrue(items[1]["cache_hit"])
                self.assertNotIn("base64",str(items))
                ids=[r["attachment"]["id"] for r in items]
                scope=dict(cid="scope",mode=STRICT,workspace=d,ids=ids,provider="local",base=p["base_url"],model="fixture")
                cfg=dict(workspace=d,provider_id="local",mode=STRICT,model="fixture",attachment_ids=ids,attachment_send=scope)
                with patch("desktop_shell.agent_run",return_value="看到了紫色") as run,patch.object(b,"_ask",return_value=False) as ask:
                    res=b.start_task("请描述图中颜色",cfg,"scope")
                    if not vision:
                        self.assertIn("图片",res["error"])
                        self.assertEqual(len(b._attachments),2)
                        run.assert_not_called()
                        continue
                    self.assertTrue(res.get("ok"),res)
                    until=time.monotonic()+5
                    while b._running and time.monotonic()<until:time.sleep(.01)
                    ask.assert_not_called()
                    wire=run.call_args.args[0]
                    self.assertEqual(len([p for p in wire if p["type"]=="image_url"]),1)
                    url=wire[-1]["image_url"]["url"]
                    self.assertTrue(url.startswith("data:image/png;base64,"))
                    self.assertNotIn(b"PRIVATE_METADATA_TEST",base64.b64decode(url.split(",")[1]))
                    self.assertTrue(run.call_args.args[2].chat_only)
                    self.assertFalse(b._attachments)
                    self.assertNotIn("data:image",json.dumps(b._history.load("scope")))

    def test_bad_cache_statistics_never_overflow(self):
        from task_metrics import parse_provider_usage
        for bad in [dict(prompt_cache_hit_tokens=12),dict(prompt_cache_miss_tokens=11),
                    dict(prompt_cache_hit_tokens=6,prompt_cache_miss_tokens=8)]:
            self.assertFalse(parse_provider_usage(dict(prompt_tokens=10,**bad))["cache_known"])

    def test_stream_and_thinking_options_are_independent(self):
        from model_provider import request_chat
        from core import Endpoint
        import httpx
        rows=[]
        def capture(r):
            rows.append(json.loads(r.read()))
            return httpx.Response(200,json=dict(choices=[dict(message=dict(content="ok"))]))
        endpoint=Endpoint("https://api.deepseek.com","deepseek-flash","dummy",True,kind="deepseek")
        with httpx.Client(transport=httpx.MockTransport(capture)) as client:
            request_chat(endpoint,client,{"reasoning_effort":"none"},"system","hi")
        self.assertNotIn("reasoning_effort",rows[0])
        self.assertEqual(rows[0]["thinking"]["type"],"disabled")
        cap=capabilities_for("custom","remote",dict(supported_parameters=["stream"]))
        self.assertTrue(cap["stream"]["supported"])
        self.assertFalse(cap["stream"]["include_usage"])
