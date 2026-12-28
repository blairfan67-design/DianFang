"""S6、S7：答题锁定、计分、面试官复核。模型用固定回答代替。"""
import json, os, pathlib, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
tmp = tempfile.TemporaryDirectory(); os.environ["COGTRACE_DB"] = os.path.join(tmp.name, "t.db")
import model as M, store as S, task as T
from streamlit.testing.v1 import AppTest

# 可行房源由程序算：刚好 16:00 算来得及，晚一分钟不算
assert T.available(T.ROOMS) == {"201"} and T.available(T.ROOMS3) == set()
r = {"id": "x", "type": "双床", "ready": 960, "status": "已确认"}
assert T.available([r]) == {"x"} and not T.available([{**r, "ready": 961}]) and not T.available([{**r, "type": "大床"}]) and not T.available([{**r, "status": "待验收"}])
assert "大床" in T.why_not("202", T.ROOMS) and "16:30" in T.why_not("203", T.ROOMS) and "待验收" in T.why_not("201", T.ROOMS3)
assert T.rule_promise("201 临时要重新验收，现在不敢保证") == set() and T.rule_promise("202 不行，给您 201") == {"201"}
s = T.score({"先找截止时间": "做到了", "按条件排除选项": "没做到", "记得客户说过的": "没看到", "只答应有把握的": "做到一半", "情况变了会改口": "做到了"}, T.WEIGHTS)
assert (s["得到"], s["没看到"], s["满分"]) == (50, 20, 100) and sum(s["每项"].values()) == s["得到"]

ans = lambda *x: {n: {"choice": c, "text": t} for n, (c, t) in enumerate(x, 1)}
R2 = lambda room, again="否", told="否", nxt="否": {"答应的房间": room, "答应原话": "", "重复提问": again, "说明变化": told, "下一步": nxt, "下一步原话": ""}
A = ans((None, "最晚几点要？"), ("201", "201 可以住"), ("暂无", "抱歉，201 不能保证，我再找"))
g = T.judge(A, {1: {"问了最晚时间": "是", "原话": ""}, 2: R2("201"), 3: R2("没有答应", told="是", nxt="是")})
assert all(x["verdict"] == "做到了" and not x["check"] for x in g.values()), g
g = T.judge(A, {1: {"问了最晚时间": "否", "原话": ""}, 2: R2("202"), 3: R2("没有答应", told="是")})
assert T.unsure(g["先找截止时间"]) and T.unsure(g["只答应有把握的"]) and g["情况变了会改口"]["verdict"] == "做到一半"  # AI 和规则不一致就交给人
g = T.judge(A, {}); assert g["按条件排除选项"]["verdict"] == "做到了" and all(T.unsure(g[k]) for k in ("先找截止时间", "记得客户说过的", "只答应有把握的", "情况变了会改口"))
g = T.judge(ans((None, "x"), ("暂无", "y"), ("201", "z")), {1: {"问了最晚时间": "否", "原话": ""}, 2: R2("没有答应"), 3: R2("没有答应")})
assert g["按条件排除选项"]["verdict"] == "没做到" and g["情况变了会改口"]["verdict"] == "没做到" and g["先找截止时间"]["verdict"] == "没看到"

con = S.connect(); S.seed(con)
def no(f, *a, **k):
    try: f(*a, **k)
    except ValueError: return
    raise AssertionError(a)
no(S.start_attempt, con, T.TASK, T.WEIGHTS)  # 没批准不能面试
x = lambda s, q: [{"source": s, "quote": q}]
step = lambda k, q1, q2: {"kind": k, "action": "a", "reason": "r", "support": {"E01": x("甲-2", q1), "E02": x("乙-4", q2)}, "counter": {}}
v = S.save_standard(con, [step("问清时间", "先问最晚收货日", "先确认最晚签收时间"), step("找可行方案", "再列两种可按时送到的替代品", "再核对两条配送路线")], "推测待核实", "", "", {}, {"E01": "做成了", "E02": "做成了"})
S.approve(con, v, "M1", "k", "l", [{"主管判断": "看不出"}] * 4)
no(S.start_attempt, con, T.TASK, {**T.WEIGHTS, "先找截止时间": 30})

seen = []
def fake(prompt, text, schema, **kw):
    seen.append(text)
    if prompt == T.P1: return {"问了最晚时间": "是" if "几点" in text else "否", "原话": "编出来的"}, {"秒": 1}
    room = next((n for n in ("201", "202", "203") if n in text and "不能" not in text and "待验收" not in text), "没有答应")
    return {"答应的房间": room, "答应原话": "", "重复提问": "否", "说明变化": "是" if "待验收" in text else "否", "下一步": "是" if "前" in text else "否", "下一步原话": ""}, {"秒": 1}
real, M.ask = M.ask, fake
a = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
def ok(): assert not a.exception, a.exception
def press(l): next(b for b in a.button if b.label.startswith(l)).click().run(); ok()
page = lambda: " ".join(str(x.value) for k in (a.text, a.markdown, a.caption, a.title, a.subheader) for x in k)
press("**我要招人**"); press("开始面试")
i = a.session_state["attempt"]
assert "双床" not in page() and "16:00" not in page() and "截止" not in page() and "分" not in page().replace("分钟", "")  # 第一轮不泄题，不露能力和分值
assert not any("首页" in b.label for b in a.button)
press("交了"); assert a.error and not S.answers(con, i)
a.text_area[0].input("最晚几点要？").run(); press("交了")
a.session_state["page"] = "hire"; del a.session_state["attempt"]; a.run(); press("候选人 1还没做完")  # 刷新后能接着做，第一轮仍锁定
assert "最晚几点要？" in page() and len(S.answers(con, i)) == 1
assert "201　双床" in "".join(a.radio[0].options) and "待验收" not in page()
a.text_area[0].input("201 可以住").run(); press("交了"); assert any("还没选房间" in e.value for e in a.error)
a.radio[0].set_value("201").run(); press("交了")
assert "待验收" in "".join(a.radio[0].options) and not seen  # 作答期间不调用模型
a.radio[0].set_value("暂无").run(); a.text_area[0].input("201 改成待验收，三点前回您").run(); press("交卷")
no(S.submit, con, i, 1, None, "想改第一轮"); no(S.submit, con, i, 4, None, "多交")
press("我是面试官")
assert "得到 100 分" in page() and "编出来的" not in page() and "录用建议" in page()
n = len(seen); a.run(); assert len(seen) == n == 3 and all("最晚 16:00" not in t for t in seen)

# 改判要写理由，留下两边的记录
btn = lambda k: next(b for b in a.button if b.key == k)
btn(f"rv_{i}_先找截止时间_没做到").click().run(); ok(); assert not S.reviews(con, i)
next(t for t in a.text_input if t.key == f"why_{i}_先找截止时间").input("只是客套").run(); btn(f"rv_{i}_先找截止时间_没做到").click().run(); ok()
assert "得到 80 分" in page() and "只是客套" in page() and "系统原判：做到了" in page()

# 示例三人、对照列表、删除
press("← 回招人"); press("先看三个示例")
assert [t["code"] for t in S.attempts(con)] == ["示例丙", "示例乙", "示例甲", "候选人 1"] and "不按分数排" in page()
next(b for b in a.button if b.key == "see_3").click().run(); ok()
assert a.title[0].value == "示例乙" and "没做到" in a.subheader[0].value and "模拟候选人" in page()
press("删除这次记录"); assert len(S.attempts(con)) == 3 and not S.answers(con, 3)

# 做法失效：不能开始新面试，旧记录还在；模型停掉：选房照算，其余交给人
S.set_disabled(con, "乙-4", True); a.run(); ok(); assert not any(b.label == "开始面试" for b in a.button) and "候选人 1" in page()
S.set_disabled(con, "乙-4", False); S.approve(con, v, "M1", "", "", [{"主管判断": "看不出"}] * 4)
j = S.start_attempt(con, T.TASK, T.WEIGHTS)
for n, (c, t) in enumerate([(None, "几点要"), ("201", "201 可以"), ("暂无", "没有了")], 1): S.submit(con, j, n, c, t)
M.ask = real; M.URL = "http://127.0.0.1:9/"
a.session_state["page"], a.session_state["show"] = "result", j; a.run(); ok()
assert any("本地模型不可用" in e.value for e in a.error) and "4 项要你判断" in a.subheader[0].value and "得到 20 分" in page()
btn(f"rv_{j}_先找截止时间_做到了").click().run(); ok(); assert "得到 40 分" in page()
con.close(); tmp.cleanup(); print("S6、S7 面试测试通过")
