"""确认栏回归。模拟模型返回值，临时库覆盖旧记录、经营核对、选择、修改、留空和发布。"""
from contextlib import closing
from datetime import date
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = tempfile.TemporaryDirectory()
os.environ.update(COGTRACE_DAY_DIR=tmp.name, COGTRACE_RETAIL_DB=tmp.name + "/shop.db")
os.environ.pop("COGTRACE_BACKUP_DIR", None)
import day_audio as audio
import day_proof as proof
import model
import retail_data as data
import retail_month as month
import retail_pos as pos
import retail_shops as shops
import retail_skills as skills


def lines(*strings):
    return [{"id": n, "text": s, "at": n * 2} for n, s in enumerate(strings, 1)]


action = "我用原订单号查了收款流水。"
result = "小票金额和手机上的一致。"
scene = lines("小票号 S0801。", action, result)
with patch.object(model, "ask", return_value=({"结果原话": "L3"}, {})):
    assert proof.extract(scene, 2) == result
    for text in ("请再试试。", "已处理", "刚才看错了。", "没用，还是打不开。", "还没到账。", "打算明天再来。",
                 "我已经给您补打好了。", "我马上处理。", "谢谢您。", "先看队伍有没有散开。", "是否一致？",
                 "这个不是我要的。", "还不能用。", "差不多就行。", "我还不知道。", "放好以后，再点一遍。"):
        assert not proof.extract(lines("您好。", action, text), 2), text
    assert not proof.extract(scene + [dict(id=4, text="不对，我看错了。")], 2)
    assert not proof.extract(scene, 4)
    assert not proof.extract(lines("您好。", "您看一下。", "查一下库存。"), 3)
with patch.object(model, "ask", return_value=({"结果原话": "我已经查到订单了"}, {})):
    assert not proof.extract(scene, 2)

assert proof.corroborate("两个支架都在，其他零件联系了。", "两个支架都在，其他零件也齐了。") == "两个支架都在"
assert not proof.corroborate("两个支架都在，但是仍然坏的。", "两个支架都在。")
assert not proof.corroborate("小票金额一致。", "小票金额不一致。")
options = ["查看原单对应的支付状态和到账笔数", "核对支付流水和原单是否一一对应", "询问顾客扣款笔数和金额是否符合预期"]
fake_options = dict(zip(("方法一", "方法二", "方法三"), options))
with patch.object(model, "ask", return_value=(fake_options, {})) as ask:
    verified, info = proof.review("收银复核", action, scene, result, lambda at: result)
    assert verified == result and not json.loads(info)["choices"] and not ask.called
    for claim in (result, "收到的是五点场的票。", ""):
        verified, info = proof.review("收银复核", action, lines(action, claim), claim,
                                     lambda at, wider=False: "收到的是五点场的票。")
        assert not verified and json.loads(info)["choices"] == options and json.loads(info)["pending"] == claim
with patch.object(model, "ask", return_value=(dict(fake_options, 方法一="请顾客再试一次扫码支付确认"), {})):
    assert proof.suggestions("收银复核", action, scene) == options[1:]
with patch.object(model, "ask", return_value=(dict(fake_options, 方法一="查看原单的退款状态和退款金额"), {})):
    assert proof.suggestions("收银复核", action, scene) == options[1:]
with patch.object(model, "ask", side_effect=model.ModelUnavailable("离线")):
    verified, info = proof.review("收银复核", action, scene, "")
    assert not verified and not json.loads(info)["choices"]

# 导入实际格式的小票和盘点。页面当前选中的营业日与录音可以不同。
shop = "咖啡研究院"
day = date(2026, 12, 27)
db = month.location(shop)
data.prepare(db, shop)
cfg = shops.load(db, shop)
data.save(db, day, cfg, "收银与库存", pos.samples(day, cfg))
inputs, _, errors = data.load(db, day, cfg)
assert not errors
record = dict(shop=shop, day=str(day), who="M01", source="现场录音", begin=8 * 3600)
moment = dict(at=0, kind="收银复核")
assert "应实相符" in proof.business(record, moment, scene, inputs, cfg)[0]
assert "-2.00" in proof.business(record, moment, lines("订单号 S1201"), inputs, cfg)[0]
assert "经手人与录音员工不同" in proof.business(dict(record, who="M02"), moment, scene, inputs, cfg)[0]
for change in ({"shop": "另一家店"}, {"day": "2026-12-26"}, {"source": "模拟录音"}, {"begin": 86400}):
    assert not proof.business(dict(record, **change), moment, scene, inputs, cfg)
assert not proof.business(record, moment, scene, {"收银与库存": pos.analyze(day, shop=cfg)}, cfg)
assert not proof.business(record, moment, scene, {}, cfg)
stock = dict(moment, kind="补货陈列")
assert "差异 -2 件" in proof.business(record, stock, lines("P02"), inputs, cfg)[0]
assert not proof.business(record, stock, lines("P01 和 P02"), inputs, cfg)
flow = proof.business(record, dict(moment, kind="高峰分流"), scene, {"客流": cfg["flow"]}, cfg)
assert "38 人次" in flow[0] and "现场核实" in flow[0]

# 模拟已有旧表，重提取一次。店长编辑和原话分别保存，发布时仍可留空。
with closing(sqlite3.connect(Path(tmp.name) / "days.db")) as con, con:
    con.execute("""CREATE TABLE moments(id INTEGER PRIMARY KEY, day_id INTEGER, at REAL, first INTEGER,
        last INTEGER, line INTEGER, kind TEXT, state TEXT, scene TEXT, action TEXT, reason TEXT, note TEXT)""")
i = audio.add(day, shop, "M01", record["begin"])
with closing(audio.connect()) as con, con:
    con.executemany("INSERT INTO lines(day_id,at,text) VALUES(?,?,?)", [(i, r["at"], r["text"]) for r in scene])
    con.execute("""INSERT INTO moments(day_id,at,first,last,line,kind,state,scene,action,proof,ask)
        VALUES(?,0,1,3,2,'收银复核','做了','小票未打印',?,'请再试试',?)""",
                (i, action, json.dumps(skills.PRACTICES["收银复核"])))
    audio.put(con, i, state="完成")


def open_day():
    app = AppTest.from_file(str(ROOT / "retail_app.py"), default_timeout=45).run()
    app.selectbox(key="shop_pick").set_value(shop).run()
    app.button(key="nav_day").click().run()
    assert not app.exception, app.exception
    return app


app = open_day()
assert app.text_input(key="confirm_1_1_0").value == ""
assert any("S0801" in r.value for r in app.caption)
with patch.object(model, "ask", return_value=({"结果原话": "L3"}, {})):
    app.button(key="day_confirm").click().run()
key = "confirm_1_1_1"
assert not app.exception and app.text_input(key=key).value == result
app.button(key=key+"_blank").click().run()
assert app.text_input(key=key).value == "" and audio.get(i)["moments"][0]["proof"] == result
app.button(key=key+"_reset").click().run()
assert app.text_input(key=key).value == result

# 模拟复听未能核实且生成服务暂不可用。恢复后可重试，转写和核实方法均需主动选用。
with closing(audio.connect()) as con, con:
    con.execute("UPDATE moments SET proof='', proof_info=?, proof_edit=NULL",
                (json.dumps(dict(choices=[], pending=result)),))
app = open_day()
with patch.object(model, "ask", side_effect=model.ModelUnavailable("离线")):
    app.button(key=key+"_generate").click().run()
    assert any("手动补充或留空" in w.value for w in app.warning)
with patch.object(model, "ask", return_value=(fake_options, {})):
    app.button(key=key+"_generate").click().run()
assert app.text_input(key=key).value == ""
app.button(key=key+"_pending").click().run()
assert app.text_input(key=key).value == result
app.button(key=key+"_option_1").click().run()
assert app.text_input(key=key).value == options[1]
app.checkbox(key="day_use_1").check().run()
app.button(key="day_send").click().run()
assert app.session_state["skill_day"]["drafts"][0]["proof_source"] == "店长选用的 AI 核实方法"
app.button(key="nav_day").click().run()
edited = "核对小票、支付记录与顾客手机上的金额"
app.text_input(key=key).input(edited).run()
assert not app.exception and audio.get(i)["moments"][0]["proof_edit"] == edited
app = open_day()
assert app.text_input(key=key).value == edited
app.checkbox(key="day_use_1").check().run()
app.button(key="day_send").click().run()
assert next(t for t in app.text_input if t.label == "怎么确认有效").value == edited
assert app.session_state["skill_day"]["drafts"][0]["proof_source"] == "店长补充"
app.button(key="nav_day").click().run()
app.button(key=key+"_blank").click().run()
assert audio.get(i)["moments"][0]["proof_edit"] == ""
app.checkbox(key="day_use_1").check().run()
app.button(key="day_send").click().run()
assert not next(t for t in app.text_input if t.label == "怎么确认有效").value
next(c for c in app.checkbox if "已核对" in c.label).check()
next(t for t in app.text_input if "由店长写" in t.label).input("避免重复扣费")
app.text_input(key="skill_manager").input("店长A")
app.button(key="skill_publish").click().run()
assert not app.exception and not app.error, (app.exception, app.error)
published = skills.current(db)["items"][0]
assert not published["proof"] and not published["proof_source"]
print("确认栏通过，覆盖原话与反例、门店和日期隔离、经营参考、旧记录、候选、修改、留空与发布")
