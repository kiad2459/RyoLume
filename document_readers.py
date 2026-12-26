"""Narrow input formats. No formulas, macros, external links or embedded objects run."""
from __future__ import annotations

import base64
from io import BytesIO
from pathlib import PurePosixPath
import re
from zipfile import BadZipFile, ZipFile

PICTURES = {".png":"PNG", ".jpeg":"JPEG", ".jpg":"JPEG", ".webp":"WEBP"}
MAX_RASTER_PIXELS = 12_000_000
MAX_PICTURE = 8 * 1024 * 1024
MAX_OFFICE_XML = 12 * 1024 * 1024
MAX_OFFICE_TOTAL = 32 * 1024 * 1024
MAX_SHEET_CELLS = 120_000


def check(stopped):
    if stopped and stopped():
        raise ValueError("已取消读取 / Reading cancelled")


def image_input(suffix, data, stopped=None):
    """Send only a decoded, oriented frame without EXIF, GPS or other metadata."""
    from PIL import Image, ImageOps, UnidentifiedImageError
    check(stopped)
    try:
        with Image.open(BytesIO(data), formats=[PICTURES[suffix]]) as im:
            if im.format != PICTURES[suffix] or im.width * im.height > MAX_RASTER_PIXELS:
                raise ValueError("图片格式不匹配或像素过多 / Up to 12 megapixels")
            if getattr(im, "n_frames", 1) != 1:
                raise ValueError("请先选择一帧静态图片 / Choose a single frame")
            im.load()
            check(stopped)
            view = ImageOps.exif_transpose(im)
            pixels = view.convert("RGBA" if "A" in view.getbands() or "transparency" in view.info else "RGB")
            pixels.info.clear()
            output = BytesIO()
            pixels.save(output,format="PNG",compress_level=4)
            if output.tell() > MAX_PICTURE:
                raise ValueError("图片无损转换后超过 8 MiB，请先裁剪 / Crop the image before sending")
            check(stopped)
            return {"width":pixels.width, "height":pixels.height, "_png":output.getvalue()}
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("图片格式与扩展名不符或文件损坏 / Invalid image") from exc


def image_message(prompt, images):
    if not images:
        return prompt
    content = [{"type":"text", "text":prompt}]
    for png in images:
        url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        content.append({"type":"image_url","image_url":{"url":url}})
    return content


def _parts(z, stopped):
    seen = set()
    total = 0
    if len(z.infolist()) > 2048:
        raise ValueError("Office 文档部件过多 / Too many Office parts")
    for entry in z.infolist():
        check(stopped)
        name = entry.filename
        p = PurePosixPath(name)
        if (p.is_absolute() or ".." in p.parts or "\\" in name or name.lower() in seen
                or entry.flag_bits & 1 or name.lower().endswith("vbaproject.bin")):
            raise ValueError("拒绝重复、加密或含宏的 Office 部件 / Unsafe Office part")
        seen.add(name.lower())
        if name.lower().endswith((".xml",".rels")):
            total += entry.file_size
            if entry.file_size > MAX_OFFICE_XML or total > MAX_OFFICE_TOTAL:
                raise ValueError("Office XML 超出解析上限 / Split this document")


def _xml(z, name):
    from defusedxml.ElementTree import fromstring
    raw = z.read(name)
    return fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)


def _word(z, stopped, index=None):
    """Stream the main part. Retain only an open paragraph or table row.

    Coordinates refer to the same visible line selection as the attachment
    picker. Word pagination depends on the layout engine, so never invent pages.
    """
    from defusedxml.ElementTree import iterparse
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    specials = {w+"tab":"\t", w+"br":"\n", w+"cr":"\n"}
    ignore = {w+k for k in ("del","moveFrom","instrText","object","drawing","pict")}
    notes = set()
    if index is not None:
        index.update(headings=[], rows=[], breaks=[])
        if any(re.fullmatch(r"word/(?:header|footer)\d*\.xml",n) for n in z.namelist()):
            notes.add("headers_footers")
        if any(n in z.namelist() for n in ("word/footnotes.xml","word/endnotes.xml","word/comments.xml")):
            notes.add("notes_comments")

    def inner(node):
        if node.tag in ignore:return ""
        if node.tag==w+"r" and node.find(w+"rPr/"+w+"vanish") is not None:return ""
        if node.tag==w+"t":return node.text or ""
        if node.tag in specials:return specials[node.tag]
        return "".join(inner(kid) for kid in node)

    def cell(node):
        if node.tag in ignore:return
        if node.tag==w+"p":yield inner(node)
        else:
            for child in node:yield from cell(child)

    def heading(node):
        level=node.find(w+"pPr/"+w+"outlineLvl")
        if level is not None and level.get(w+"val","") in tuple("012345678"):
            return int(level.get(w+"val"))+1
        style=node.find(w+"pPr/"+w+"pStyle")
        if style is not None:
            match=re.fullmatch(r"(?:Heading|标题)\s*([1-9])",style.get(w+"val",""),re.I)
            if match:return int(match[1])
        return 0

    stack=[]
    block=None
    skip=None
    line=1
    table=row_no=0
    with z.open("word/document.xml") as doc:
        for event,node in iterparse(doc,events=("start","end"),forbid_dtd=True,forbid_entities=True,forbid_external=True):
            check(stopped)
            tag=node.tag
            if event=="start":
                stack.append(node)
                if tag in (w+"drawing",w+"pict",w+"object",w+"altChunk"):notes.add("embedded")
                if skip is not None:continue
                if block is None:
                    if tag in ignore:skip=node
                    elif tag in (w+"p",w+"tr"):block=node
                    elif tag==w+"tbl":table+=1;row_no=0
                elif tag==w+"tbl":notes.add("nested_table")
                continue
            stack.pop()
            if node is block:
                if tag==w+"tr":
                    row_no+=1
                    cells=[" ".join(cell(c)) for c in node if c.tag==w+"tc"]
                    text="\t".join(cells)
                    if index is not None:
                        index["rows"].append([line,table,row_no,[len(c) for c in cells]])
                else:
                    text=inner(node)
                    if index is not None and (level:=heading(node)):
                        index["headings"].append([line,level])
                n=text.count("\n")
                if index is not None and n:index["breaks"].append([line,n])
                line+=1+n
                block=None
                yield text
            if node is skip:skip=None
            if block is None:
                if stack:stack[-1].remove(node)
                node.clear()
    if index is not None:index["notes"]=sorted(notes)


def _cells(z, stopped):
    from posixpath import normpath
    def column_index_from_string(label):
        n=0
        for ch in label:n=n*26+ord(ch)-64
        if not 1<=n<=16384:raise ValueError("Invalid column")
        return n
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rel_id = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    book = _xml(z,"xl/workbook.xml")
    links = {}
    for entry in _xml(z, "xl/_rels/workbook.xml.rels"):
        if entry.get("TargetMode","Internal")!="Internal" or not entry.get("Type","").endswith("/worksheet"):
            continue
        target = normpath("xl/"+entry.get("Target","")) if not entry.get("Target","").startswith("/") else entry.get("Target")[1:]
        if re.fullmatch(r"xl/worksheets/[a-zA-Z0-9_-]+\.xml",target):
            links[entry.get("Id")]=target
    def plain(node):
        return "".join(t.text or "" for t in node.iter(ns+"t"))
    strings = []
    if "xl/sharedStrings.xml" in z.namelist():
        strings=[plain(s) for s in _xml(z,"xl/sharedStrings.xml") if s.tag==ns+"si"]
    cells = 0
    for sheet in book.iter(ns+"sheet"):
        if sheet.get("state","visible")!="visible":
            continue
        check(stopped)
        name=sheet.get("name","")
        target=links.get(sheet.get(rel_id))
        if target is None:
            raise ValueError("工作表引用无效 / Invalid worksheet reference")
        worksheet=_xml(z,target)
        hidden = set()
        for col in worksheet.iter(ns+"col"):
            if col.get("hidden") in ("1","true"):
                lo,hi=int(col.get("min")),int(col.get("max"))
                if not 1<=lo<=hi<=16384 or hi-lo>MAX_SHEET_CELLS:
                    raise ValueError("Invalid hidden column index")
                cells+=hi-lo+1
                if cells>MAX_SHEET_CELLS:
                    raise ValueError("工作簿过大 / Too many cells")
                hidden.update(range(lo,hi+1))
        for row in worksheet.iter(ns+"row"):
            check(stopped)
            if row.get("hidden") in ("1","true"):
                continue
            result=[]
            row_id=int(row.get("r"))
            result_size=0
            for cell in row.iter(ns+"c"):
                cells+=1
                if cells>MAX_SHEET_CELLS:
                    raise ValueError("工作簿过大 / Too many cells")
                ref=re.fullmatch(r"([A-Z]{1,3})([0-9]+)",cell.get("r",""))
                if not ref or int(ref[2])!=row_id:
                    raise ValueError("单元格位置无效 / Invalid cell reference")
                if column_index_from_string(ref[1]) in hidden:
                    continue
                typ=cell.get("t","n")
                val=cell.findtext(ns+"v") or ""
                formula=cell.find(ns+"f")
                if typ=="s":
                    if not val.isdecimal() or int(val)>=len(strings):
                        raise ValueError("工作簿文本引用无效 / Invalid string reference")
                    val=strings[int(val)]
                elif typ=="inlineStr":
                    val=plain(cell)
                elif typ=="b":
                    val="TRUE" if val=="1" else "FALSE"
                if formula is not None:
                    val="="+(formula.text or "[shared]")+((" [cached: "+val+"]") if val else "")
                if val!="":
                    result_size+=len(val)
                    if result_size>512_000:raise ValueError("行过长 / Row too long")
                    result.append(ref[1]+"="+val.replace("\r","\\r").replace("\n","\\n").replace("\t","\\t"))
            if result:
                yield name+"!"+str(row_id)+"\t"+"\t".join(result)


def office_text(suffix, data, limit, stopped=None, *, index=None):
    from xml.etree.ElementTree import ParseError
    from defusedxml.common import DefusedXmlException
    try:
        with ZipFile(BytesIO(data)) as z:
            _parts(z,stopped)
            rows=[]
            length=0
            reader=_cells(z,stopped) if suffix==".xlsx" else _word(z,stopped,index)
            for row in reader:
                length+=len(row)+1
                if length>limit+1:
                    raise ValueError("文档内容过多，请拆分 / Split this document before importing")
                rows.append(row)
            return "\n".join(rows)
    except (BadZipFile,DefusedXmlException,ParseError,KeyError,TypeError,RecursionError,RuntimeError) as exc:
        raise ValueError("不支持的 Office 文档、外部引用或 XML / Invalid Office document") from exc
