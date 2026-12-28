"""S3 流程：核对、修改、确认、补充、撤回。模型用固定回答代替。"""
import os, pathlib, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
tmp = tempfile.TemporaryDirectory(); os.environ["COGTRACE_DB"] = os.path.join(tmp.name, "t.db")
import model as M, store as S
from streamlit.testing.v1 import AppTest

A = M.KINDS[0]
def fake(prompt, text, schema, **kw):
    if prompt == M.SUGGEST_PROMPT:
        return {"options": ["查库存", "核对班次", "联系配送"]}, {"秒": 1}
    f = lambda s, q, st="做了": {"source": s, "quote": q, "action": q, "state": st, "order": None, "actor": "员工"}
    if "[L04]" in text:
        return {"kinds": {"L04": A, "W04": A, "R04-1": A, "R04-2": A}, "question": "原款为什么缺货？", "facts": [
            f("L04", "原款缺货"), f("L04", "换货已处理"), f("W04", "那就第二款吧"), f("R04-1", "您最晚周几需要？", "计划"), f("R04-2", "你应该先查库存")]}, {"秒": 1}
    return {"kinds": {"甲-1": M.KINDS[1], "甲-2": A}, "question": None, "facts": [f("甲-2", "先问最晚收货日"), f("甲-2", "编出来的话")]}, {"秒": 1}
M.ask = fake

con = S.connect(); S.seed(con)
a = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30); a.session_state["page"] = "detail"; a.run()
def ok():
    assert not a.exception, a.exception
    return a
press = lambda label: (next(x for x in a.button if x.label.startswith(label)).click().run(), ok())
box = lambda label: next(x for x in a.selectbox if x.label == label)

# E01：编造的引用不勾选，漏掉的一步列为待选
press("提取动作")
t = a.data_editor[0].value
rows = t.to_dict("records") if hasattr(t, "to_dict") else t
assert [(r["采用"], r["原文引用"]) for r in rows] == [(True, "先问最晚收货日"), (False, "编出来的话"), (False, "再列两种可按时送到的替代品")]
press("确认采用 1 条")
got, stale = S.facts(con, "E01")
assert [(f["id"], f["quote"], f["state"]) for f in got] == [("E01-C1", "先问最晚收货日", "做了")] and not stale

# E04：登记状态不进动作，问题来自程序，补充与证据分开
box("选一件事").select("E04").run(); ok(); press("提取动作")
t = a.data_editor[0].value; rows = t.to_dict("records") if hasattr(t, "to_dict") else t
assert [(r["片段"], r["状态"]) for r in rows] == [("R04-1", "做了"), ("R04-2", "指导")]
assert any("只说明登记过" in w.value for w in a.warning)
assert any("员工具体做了什么" in x.value for x in a.text)
press("确认采用 2 条")
press("提交补充"); assert any("请选择依据" in e.value for e in a.error)
press("想不起来")
assert "不是证据" in " ".join(c.value for c in a.caption) and S.supplements(con, "E04") == []
a.text_area(key="answer_E04_0").input("联系分仓确认第二款有货"); box("你是怎么知道的").select("查阅资料"); press("提交补充")
assert [(s["text"], s["basis"]) for s in S.supplements(con, "E04")] == [("联系分仓确认第二款有货", "查阅资料")]
assert not any("分仓" in f["quote"] + f["action"] for f in S.facts(con, "E04")[0])  # 补充不进原始证据
assert "分仓" not in str(S.segments(con, "E04"))
press("撤回"); assert S.supplements(con, "E04") == []

# 存储层：编造引用、混入一条坏的、空动作都不存；材料改动后确认过期
g = {"source": "丙-1", "quote": "没问时间", "action": "问时间", "state": "明确没做", "found_by": "AI 提取"}
S.confirm(con, "E03", [g])
for x in ({"quote": "没问过时间"}, {"action": " "}, {"state": "优秀"}, {"source": "丙-2", "quote": "我周末喜欢看电影"}):
    try: S.confirm(con, "E03", [g, {**g, **x}])
    except ValueError: pass
    else: raise AssertionError(x)
assert len(S.facts(con, "E03")[0]) == 1
S.add(con, "E03", "微信", "员工", "案例", "我问过了", "微信"); assert S.facts(con, "E03")[1]
S.supplement(con, "E03", "q", ["随便写的"], "不清楚"); assert S.supplements(con, "E03")[0]["text"] == "不清楚"
con.close(); tmp.cleanup(); print("S3 核对与补充测试通过")
