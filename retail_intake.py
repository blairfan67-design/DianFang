"""把文件拖进工作台：认出每一份是什么，按日期存进本店。这里全是程序算的，不用 AI；录音另交给全天录音处理。"""
import csv
import io
import re
import threading
from datetime import date, datetime
from pathlib import Path

import day_audio as audio
import retail_data as data
import retail_month as month
import retail_pos as pos
import retail_shops as shops

TABLES = {"分时客流": month.FLOW_FIELDS, "收银小票": pos.RECEIPT_FIELDS, "库存快照": pos.STOCK_FIELDS, "月度台账": month.MONTH_FIELDS}
SOUND = tuple(audio.TYPES)
TYPES = ["csv", "xlsx", *SOUND]


def cell(v):
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d") if v.time() == v.time().min else v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def tables(name, blob):
    """读出表格的每一行。CSV 认 UTF-8 和国内收银系统常见的 GBK，Excel 每张表分开读。"""
    if name.lower().endswith(".xlsx"):
        import openpyxl
        try:
            book = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
            return [[[cell(v) for v in row] for row in sheet.iter_rows(values_only=True)] for sheet in book.worksheets]
        except Exception as e:  # 坏文件、加密文件的报错种类很多
            raise ValueError("这个 Excel 打不开，请另存为 CSV 再试。") from e
    for code in ("utf-8-sig", "gb18030"):
        try:
            return [[[v.strip() for v in row] for row in csv.reader(io.StringIO(blob.decode(code), newline=""), strict=True)]]
        except UnicodeDecodeError:
            continue
        except csv.Error as e:
            raise ValueError("这份 CSV 的格式坏了，请重新导出。") from e
    raise ValueError("这份 CSV 的文字编码认不出来，请重新导出。")


def recognize(name, blob):
    """看列名认出是哪种表。返回 [(种类, 日期, 只含所需列的 CSV, 行数)]。多出来的列（例如顾客电话）不带进来。"""
    if len(blob) > 10_000_000:
        raise ValueError("表格超过 10 MB，请只导出当天的。")
    out = []
    for rows in tables(name, blob):
        rows = [r for r in rows if any(r)]
        if not rows:
            continue
        head = rows[0]
        kind = next((k for k, need in TABLES.items() if set(need) <= set(head)), None)
        if not kind:
            continue
        need = TABLES[kind]
        if len(set(head)) != len(head) and any(head.count(f) > 1 for f in need):
            raise ValueError("有重复的列名。")
        at = [head.index(f) for f in need]
        body = [[r[i] if i < len(r) else "" for i in at] for r in rows[1:]]
        stamps = [m[0] for r in body if (m := re.match(r"\d{4}-\d{2}-\d{2}", r[need.index("时间" if kind == "收银小票" else "日期")]))]
        if not stamps:
            raise ValueError(f"认出是{kind}，但没有找到像 2026-12-28 这样的日期。")
        out.append((kind, date.fromisoformat(max(stamps)), month.encode(need, body), len(body)))
    if not out:
        raise ValueError("认不出是哪种表。需要的列名请看下面的样表。")
    return out


def other_shop(stock, cfg):
    """商品全是另一家店的，多半是拖错了店。"""
    names = {r["品名"] for _, r in pos._rows(stock, pos.STOCK_FIELDS, "库存")}
    if names & {g for g, _ in cfg["goods"]}:
        return None
    return next((s for s, v in shops.SHOPS.items() if s != cfg["name"] and names & {g for g, _ in v["goods"]}), None)


def take(db, cfg, files):
    """files 是 [(名字, 内容)]。能用的先存好，有问题的说清楚。返回 (存好的 [(说明, 日期)], 问题)。"""
    found, good, bad = {}, [], []
    for name, blob in files:
        try:
            for kind, day, body, n in recognize(name, blob):
                if (day, kind) in found:
                    bad.append(f"{name}：同一天的{kind}有两份，只用了第一份。")
                else:
                    found[day, kind] = (name, body, n)
        except ValueError as e:
            bad.append(f"{name}：{e}")
    groups = (("客流", ("分时客流",)), ("收银与库存", ("收银小票", "库存快照")), ("月度台账", ("月度台账",)))
    for day in sorted({d for d, _ in found}):
        for group, kinds in groups:
            have = [found.get((day, k)) for k in kinds]
            if not any(have):
                continue
            names = "、".join(h[0] for h in have if h)
            if not all(have):
                lack = "、".join(k for k, h in zip(kinds, have) if not h)
                bad.append(f"{names}：还差 {day} 的{lack}。小票和库存要一起拖进来才能对账。")
                continue
            try:
                if group == "收银与库存" and (wrong := other_shop(have[1][1], cfg)):
                    raise ValueError(f"这里面是{wrong}的商品，请先在上面换到那家店。")
                data.save(db, day, cfg, group, [h[1] for h in have])
            except ValueError as e:
                hint = "如果营业时间对不上，请看一下是不是拖错了店。" if group == "客流" else ""
                bad.append(f"{names}：{e}{hint}")
            else:
                good.append(("、".join(f"{k} {h[2]} 行" for k, h in zip(kinds, have)), day))
    return good, bad


def dated(name, day):
    """文件名里写了日期就用那一天，没写就算当前这一天。"""
    m = re.search(r"(20\d{2})[-_.年]?(\d{1,2})[-_.月]?(\d{1,2})", name)
    try:
        return date(*map(int, m.groups())) if m else day
    except ValueError:
        return day


def hear(cfg, day, files):
    """录音按日期分开，同一天的几段接起来，在后台一天一天地听，不同时抢电脑。返回编号。"""
    days = {}
    for name, blob in sorted(files):
        days.setdefault(dated(name, day), []).append((name, io.BytesIO(blob)))
    ids = [audio.add(d, cfg["name"], "M01", cfg["open"] * 3600, some) for d, some in sorted(days.items())]
    threading.Thread(target=line_up, args=(ids,), daemon=True).start()
    return ids


def line_up(ids):
    for i in ids:
        if (d := audio.get(i)) and d["state"] == "等待":
            audio.start(i).wait()


def is_sound(name):
    return Path(name).suffix.lower().lstrip(".") in SOUND
