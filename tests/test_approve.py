"""S5：试判、批准、停用证据后重算。模型用固定回答代替。"""
import os, pathlib, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
tmp = tempfile.TemporaryDirectory(); os.environ["COGTRACE_DB"] = os.path.join(tmp.name, "t.db")
import insight as I, model as M, store as S
from streamlit.testing.v1 import AppTest

seg = lambda t: [{"id": "1", "role": "记录", "text": t}]
for t, w in {"周五前要": True, "客户下午三点前要": True, "最晚周四": True, "您最晚周几需要？": False, "明天能到": False,
             "答应明天之前一定要送到": False, "我打算明早要问一下": False, "周四可以送达": False}.items(): assert bool(I.told_time(seg(t))) == w, t

con = S.connect(); S.seed(con)
x = lambda s, q: {"source": s, "quote": q}
A = {"kind": "问清时间", "action": "先问期限", "reason": "r", "support": {"E01": [x("甲-2", "先问最晚收货日")], "E02": [x("乙-4", "先确认最晚签收时间")], "E04": [x("R04-1", "您最晚周几需要？")]}, "counter": {"E03": [x("丙-1", "没问时间")]}}
B = {"kind": "找可行方案", "action": "再找办法", "reason": "r", "support": {"E01": [x("甲-2", "再列两种可按时送到的替代品")], "E02": [x("乙-4", "再核对两条配送路线")]}, "counter": {}}
won = {"E01": "做成了", "E02": "做成了", "E03": "没做成", "E04": "做成了"}
v = S.save_standard(con, [A, B], "推测待核实", "", "", {}, won)
cnt = lambda: [len(s["support"]) for s in S.standards(con)[0]["live"]]
state = lambda: S.standards(con)[0]["status"]
T = [{"材料": str(i), "主管判断": "看不出"} for i in range(4)]
def no(*a):
    try: S.approve(con, *a)
    except ValueError: return
    raise AssertionError(a)
assert cnt() == [3, 2] and S.active_standard(con) is None
no(v, "M1", "k", "l", []); no(v, "M1", "k", "l", T[:3]); no(v, "", "k", "l", T); no(v, "M1", "", "l", T); no(v, "M1", "k", "l", [{**T[0], "主管判断": None}, *T[1:]])
S.approve(con, v, "M1", "客户已说明期限", "没核实清楚", T); assert state() == S.OK and S.active_standard(con)["version"] == v
no(v, "M1", "k", "l", T)  # 批准过的不能重复批准或改写
# 方案里的五行计数表
S.set_disabled(con, "乙-4", True); assert cnt() == [2, 1] and state() == S.STOP and S.active_standard(con) is None
no(v, "M1", "k", "l", T)
S.set_disabled(con, "乙-4", False); assert cnt() == [3, 2] and state() == S.AGAIN and S.active_standard(con) is None  # 恢复后不自动生效
S.approve(con, v, "M2", "想改内容", "想改内容", T); r = S.standards(con)[0]; assert (r["status"], r["not_needed"]) == (S.OK, "客户已说明期限")
S.set_disabled(con, "R04-1", True); assert cnt() == [2, 2] and state() == S.AGAIN
S.set_disabled(con, "R04-1", False); S.approve(con, v, "M1", "", "", T)
# 改归并、改结果也会让批准失效
S.move(con, "甲-2", "E03"); assert cnt() == [2, 1] and state() == S.STOP
S.move(con, "甲-2", "E01"); S.approve(con, v, "M1", "", "", T); S.set_outcome(con, "E02", "没做成"); assert state() == S.STOP
S.set_outcome(con, "E02", "做成了"); S.approve(con, v, "M1", "", "", T)
# 新草稿不影响已批准的；新版批准后失效，不退回旧版
v2 = S.save_standard(con, [A], "主管制定", "a", "b", {}); assert S.active_standard(con)["version"] == v
S.approve(con, v2, "M1", "a", "b", T); assert S.active_standard(con)["version"] == v2
S.set_disabled(con, "丙-1", True); assert S.active_standard(con) is None
S.set_disabled(con, "丙-1", False)

# 页面：没试判不能批准；试判 → 批准 → 停用
want = {c["text"]: c["应为"] for c in __import__("json").loads((ROOT / "data/trials.json").read_text())["边界"]}
real, I.trial = I.trial, lambda kinds, segs: {k: ("看不出" if segs[0]["text"].startswith("周五") else want.get(segs[0]["text"], {}).get(k, "看不出"), "") for k in kinds}
S.save_standard(con, [A, B], "推测待核实", "", "", {}, won)
a = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30); a.session_state["page"] = "detail"; a.run()
def ok(): assert not a.exception, a.exception
btn = lambda l: next(b for b in a.button if b.label == l)
a.radio[0].set_value("试判与批准").run(); ok()
assert btn("批准这一版").disabled
btn("开始试判").click().run(); ok()
assert any("有 2 处" in w.value for w in a.warning) and not btn("批准这一版").disabled
box = lambda l: next(t for t in a.text_input if t.label.startswith(l))
box("什么情况下不用做").input("客户已说明期限"); box("什么情况下不能").input("没核实清楚"); btn("批准这一版").click().run(); ok()
assert any("请填写批准人代号" in e.value for e in a.error)
box("批准人").input("M1"); btn("批准这一版").click().run(); ok()
r = S.active_standard(con); assert r["version"] == 3 and len(r["trials"]) == 8 and r["trials"][0]["AI 判断"] == "看不出" and r["trials"][0]["主管判断"] == "已知，不用问"
next(b for b in a.button if b.label == "停用" and "找可行方案" in b.key and "乙-4" in b.key).click().run(); ok()
assert S.active_standard(con) is None and any("依据不足" in e.value for e in a.error)
con.close()

# 旧库升级：缺少新列也能打开
import sqlite3
p = os.path.join(tmp.name, "old.db"); os.environ["COGTRACE_DB"] = p
c = sqlite3.connect(p); c.execute("CREATE TABLE standards(version INTEGER PRIMARY KEY, status TEXT NOT NULL, steps TEXT NOT NULL, reason_origin TEXT NOT NULL, not_needed TEXT, no_promise TEXT, created_at TEXT NOT NULL)"); c.commit(); c.close()
con = S.connect(); assert S.standards(con) == []; con.close(); S.connect().close()
tmp.cleanup(); print("S5 试判与批准测试通过")
