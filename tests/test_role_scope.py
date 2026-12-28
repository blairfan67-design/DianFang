"""换标准、改判和撤证后，入口和实际开题必须一致。只用临时库。"""
import os
import pathlib
import sys
import tempfile

from streamlit.testing.v1 import AppTest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import role_scope
import store as S
import task


def step(kind, first, second):
    return dict(kind=kind, action=kind, reason="模拟解释", counter={}, support={
        "E01": [{"source": "甲-2", "quote": first}],
        "E02": [{"source": "乙-4", "quote": second}]})


def approve(con, steps):
    v = S.save_standard(con, steps, "推测待核实", "", "", {}, {"E01": "做成了", "E02": "做成了"})
    S.approve(con, v, "M", "已说明", "未核实", [{"主管判断": "看不出"}] * 4)
    return v


def blocked(f, *args):
    try:
        f(*args)
    except ValueError:
        return
    raise AssertionError(f.__name__)


with tempfile.TemporaryDirectory() as tmp:
    os.environ["COGTRACE_DB"] = os.path.join(tmp, "case.db")
    con = S.connect()
    S.seed(con)
    a = step("问清时间", "先问最晚收货日", "先确认最晚签收时间")
    b = step("找可行方案", "再列两种可按时送到的替代品", "再核对两条配送路线")
    first = approve(con, [a, b])
    home = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    door = lambda k: home.button(key=f"door_{k}").label
    assert not home.exception and "5 项观察点" in door("hire") and "2 项练习要点" in door("train")
    assert any("官方模拟 2 件" in x.label for x in home.expander)
    assert any("推测待核实" in x.value for x in home.text)
    home.button(key="evidence_1_支持_E02").click().run()
    assert home.session_state["event"] == "E02" and not home.exception
    home.button(key="back").click().run()
    draft = S.save_standard(con, [b], "推测待核实", "", "", {})
    home.run()
    assert "5 项观察点" in door("hire") and home.button(key=f"approve_{draft}")
    home.button(key=f"approve_{first}").click().run()
    assert not home.exception and home.selectbox[0].value == first
    home.button(key="back").click().run()
    home.button(key=f"approve_{draft}").click().run()
    assert not home.exception and home.selectbox[0].value == draft
    home.button(key="back").click().run()
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    app.session_state["page"] = "hire"
    app.run()
    assert not app.exception and [x.value for x in app.number_input] == [20] * 5
    i = S.start_attempt(con, task.TASK, task.WEIGHTS)
    approve(con, [b])
    home.run()
    assert "4 项观察点" in door("hire") and "不适用" in door("train")
    app.run()
    assert not app.exception and [x.value for x in app.number_input] == [25] * 4
    assert S.attempts(con)[0]["version"] == first and S.attempts(con)[0]["weights"] == task.WEIGHTS
    assert not role_scope.practice(S.active_standard(con))
    blocked(S.start_lesson, con, ["先问清时间"])
    blocked(S.start_attempt, con, task.TASK, task.WEIGHTS)
    approve(con, [{**a, "kind": "登记手续"}])
    home.run()
    assert "不适用" in door("hire") and "不适用" in door("train")
    app.run()
    assert not app.exception and not app.number_input and not any(x.label == "开始面试" for x in app.button)
    blocked(S.start_attempt, con, task.TASK, task.WEIGHTS)

    # 同一引文被主管改为指导、之后再恢复，仍然要求重新批准。
    fact = dict(a["support"]["E01"][0], action="确认期限", state="做了", found_by="人工")
    S.confirm(con, "E01", [fact])
    approve(con, [a])
    assert S.active_standard(con)
    S.confirm(con, "E01", [dict(fact, state="指导")])
    assert S.standards(con)[0]["status"] == S.STOP
    home.run()
    assert home.warning and "重新批准" in door("hire") and "重新批准" in door("train")
    assert not any("已批准" in x.value for x in home.caption)
    S.confirm(con, "E01", [fact])
    assert S.standards(con)[0]["status"] == S.AGAIN
    assert not S.active_standard(con)
    approve(con, [a])
    S.add(con, "E01", "微信", "客户", "案例", "其实还没确定", "测试补充材料")
    assert not S.active_standard(con)
    con.close()
print("考点、版本分值与确认状态联动测试通过")
