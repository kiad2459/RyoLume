"""Local completion evidence, user denial, collision and recovery."""
import csv
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from core import Tools
from permission_policy import PermissionPolicy, LOW, PLAN, STRICT, WORKSPACE
from tool_plugins import ToolRegistry


class FileTasksTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root=Path(self.directory.name).resolve()
        self.reviews=[]
        self.allow=True
        self.items=[]
        self.steps=[]
        self.made=0
        self.tools=self.executor()

    def executor(self,mode=WORKSPACE):
        def approve(title,detail):
            self.reviews.append((title,detail))
            return self.allow
        t=Tools(self.root,approve,self.steps.append,permission=PermissionPolicy(mode))
        t.user_text="请整理文件、读取文档，生成一个 Word 文件和 Excel 表格"
        t.access_guard=lambda action:True
        t.receipt=self.items.append
        t.evidence=self.steps.append
        return t

    def create(self,path,**kwargs):
        return self.tools.act(dict(action="create_document",path=path,**kwargs))

    def test_openable_docx_title_text_table_and_readback(self):
        from docx import Document
        from task_files import load_receipt
        res=self.create("report.docx",title="四月",paragraphs=["准确内容","第二段"],rows=[["项目","结果"],["订单",37]])
        self.assertIn("SHA-256",res)
        doc=Document(self.root/"report.docx")
        self.assertEqual(doc.paragraphs[0].text,"四月")
        self.assertEqual(doc.tables[0].cell(1,1).text,"37")
        self.assertIn("准确内容",load_receipt(self.root,self.items[-1])[1])
        self.assertFalse(self.reviews)
        content=self.tools.act(dict(action="read_document",path="report.docx",start=2,end=2))
        self.assertIn("准确内容",content)
        self.assertNotIn("第二段",content)

    def test_real_xlsx_and_formula_text(self):
        from openpyxl import load_workbook
        rows=[["label","count"],["=1+2",3],["下一行",4.5]]
        self.assertIn("SHA-256", self.create("订单.xlsx",rows=rows))
        w=load_workbook(self.root/"订单.xlsx")
        self.assertEqual(w.active["A2"].data_type,"s")
        self.assertEqual(w.active["A2"].value,"=1+2")
        self.assertEqual(w.active["B3"].value,4.5)
        w.close()

    def test_workbook_preview_is_bounded_and_exact(self):
        from document_output import workbook_preview
        rows=[["标题","数值"],["<script>text</script>",158]]+[["项目",i] for i in range(100)]
        self.create("preview.xlsx",title="测试",rows=rows)
        preview=workbook_preview((self.root/"preview.xlsx").read_bytes())
        self.assertEqual(preview["sheet"],"测试")
        self.assertEqual(preview["rows"][1],["<script>text</script>","158"])
        self.assertEqual(len(preview["rows"]),100)
        self.assertTrue(preview["clipped"])
        self.assertTrue(workbook_preview((self.root/"preview.xlsx").read_bytes(),max_chars=5)["clipped"])

    def test_csv_neutralizes_spreadsheet_actions(self):
        self.create("data.csv",rows=[["name","amount"],["\t=1+1",-10]])
        raw=(self.root/"data.csv").read_text("utf-8-sig")
        self.assertEqual(list(csv.reader(io.StringIO(raw)))[1],["'\t=1+1","-10"])

    def test_text_receipts_are_inert_and_survive_local_history(self):
        from task_files import load_receipt
        from history_store import _clean_message
        self.tools.act(dict(action="write_file",path="folder/main.py",content="print(42)"))
        receipt,=_clean_message(dict(kind="agent",value="done",files=self.items))["files"]
        self.assertEqual((receipt["kind"],receipt["path"]),("text","folder/main.py"))
        self.assertEqual(load_receipt(self.root,receipt)[1],"print(42)")
        for op in ("open","save"):
            with self.assertRaises(ValueError):load_receipt(self.root,receipt,op)
        self.tools.act(dict(action="write_file",path="folder/note.md",content="# Text"))
        self.assertEqual(load_receipt(self.root,self.items[-1],"save")[2],b"# Text")
        self.tools.private_value=lambda text:"sensitive-value" in text
        self.tools.act(dict(action="write_file",path="unlisted.txt",content="sensitive-value"))
        self.assertEqual(len(self.items),2)
        (self.root/"folder/alias.py").hardlink_to(self.root/"folder/main.py")
        with self.assertRaises((ValueError,OSError)):load_receipt(self.root,receipt,"folder")

    def test_file_contract_needs_the_requested_format_still_present(self):
        from task_intent import delivered
        self.tools.act(dict(action="write_file",path="helper.py",content="print(1)"))
        task="把原文.docx 导出为 Excel 表格"
        self.assertFalse(delivered(task,self.root,self.items))
        self.create("result.xlsx",rows=[["a"],["b"]])
        self.assertTrue(delivered(task,self.root,self.items))
        self.assertFalse(delivered("制作 Word 文档和 Excel 表格",self.root,self.items))
        self.assertFalse(delivered(task,self.root,[dict(self.items[-1],kind="moved")]))
        (self.root/"result.xlsx").write_bytes(b"changed")
        self.assertFalse(delivered(task,self.root,self.items))

    def test_a_generated_file_subsequently_moved_has_one_current_result(self):
        from task_files import record_receipt,load_receipt
        from task_intent import delivered
        self.tools.receipt=lambda item:record_receipt(self.items,item)
        self.create("result.xlsx",rows=[["a"],["b"]])
        self.tools.act(dict(action="organize_files",moves=[dict(source="result.xlsx",destination="out/result.xlsx")]))
        current,=self.items
        self.assertEqual(current["path"],"out/result.xlsx")
        self.assertTrue(delivered("导出为 Excel 表格",self.root,self.items))
        self.assertIn("b",load_receipt(self.root,current)[1])

    def test_move_receipts_are_only_for_location_after_commit(self):
        from history_store import _clean_message
        from task_files import load_receipt
        self.tools.act(self.moves())
        files=_clean_message(dict(kind="agent",value="done",files=self.items))["files"]
        self.assertEqual(len(files),2)
        for file in files:
            self.assertNotIn("source",file)
            self.assertEqual(file["kind"],"moved")
            self.assertEqual(load_receipt(self.root,file,"folder")[0].parent,self.root/"notes")
            for op in ("preview","save","open"):
                with self.assertRaises(ValueError):load_receipt(self.root,file,op)

    def test_no_overwrite_or_late_open(self):
        from task_files import load_receipt
        self.create("note.txt",paragraphs=["clean"])
        target=self.root/"note.txt"
        target.write_text("changed")
        with self.assertRaisesRegex(ValueError,"变化|changed"):
            load_receipt(self.root,self.items[0])
        with self.assertRaises((ValueError,FileExistsError)):
            self.create("note.txt",paragraphs=["other"])
        self.assertEqual(target.read_text(),"changed")

    def test_destination_tampering_during_review(self):
        self.tools=self.executor(STRICT)
        def race(*args):
            (self.root/"occupied.docx").write_bytes(b"existing")
            return True
        self.tools.approve=race
        with self.assertRaises((ValueError,FileExistsError)):
            self.create("occupied.docx",paragraphs=["replacement"])
        self.assertEqual((self.root/"occupied.docx").read_bytes(),b"existing")
        self.assertFalse(self.items)

    def test_scopes_and_denial_cannot_be_retried(self):
        self.tools=self.executor(PLAN)
        self.assertIn("只读",self.create("a.docx",paragraphs=["write"]))
        self.assertFalse(self.reviews)
        self.tools=self.executor(STRICT)
        self.allow=False
        self.assertIn("拒绝",self.create("a.docx",paragraphs=["write"]))
        self.assertIn("拒绝",self.create("other.docx",paragraphs=["another"]))
        self.assertEqual(len(self.reviews),1)
        self.assertFalse(list(self.root.iterdir()))
        for name in ["../escape.txt","bad.exe",".env","sub/CON.txt","a.txt:stream","credentials.json","bad \u202e.csv","x.pdf"]:
            with self.subTest(name=name),self.assertRaises((OSError,ValueError)):
                self.executor().act(dict(action="create_document",path=name,paragraphs=["x"]))

    def test_revoke_stops_before_publication(self):
        t=self.executor(STRICT)
        cancelled=[]
        t.stopped=lambda:bool(cancelled)
        t.approve=lambda *_:not cancelled.append(1)
        result=t.act(dict(action="create_document",path="late.txt",paragraphs=["sample"]))
        self.assertIn("停止",result)
        self.assertFalse((self.root/"late.txt").exists())

    def test_delivery_requires_files_even_when_the_model_claims_success(self):
        from task_intent import requires_file
        self.assertTrue(requires_file("整理成 Excel 表格，列出每项费用。"))
        self.assertTrue(requires_file("导出为 data.xlsx"))
        self.assertFalse(requires_file("如何生成 Excel 表格？"))
        self.assertFalse(requires_file("请分析 Excel 表格，不要写入文件"))

    def test_tools_follow_user_intent_only(self):
        t=self.executor()
        t.user_text="请问今天是什么节日"
        registry=ToolRegistry(t,self.steps.append,lambda:False)
        names={x.name for x in registry.build()}
        self.assertFalse(names & {"create_document","organize_files"})
        registry=ToolRegistry(self.tools,self.steps.append,lambda:False)
        self.assertTrue({"create_document","organize_files","read_document"}<={x.name for x in registry.build()})

    def moves(self):
        for name in ("a.txt","b.txt"):(self.root/name).write_text(name)
        return dict(action="organize_files",moves=[{"source":s,"destination":"notes/"+s} for s in ("a.txt","b.txt")])

    def test_group_preflight_collision_and_rollback(self):
        from task_files import move_once
        job=self.moves()
        folder=self.root/"notes"
        folder.mkdir()
        (folder/"b.txt").write_text("existing")
        with self.assertRaises((OSError,ValueError)):self.tools.act(job)
        self.assertTrue((self.root/"a.txt").is_file())
        (folder/"b.txt").unlink()
        def fail_second(src,dst):
            if src==self.root/"b.txt":raise OSError("retry manually")
            return move_once(src,dst)
        with patch("task_files.move_once",side_effect=fail_second),self.assertRaises(OSError):
            self.tools.act(job)
        self.assertEqual((self.root/"a.txt").read_text(),"a.txt")
        self.assertFalse(list(folder.iterdir()))
        self.assertFalse(self.items)

    def test_verify_moves_one_scoped_review(self):
        result=self.tools.act(self.moves())
        self.assertIn("2",result)
        self.assertEqual(len(self.reviews),1)
        for name in ("a.txt","b.txt"):
            self.assertFalse((self.root/name).exists())
            self.assertEqual((self.root/"notes"/name).read_text(),name)

    def test_hardlinks_and_secret_paths_fail_closed(self):
        f=self.root/"hello.txt";f.write_text("test")
        (self.root/"copy.txt").hardlink_to(f)
        for p in ("hello.txt","copy.txt",".ssh/id_rsa","../home","../token","secret.txt"):
            with self.subTest(p=p),self.assertRaises((OSError,ValueError)):
                self.tools.act(dict(action="read_document",path=p))

    def test_result_bridge_requires_scoped_known_receipt_and_native_destination(self):
        from desktop_shell import Bridge
        from credential_store import InMemoryCredentialStore
        from unittest.mock import Mock
        from platform_adapter import HOST
        self.create("note.txt",paragraphs=["verified"])
        bridge=Bridge(self.root/"profile",credential_backend=InMemoryCredentialStore())
        bridge.add_workspace(self.root)
        bridge._history.ensure("a",str(self.root))
        bridge._history.ensure("b",str(self.root))
        bridge._history.add_message("a","agent","done",files=self.items)
        rid=self.items[0]["id"]
        self.assertIn("error",bridge.result_file("b",rid,"preview"))
        self.assertIn("error",bridge.result_file("a","note.txt","open"))
        self.assertIn("verified",bridge.result_file("a",rid,"preview")["text"])
        bridge._window=Mock()
        bridge._window.create_file_dialog.return_value=str(self.root/"copy.exe")
        self.assertIn("error",bridge.result_file("a",rid,"save"))
        bridge._window.create_file_dialog.return_value=str(self.root/"copy.txt")
        saved=bridge.result_file("a",rid,"save")
        self.assertTrue(saved["ok"])
        self.assertEqual(saved["saved_location"]["path"],str(self.root/"copy.txt"))
        self.assertEqual((self.root/"copy.txt").read_bytes(),(self.root/"note.txt").read_bytes())
        with patch.object(HOST,"open_local") as folder_open:
            self.assertTrue(bridge.result_file("a",rid,"folder")["ok"])
            self.assertTrue(bridge.open_saved_location(saved["saved_location"]["id"])["ok"])
            self.assertEqual(folder_open.call_count,2)
            self.assertEqual(folder_open.call_args.args[0],self.root)
            self.assertIn("error",bridge.open_saved_location("not-receipt"))
        self.assertIn("error",bridge.result_file("a",rid,"save"))
        with patch.object(HOST,"open_local") as op:
            self.assertTrue(bridge.result_file("a",rid,"open")["ok"])
            (self.root/"note.txt").write_text("new")
            self.assertIn("error",bridge.result_file("a",rid,"open"))
            op.assert_called_once()
        self.assertTrue(bridge.delete_conversation("a")["deleted"])
        self.assertIn("error",bridge.result_file("a",rid,"preview"))
        self.assertTrue((self.root/"copy.txt").exists())

    def test_generic_text_write_cannot_follow_link_or_spoof_office_output(self):
        t=self.executor()
        target=self.root/"initial.txt"
        target.write_text("outside")
        (self.root/"alias.txt").hardlink_to(target)
        for name in ("alias.txt","wrong.xlsx","wrong.docx"):
            with self.assertRaises((ValueError,PermissionError)):
                t.act(dict(action="write_file",path=name,content="not an Office document"))
        self.assertEqual(target.read_text(),"outside")
        self.assertFalse((self.root/"wrong.xlsx").exists())

    def test_denial_blocks_fallback_into_command_or_generic_write(self):
        t=self.executor(STRICT)
        self.allow=False
        t.act(dict(action="create_document",path="a.docx",paragraphs=["x"]))
        r=ToolRegistry(t,self.steps.append,lambda:False)
        self.assertIn("拒绝",r.execute(dict(action="write_file",path="a.txt",content="x")))
        self.assertIn("拒绝",r.execute(dict(action="run_command",command="Get-Location")))
        self.assertEqual(len(self.reviews),1)

    def test_policy_denial_precedes_any_transfer_request(self):
        t=self.executor(PLAN)
        calls=[]
        t.remote_guard=lambda a:calls.append(a)
        r=ToolRegistry(t,self.steps.append,lambda:False)
        self.assertIn("只读",r.execute(dict(action="create_document",path="a.docx",paragraphs=["x"])))
        self.assertFalse(calls)
