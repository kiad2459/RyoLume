"""Offline document rendering with a second read before publication."""
from __future__ import annotations

import csv
import io
import math
from pathlib import Path
import re
from unicodedata import east_asian_width

from document_readers import office_text

OUTPUT_TYPES = frozenset((".docx", ".xlsx", ".csv", ".txt", ".md"))
MAX_RENDERED = 5 * 1024 * 1024
MAX_CHARACTERS = 180_000


def _number(item):
    return (type(item) is int and abs(item) <= 999_999_999_999_999 or
            type(item) is float and math.isfinite(item) and -1e100 < item < 1e100)


def _text(s, limit):
    if not isinstance(s, str) or len(s)>limit or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]",s):
        raise ValueError("文档含无效文本或超长字段 / Invalid text or field length")
    return s.replace("\r\n","\n").replace("\r","\n")


def validate(title, paragraphs, rows, suffix):
    title = _text(title, 240)
    if not isinstance(paragraphs,list) or len(paragraphs)>2000:
        raise ValueError("Too many paragraphs")
    paragraphs = [_text(p,16000) for p in paragraphs]
    if not isinstance(rows,list) or len(rows)>5000:
        raise ValueError("表格最多 5000 行 / At most 5000 records")
    cleaned=[]
    length = len(title)+sum(map(len,paragraphs))
    for row in rows:
        if (not isinstance(row,list) or not 1<=len(row)<=64 or
                (cleaned and len(row)!=len(cleaned[0])) or len(row)*len(rows)>24000):
            raise ValueError("表格各行列数需一致，最多 64 列、24,000 格 / Check table dimensions")
        cells=[v if _number(v) else _text(v,8192) for v in row]
        if not any(str(v).strip() for v in cells):
            raise ValueError("请移除空白行 / Remove empty records")
        length+=sum(len(str(v)) for v in cells)
        cleaned.append(cells)
    if length>MAX_CHARACTERS:
        raise ValueError("文档过长 / Document too large")
    if suffix in (".csv",".xlsx"):
        if not cleaned or paragraphs:
            raise ValueError("表格需要 rows，首行为列名。请勿另传段落。 / Use rows with column headings")
        if title and suffix==".csv":
            raise ValueError("CSV 请仅提供 rows / CSV takes rows only")
    elif not cleaned and not any(s.strip() for s in paragraphs):
        raise ValueError("没有可写入的正文 / No body")
    if suffix==".docx" and cleaned and (len(cleaned[0])>12 or len(cleaned)*len(cleaned[0])>1500):
        raise ValueError("大型表格请使用 XLSX / Use XLSX for large tables")
    return title,paragraphs,cleaned


def _word(title,paragraphs,rows,stop):
    from docx import Document
    from docx.shared import Pt, Cm, RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    buf=io.BytesIO()
    doc=Document()
    doc.core_properties.author="RyoLume"
    doc.core_properties.last_modified_by="RyoLume"
    doc.core_properties.title=title
    doc.core_properties.comments=""
    section=doc.sections[0]
    section.page_width=Cm(21)
    section.page_height=Cm(29.7)
    section.top_margin=section.bottom_margin=Cm(2.2)
    section.left_margin=section.right_margin=Cm(2.4)
    normal=doc.styles["Normal"]
    normal.font.name="Calibri"
    normal.font.size=Pt(11)
    normal.font.color.rgb=RGBColor.from_string("252431")
    normal.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),"Microsoft YaHei")
    normal.paragraph_format.space_after=Pt(7)
    normal.paragraph_format.line_spacing=1.35
    if title:
        heading=doc.add_heading(title,level=0)
        for run in heading.runs:
            run.font.color.rgb=RGBColor.from_string("6B5BA8")
            run.font.size=Pt(22)
    for p in paragraphs:
        stop()
        doc.add_paragraph(p)
    if rows:
        table=doc.add_table(rows=0,cols=len(rows[0]))
        table.style="Table Grid"
        for i,row in enumerate(rows):
            stop()
            line=table.add_row()
            if i==0:
                line._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
            for cell,value in zip(line.cells,row):
                cell.text=str(value)
                if i==0:
                    color=OxmlElement("w:shd")
                    color.set(qn("w:fill"),"EFECF7")
                    cell._tc.get_or_add_tcPr().append(color)
                    for run in cell.paragraphs[0].runs:run.bold=True
    doc.save(buf)
    expected=([title] if title else [])+paragraphs+["\t".join(map(str,r)) for r in rows]
    if office_text(".docx",buf.getvalue(),1_000_000)!="\n".join(expected):
        raise ValueError("Word 回读不一致 / Word verification failed")
    return buf.getvalue()


def _sheet(title,rows,stop):
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    buf=io.BytesIO()
    wb=Workbook()
    wb.properties.creator="RyoLume"
    wb.properties.title=title
    sheet=wb.active
    sheet.title=(re.sub(r"[\\/?*\[\]:\n\t]", "_",title).strip("' ")[:31] or "Data")
    sheet.freeze_panes="A2"
    sheet.sheet_view.showGridLines=False
    widths=[8]*len(rows[0])
    head=PatternFill("solid",fgColor="6B5BA8")
    tint=PatternFill("solid",fgColor="F3F0FA")
    font=Font(name="Calibri",color="FFFFFF",bold=True,size=11)
    align=Alignment(vertical="center",wrap_text=True)
    for r,row in enumerate(rows,1):
        stop()
        for c,value in enumerate(row,1):
            cell=sheet.cell(r,c,value)
            if isinstance(value,str):cell.data_type="s"
            cell.alignment=align
            if r==1:cell.fill=head;cell.font=font
            elif r%2==0:cell.fill=tint
            width=max((sum(2 if east_asian_width(ch) in "WF" else 1 for ch in line) for line in str(value).splitlines()),default=0)
            widths[c-1]=min(52,max(widths[c-1],width+4))
        sheet.row_dimensions[r].height=25 if r==1 else None
    for i,w in enumerate(widths,1):sheet.column_dimensions[get_column_letter(i)].width=w
    sheet.auto_filter.ref=sheet.dimensions
    wb.save(buf)
    wb.close()
    actual=load_workbook(io.BytesIO(buf.getvalue()),read_only=True,data_only=False,keep_links=False)
    try:
        count=0
        for r,line in enumerate(actual.active.iter_rows()):
            stop()
            count+=1
            if r>=len(rows) or len(line)!=len(rows[r]):
                raise ValueError("Excel dimensions changed")
            for cell,expected in zip(line,rows[r]):
                got=cell.value
                if (cell.data_type=="f" or not (got==expected or (expected=="" and got is None)
                        or (type(expected) is float and _number(got) and math.isclose(got,expected,rel_tol=1e-15)))):
                    raise ValueError("Excel 回读不一致 / Workbook verification failed")
        if count!=len(rows):raise ValueError("Excel row count changed")
    finally:
        actual.close()
    return buf.getvalue()


def _csv(rows):
    # Neutralize text which a spreadsheet could interpret as a formula.
    def value(v):
        if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@","＝","＋","－","＠")):
            return "'"+v
        return str(v)
    cleaned=[[value(v) for v in row] for row in rows]
    buf=io.StringIO(newline="")
    csv.writer(buf,quoting=csv.QUOTE_ALL).writerows(cleaned)
    if list(csv.reader(io.StringIO(buf.getvalue())))!=cleaned:
        raise ValueError("CSV verification failed")
    return buf.getvalue().encode("utf-8-sig")


def workbook_preview(data, max_rows=100, max_chars=24000):
    """Read the verified generated workbook, not guessed or model-provided cells."""
    from openpyxl import load_workbook
    wb=load_workbook(io.BytesIO(data),read_only=True,data_only=False,keep_links=False)
    try:
        sheet=wb.active
        result=[]
        count=0
        clipped=False
        for row in sheet.iter_rows(values_only=True):
            values=["" if v is None else str(v) for v in row]
            units=sum(map(len,values))
            if len(result)>=max_rows or count+units>max_chars:
                clipped=True
                break
            result.append(values)
            count+=units
        return {"sheet":sheet.title,"rows":result,"clipped":clipped}
    finally:
        wb.close()


def render(suffix, title, paragraphs, rows, stop):
    if suffix not in OUTPUT_TYPES:
        raise ValueError("仅支持 DOCX、XLSX、CSV、TXT 和 Markdown")
    title,paragraphs,rows=validate(title,paragraphs,rows,suffix)
    stop()
    if suffix==".docx":
        data=_word(title,paragraphs,rows,stop)
    elif suffix==".xlsx":
        data=_sheet(title,rows,stop)
    elif suffix==".csv":
        data=_csv(rows)
    else:
        contents=([("# " if suffix==".md" else "")+title] if title else [])+paragraphs
        if rows:contents.append("\n".join("\t".join(map(str,row)) for row in rows))
        data=("\n\n".join(contents)+"\n").encode("utf-8")
    if not data or len(data)>MAX_RENDERED:
        raise ValueError("单个生成文件最多 5 MiB / Output too large")
    return data
