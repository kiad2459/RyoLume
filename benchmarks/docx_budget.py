"""Reproducible offline DOCX probe. No profile, real credentials or network provider.

Run from repo root with python -B -m benchmarks.docx_budget. The loopback
responder carries compact receipts, not an assessment of model quality or billing.
"""
import base64
import hashlib
import io
import json
import re
import sys
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from test_desktop_v02 import HttpFixture, chat_payload, json_http

MODEL = "document-fixture"
GOAL = "总结 Word，保留各章关键事实和表格结论。"
BODY = {"zh": "本章记录各地河流水位以及桥梁巡检结果。下游完成监测，复查数据见附表。",
        "en": "The river survey covered all stations. The final readings appear in the table. ",
        "mixed": "复测项目 Trial 042 的 score=0.87，详见附表。Data verified on site. "}


def sample(size, language="zh"):
    """A real OPC document with tagged headings, paragraphs and two-cell rows."""
    def paragraph(text, heading=False):
        style = '<w:pPr><w:pStyle w:val="Heading1"/></w:pPr>' if heading else ""
        return f'<w:p>{style}<w:r><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'

    parts = []
    expected = []
    for i in range((size+199)//200):
        kind = "H" if i % 10 == 0 else "T" if i % 10 == 9 else "P"
        text = (BODY[language]*10)[:min(200, size-i*200)]
        start = f"LG{kind}{i:05d}"
        end = f"END{i:05d}"
        value = start + text + end
        if kind == "T":
            parts.append("<w:tbl><w:tr><w:tc>"+paragraph(start)+"</w:tc><w:tc>"+
                         paragraph(text+end)+"</w:tc></w:tr></w:tbl>")
            value = start+"\t"+text+end
        else:
            parts.append(paragraph(value, kind == "H"))
        expected.append(value)
    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           '<w:body>'+''.join(parts)+'</w:body></w:document>')
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr(ZipInfo("[Content_Types].xml"), '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr(ZipInfo("_rels/.rels"), '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr(ZipInfo("word/document.xml"), xml.encode())
    return buf.getvalue(), expected


def receipts(content):
    ids = set()
    for start, end in re.findall(r"ROWS\[(\d+)-(\d+)\]", content):
        ids.update(range(int(start), int(end)+1))
    return ids


def respond(method, path, body, number):
    if method != "POST":
        return json_http({}, 404)
    content = "\n".join(m["content"] for m in body["messages"] if m["role"]=="user")
    ids = receipts(content)
    ids.update(int(i) for i in re.findall(r"LG[HTP](\d{5})", content))
    ranges = []
    for i in sorted(ids):
        if ranges and ranges[-1][1] == i-1:
            ranges[-1][1] = i
        else:
            ranges.append([i, i])
    reply = "监测汇总 " + " ".join(f"ROWS[{a}-{b}]" for a,b in ranges)
    if content.startswith(("EVIDENCE_PART","EVIDENCE_MERGE")):
        reply=json.dumps({"summary":reply,"facts":["river survey"],"entities":["stations"],"open_questions":[]},ensure_ascii=False)
    payload = chat_payload(reply)
    payload.pop("usage", None)
    return json_http(payload)


def wait(b, timeout=40):
    events = []
    end = time.monotonic()+timeout
    while time.monotonic() < end:
        events.extend(b.poll())
        if any(evt["kind"] == "done" for evt in events):
            return events
        time.sleep(.005)
    b.stop()
    raise TimeoutError("DOCX flow stalled")


def setup(root, url, capacity):
    ws = root/"workspace"
    ws.mkdir()
    b = Bridge(root/"profile", credential_backend=InMemoryCredentialStore(), seed_bundle=False)
    assert b.add_workspace(str(ws)).get("ok")
    result = b.save_provider({"id":"fixture","kind":"custom","name":"Local fixture",
        "base_url":url+"/v1","credential_mode":"none","request_timeout":10,
        "rate_limit_retries":1, "rate_limit_max_wait":1})
    assert result.get("ok"), result.get("error")
    assert b.select_provider("fixture", MODEL).get("ok")
    b._config["providers"][0]["models"] = [MODEL]
    b._config["providers"][0]["model_metadata"] = {MODEL:{"context_length":capacity}} if capacity else {}
    cid = b.create_conversation(str(ws))["conversation"]["id"]
    assert b.provider_capabilities("fixture", MODEL)["capabilities"]["context_length"] == capacity
    return b, cid, {"workspace":str(ws), "mode":"严格确认", "provider_id":"fixture",
                    "model":MODEL,"use_mcp":False}


def attach(b, cid, opts, data, first=1, last=None):
    result = b.add_attachment(cid, "survey.docx", base64.b64encode(data).decode("ascii"))
    assert "attachment" in result, result
    item = result["attachment"]
    selected = b.select_attachment_range(cid, item["id"], first, last or item["count"])["attachment"]
    ids = [selected["id"]]
    scope = dict(cid=cid, workspace=opts["workspace"], mode=opts["mode"], ids=ids,
                 provider=opts["provider_id"], base=b._config["providers"][0]["base_url"], model=MODEL)
    return dict(opts, attachment_ids=ids, attachment_send=scope)


def case(size, capacity, language="zh"):
    server = HttpFixture(respond)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            b,cid,opts = setup(Path(tmp), server.url, capacity)
            data, expected = sample(size, language)
            start = time.perf_counter()
            args = attach(b,cid,opts,data)
            result = b.start_task(GOAL,args,cid)
            events = wait(b) if result.get("ok") else []
            ms = round(1000*(time.perf_counter()-start),2)
            state = next((e["state"] for e in events if e["kind"]=="done"), "not_started")
            reply = next((e["value"] for e in events if e["kind"]=="reply"), "")
            info = b.recovery_info(cid,opts)
            inputs = [m["content"] for req in server.requests for m in req["body"]["messages"] if m["role"]=="user"]
            actual = "\n".join(inputs).replace("\\t", "\t")
            counts = [actual.count(row) for row in expected]
            covered = sum(n>0 for n in counts)
            final = receipts(reply) == set(range(len(expected)))
            metric=next((e["value"] for e in events if e["kind"]=="metrics"),{})
            return dict(body_chars=size, language=language, capacity=capacity, sha256=hashlib.sha256(data).hexdigest(),
                        doc=metric.get("document"),estimated_tokens=metric.get("budget",{}).get("estimated_tokens"),
                        calls=len(server.requests), elapsed_ms=ms, state=state, rows=len(counts), covered=covered,
                        repeated_rows=sum(max(0,n-1) for n in counts), final_receipts=final,
                        success=state=="complete" and final and covered==len(counts),
                        error=result.get("error",""), recovery=info, actual_tokens=None)
    finally:
        server.close()


if __name__ == "__main__":
    for args in [(1000,128000), (20000,128000), (80000,1000000), (80000,4096), (20000,None),
                 (20000,128000,"en"), (20000,128000,"mixed")]:
        print(json.dumps(case(*args), ensure_ascii=False), flush=True)
