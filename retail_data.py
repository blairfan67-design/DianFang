"""按营业日保存导入文件。每店独立库，小票和库存始终是同一行、同一批。"""
import csv
import io
import sqlite3
from contextlib import closing
from datetime import date
from hashlib import sha256

import retail_backup as backup
import retail_month as month
import retail_pos as pos
import retail_shops as shops

GROUPS = ("客流", "收银与库存", "月度台账")


def prepare(path, shop):
    """原有库只增表。库内也标明门店，防止错用其他店的备份。"""
    new = not path.exists()
    with closing(sqlite3.connect(path)) as db, db:
        if new:
            path.chmod(0o600)
        db.execute("""CREATE TABLE IF NOT EXISTS store_info (
            id INTEGER PRIMARY KEY CHECK(id=1), shop TEXT NOT NULL,
            revision TEXT NOT NULL DEFAULT (lower(hex(randomblob(8)))))""")
        row = db.execute("SELECT shop,revision FROM store_info").fetchone()
        if not row:
            db.execute("INSERT OR IGNORE INTO store_info(id, shop) VALUES(1, ?)", (shop,))
            row = db.execute("SELECT shop,revision FROM store_info").fetchone()
        if row[0] != shop:
            raise ValueError("数据库属于其他门店，已停止读取，请检查本店数据库。")
        db.execute("""CREATE TABLE IF NOT EXISTS business_imports (
            day TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('客流','收银与库存','月度台账')),
            content BLOB NOT NULL, stock BLOB, fingerprint TEXT NOT NULL, saved_at TEXT NOT NULL,
            PRIMARY KEY(day, kind), CHECK((kind='收银与库存') = (stock IS NOT NULL)))""")
        db.execute("""CREATE TABLE IF NOT EXISTS todo_done (day TEXT NOT NULL, item TEXT NOT NULL,
            changed TEXT NOT NULL DEFAULT (datetime('now','localtime')), PRIMARY KEY(day, item))""")
        return row[1]


def dates(path):
    with closing(sqlite3.connect(path)) as db:
        return [date.fromisoformat(row[0]) for row in
                db.execute("SELECT DISTINCT day FROM business_imports ORDER BY day DESC")]


def _required(data, fields, label):
    # POS 导出常带额外的顾客信息。标准模板保留原字节，额外列不进入数据库和备份。
    try:
        header = next(csv.reader(io.StringIO(data.decode("utf-8-sig")), strict=True), None)
    except (UnicodeDecodeError, csv.Error) as e:
        raise ValueError(f"{label}请使用 UTF-8 CSV。") from e
    if header == list(fields):
        return data
    return month.encode(fields, ([row[k] for k in fields] for _, row in pos._rows(data, fields, label)))


def _parse(kind, values, day, cfg):
    if kind == GROUPS[0]:
        return month.flow_input(values[0], day, shops.hours(cfg))
    if kind == GROUPS[1]:
        return pos.analyze(day, *values, shop=cfg)
    if kind == GROUPS[2]:
        return month.aggregate(values[0], day, cfg["staff"])
    raise ValueError("未知的导入类型。")


def _fingerprint(values):
    return ".".join(sha256(value).hexdigest() for value in values)


def save(path, day, cfg, kind, values):
    """先做整批校验，再替换这一天的一组数据。完全相同的批次不重复写入。"""
    paired = kind == GROUPS[1]
    if len(values) != (2 if paired else 1):
        raise ValueError("请按所选类型上传完整的一组文件。")
    if paired:
        values = (_required(values[0], pos.RECEIPT_FIELDS, "小票"),
                  _required(values[1], pos.STOCK_FIELDS, "库存"))
    _parse(kind, values, day, cfg)
    with closing(sqlite3.connect(path)) as db, backup.write(db):
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT shop FROM store_info").fetchone()[0] != cfg["name"]:
            raise ValueError("门店已切换，请重新选择文件。")
        result = db.execute("""INSERT INTO business_imports VALUES(?,?,?,?,?,datetime('now','localtime'))
            ON CONFLICT(day,kind) DO UPDATE SET content=excluded.content, stock=excluded.stock,
                fingerprint=excluded.fingerprint, saved_at=excluded.saved_at
            WHERE fingerprint != excluded.fingerprint OR content != excluded.content
               OR stock IS NOT excluded.stock""",
            (day.isoformat(), kind, values[0], values[1] if paired else None, _fingerprint(values)))
        return result.rowcount == 1


def clear(path, day):
    """清掉这一天导入的经营数据，标准、复核和录音不动。清之前的内容在自动备份里。"""
    with closing(sqlite3.connect(path)) as db, backup.write(db):
        db.execute("DELETE FROM business_imports WHERE day=?", (day.isoformat(),))
        db.execute("DELETE FROM todo_done WHERE day=?", (day.isoformat(),))


def ticked(path, day):
    """这一天店长打过勾的待办。"""
    with closing(sqlite3.connect(path)) as db:
        return {row[0] for row in db.execute("SELECT item FROM todo_done WHERE day=?", (day.isoformat(),))}


def tick(path, day, item, done):
    """打勾只收起待办，不改小票、库存和核对记录。"""
    with closing(sqlite3.connect(path)) as db, backup.write(db):
        db.execute("INSERT OR IGNORE INTO todo_done(day,item) VALUES(?,?)" if done
                   else "DELETE FROM todo_done WHERE day=? AND item=?", (day.isoformat(), item))


def load(path, day, cfg):
    """按原始口径重建金额、交班批次和月报标识。设置变动后不删除不兼容的历史批次。"""
    inputs, saved, errors = {}, {}, {}
    with closing(sqlite3.connect(path)) as db:
        if db.execute("SELECT shop FROM store_info").fetchone()[0] != cfg["name"]:
            raise ValueError("门店和数据库不符。")
        for kind, first, stock, fingerprint, stamp in db.execute(
                "SELECT kind,content,stock,fingerprint,saved_at FROM business_imports WHERE day=?",
                (day.isoformat(),)):
            values = (first, stock) if stock is not None else (first,)
            saved[kind] = (stamp, fingerprint)
            if _fingerprint(values) != fingerprint:
                errors[kind] = "文件校验失败，请恢复备份或重新导入。"
                continue
            try:
                inputs[kind] = _parse(kind, values, day, cfg)
            except ValueError as exc:
                errors[kind] = str(exc)
    return inputs, saved, errors
