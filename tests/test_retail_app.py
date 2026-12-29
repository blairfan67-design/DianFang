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
import retail_shops as shops
import retail_skills as skills

day = date(2026, 12, 28)
tmp = tempfile.TemporaryDirectory()
os.environ["COGTRACE_RETAIL_DB"] = str(Path(tmp.name) / "shop.db")
SHOP = "巫造非遗体验中心"
path = ledger.location(SHOP)
cfg = shops.load(path, SHOP)
HOURS = shops.hours(cfg)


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
        [u for u in app.file_uploader if str(u.key).startswith("input_")][i].set_value([(f"脱敏{i}.csv", f, "text/csv")])
    app.run()
    check()
    assert not app.button(key="apply_source").disabled
    button("apply_source")


app = AppTest.from_file(str(ROOT/"retail_app.py"), default_timeout=30).run()
check()
assert not skills.current(path)
shown = lambda: any(str(b.key) in ("home_shifts", "home_cash") for b in app.button) or any("销售单数" in d.value for d in app.dataframe)
assert not shown() and app.session_state["imports"] == {}  # 没拖文件前不显示任何经营数字
button("nav_cash")
assert not app.dataframe
button("nav_overview")
button("see_demo")
assert len(app.dataframe[0].value) == 9 and sum(app.dataframe[0].value["销售单数"]) == pos.analyze(day, shop=cfg)["sales"]
todos = lambda state="": [c for c in app.checkbox if str(c.key).startswith(f"todo_{state}")]
todos()[0].check().run()  # 打勾收起，取消勾选放回来
check()
assert len(todos("on")) == 1
todos("on")[0].uncheck().run()
check()
assert not todos("on") and todos()
button("home_shifts")
app.multiselect(key="s_off").select("M01").run()
check()
assert app.session_state["away"] == ["M01"]
assert any("建议申请支援" in x.value for x in app.markdown) and any("缺收银员" in x.value for x in app.markdown)
button("nav_overview")
button("nav_schedule")
assert app.multiselect[0].value == ["M01"]
app.multiselect[0].unselect("M01").run()
assert app.session_state["away"] == []
button("nav_overview")
flow = ledger.encode(ledger.FLOW_FIELDS, [[day, h, h] for h in HOURS])
upload([flow])
assert tuple(app.session_state["imports"]["客流"]) == HOURS and not any("销售单数" in x.value for x in app.dataframe)
upload([b"bad"])
assert app.error and app.session_state["imports"]["客流"] == HOURS
app.radio(key="file_kind").set_value("收银与库存").run()
receipts, stocks = pos.samples(day, cfg)
upload([receipts, stocks])
check()
assert not app.session_state["imports"]["收银与库存"]["demo"]
assert sum("销售单数" in x.value for x in app.dataframe) == 1 and sum(app.dataframe[0].value["预计进店"]) == sum(HOURS)
button("home_cash")
assert len(app.dataframe[0].value) == 4
field("按小票号筛选", "S1301")
app.run()
assert len(app.dataframe[-1].value) == 1
click("记录交班")
assert app.error
app.radio[0].set_value("已核对")
field("店长代号", "店长A")
field("核对依据或交班事项", "模拟复核，保留差额记录")
click("记录交班")
assert app.dataframe[0].value.iloc[0]["交班状态"] == "已核对"
assert pos.handovers(path,pos.analyze(day,receipts,stocks,cfg))[0]["manager"] == "店长A"
assert not pos.handovers(path,pos.analyze(day, shop=cfg))
assert app.session_state["imports"]["收银与库存"]["gap"] == -2
next(x for x in app.selectbox if str(x.key).startswith("issue_")).select(1).run()
check()
assert set(app.dataframe[1].value["SKU"]) == {"P02"}
button("clear_imports")
button("nav_month")
assert app.info and not any(b.label == "保存月度复核" for b in app.button)
button("month_build")
for n in range(2):
    app.checkbox[n].check()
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
upload([ledger.sample(day, cfg["staff"])])
assert app.warning and not any(b.label == "保存月度复核" for b in app.button)
app.date_input[0].set_value(day.replace(day=27)).run()
check()
assert not app.session_state["imports"] and app.session_state["business_day"] == day.replace(day=27)
# 四家店分开：换店后看不到上一家的标准；改时间和员工只影响这家；人不够时提示支援
def go(shop):
    app.selectbox(key="shop_pick").set_value(shop).run()
    check()
for other in list(shops.SHOPS)[1:]:
    go(other)
    assert not skills.current(ledger.location(other)) and app.session_state["cfg"]["name"] == other and not app.session_state["imports"]
    assert app.session_state["capacity"] == shops.SHOPS[other]["capacity"]
    for page in ("overview", "schedule", "cash", "talent", "day", "month", "overview"):
        button(f"nav_{page}")
item = dict(kind="推荐销售", source="R1", quote="先问口味再推荐豆子", contrast="", action="先问口味，再推荐", reason="避免买错", cue="怕酸",
            ask=dict(hire=["甲题", "乙题"], train=["丙题", "丁题"]))
skills.publish(ledger.location("咖啡研究院"), day, "店长K", "先问口味再推荐豆子。", "", [item], "测试")
assert skills.current(path)["items"][0]["kind"] == "高峰分流" and skills.current(ledger.location("咖啡研究院"))["items"][0]["kind"] == "推荐销售"
assert skills.exercise(skills.current(ledger.location("咖啡研究院")), "推荐销售", "hire")["prompts"] == ["甲题", "乙题"]
for bad in ([("N1", 7, 15, 6, True, 8)], [("N1", 8, 12, 6, True, 8)], [("N1", 8, 15, 6, True, 8)] * 2, [], [("N1", 8, None, 6, True, 8)], [("N1", 8, 15, 5, True, 8)]):
    try:
        shops.save(ledger.location("咖啡研究院"), 8, 20, 18, bad)
    except ValueError:
        continue
    raise AssertionError(bad)
go("咖啡研究院")
app.number_input(key="set_close").set_value(21).run()
button("set_save")
assert app.session_state["cfg"]["close"] == 21 and app.session_state["cfg"]["own"] and shops.load(path, SHOP)["close"] == 19
for page in ("schedule", "cash", "month", "overview"):
    button(f"nav_{page}")
button("set_reset")
assert app.session_state["cfg"]["close"] == 20
tmp.cleanup()
print("门店端到端通过，含换日、请假、文件校验、月度复核转带教与作答隔离")
