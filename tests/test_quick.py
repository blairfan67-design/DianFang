"""首页和“总结经验”流程。模型用固定回答代替。"""
import os, pathlib, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
tmp = tempfile.TemporaryDirectory(); os.environ["COGTRACE_DB"] = os.path.join(tmp.name, "t.db")
import ingest as G, insight as I, model as M, store as S
from streamlit.testing.v1 import AppTest

def fake(prompt, text, schema, **kw):
    if prompt == G.COLUMN_PROMPT: return {"原文": "经过", "结果": "结果", "事件": "单号", "说话人": G.NONE}, {"秒": 1}
    ids = schema["required"]; line = {l[1:].split("] ")[0]: l.split("] ", 1)[1] for l in text.splitlines() if l.startswith("[")}
    if prompt == G.LABEL_PROMPT: return {i: {"说话人": "员工" if line[i].startswith("小周") else "客户", "用途": "案例", "新事": line[i].split("：")[-1].startswith("我")} for i in ids}, {"秒": 1}
    if prompt == I.OUTCOME_PROMPT: return {i: "没做成" if "协调" in line[i] else "做成了" for i in ids}, {"秒": 1}
    if prompt == I.KIND_PROMPT: return {i: "问清时间" if any(w in line[i] for w in ("时间", "收货日", "几点")) else "作出承诺" if "答应" in line[i] else "找可行方案" for i in ids}, {"秒": 1}
    if prompt == I.EXPLAIN_PROMPT: return {"做法": "先问期限", "理由": "理由", "追问": "追问"}, {"秒": 1}
    fs = [{"source": i, "quote": c, "action": c, "state": "明确没做" if c.startswith("没") else "做了", "order": None, "actor": "员工"}
          for i, t in line.items() if not t.startswith(("记录：客户", "微信，客户")) for c in __import__("logic").clauses(t.split("：", 1)[1])]
    return {"kinds": {i: M.KINDS[0] for i in line}, "question": None, "facts": fs}, {"秒": 1}
M.ask = fake
con = S.connect(); S.seed(con)
a = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
def ok(): assert not a.exception, a.exception
def press(label): next(b for b in a.button if b.label.startswith(label)).click().run(); ok()
door = lambda k: next(b for b in a.button if b.key == f"door_{k}")
ok(); assert a.title[0].value == "今天要做什么？" and "先总结一次" in door("train").label and "先总结一次" in door("hire").label and not a.file_uploader

# 还没批准就点招人：只告诉他下一步去哪
door("hire").click().run(); ok(); press("去总结经验"); assert a.title[0].value == "哪一步做对了？"

# 示例 → 结论 → 批准 → 招人页
press("没有文件")
assert "2 件做成的事，都做了同一步：问清时间" in [s.value for s in a.subheader] and not S.standards(con)
press("批准"); assert any("代号" in e.value for e in a.error) and not S.standards(con)
next(x for x in a.text_input if x.label == "你的代号").input("M1"); press("批准")
r = S.active_standard(con); assert r and r["trials"][0]["主管判断"] == "已知，不用问" and "没有逐条" in r["trials"][0]["说明"]
assert a.title[0].value == "招人" and any("问清时间" in c.value for c in a.caption)
press("← 回首页"); assert "可以用了" in door("hire").label
S.set_disabled(con, "乙-4", True); a.run(); assert "重新批准" in door("hire").label
S.set_disabled(con, "乙-4", False)

# 聊天记录：先确认谁是自己人，再问结果；确认前不入库；可以撤销
chat = "李女士 2026-12-20 09:12\n我订的砖能提前吗\n小周 2026-12-20 09:15\n您几点前要用？\n赵先生 2026-12-20 11:02\n我要退水龙头\n小周 2026-12-20 11:05\n明天肯定给您退\n"
door("learn").click().run(); ok()
a.file_uploader[0].set_value([("聊.txt", chat.encode(), "text/plain")]).run(); ok()
assert a.subheader[0].value == "哪些是自己人？" and len(S.rows(con)) == 11
press("对，继续")
new = S.rows(con)[11:]; assert [(x["event_id"], x["role"]) for x in new] == [("E05", "客户"), ("E05", "员工"), ("E06", "客户"), ("E06", "员工")]
assert a.subheader[0].value == "这件事最后做成了吗？"
press("做成了"); press("不知道"); assert S.outcomes(con)["E05"] == "做成了" and "E06" not in S.outcomes(con)
assert "还没找到" in a.subheader[0].value and any("没有采用：我要退水龙头" in c.value for c in a.caption)
assert not any("常用款" in str(x.value) for x in [*a.text, *a.markdown])  # 示例不混进自己的材料
press("撤销这次导入"); assert len(S.rows(con)) == 11 and "E05" not in S.outcomes(con) and len(S.standards(con)) == 1

S.remove(con, ["甲-1"]); assert len(S.rows(con)) == 11  # 官方材料删不掉

# 只写办结状态的报修单可以直接回原文，不会算进正反例。
payload = ("物业.csv", "单号,经过,结果\nWX01,走廊灯不亮,已处理".encode(), "text/csv")
a.file_uploader[0].set_value([payload]).run(); ok()
assert any("已处理" in x.value and "没有采用" in x.value for x in a.caption)
press("核对原文")
assert a.session_state["event"] == "E05" and a.session_state["view"] == "整理记录"
press("← 回首页"); door("learn").click().run(); ok()
press("再拖一份")
a.file_uploader[0].set_value([("其他.csv", "单号,经过,结果\nWX02,电梯报修,已登记".encode(), "text/csv")]).run(); ok()
assert a.session_state["q"]["events"] == ["E06"]
press("再拖一份")
a.file_uploader[0].set_value([payload]).run(); ok()
assert a.session_state["q"]["events"] == ["E05"] and not a.session_state["q"]["saved"]
press("再拖一份")
a.file_uploader[0].set_value([("副本.csv", *payload[1:])]).run(); ok()
assert not a.session_state["q"]["events"] and len(S.rows(con)) == 13
press("再拖一份")
S.remove(con, [r["id"] for r in S.rows(con)[11:]])

# 模型停掉：说清楚没保存
def down(*x, **k): raise M.ModelUnavailable("本地模型不可用")
M.ask = down
a.file_uploader[0].set_value([("乙.txt", "客户：灯坏了".encode(), "text/plain")]).run(); ok()
assert any("没有保存" in e.value for e in a.error) and len(S.rows(con)) == 11
con.close(); tmp.cleanup(); print("首页和总结经验测试通过")
