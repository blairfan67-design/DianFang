"""S4 倒推：程序计算部分和页面流程。模型用固定回答代替。"""
import os, pathlib, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
tmp = tempfile.TemporaryDirectory(); os.environ["COGTRACE_DB"] = os.path.join(tmp.name, "t.db")
import insight as I, model as M, store as S
from streamlit.testing.v1 import AppTest

n = 0
def F(kind, state="做了"):
    global n; n += 1
    return {"id": f"C{n}", "action": f"动作{n}", "state": state, "kind": kind}
C = lambda e, o, *fs: {"id": e, "outcome": o, "facts": list(fs)}
d10 = [C("E01", "做成了", F("问清时间"), F("找可行方案")), C("E02", "做成了", F("问清时间"), F("找可行方案")), C("E03", "没做成", F("问清时间", "明确没做"), F("作出承诺"))]
s = I.compare(d10)
assert (s[0]["kind"], list(s[0]["support"]), list(s[0]["counter"])) == ("问清时间", ["E01", "E02"], ["E03"])
assert s[0]["after"]["E01"]["kind"] == "找可行方案" and s[1]["kind"] == "找可行方案" and s[1]["silent"] == ["E03"]
assert not any(x["shared"] for x in I.compare([C("P", "做成了", F("安抚")), C("Q", "做成了", F("登记手续"))]))  # 没有共同点就不编
assert not any(x["shared"] for x in I.compare([C("P", "做成了", F("安抚"), F("安抚"))]))  # 同一件事不能算两次
assert not any(x["shared"] for x in I.compare([C("P", "做成了", F("问清时间")), C("Q", "做成了", F("问清时间", "计划"))]))  # 打算不算做了
assert not any(x["shared"] for x in I.compare([C("P", "做成了", F("问清时间")), C("Q", "不清楚", F("问清时间"))]))
t = I.compare([C("P", "做成了", F("安抚"), F("问清时间")), C("Q", "做成了", F("安抚"), F("问清时间")), C("R", "没做成", F("安抚"))])
assert t[0]["kind"] == "问清时间" and "R" in t[1]["also"]  # 没做成的事也做了，排到后面
assert I.guess_outcomes({"E04": ""}) == ({"E04": "不清楚"}, 0)

A, calls = M.KINDS[0], []
def fake(prompt, text, schema, **kw):
    calls.append(prompt); ids = schema["required"]; line = {l[1:].split("] ")[0]: l.split("] ", 1)[1] for l in text.splitlines() if l.startswith("[")}
    if prompt == I.OUTCOME_PROMPT: return {e: "没做成" if "协调" in line[e] else "做成了" for e in ids}, {"秒": 1}
    if prompt == I.KIND_PROMPT:
        return {i: "作出承诺" if "答应" in line[i] else "问清时间" if "时间" in line[i] or "收货日" in line[i] else "找可行方案" for i in ids}, {"秒": 1}
    if prompt == I.EXPLAIN_PROMPT: return {"做法": "先问清期限，再找方案", "理由": "知道期限才能排除", "追问": "为什么先问？"}, {"秒": 1}
    f = lambda s, q, st="做了": {"source": s, "quote": q, "action": q, "state": st, "order": None, "actor": "员工"}
    pool = [f("甲-2", "先问最晚收货日"), f("乙-4", "先确认最晚签收时间"), f("乙-4", "再核对两条配送路线"), f("丙-1", "没问时间", "明确没做"), f("丙-1", "直接答应明天一定到")]
    return {"kinds": {i: A if i in ("甲-2", "乙-4", "丙-1") else M.KINDS[1] for i in line}, "question": None, "facts": [x for x in pool if x["source"] in line]}, {"秒": 1}
M.ask = fake
statuses = {"甲": "已处理。", "乙": "已经登记，已完成", "丙": " ", "丁": None}
assert I.guess_outcomes(statuses) == (dict.fromkeys(statuses, "不清楚"), 0) and not calls
assert I.guess_outcomes({"甲": "已处理，但需要重新协调", "乙": "已处理"}) == ({"甲": "没做成", "乙": "不清楚"}, 1)
calls.clear()
con = S.connect(); S.seed(con)
a = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30); a.session_state["page"] = "detail"; a.run()
def ok(): assert not a.exception, a.exception
press = lambda label: (next(x for x in a.button if x.label == label).click().run(), ok())
a.radio[0].set_value("倒推关键一步").run(); ok(); assert not calls
press("从结果倒推")
md = [m.value for m in a.markdown]
assert any("都做对了同一步：问清时间" in m for m in md) and any("表面上是 2 件不同的事" in m for m in md)
assert any("没问时间" in m and "丙-1" in m for m in md) and any("不能证明" in c.value for c in a.caption)
assert "甲-1" not in " ".join(m for m in md if "<mark>" in m)
k = len(calls); a.run(); ok(); assert len(calls) == k  # 重跑不再调用模型
press("确认并存为草稿")
r = S.standards(con)[0]
assert r["status"].startswith("草稿") and r["steps"][0]["support"] == {"E01": [{"source": "甲-2", "quote": "先问最晚收货日"}], "E02": [{"source": "乙-4", "quote": "先确认最晚签收时间"}]} and list(r["steps"][0]["counter"]) == ["E03"]
assert r["reason_origin"] == "推测待核实" and all(S.facts(con, e)[0] and not S.facts(con, e)[1] for e in ("E01", "E02", "E03"))
# 主管把 E02 改成没做成：只剩一件支持，结论消失
next(x for x in a.selectbox if x.key == "o_E02_做成了").select("没做成").run(); ok()
assert S.outcomes(con) == {"E01": "做成了", "E02": "没做成", "E03": "没做成"} and any("还没有找到" in i.value for i in a.info)
one = {"kind": "问清时间", "action": "x", "reason": "", "support": {"E01": ["q"]}, "counter": {}}
two = {**one, "support": {"E01": ["q"], "E02": ["q"]}}
for steps, bad in (([one], {}), ([{**two, "action": " "}], {}), ([two], {"E01": [{"source": "甲-2", "quote": "编的", "action": "a", "state": "做了", "found_by": "x"}]})):
    try: S.save_standard(con, steps, "主管制定", "", "", bad)
    except ValueError: pass
    else: raise AssertionError(steps)
assert len(S.standards(con)) == 1
con.close(); tmp.cleanup(); print("S4 倒推测试通过")
