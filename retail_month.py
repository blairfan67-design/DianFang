"""店长工作台的客流与月度台账。各项按原始分母汇总，不合成个人分数。"""
import csv
import io
import os
import re
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

import retail_backup as backup

FLOW_FIELDS = ("日期", "小时", "预计进店人数")
METRICS = ("计划工时", "出勤工时", "收银单数", "核实差错单数", "应修课程", "已完成课程")
MONTH_FIELDS = ("日期", "员工", *METRICS)
STATES = ("独立做到", "提醒后做到", "明确没做", "证据不足", "无机会")


def location(shop=""):
    """每家店一个库，标准、复核、交班和名册都不会混。"""
    default = Path.home() / "Library/Application Support/CogTrace/retail.db"
    path = Path(os.environ.get("COGTRACE_RETAIL_DB", str(default)))
    path = path.with_name(f"{path.stem}_{shop}{path.suffix}") if shop else path
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def encode(fields, rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(fields)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def read(data, fields):
    if len(data) > 2_000_000:
        raise ValueError("请上传不超过 2 MB 的 CSV。")
    try:
        table = csv.reader(io.StringIO(data.decode("utf-8-sig")), strict=True)
        header = next(table, None)
        if header != list(fields):
            raise ValueError("请按照模板填写 " + "、".join(fields))
        rows = []
        for n, row in enumerate(table, 2):
            if not row:
                continue
            if len(row) != len(fields):
                raise ValueError(f"第 {n} 行列数不符。")
            try:
                day = date.fromisoformat(row[0])
            except ValueError:
                raise ValueError(f"第 {n} 行日期请写成 YYYY-MM-DD。") from None
            if not all(re.fullmatch(r"[0-9]{1,6}", v) for v in row[2:]):
                raise ValueError(f"第 {n} 行需要非负整数。")
            rows.append((day, row[1].strip(), *map(int, row[2:])))
    except (csv.Error, UnicodeDecodeError):
        raise ValueError("请重新导出 UTF-8 编码的 CSV。") from None
    if not rows:
        raise ValueError("没有可读取的记录。")
    return rows


def flow_input(data, day, hours=tuple(range(9, 19))):
    items = read(data, FLOW_FIELDS)
    if len(items) != len(hours) or any(d != day or not re.fullmatch(r"[0-9]{1,2}", h) or int(h) not in hours for d, h, _ in items):
        raise ValueError(f"需要 {day} 当天 {hours[0]} 至 {hours[-1]} 点共 {len(hours)} 行客流。")
    flow = {int(h): f for d, h, f in items}
    if len(flow) != len(hours):
        raise ValueError("客流时段重复或遗漏，请每小时只填一行。")
    return tuple(flow[h] for h in hours)


def sample(day, staff, today_sales=None):
    rows = []
    for n, (who, person) in enumerate(staff.items()):
        for i in range(1, day.day + 1):
            d = day.replace(day=i)
            if d != day and (i + n) % 7 in (0, 1):
                continue
            plan = person.get("hours", 6)
            actual = plan - int(n == 1 and i in (5, 19))
            sales = (17 + (i + n) % 13) if person["cashier"] else 0
            mistakes = int(bool(sales) and (i + 3*n) % 17 == 0)
            if d == day and today_sales is not None:
                sales, mistakes = today_sales.get(who, 0), 0
            course = int(i in (3, 12, 23))
            rows.append([d, who, plan, actual, sales, mistakes, course, int(course and (n % 2 == 0 or i != 12))])
    return encode(MONTH_FIELDS, rows)


def aggregate(data, day, staff):
    rows = read(data, MONTH_FIELDS)
    seen, totals = set(), {}
    for d, who, *values in rows:
        if not day.replace(day=1) <= d <= day:
            raise ValueError(f"仅核对 {day:%Y-%m} 月初至 {day} 的记录。")
        if who not in staff:
            raise ValueError("员工编号不在本店名册中，不能合并。")
        if (d, who) in seen:
            raise ValueError(f"{d} 的 {who} 重复，每人每天只保留一行。")
        seen.add((d, who))
        plan, actual, sales, mistakes, assigned, done = values
        if max(plan, actual) > 24 or mistakes > sales or done > assigned:
            raise ValueError(f"{d} 的 {who} 工时、差错或课程数量不合理。")
        total = totals.setdefault(who, dict.fromkeys(METRICS, 0))
        for k, v in zip(METRICS, values):
            total[k] += v
    return totals


def ratio(n, d):
    return f"{n / d:.1%}" if d else "无可比数据"


def connect(path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS monthly_review (
        scope TEXT, month TEXT, staff TEXT, version INTEGER, kind TEXT, state TEXT,
        evidence TEXT, next_action TEXT, manager TEXT, changed TEXT,
        PRIMARY KEY (scope, month, staff, version, kind))""")
    return db


def save(path, scope, day, staff, standard, kind, state, evidence, action, manager):
    if not standard or kind not in {i["kind"] for i in standard["items"]} or state not in STATES:
        raise ValueError("请选择本版已经核对的行为和观察结果。")
    if not manager.strip() or not evidence.strip():
        raise ValueError("请填写店长代号和可核对的依据，缺少证据时请注明原因。")
    if state in ("提醒后做到", "明确没做") and not action.strip():
        raise ValueError("请说明下一次要练习或观察什么。")
    with closing(connect(path)) as db, backup.write(db):
        db.execute("""INSERT OR REPLACE INTO monthly_review
          VALUES (?,?,?,?,?,?,?,?,?,datetime('now','localtime'))""",
          (scope, day.strftime("%Y-%m"), staff, standard["version"], kind, state,
           evidence.strip(), action.strip(), manager.strip()))


def reviews(path, scope, day, staff):
    with closing(connect(path)) as db:
        return [dict(r) for r in db.execute("""SELECT * FROM monthly_review
          WHERE scope=? AND month=? AND staff=? ORDER BY version DESC, kind""",
          (scope, day.strftime("%Y-%m"), staff))]
