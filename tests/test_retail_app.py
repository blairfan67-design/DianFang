"""门店主界面，使用临时数据库和本地生成的 CSV。"""
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import retail_month as ledger
import retail_pos as pos
import retail_roster as shifts
import retail_skills as skills

day = date(2026, 12, 28)
tmp = tempfile.TemporaryDirectory()
os.environ["COGTRACE_RETAIL_DB"] = str(Path(tmp.name) / "shop.db")
path = ledger.location()


def check():
    assert not app.exception, app.exception


def button(key):
    app.button(key=key).click().run()
    check()


def click(label):
    next(b for b in app.button if b.label == label).click().run()
    check()


def field(label, value):
    next(t for t in app.text_input if t.label == label).input(value)


def upload(files):
    for i,f in enumerate(files):
        app.file_uploader[i].set_value([(f"脱敏{i}.csv", f, "text/csv")])
    app.run()
    check()
    assert not app.button(key="apply_source").disabled
    button("apply_source")


app = AppTest.from_file(str(ROOT/"retail_app.py"), default_timeout=30).run()
check()
assert not skills.current(path)
assert len(app.dataframe[0].value) == 10 and sum(app.dataframe[0].value["销售单数"]) == 96
button("home_shifts")
app.multiselect(key="s_off").select("M01").run()
check()
assert app.session_state["away"] == ["M01"]
assert any("缺收银员" in x.value for x in app.markdown)
button("nav_overview")
button("nav_schedule")
assert app.multiselect[0].value == ["M01"]
app.multiselect[0].unselect("M01").run()
assert app.session_state["away"] == []
button("nav_overview")
flow = ledger.encode(ledger.FLOW_FIELDS, [[day, h, h] for h in shifts.HOURS])
upload([flow])
assert tuple(app.session_state["imports"]["客流"]) == tuple(shifts.HOURS) and not app.dataframe
upload([b"bad"])
assert app.error and app.session_state["imports"]["客流"] == shifts.HOURS
app.radio(key="file_kind").set_value("收银与库存").run()
receipts, stocks = pos.samples(day)
upload([receipts, stocks])
check()
assert not app.session_state["imports"]["收银与库存"]["demo"]
assert len(app.dataframe) == 1 and sum(app.dataframe[0].value["预计进店"]) == sum(shifts.HOURS)
button("home_cash")
assert len(app.dataframe[0].value) == 4
field("按小票号筛选", "S1505")
app.run()
assert len(app.dataframe[-1].value) == 1
click("记录交班")
assert app.error
app.radio[0].set_value("已核对")
field("店长代号", "店长A")
field("核对依据或交班事项", "模拟复核，保留差额记录")
click("记录交班")
assert app.dataframe[0].value.iloc[0]["交班状态"] == "已核对"
assert pos.handovers(path,pos.analyze(day,receipts,stocks))[0]["manager"] == "店长A"
assert not pos.handovers(path,pos.analyze(day))
assert app.session_state["imports"]["收银与库存"]["gap"] == -2
app.selectbox[0].select(1).run()
check()
assert set(app.dataframe[1].value["SKU"]) == {"P01"}
button("clear_imports")
button("nav_month")
assert app.info and not any(b.label == "保存月度复核" for b in app.button)
button("month_build")
for box in app.checkbox:
    box.check()
app.text_input(key="skill_manager").input("主管A")
button("skill_publish")
release = skills.current(path)
assert release["sample"] and len(release["items"]) == 2
button("nav_month")
app.selectbox(key="review_kind").select("收银复核").run()
app.radio[0].set_value("提醒后做到")
field("脱敏事例与依据", "当班核对了原单，店长提醒后才暂停收款。")
field("下一步带教或观察安排", "练习支付超时")
field("店长代号", "代号A")
click("保存月度复核")
assert ledger.reviews(path, "sample", day, "M01")[0]["kind"] == "收银复核"
button("review_training")
assert app.radio(key="skill_section").value == "举一反三"
assert app.radio[-1].value == "收银复核"
click("开始独立练习")
assert not app.radio and not any(str(b.key).startswith("nav_") for b in app.button)
for answer in ["先核对原支付记录。", "联系负责人并留存线索，告知顾客预计回复时间。"]:
    app.text_area[0].input(answer)
    click("提交本轮回答")
assert not app.radio and not app.text_area
click("店长开始复核")
app.radio[0].set_value(skills.VERDICTS[0])
app.radio[1].set_value(skills.VERDICTS[2])
field("写下回答依据、追问或带教建议", "请补充异常处理依据")
field("复核人代号", "A")
click("保存复核")
click("返回店长工作台")
assert app.session_state["shop_section"] == "overview"
assert len(skills.recent(path)) == 1 and skills.recent(path)[0]["kind"] == "收银复核"
button("nav_month")
assert ledger.reviews(path, "sample", day, "M01")[0]["state"] == "提醒后做到"
app.radio(key="file_kind").set_value("月度台账").run()
upload([ledger.sample(day, shifts.STAFF)])
assert app.warning and not any(b.label == "保存月度复核" for b in app.button)
app.date_input[0].set_value(day.replace(day=27)).run()
check()
assert not app.session_state["imports"] and app.session_state["business_day"] == day.replace(day=27)
tmp.cleanup()
print("门店端到端通过，含换日、请假、文件校验、月度复核转带教与作答隔离")
