"""文件读取、草稿和拖拽页面流程。模型用固定回答代替，不需要 Ollama。"""
import io, os, pathlib, sys, tempfile, zipfile
ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
tmp = tempfile.TemporaryDirectory(); os.environ["COGTRACE_DB"] = os.path.join(tmp.name, "t.db")
import openpyxl
import ingest as I, model, store as S

def bad(name, data):
    try: I.read(name, data)
    except I.Unreadable as e: return str(e)
    raise AssertionError(name)

# 读取：编码、Excel、Word、坏文件
gb = I.read("a.csv", "单号,经过\nA1,先问时间\n".encode("gb18030"))
assert gb["rows"] == [(2, {"单号": "A1", "经过": "先问时间"})]
b = openpyxl.Workbook(); b.active.append(["单号", "经过"]); b.active.append([7, "换行\n内容"]); b.create_sheet("二").append(["x"])
f = io.BytesIO(); b.save(f); x = I.read("a.xlsx", f.getvalue())
assert x["rows"][0][1] == {"单号": "7", "经过": "换行\n内容"} and "没有读取" in x["note"]
f = io.BytesIO()
with zipfile.ZipFile(f, "w") as z:
    z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>客户：</w:t></w:r><w:r><w:t>要退货</w:t></w:r></w:p></w:body></w:document>')
assert I.read("a.docx", f.getvalue())["lines"] == [(1, "客户：要退货")]
assert "没有文字" in bad("a.txt", b"  \n") and "没有数据行" in bad("a.csv", "a,b\n".encode()) and "打不开" in bad("a.xlsx", b"junk") and "不支持" in bad("a.pdf", b"")

# 说话人：微信格式、冒号格式；“备注：”和网址不算
g = lambda t: [(s["speaker"], s["text"]) for s in I.split_lines(I.read("a.txt", t.encode())["lines"])]
assert g("小周 2026-12-20 09:15\n几点要？\n14:20\n客户：周四 10:30 前") == [("小周", "几点要？"), ("客户", "周四 10:30 前")]
assert g("备注：换过一次\nhttps://a.b") == [("", "备注：换过一次"), ("", "https://a.b")]

calls = []
def fake(prompt, text, schema, **kw):
    calls.append(text)
    if prompt == I.COLUMN_PROMPT:
        return {"原文": "模拟记录", "结果": "结果", "事件": "材料", "说话人": I.NONE}, {"秒": 1}
    return {i: {"说话人": "员工", "用途": "排除" if "爬山" in l else "案例", "新事": False}
            for i, l in zip(schema["required"], [l for l in text.splitlines() if l.startswith("[")])}, {"秒": 1}
real_ask, model.ask = model.ask, fake

segs = [{"line": i, "speaker": "", "text": f"第{i}件", "result": "", "group": ""} for i in range(25)]
assert len(I.label(segs)[0]) == 25 and len(calls) == 3 and calls[1].startswith("上一个片段")
d = I.draft("x.txt", [{"line": 1, "speaker": "小周", "text": "电话 13800138000", "result": "", "group": ""}], None, False)
assert "手机号" in d[0]["请核对"] and d[0]["说话人"] == "不清楚"

# 页面：拖入 → 修改 → 保存；确认前不入库；重跑不再调用模型
from streamlit.testing.v1 import AppTest
con = S.connect(); S.seed(con)
a = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30); a.session_state["page"] = "detail"; a.run()
csv = "材料,模拟记录,结果\n台账壬,客户要换货,\n台账壬,没查库存就答应了,缺货\n台账癸,我周末喜欢爬山,\n".encode()
a.file_uploader[0].upload("新.csv", csv, "text/csv").run() if hasattr(a.file_uploader[0], "upload") else a.file_uploader[0].set_value([("新.csv", csv, "text/csv")]).run()
assert not a.exception, a.exception
assert len(S.rows(con)) == 11
n = len(calls); a.run(); assert len(calls) == n
btn = next(x for x in a.button if x.label.startswith("确认并保存"))
assert btn.label == "确认并保存 3 段"
btn.click().run(); assert not a.exception, a.exception
got = {r["text"]: r for r in S.rows(con)}
assert got["没查库存就答应了"]["event_id"] == got["客户要换货"]["event_id"] == "E05" and got["没查库存就答应了"]["result"] == "缺货"
assert got["我周末喜欢爬山"]["event_id"] is None and "爬山" not in str(S.segments(con, "E05"))
assert next(x for x in a.selectbox if x.label == "选一件事").value == "E05"

dup = I.draft("y.csv", [{"line": 2, "speaker": "", "text": "客户要换货", "result": "", "group": "A"}], [{"说话人": "记录", "用途": "案例", "新事": True}], True, set(got))
assert not dup[0]["保存"] and "已有" in dup[0]["请核对"]

# 改过的原文留痕；一批里有一条不合格就全部不存
row = lambda t, **k: {"事件": "新事件 1", "说话人": "员工", "原文": t, "结果": "", "用途": "案例", "渠道": "台账", "出处": "z", "_原文": t, **k}
S.add_draft(con, [row("改过", _原文="原来"), row("另一件", 事件="新事件 2")])
got = {r["text"]: r for r in S.rows(con)}
assert "人工改过" in got["改过"]["origin"] and got["改过"]["event_id"] == "E06" and got["另一件"]["event_id"] == "E07"
n = len(S.rows(con))
try: S.add_draft(con, [row("好的"), row(" ")])
except ValueError: pass
else: raise AssertionError
assert len(S.rows(con)) == n

# 模型停掉：原文照抄，提示人工填写
model.ask = real_ask; model.URL = "http://127.0.0.1:9/"
a = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30); a.session_state["page"] = "detail"; a.run()
u = a.file_uploader[0]; (u.upload if hasattr(u, "upload") else u.set_value)(*(("乙.txt", "客户：灯坏了".encode(), "text/plain") if hasattr(u, "upload") else ([("乙.txt", "客户：灯坏了".encode(), "text/plain")],)))
a.run(); assert not a.exception, a.exception
assert any("本地模型不可用" in e.value for e in a.error) and any(x.label == "确认并保存 1 段" for x in a.button)
con.close(); tmp.cleanup(); print("拖拽导入测试通过")
