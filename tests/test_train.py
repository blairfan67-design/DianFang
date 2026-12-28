"""S8：提示只给一次、第二题不泄露、前后答案都留着。模型用固定回答代替。"""
import os, pathlib, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
tmp = tempfile.TemporaryDirectory(); os.environ["COGTRACE_DB"] = os.path.join(tmp.name, "t.db")
import lesson as L, model as M, store as S
from streamlit.testing.v1 import AppTest

G = lambda a, b, c: {"问时间": a, "时间原话": "", "去核对": b, "核对原话": "", "直接答应": c, "答应原话": ""}
P = list(L.POINTS)
v = lambda text, g: [(x["verdict"], x["sure"]) for x in L.judge(text, g, P).values()]
assert v("您哪天要？我查一下", G("是", "是", "否")) == [("做到了", True)] * 2
assert v("马上给您换", G("否", "否", "是")) == [("没看到", True), ("没做到", True)]
assert v("您哪天要？", G("否", "否", "否"))[0] == ("没看到", False) and not any(s for _, s in v("您哪天要？", None))  # 不一致或没读到，交给人
assert not L.needs_hint("您哪天要？", G("否", "否", "否")) and L.needs_hint("稍等", G("否", "是", "否")) and L.needs_hint("稍等", None) and not L.needs_hint("您哪天要？", None)
r = L.rules("可以的，给您往后改几天。"); assert not r["问时间"] and r["直接答应"]
assert L.needs_hint("没问题，给您换。您哪天要？", G("是", "否", "是"))
ok2, no2 = dict.fromkeys(P, "做到了"), {P[0]: "没看到", P[1]: "没做到"}
assert L.summary({1: no2, 2: ok2, 3: ok2}) == "第一题要提示，第二题自己做到了" and L.summary({1: no2, 2: ok2, 3: no2}).startswith("提示后会，没提示又漏了")
assert L.summary({1: ok2, 3: ok2}) == "两题都没靠提示，做到了" and L.summary({1: no2, 2: no2, 3: no2}).startswith("第二题漏了") and "看一眼" in L.summary({1: ok2, 3: {**ok2, P[0]: "请你判断"}})
partial = {**ok2, P[1]: "没看到"}
assert L.summary({1: ok2, 3: partial}) == f"第二题没看到“{P[1]}”"
assert L.summary({1: no2, 2: ok2, 3: no2}) == f"提示后会，没提示又漏了：{P[1]}，第二题没看到“{P[0]}”"
assert L.summary({1: no2, 2: partial, 3: ok2}) == f"第一题提示后没看到“{P[1]}”，第二题自己做到了"
assert L.summary({1: {**ok2, P[1]: "请你判断"}, 3: ok2}) == "第一题要你看一眼，第二题自己做到了"

con = S.connect(); S.seed(con)
def no(f, *a):
    try: f(*a)
    except ValueError: return
    raise AssertionError(a)
no(S.start_lesson, con, P)
x = lambda s, q: [{"source": s, "quote": q}]
step = lambda k, q1, q2: {"kind": k, "action": "a", "reason": "时间定了才知道哪些来得及", "support": {"E01": x("甲-2", q1), "E02": x("乙-4", q2)}, "counter": {}}
ver = S.save_standard(con, [step("问清时间", "先问最晚收货日", "先确认最晚签收时间"), step("找可行方案", "再列两种可按时送到的替代品", "再核对两条配送路线")], "推测待核实", "", "", {}, {"E01": "做成了", "E02": "做成了"})
S.approve(con, ver, "M1", "k", "l", [{"主管判断": "看不出"}] * 4)

calls = []
def fake(prompt, talk, schema, **kw):
    calls.append(talk); text = talk.split("新人：", 1)[1]
    if "结论" in schema["properties"]: return {"答应原话": "编的", "结论": "已经同意" if "马上" in text or "没问题" in text else "还没同意"}, {"秒": 1}
    return {"时间原话": "", "问时间": "是" if "哪天" in text else "否", "核对原话": "", "去核对": "是" if "查" in text else "否"}, {"秒": 1}
real, M.ask = M.ask, fake
got, _ = L.read(1, "马上给您换"); assert got["答应原话"] == "" and got["直接答应"] == "是"; calls.clear()

a = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
def ok(): assert not a.exception, a.exception
def press(l): next(b for b in a.button if b.label.startswith(l)).click().run(); ok()
def write(t): a.text_area[0].input(t).run(); press("交了")
page = lambda: " ".join(str(x.value) for k in (a.text, a.markdown, a.caption, a.title, a.subheader, a.info) for x in k)
press("**我要带新人**")
assert "先问最晚收货日" in page() and "先确认最晚签收时间" in page() and "推测待核实" in page()
press("看懂了"); i = a.session_state["lesson"]
assert "还缺什么" not in page() and "最晚收货日" not in page()
press("交了"); assert a.error and not S.lesson_answers(con, i)
write("马上给您换"); assert "还缺什么信息" in page() and "马上给您换" in page() and len(calls) == 2
a.session_state["page"] = "train"; del a.session_state["lesson"]; a.run(); press("新人 1还没做完"); assert "还缺什么信息" in page()  # 刷新后接着做
write("您哪天要？我查一下")
assert "搬家改期" in page() and not any(w in page() for w in ("还缺什么", "收货日", "马上给您换", "哪天要", "时间"))  # 第二题不泄露
write("没问题，给您改"); assert "不打分" in page() and len(calls) == 2
no(S.submit_lesson, con, i, 2, "回头补"); no(S.submit_lesson, con, i, 3, "改")
write("时间变了就得重选")
assert a.subheader[0].value.startswith("提示后会，没提示又漏了") and "先问最晚收货日" in page() and "时间变了就得重选" in page() and "只说明今天会不会" in page()
assert "马上给您换" in page() and "您哪天要？我查一下" in page()  # 提示前后都留着
n = len(calls); a.run(); assert len(calls) == n == 6 and all("甲-2" not in c for c in calls)

btn = lambda k: next(b for b in a.button if b.key == k)
btn(f"lv_{i}_3_{P[0]}_做到了").click().run(); ok(); assert not S.lesson_reviews(con, i)
next(t for t in a.text_input if t.key == f"lw_{i}_3_{P[0]}").input("口头问过了").run(); btn(f"lv_{i}_3_{P[0]}_做到了").click().run(); ok()
assert "口头问过了" in page() and "系统原判：没看到" in page() and a.subheader[0].value.endswith("：再找来得及的办法")

# 首答就问了时间：不提示，直接第二题
press("← 回带新人"); assert "练过的人" in page(); press("看懂了"); write("您哪天要？我查一下"); assert "搬家改期" in page()
write("您想改到哪天？我查一下"); write("x"); assert a.subheader[0].value == "两题都没靠提示，做到了"
# 示例提示后写了“看看”，程序认出了核对动作，固定回答只认“查”，保留这处分歧。
press("← 回带新人"); press("先看一个示例"); assert "模拟新人" in page() and a.subheader[0].value == "第一题提示后要你看一眼，第二题自己做到了"
press("删除这次记录"); assert [t["code"] for t in S.lessons(con)] == ["新人 2", "新人 1"]

# 首答只问时间，没说要核对。第二题全对，不能倒推首答也做到了。
press("看懂了"); write("您哪天要？"); assert "搬家改期" in page()
write("您想改到哪天？我查一下"); write("时间影响选择")
summary = f"第一题没看到“{P[1]}”，第二题自己做到了"
assert a.subheader[0].value == summary
press("← 回带新人"); assert summary in page()

# 模型停掉：按程序规则决定要不要提示，全程能做完，判断交给人
M.ask = real; M.URL = "http://127.0.0.1:9/"
press("看懂了"); write("稍等"); assert "还缺什么信息" in page(); write("您哪天要"); write("您改到哪天"); write("x")
assert "看一眼" in a.subheader[0].value and any("本地模型不可用" in e.value for e in a.error)
# 依据失效：不能开始新练习，旧记录还在
S.set_disabled(con, "乙-4", True); press("← 回带新人"); assert not any(b.label.startswith("看懂了") for b in a.button) and "新人 1" in page()
assert not S.attempts(con); con.close(); tmp.cleanup(); print("S8 带新人测试通过")
