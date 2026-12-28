"""临时 SQLite 真备份与恢复。真实门店库、备份和录音各自保持隔离。"""
import os
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import retail_backup as backup
import retail_data as data
import retail_month as month
import retail_pos as pos
import retail_shops as shops
import retail_skills as skills


def reject(call, *args):
    try:
        call(*args)
    except backup.ERRORS:
        return
    raise AssertionError("应拒绝本次操作")


def flow(n):
    return month.encode(month.FLOW_FIELDS, [(day, h, n) for h in shops.hours(cfg)])


def total():
    return sum(data.load(path, day, cfg)[0]["客流"])


def rev():
    return data.prepare(path, shop)


def open_app():
    return AppTest.from_file(str(ROOT / "retail_app.py"), default_timeout=30).run()


def choose(item):
    app.selectbox(key="backup_pick").select(item.file.name).run()
    assert not app.exception, app.exception


def restore_selected():
    def submit():
        return next(b for b in app.button if str(b.key).startswith("restore_"))
    assert submit().disabled
    next(c for c in app.checkbox if str(c.key).startswith("confirm_")).check().run()
    assert not submit().disabled
    submit().click().run()
    assert not app.exception and not app.error, (app.exception, app.error)


with TemporaryDirectory() as root:
    os.environ["COGTRACE_RETAIL_DB"] = root + "/test.db"
    os.environ["COGTRACE_DAY_DIR"] = root + "/audio"
    os.environ.pop("COGTRACE_BACKUP_DIR", None)
    shop, other = list(shops.SHOPS)[:2]
    path, other_path = month.location(shop), month.location(other)
    cfg = shops.load(path, shop)
    day = date(2026, 12, 29)
    # 原有表在升级时留下，WAL 模式下提交内容也进入快照。
    version = skills.publish(path, day, "A", skills.EXAMPLE, skills.COMPARE, skills.preset(), "人工")
    with closing(sqlite3.connect(path)) as con:
        assert con.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        rev()
        daily = backup.ensure(path, shop)
        assert daily.kind == "daily" and backup.ensure(path, shop) == daily
        assert len(backup.history(path)) == 1
        data.save(path, day, cfg, "客流", [flow(4)])
        receipts, stocks = pos.samples(day, cfg)
        data.save(path, day, cfg, "收银与库存", [receipts, stocks])
        data.save(path, day, cfg, "月度台账", [month.sample(day, cfg["staff"])])
        inputs, saved, _ = data.load(path, day, cfg)
        cash = inputs["收银与库存"]
        pos.handovers(path, cash, (0, "已核对", "原单", "A"))
        scope = "imported_" + saved["月度台账"][1]
        month.save(path, scope, day, "M01", skills.current(path), "收银复核", "独立做到", "原单", "", "A")
        target = backup.history(path)[0]
        assert target.kind == "auto" and backup.inspect(path, shop, target) == (1, str(day), str(day))
        assert not (target.file.stat().st_mode & 0o077)
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    old = rev()
    data.save(path, day, cfg, "客流", [flow(7)])
    current = total()
    assert current == 7 * len(shops.hours(cfg))
    shops.save(path, 9, 18, 10, [("E1", 9, 16, 6, True, 9)])
    reject(backup.restore, path, shop, target, old)  # 别的标签页修改过
    data.prepare(other_path, other)
    reject(backup.restore, other_path, other, target, data.prepare(other_path, other))
    # 即使有人把备份搬到另一家店目录，仍需核对库内门店。
    backup.manual(other_path, other)
    shutil.copyfile(target.file, backup.folder(other_path) / target.file.name)
    moved = next(s for s in backup.history(other_path) if s.file.name == target.file.name)
    reject(backup.restore, other_path, other, moved, data.prepare(other_path, other))
    assert not data.dates(other_path)
    broken = backup.manual(path, shop)
    broken.file.write_bytes(b"bad")
    reject(backup.restore, path, shop, broken, rev())
    assert total() == current
    with patch.object(backup, "_make", side_effect=OSError("无法写入")):
        reject(backup.restore, path, shop, target, rev())
    assert total() == current
    undo = backup.restore(path, shop, target, rev())
    assert undo.kind == "before" and rev() == old
    assert data.load(path, day, cfg)[0] == inputs and not shops.load(path, shop)["own"]
    assert skills.current(path)["version"] == version
    assert month.reviews(path, scope, day, "M01")[0]["state"] == "独立做到"
    assert pos.handovers(path, cash)[0]["manager"] == "A"
    backup.restore(path, shop, undo, rev())
    assert total() == current and shops.load(path, shop)["own"]
    shops.reset(path)
    # 备份盘离线时仍然能保存，盘重新上线后补备份。日期以机器时钟为准。
    with patch.dict(os.environ, {"COGTRACE_BACKUP_DIR": root + "/offline"}):
        with patch.object(backup.logging.Logger, "warning") as log:
            assert data.save(path, day, cfg, "客流", [flow(12)])
            assert log.called
        assert total() == 12 * len(shops.hours(cfg))
        reject(backup.ensure, path, shop)
        app = open_app()
        assert not app.exception and any("备份未完成" in w.value for w in app.warning)
        assert not (Path(root) / "offline").exists()
        (Path(root) / "offline").mkdir()
        app.button(key="backup_retry").click().run()
        assert not app.exception and not app.warning and backup.history(path)[0].revision == rev()
    # 新的一天首次访问补做每日备份，同一天再次访问只读。保留策略不会清理手动备份。
    manual = backup.manual(path, shop)
    real_now = datetime.now()
    with patch.object(backup, "datetime", wraps=datetime) as clock:
        for i in range(1, 18):
            clock.now.return_value = real_now + timedelta(days=i)
            assert backup.ensure(path, shop).kind == "daily"
            backup.ensure(path, shop)
    assert len([s for s in backup.history(path) if s.kind == "daily"]) == 14
    assert manual in backup.history(path)
    for n in range(1, 14):
        data.save(path, day, cfg, "客流", [flow(n)])
    assert len([s for s in backup.history(path) if s.kind == "auto"]) == 10
    assert manual in backup.history(path)
    assert not list(backup.folder(path).glob(".writing-*"))

with TemporaryDirectory() as root:
    os.environ["COGTRACE_RETAIL_DB"] = root + "/app.db"
    os.environ["COGTRACE_DAY_DIR"] = root + "/audio"
    path = month.location(shop)
    rev()
    data.save(path, day, cfg, "客流", [flow(81)])
    app = open_app()
    app.button(key="backup_now").click().run()
    assert not app.exception and app.success
    chosen = backup.history(path)[0]
    assert chosen.kind == "manual"
    data.save(path, day, cfg, "客流", [flow(13)])
    app.run()
    assert app.session_state["imports"]["客流"][0] == 13
    choose(chosen)
    restore_selected()
    assert app.session_state["imports"]["客流"][0] == 81
    choose(next(i for i in backup.history(path) if i.kind == "before"))
    restore_selected()
    assert app.session_state["imports"]["客流"][0] == 13
    chosen.file.write_bytes(b"broken")
    choose(chosen)
    assert app.error and not any(str(b.key).startswith("restore_") for b in app.button)
    assert total() == 13 * len(shops.hours(cfg))
    # 主库损坏时，恢复入口应能独立工作，还要保留原文件。主库丢失时不创建空库。
    valid = backup.ensure(path, shop)
    reject(backup.recover, path, shop, valid)
    path.write_bytes(b"not a valid database")
    app = open_app()
    assert not any(b.key == "backup_now" for b in app.button)
    assert not app.exception and any("缺失或损坏" in x.value for x in app.error)
    choose(valid)
    restore_selected()
    assert total() == 13 * len(shops.hours(cfg))
    assert next(path.parent.glob("保留损坏库-*/*.db")).read_bytes() == b"not a valid database"
    path.unlink()
    app = open_app()
    assert not path.exists() and not app.exception
    choose(valid)
    restore_selected()
    assert total() == 13 * len(shops.hours(cfg))
    # 非首页默认店恢复后仍留在本店，不混入其他店的记录。
    next(w for w in (*app.selectbox, *app.segmented_control) if w.key == "shop_pick").set_value(other).run()
    app.button(key="backup_now").click().run()
    other_copy = backup.history(month.location(other))[0]
    choose(other_copy)
    restore_selected()
    assert app.session_state["shop_pick"] == other and not app.session_state["imports"]
    assert total() == 13 * len(shops.hours(cfg))
print("备份恢复通过，含 WAL、自动与手动、异盘失败重试、保留策略、损坏与跨店拒绝、恢复前保护和界面撤回")
