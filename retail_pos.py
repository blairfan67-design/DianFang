"""店长对账。核对同日 CSV，不接真实 POS，不收款或写回结算、库存。"""
import csv
import hashlib
import io
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from decimal import Decimal

import retail_backup as backup

RECEIPT_FIELDS = ("小票号", "行号", "时间", "类型", "员工", "SKU", "数量", "应收", "实收")
STOCK_FIELDS = ("日期", "SKU", "品名", "期初", "入库", "实盘", "预警线")
NOTE = ("只读文件核对，不连接 POS 或写回结算。小票应实差不代表钱箱差额。"
        "每行填写折后应收和实收的金额绝对值，退货按原额冲减、商品全部回库。")


def _csv(fields, rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(fields)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


HOURS = tuple(range(9, 19))


def samples(day, shop=None):
    """配套模拟小票与闭店盘点表。每一次调用都是同一份演示场景。"""
    products = [("P01", 30), ("P02", 8), ("P03", 3), ("P04", 18)]
    lines = []
    counts = (3, 6, 12, 16, 6, 7, 12, 14, 15, 5)
    staff = ("M01", "M01", "M01", "M01", "M03", "M01", "M01", "M05", "M05", "M05")
    hours = HOURS
    if shop:  # 各店换成自己的商品、时段和收银员；每六位进店的人大约开一张小票
        hours = tuple(range(shop["open"], shop["close"]))
        products = [(f"P{n:02d}", price) for n, (_, price) in enumerate(shop["goods"], 1)]
        counts = [max(1, n // 6) for n in shop["flow"]]
        tills = [p for p, v in shop["staff"].items() if v["cashier"]] or list(shop["staff"])
        staff = [next((p for p in tills if h in shop["staff"][p]["fixed"]), tills[0]) for h in hours]
    odd = f"S{hours[len(hours) // 3]:02d}01"  # 埋一张少收 2 元的小票
    for hour, n in zip(hours, counts):
        for i in range(n):
            ticket = f"S{hour:02d}{i+1:02d}"
            stamp = f"{day} {hour:02d}:{i*60//n:02d}"
            sku, price = products[(hour + i) % len(products)]
            paid = price - 2 if ticket == odd else price
            lines.append((ticket, 1, stamp, "销售", staff[hour-hours[0]], sku, 1, price, paid))
            if i == 1:
                lines.append((ticket, 2, stamp, "销售", staff[hour-hours[0]], "P03", 2, 2 * products[2][1], 2 * products[2][1]))
    lines.append(("R01", 1, f"{day} {hours[-2]:02d}:57", "退货", staff[-1], "P01", 1, products[0][1], products[0][1]))
    if shop:
        sold = {f"P{n:02d}": sum(r[6] * (1 if r[3] == "销售" else -1) for r in lines if r[5] == f"P{n:02d}") for n in range(1, 5)}
        # 每行：闭店实盘、盘亏、预警线。P02 埋一处盘亏 2 件，P03 卖空
        return _csv(RECEIPT_FIELDS, lines), _csv(STOCK_FIELDS, [(day, sku, name, sold[sku] + left + lost, 0, left, warn)
                for (sku, _), (name, _), (left, lost, warn) in zip(products, shop["goods"], ((18, 0, 6), (6, 2, 6), (0, 0, 8), (26, 0, 8)))])
    # 独立给出实盘数量，不用计算出的账面数充当实盘。
    stock = [(day, "P01", "帆布袋", 40, 0, 18, 6),
             (day, "P02", "城市明信片", 30, 0, 6, 6),
             (day, "P03", "矿泉水", 36, 10, 0, 8),
             (day, "P04", "文创冰箱贴", 50, 0, 26, 8)]
    return _csv(RECEIPT_FIELDS, lines), _csv(STOCK_FIELDS, stock)


def _rows(blob, fields, kind):
    if not isinstance(blob, bytes):
        raise ValueError(f"{kind}需要 CSV 文件")
    try:
        reader = csv.reader(io.StringIO(blob.decode("utf-8-sig"), newline=""), strict=True)
        header = [h.strip() for h in next(reader, [])]
        if len(header) != len(set(header)):
            raise ValueError(f"{kind}有重复的列名")
        missing = [h for h in fields if h not in header]
        if missing:
            raise ValueError(f"{kind}缺少列 {'、'.join(missing)}")
        for line in reader:
            if not line:
                continue
            where = f"{kind}第 {reader.line_num} 行"
            if len(line) != len(header):
                raise ValueError(f"{where}的列数与表头不一致")
            row = dict(zip(header, (cell.strip() for cell in line)))
            for key in fields:
                if not row[key]:
                    raise ValueError(f"{where}的“{key}”为空")
            yield where, row
    except UnicodeDecodeError as exc:
        raise ValueError(f"{kind}请另存为 UTF-8 CSV 后上传") from exc
    except csv.Error as exc:
        raise ValueError(f"{kind} CSV 格式有误，检查引号和分隔符") from exc


def _integer(row, key, where, positive=False):
    value = row[key]
    if not re.fullmatch(r"[0-9]{1,12}", value) or (positive and not int(value)):
        raise ValueError(f"{where}的“{key}”须为{'正' if positive else '非负'}整数")
    return int(value)


def _money(row, key, where):
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", row[key]):
        raise ValueError(f"{where}的“{key}”须为非负金额，最多两位小数，退货也填正数")
    return Decimal(row[key]).quantize(Decimal("0.01"))


def _stamp(value, day, where, hours):
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        stamp = None
    if not stamp or not re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?", value):
        raise ValueError(f"{where}的时间请按 YYYY-MM-DD HH:MM 填写，可含秒")
    if stamp.date() != day or stamp.hour not in hours:
        raise ValueError(f"{where}不在 {day} 营业时段内（{hours[0]:02d}:00 起，{hours[-1] + 1}:00 前）")
    return stamp.strftime("%H:%M:%S")


def _inventory(blob, day):
    items = {}
    for where, row in _rows(blob, STOCK_FIELDS, "库存"):
        if row["日期"] != day.isoformat():
            raise ValueError(f"{where}的日期须为 {day}")
        sku = row["SKU"]
        if sku in items:
            raise ValueError(f"{where}的 SKU 重复，请按商品汇总后导入")
        item = {"SKU": sku, "品名": row["品名"]}
        for key in ("期初", "入库", "实盘", "预警线"):
            item[key] = _integer(row, key, where)
        item["净售"] = 0
        items[sku] = item
    if not items:
        raise ValueError("库存表没有盘点记录")
    return items


def _tickets(blob, day, items, hours):
    tickets, seen, details = {}, set(), []
    for where, row in _rows(blob, RECEIPT_FIELDS, "小票"):
        code, kind, sku = row["小票号"], row["类型"], row["SKU"]
        line = code, _integer(row, "行号", where, positive=True)
        if line in seen:
            raise ValueError(f"{where}的小票号和行号重复，请核对重复导出")
        seen.add(line)
        if sku not in items:
            raise ValueError(f"{where}的 SKU 在库存表中不存在")
        if kind not in ("销售", "退货"):
            raise ValueError(f"{where}的类型请填销售或退货")
        info = {"小票号": code, "时间": _stamp(row["时间"], day, where, hours), "类型": kind, "员工": row["员工"]}
        ticket = tickets.setdefault(code, {**info, "应收": Decimal(0), "实收": Decimal(0)})
        if any(ticket[k] != value for k, value in info.items()):
            raise ValueError(f"{where}与同一张小票的时间、类型或员工不一致")
        sign = 1 if kind == "销售" else -1
        num = sign * _integer(row, "数量", where, positive=True)
        items[sku]["净售"] += num
        detail = {**info, "行号": line[1], "SKU":sku, "品名":items[sku]["品名"], "净售": num}
        for key in ("应收", "实收"):
            detail[key] = sign * _money(row, key, where)
            ticket[key] += detail[key]
        details.append(detail)
    return sorted(tickets.values(), key=lambda x: x["时间"]), details


def analyze(day, receipts=None, stocks=None, shop=None):
    """两张表一并传入。两项均未传时才演示，导入失败时不回退到样例。"""
    demo = receipts is None and stocks is None
    if demo:
        receipts, stocks = samples(day, shop)
    elif receipts is None or stocks is None:
        raise ValueError("请同时导入当日小票明细和库存快照")
    hours = tuple(range(shop["open"], shop["close"])) if shop else HOURS
    items = _inventory(stocks, day)
    tickets, details = _tickets(receipts, day, items, hours)
    # 不同营业日、不同文件、内置样例与导入副本均各自交班，不能沿用另一批的结论。
    batch = f"{day}:{demo}:{hashlib.sha256(receipts).hexdigest()}:{hashlib.sha256(stocks).hexdigest()}"
    hourly, alerts, staff = [0] * len(hours), [], {}
    due = net = Decimal("0.00")
    for t in tickets:
        due += t["应收"]
        net += t["实收"]
        t["差异"] = t["实收"] - t["应收"]
        if t["差异"]:
            alerts.append({"类型": "小票应实差", "对象": t["小票号"], "情况": f"{t['时间']} 差额 {t['差异']:+.2f} 元",
                           "建议": "核对折扣、支付流水与退款记录"})
        if t["类型"] == "销售":
            hourly[int(t["时间"][:2]) - hours[0]] += 1
        person = staff.setdefault(t["员工"], {"员工": t["员工"], "销售单": 0, "退货单": 0, "净实收": Decimal(0)})
        person[t["类型"] + "单"] += 1
        person["净实收"] += t["实收"]
    cash_alerts = len(alerts)
    low = mismatch = 0
    for item in items.values():
        state = []
        item["账面"] = item["期初"] + item["入库"] - item["净售"]
        item["差异"] = item["实盘"] - item["账面"]
        name = item["SKU"] + " · " + item["品名"]
        if item["差异"]:
            mismatch += 1
            state.append("盘点差异")
            alerts.append({"类型": state[-1], "对象": name, "情况": f"实盘较账面 {item['差异']:+d} 件",
                           "建议": "复盘并核对入库、退货、报损和调拨记录"})
        if item["实盘"] <= item["预警线"]:
            low += 1
            state.append("缺货" if not item["实盘"] else "库存预警")
            alerts.append({"类型": state[-1], "对象": name, "情况": f"实盘 {item['实盘']} 件，预警线 {item['预警线']} 件",
                           "建议": "确认可售库存与在途数量，再决定补货"})
        item["状态"] = "、".join(state) or "正常"
    return dict(demo=demo, batch=batch, details=details, net=net, due=due, gap=net-due, sales=sum(hourly), returns=len(tickets)-sum(hourly),
                hourly=hourly, receipts=tickets, stock=list(items.values()), staff=list(staff.values()),
                alerts=alerts, cash_alerts=cash_alerts, low=low, mismatch=mismatch)


STATES = ("待核对", "交下一班", "已核对")


def handovers(path, cash, update=None):
    """只追加店长交班说明，报表金额和库存始终来自导入文件。"""
    with closing(sqlite3.connect(path)) as con:
        con.row_factory = sqlite3.Row
        con.execute("""CREATE TABLE IF NOT EXISTS handovers (
            id INTEGER PRIMARY KEY, batch TEXT, item INTEGER, state TEXT,
            evidence TEXT, manager TEXT, changed TEXT DEFAULT (datetime('now','localtime')))""")
        if update:
            item, state, note, manager = update
            if item not in range(len(cash["alerts"])) or state not in STATES:
                raise ValueError("请重新选择本批提醒。")
            if not note.strip() or not manager.strip():
                raise ValueError("请记录核对依据或交班事项，并填写店长代号。")
            with backup.write(con):
                con.execute("INSERT INTO handovers(batch,item,state,evidence,manager) VALUES (?,?,?,?,?)",
                        (cash["batch"], item, state, note.strip(), manager.strip()))
        return [dict(r) for r in con.execute("SELECT * FROM handovers WHERE batch=? ORDER BY id", (cash["batch"],))]
