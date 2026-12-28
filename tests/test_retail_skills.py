"""门店示范记录与面试、带教同版验证。仅用临时库和本地替身。"""
import datetime
import pathlib
import sqlite3
import sys
import tempfile
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model
import retail_skills as s

day = datetime.date(2026, 12, 28)


def fails(func, *args):
    try:
        func(*args)
    except ValueError:
        return
    raise AssertionError(func.__name__)


def fake(prompt, data, schema, **kwargs):
    assert "退货问题" not in data
    a, b = s.preset()
    return {a["kind"]: a, b["kind"]: {**b, "quote": "凭空补写的动作"}}, {"秒": 1}


with patch.object(model, "ask", fake):
    assert s.extract("已处理。\n已跟进", "")[0] == []
    chosen, warnings = s.extract(s.EXAMPLE, s.COMPARE)
    assert chosen == s.preset()[:1] and len(warnings) == 1
a, b = s.preset()
for quote, text in (("已处理", "15:45 订单已处理"), ("查原单", "没查原单"), ("付款", "出现付款异常")):
    fails(s.check, {"R2": text}, {}, {**a, "quote": quote, "contrast": ""})

with tempfile.TemporaryDirectory() as temp:
    path = pathlib.Path(temp) / "skills.db"
    assert s.current(path) is None
    fails(s.publish, path, day, "", s.EXAMPLE, s.COMPARE, [a], "人工")
    fails(s.publish, path, day, "M", s.EXAMPLE, s.COMPARE, [], "人工")
    fails(s.publish, path, day, "M", s.EXAMPLE, s.COMPARE, [{**a, "source": "C1"}], "人工")
    app = AppTest.from_string(
        f"import datetime, pathlib, retail_skills_view as v; v.render({day!r}, pathlib.Path({str(path)!r}))",
        default_timeout=30).run()

    def click(label):
        next(x for x in app.button if x.label == label).click().run()
        assert not app.exception, app.exception

    def field(label, text):
        next(x for x in app.text_input if x.label == label).input(text)

    assert not app.exception
    click("发布试行标准")
    assert app.error and s.current(path) is None
    with patch.object(model, "ask", side_effect=model.ModelUnavailable("测试断开")):
        click("本机 AI 提炼")
        assert app.warning and len(app.checkbox) == 2
    app.checkbox[0].check()
    app.checkbox[1].check()
    field("店长代号", "M09")
    click("发布试行标准")
    version = s.current(path)
    assert version["sample"] and all(x[k] == y[k] for x, y in zip(version["items"], (a, b)) for k in a) and version["version"] == 1

    for mode, begin in (("招聘实操", "开始实操"), ("举一反三", "开始独立练习")):
        app.radio(key="skill_section").set_value(mode).run()
        click(begin)
        assert all(a["quote"] not in line.value and a["action"] not in line.value for line in app.text)
        click("提交本轮回答")
        assert app.error
        for reply in ("核对同事权限，再分流。", "备用台不可用，协调支援。"):
            app.text_area[0].input(reply)
            click("提交本轮回答")
        assert not app.radio and not any(a["action"] in line.value for line in app.text)
        click("店长开始复核")
        assert any(a["action"] in line.value for line in app.text)
        click("保存复核")
        assert app.error
        app.radio[-2].set_value(s.VERDICTS[0])
        app.radio[-1].set_value(s.VERDICTS[2])
        field("写下回答依据、追问或带教建议", "需追问怎样跟进队长")
        field("复核人代号", "M09")
        click("保存复核")
        assert app.success
        click("换人重新开始")
        assert not any("协调支援" in line.value for line in app.text)

    app.radio(key="skill_section").set_value("提炼标准").run()
    app.radio(key="skill_source").set_value("粘贴脱敏记录").run()
    app.text_area[0].input("仅有登记，已处理。").run()
    assert not app.checkbox and app.info
    app.text_area[0].input("午间接到排队报告，先确认收银权限再分流。").run()
    app.checkbox[0].check()
    field("怎么做", "核实收银权限后再分流")
    field("为什么这样选 · 由店长写", "避免未授权收银")
    field("看到什么情况", "接到排队报告")
    app.run()
    with patch.object(model, "ask", return_value=({"东西": "凭空的东西", "变化": "2"}, {})):
        next(b for b in app.button if b.label == "按这个案例出题").click().run()
    assert not app.exception
    field("店长代号", "M09")
    click("发布试行标准")
    latest = s.current(path)
    assert "接到排队报告" in latest["items"][0]["ask"]["hire"][0] and "理货" in latest["items"][0]["ask"]["hire"][1] and "凭空" not in str(latest)
    assert not latest["sample"] and latest["version"] == 2 and len(latest["items"]) == 1
    assert [log["action"] for log in s.recent(path)] == [a["action"]] * 2
    fails(s.review, path, 2, "收银复核", "hire", ["甲","乙"], s.VERDICTS[:2], "原因", "M")
    con = sqlite3.connect(path)
    assert con.execute("SELECT version, mode FROM skill_reviews ORDER BY id").fetchall() == [(1, "hire"), (1, "train")]
    con.close()
print("门店收银岗演示、脱敏记录、实操与带教通过")
