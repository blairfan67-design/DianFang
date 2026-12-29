"""拖文件进来：自动认表、按日期存。录音只检查交接，不真转写。"""
import io
import os
import sys
import tempfile
import time
from datetime import date, datetime
from pathlib import Path

import openpyxl
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = tempfile.TemporaryDirectory()
os.environ["COGTRACE_RETAIL_DB"] = tmp.name + "/shop.db"
os.environ["COGTRACE_DAY_DIR"] = tmp.name + "/audio"
os.environ.pop("COGTRACE_BACKUP_DIR", None)
import retail_data as data
import retail_intake as intake
import retail_month as month
import retail_pos as pos
import retail_shops as shops

SHOP, OTHER = "咖啡研究院", "飞虎博物馆和文创店"
db = month.location(SHOP)
data.prepare(db, SHOP)
cfg = shops.load(db, SHOP)
day = date(2026, 12, 26)
flow = month.encode(month.FLOW_FIELDS, [(day, h, f) for h, f in zip(shops.hours(cfg), cfg["flow"])])
receipts, stock = pos.samples(day, cfg)
ledger = month.sample(day, cfg["staff"])

# 认表：文件名随便叫；GBK、列的顺序打乱、多出来的列都行，多出来的列不带进来
rows = [r.split(",") for r in receipts.decode("utf-8-sig").splitlines()]
messy = "\r\n".join(",".join([*reversed(r), "顾客电话" if not n else "13800000000"]) for n, r in enumerate(rows)).encode("gb18030")
kind, when, clean, n = intake.recognize("导出 (3).CSV", messy)[0]
assert (kind, when, n) == ("收银小票", day, len(rows) - 1) and "13800000000".encode() not in clean
assert pos.analyze(day, clean, stock, cfg)["net"] == pos.analyze(day, receipts, stock, cfg)["net"]

# 一个 Excel 里放两张表，日期和时间是 Excel 自己的格式
book = openpyxl.Workbook()
one, two = book.active, book.create_sheet("库存")
for n, r in enumerate(rows):
    one.append(r if not n else [r[0], int(r[1]), datetime.fromisoformat(r[2]), *r[3:6], int(r[6]), float(r[7]), float(r[8])])
for n, r in enumerate(x.split(",") for x in stock.decode("utf-8-sig").splitlines()):
    two.append(r if not n else [datetime.fromisoformat(r[0]), r[1], r[2], *map(float, r[3:])])
out = io.BytesIO()
book.save(out)
good, bad = intake.take(db, cfg, [("今天.xlsx", out.getvalue())])
assert not bad and good[0][1] == day
got = data.load(db, day, cfg)[0]["收银与库存"]
want = pos.analyze(day, receipts, stock, cfg)
assert all(got[k] == want[k] for k in ("net", "due", "sales", "low", "mismatch", "hourly", "alerts"))
data.clear(db, day)
assert not data.dates(db)

# 有问题的说清楚，好的照样存
for files, word in ((([("a.csv", receipts)]), "还差"), ([("a.csv", b"\x00\x01,x\n1,2")], "认不出"), ([("a.xlsx", b"bad")], "打不开"),
                    ([("a.csv", flow.replace(b",8,", b",7,", 1))], "拖错了店"), ([("a.csv", receipts), ("b.csv", pos.samples(day, shops.SHOPS[OTHER])[1])], OTHER)):
    good, bad = intake.take(db, cfg, files)
    assert not good and word in bad[0], (word, bad)
assert not data.dates(db)
good, bad = intake.take(db, cfg, [("坏.csv", b"x,y\n1,2"), ("客流.csv", flow), ("又一份.csv", flow)])
assert len(good) == 1 and len(bad) == 2 and list(data.load(db, day, cfg)[0]) == ["客流"]

data.clear(db, day)

# 页面：空的 → 一起拖 → 出结果 → 清空后又是空的
# 录音看文件名里的日期分天，一天一天排队听
order = []


class Done:
    def wait(self):
        order.append("听完")


real, intake.audio.start = intake.audio.start, lambda i: order.append(intake.audio.get(i)["day"]) or Done()
ids = intake.hear(cfg, day, [("2026-12-25_录音.m4a", b"b"), ("录音.m4a", b"c"), ("2026-12-24_录音.m4a", b"a"), ("20261224_下午.m4a", b"a")])
for _ in range(100):
    if len(order) == 6:
        break
    time.sleep(.05)
assert order == ["2026-12-24", "听完", "2026-12-25", "听完", "2026-12-26", "听完"], order
assert [intake.audio.get(i)["day"] for i in ids] == ["2026-12-24", "2026-12-25", "2026-12-26"]
assert intake.dated("编号20269988.m4a", day) == day
intake.audio.start = real

heard = []
shown = lambda: any(str(b.key) in ("home_shifts", "home_cash") for b in app.button)


def listen(cfg, day, files):
    heard.append((cfg["name"], day, [n for n, _ in files]))
    return [intake.audio.add(day, cfg["name"], "M01", 0, [(n, io.BytesIO(b)) for n, b in files])]


intake.hear, intake.audio.asr.missing = listen, lambda: ""
app = AppTest.from_file(str(ROOT / "retail_app.py"), default_timeout=30)
app.query_params["shop"] = SHOP
app.run()
assert not app.exception and app.button(key="drop_go").disabled and not shown()


def drop(*files):
    next(u for u in app.file_uploader if str(u.key).startswith("drop_")).set_value(list(files))
    app.run()
    assert not app.exception


drop(("a.csv", flow, "text/csv"), ("b.csv", receipts, "text/csv"), ("c.csv", stock, "text/csv"), ("d.csv", ledger, "text/csv"), ("e.m4a", b"x", "audio/mp4"))
assert app.button(key="drop_go").disabled  # 录音要先确认已经告诉员工和顾客
app.checkbox(key="drop_ok").check().run()
app.button(key="drop_go").click().run()
assert not app.exception and not app.error, (app.exception, app.error)
assert app.session_state["business_day"] == day and set(app.session_state["imports"]) == set(data.GROUPS)
assert heard == [(SHOP, day, ["e.m4a"])] and any("已导入 12-26" in m.value for m in app.success)
app.button(key="day_clear").click().run()
assert not app.exception and app.session_state["imports"] == {} and not shown() and app.button(key="drop_go").disabled
drop(("a.csv", receipts, "text/csv"))
app.button(key="drop_go").click().run()
assert not app.exception and any("还差" in e.value for e in app.error) and not app.session_state["imports"]
# 几天一起拖：分开存，停在最新一天；右上角可以换日期；再拖新一天会自动切过去
def daily(d):
    r, s = pos.samples(d, cfg)
    f = month.encode(month.FLOW_FIELDS, [(d, h, n) for h, n in zip(shops.hours(cfg), cfg["flow"])])
    return [(f"{d}_{n}.csv", b, "text/csv") for n, b in (("客流", f), ("小票", r), ("库存", s), ("台账", month.sample(d, cfg["staff"])))]


days = [day.replace(day=n) for n in (24, 25, 27)]
drop(*daily(days[0]), *daily(days[1]))
app.button(key="drop_go").click().run()
assert not app.exception and not app.error and app.session_state["business_day"] == days[1] and data.dates(db) == [days[1], days[0]]
drop(*daily(days[2]))
app.button(key="drop_go").click().run()
assert not app.exception and app.session_state["business_day"] == days[2] and app.selectbox(key="day_top").value == days[2]
app.selectbox(key="day_top").select(days[0]).run()
assert not app.exception and app.session_state["business_day"] == days[0] and len(app.session_state["imports"]) == 3
app.button(key="nav_cash").click().run()
assert not app.exception and app.session_state["business_day"] == days[0]
print("拖拽导入测试通过，含 GBK、Excel、多余列、缺一份、拖错店、录音交接和清空重来")
