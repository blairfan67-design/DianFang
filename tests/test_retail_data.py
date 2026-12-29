"""隔离临时库，测试真实上传入口、重开页面及按门店/营业日读取。"""
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import date
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import retail_data as data
import retail_month as month
import retail_pos as pos
import retail_shops as shops


def check(app):
    assert not app.exception, app.exception
    return app


def open_app():
    return check(AppTest.from_file(str(ROOT / "retail_app.py"), default_timeout=30).run())


def click(key):
    return check(app.button(key=key).click().run())


def upload(group, *files):
    app.radio(key="file_kind").set_value(group).run()
    for i, value in enumerate(files):
        [u for u in app.file_uploader if str(u.key).startswith("input_")][i].set_value([(f"{i}.csv", value, "text/csv")])
    check(app.run())
    click("apply_source")


with TemporaryDirectory() as temp:
    os.environ["COGTRACE_RETAIL_DB"] = temp + "/test.db"
    os.environ["COGTRACE_DAY_DIR"] = temp + "/audio"
    os.environ.pop("COGTRACE_BACKUP_DIR", None)
    shop, other = list(shops.SHOPS)[:2]
    path = month.location(shop)
    cfg = shops.load(path, shop)
    day = date(2026, 12, 29)
    yesterday = day.replace(day=28)
    flow = month.encode(month.FLOW_FIELDS, [(day, h, h + 100) for h in shops.hours(cfg)])
    receipt = pos._csv(pos.RECEIPT_FIELDS, [("B1", 1, f"{day} 11:22", "销售", "M01", "007", 1, "1.10", "0.90")])
    stock = pos._csv(pos.STOCK_FIELDS, [(day, "007", "礼盒", 3, 0, 2, 1)])
    ledger = month.encode(month.MONTH_FIELDS, [(yesterday, "M01", 6, 5, 3, 0, 1, 1), (day, "M01", 6, 6, 4, 0, 1, 1)])
    app = open_app()
    check(app.date_input[0].set_value(day).run())
    upload("客流", flow)
    upload("收银与库存", receipt, stock)
    upload("月度台账", ledger)
    assert not app.error
    expected = app.session_state["imports"]
    assert expected["收银与库存"]["net"] == pos.Decimal("0.90")
    assert expected["月度台账"]["M01"]["收银单数"] == 7
    pos.handovers(path, expected["收银与库存"], (0, "已核对", "原单", "A"))
    assert not data.save(path, day, cfg, "客流", [flow])
    with closing(sqlite3.connect(path)) as con:
        assert con.execute("SELECT COUNT(*) FROM business_imports").fetchone()[0] == 3

    # 独立进程在覆盖同日数据的事务内退出，不执行 Python 清理或回滚。
    crash = """import os, sqlite3, sys
import retail_backup
db = sqlite3.connect(sys.argv[1])
with retail_backup.write(db):
    db.execute("UPDATE business_imports SET content=zeroblob(3000000)")
    os._exit(43)
"""
    child = subprocess.run([sys.executable, "-B", "-c", crash, str(path)], cwd=ROOT, timeout=15)
    assert child.returncode == 43
    with closing(sqlite3.connect(path)) as con:
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert data.load(path, day, cfg)[0] == expected

    app = open_app()
    assert app.session_state["business_day"] == day
    assert app.session_state["imports"] == expected
    assert app.session_state["month_batch"] == sha256(ledger).hexdigest()
    click("nav_cash")
    assert app.dataframe[0].value.iloc[0]["交班状态"] == "已核对"
    upload("收银与库存", receipt.replace(b"0.90", b"0.20"), b"bad")
    assert app.error and data.load(path, day, cfg)[0] == expected
    click("clear_imports")
    assert not app.session_state["imports"]
    click("clear_imports")
    assert app.session_state["imports"] == expected
    check(app.date_input[0].set_value(yesterday).run())
    assert not app.session_state["imports"]
    upload("客流", flow.replace(str(day).encode(), str(yesterday).encode()))
    assert set(app.session_state["imports"]) == {"客流"}
    check(app.selectbox(key="saved_day").select(day).run())
    assert app.session_state["imports"] == expected and app.date_input[0].value == day
    check(next(w for w in (*app.selectbox, *app.segmented_control) if w.key == "shop_pick").set_value(other).run())
    assert not app.session_state["imports"] and not data.dates(month.location(other))
    check(next(w for w in (*app.selectbox, *app.segmented_control) if w.key == "shop_pick").set_value(shop).run())
    assert app.session_state["imports"] == expected
    try:
        data.prepare(path, other)
        raise AssertionError("不应接受其他店的数据库")
    except ValueError:
        pass
    # 改名册、营业时段后，不兼容的数据留在库里，恢复名册后可以重新使用。
    shops.save(path, 9, 18, 8, [("N07", 9, 17, 6, True, 9)])
    partial, kept, errors = data.load(path, day, shops.load(path, shop))
    assert set(errors) == {"月度台账", "客流"} and len(kept) == 3 and set(partial) == {"收银与库存"}
    shops.reset(path)
    assert data.load(path, day, shops.load(path, shop))[0] == expected
    extra = pos._csv((*pos.RECEIPT_FIELDS, "多余信息"), [
        ("B2", 1, f"{day} 11:22", "销售", "M01", "007", 1, 2, 2, "do-not-save")])
    assert data.save(path, day, cfg, "收银与库存", [extra, stock])
    assert b"do-not-save" not in path.read_bytes()
    assert data.load(path, day, cfg)[0]["收银与库存"]["net"] == 2
    assert data.dates(path) == [day, yesterday]
    data.tick(path, day, "核对小票｜差 3 元", True)
    data.tick(path, day, "核对小票｜差 3 元", True)
    assert data.ticked(path, day) == {"核对小票｜差 3 元"} and not data.ticked(path, yesterday)
    data.prepare(path, shop)  # 重开后还在
    assert data.ticked(path, day)
    data.tick(path, day, "核对小票｜差 3 元", False)
    assert not data.ticked(path, day) and data.load(path, day, cfg)[0]["收银与库存"]["net"] == 2
print("四类经营数据通过上传、重启、历史日期、门店隔离、批次复核、成对更新及坏文件保护测试")
