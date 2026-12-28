"""为店有方四家模拟门店生成五日连续经营数据和核对答案。只写指定目录，不打开业务库。"""
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from random import Random

import retail_month as month
import retail_pos as pos
import retail_roster as roster
import retail_shops as shops


# 场景名、进店转化率百分数、从开门时起的逐时预计人数。均为编写的模拟场景。
PROFILES = {
    "巫造非遗体验中心": [
        ("工作日散客", 21, (8, 16, 20, 12, 21, 31, 24, 13, 8)),
        ("学生分组扎染", 17, (12, 47, 36, 11, 19, 39, 25, 15, 9)),
        ("周六亲子手作", 25, (14, 33, 41, 23, 48, 58, 53, 32, 15)),
        ("午后手艺人示范", 22, (9, 14, 19, 18, 40, 64, 46, 23, 12)),
        ("雨天预约客", 28, (6, 11, 14, 8, 12, 18, 15, 10, 5)),
    ],
    "明日之门AI未来馆": [
        ("工作日体验", 16, (19, 31, 27, 18, 44, 58, 51, 33, 18, 10)),
        ("上午两批研学团", 13, (42, 91, 76, 22, 33, 45, 36, 27, 16, 9)),
        ("周六机器人挑战赛", 19, (32, 62, 73, 44, 88, 103, 97, 71, 42, 26)),
        ("傍晚数字人发布活动", 17, (25, 47, 54, 28, 45, 59, 68, 86, 74, 37)),
        ("新展预览场", 22, (12, 20, 24, 18, 33, 38, 32, 26, 14, 8)),
    ],
    "飞虎博物馆和文创店": [
        ("常规讲解日", 14, (12, 57, 36, 19, 27, 61, 48, 20)),
        ("旅行团集中到馆", 11, (18, 96, 78, 22, 32, 87, 56, 19)),
        ("周六纪念章首发", 21, (34, 94, 108, 52, 72, 116, 95, 38)),
        ("午后主题讲座", 18, (21, 52, 58, 32, 80, 121, 79, 31)),
        ("小团预约讲解", 16, (10, 36, 27, 16, 23, 42, 32, 13)),
    ],
    "咖啡研究院": [
        ("工作日早高峰", 51, (43, 57, 38, 31, 50, 55, 35, 29, 32, 21, 17, 12)),
        ("企业团单取货", 44, (65, 83, 62, 36, 51, 47, 34, 26, 33, 22, 15, 9)),
        ("周六咖啡市集", 40, (38, 48, 64, 72, 92, 89, 81, 79, 61, 50, 36, 24)),
        ("午后杯测体验", 42, (29, 38, 49, 57, 61, 82, 98, 74, 59, 38, 25, 18)),
        ("雨天外带为主", 55, (27, 36, 24, 18, 32, 41, 26, 20, 23, 19, 15, 8)),
    ],
}


def _receipts(day, cfg, plan, rate, store_no, i):
    """仅当班且有收银资格的员工开单。退货关联早前单件销售，原额退回。"""
    rng = Random(100 * store_no + i)
    lines, sold = [], Counter()
    peak = max((r for r in plan["rows"] if r["cashier"]), key=lambda r: r["flow"])
    difference = (Decimal("-2.00"), 0, Decimal("1.50"), 0, Decimal("-3.00"))[i]
    prefix = f"D{store_no}-{day:%m%d}"
    n = 0
    for r in plan["rows"]:
        hour = r["hour"]
        if not r["cashier"]:
            continue
        count = max(1, round(r["flow"] * (rate + rng.randint(-3, 3)) / 100))
        for j, minute in enumerate(sorted(rng.sample(range(60), count))):
            n += 1
            ticket = f"{prefix}-{n:03d}"
            stamp = f"{day} {hour:02d}:{minute:02d}"
            when_peak = r is peak and j == count // 2
            weights = (2, 3, 8, 4) if cfg["name"] == "咖啡研究院" else (2, 5, 3, 2)
            sku = rng.choices(range(4), weights)[0]
            basket = [sku]
            if n % 9 == 0:
                basket.append((sku + 1) % 4)
            for line, index in enumerate(basket, start=1):
                code = f"P{index+1:02d}"
                qty = 2 if n % 13 == 0 and line == 1 else 1
                due = Decimal(cfg["goods"][index][1] * qty)
                if i == 1 and n % 7 == 0:
                    due *= Decimal("0.90")
                paid = due + (difference if when_peak and line == 1 else 0)
                lines.append([ticket, line, stamp, "销售", r["cashier"], code, qty, f"{due:.2f}", f"{paid:.2f}"])
                sold[code] += qty
    if i in (1, 3):
        first = lines[0]
        closing = next(r for r in reversed(plan["rows"]) if r["cashier"])
        lines.append([f"R-{first[0]}", 1, f"{day} {closing['hour']:02d}:59:59", "退货",
                      closing["cashier"], *first[5:]])
        sold[first[5]] -= first[6]
    return month.encode(pos.RECEIPT_FIELDS, lines), sold


def _inventory(day, cfg, sold, carry, i):
    """按上日实盘结转。模拟当天开门前到货，低库存和盘差仅放在实物商品上。"""
    rows = []
    for j, (name, _) in enumerate(cfg["goods"]):
        code = f"P{j+1:02d}"
        start = carry.get(code, (9, 13, 12, 8)[j])
        # 周五第二款商品售罄；周末补货；周一第一款低于预警线。
        target = ((7, 6, 11, 8), (8, 0, 12, 8), (13, 15, 17, 10),
                  (9, 3, 11, 9), (2, 6, 12, 8))[i][j]
        delta = {(0, 0): -1, (3, 1): -2, (4, 1): 1}.get((i, j), 0)
        incoming = max(0, target + sold[code] - start - delta)
        carry[code] = start + incoming - sold[code] + delta
        rows.append([day, code, name, start, incoming, carry[code], 4])
    return month.encode(pos.STOCK_FIELDS, rows)


def _handover(alert, i):
    kind, obj = alert["类型"], alert["对象"]
    if kind == "小票应实差":
        return {
            0: ("待核对", f"查 {obj} 的优惠券核销记录，再对照收款流水核实少收的 2 元。"),
            2: ("已核对", f"模拟复核发现 {obj} 手输金额多收 1.50 元，已按原单登记退款申请。此单计入核实差错。"),
            4: ("交下一班", f"下班前未收到 {obj} 对应的渠道账单，早班按原单核对 3 元差额后回告店长。"),
        }[i]
    if kind == "盘点差异":
        if i == 4:
            return "待核对", f"{obj} 多出 1 件，两人复点后检查跨班入库单，暂不调账。"
        return "交下一班", f"{obj} 数量不足，下一班将展柜与后仓分别复点，再核查当日领用单。"
    if kind == "缺货":
        return "已核对", f"已复点 {obj}，本日售罄，已提交补货单，明早检查到货数量。"
    return "待核对", f"开门前确认 {obj} 在途数量，根据预约量决定是否追加补货。"


def _reference(day, label, plan, cash, totals, store_no, i):
    gaps = "、".join(f"{r['hour']:02d}点" for r in plan["rows"] if not r["cashier"])
    notes = []
    if gaps:
        notes.append(f"{gaps}无可用收银员，未生成交易，需申请有权限的支援。")
    if i in (1, 3):
        notes.append("退货单号去掉 R- 即对应原销售单号。")
    if i == 2:
        notes.append("多收款另行登记退款申请，未改写当日原始流水。")
    name = list(shops.SHOPS)[store_no - 1]
    if name == "咖啡研究院":
        notes.append("饮品库存为可售杯数的模拟折算。")
    if name == "明日之门AI未来馆":
        notes.append("体验场次票按纸质券数量模拟。")
    overview = [name, day, label, sum(r["flow"] for r in plan["rows"]), plan["hours"],
                plan["fixed_gap"], plan["gap"], plan["cashier_gap"], cash["sales"], cash["returns"],
                cash["net"], cash["gap"], cash["mismatch"], cash["low"], len(cash["alerts"]),
                " ".join(notes), " ".join(plan["suggestions"])]
    shifts = [[day, r["hour"], r["flow"], r["need"], "、".join(r["staff"]),
               r["cashier"] or "缺岗", r["gap"]] for r in plan["rows"]]
    checks = [[n, a["类型"], a["对象"], a["情况"], *_handover(a, i), f"模拟店长{store_no}"]
              for n, a in enumerate(cash["alerts"])]
    reports = [[day, who, *(row[k] for k in month.METRICS),
                month.ratio(row["核实差错单数"], row["收银单数"]),
                month.ratio(row["已完成课程"], row["应修课程"])] for who, row in totals.items()]
    return {
        "门店总览": month.encode(["模拟门店", "日期", "场景", "预计客流", "总工时", "固定班缺口人时",
                              "潮汐班缺口人时", "收银空档小时", "销售单", "退货单", "净实收", "应实差",
                              "盘差商品数", "低库存商品数", "提醒数", "说明", "调整建议"], [overview]),
        "潮汐班建议": month.encode(["日期", "小时", "客流", "所需人数", "在岗", "主收银", "缺口"], shifts),
        "交班核对": month.encode(["序号", "类型", "对象", "情况", "状态", "备注", "店长代号"], checks),
        "员工月报": month.encode(["统计至", "员工", *month.METRICS, "收银差错率", "课程完成率"], reports),
    }


def generate(root: Path):
    """生成 4 店 × 5 日，每店月表按日追加，起始日为 2026-12-24。"""
    for store_no, (shop, base) in enumerate(shops.SHOPS.items(), 1):
        cfg = dict(base, name=shop)
        staff, hours = cfg["staff"], shops.hours(cfg)
        ledger, carry = [], {}
        for i, (label, rate, flow) in enumerate(PROFILES[shop]):
            day = date(2026, 12, 24 + i)
            flow_csv = month.encode(month.FLOW_FIELDS, [[day, h, n] for h, n in zip(hours, flow, strict=True)])
            plan = roster.plan(month.flow_input(flow_csv, day, hours), cfg["capacity"], staff=staff, hours=hours)
            receipts, sold = _receipts(day, cfg, plan, rate, store_no, i)
            stock = _inventory(day, cfg, sold, carry, i)
            cash = pos.analyze(day, receipts, stock, cfg)
            sales = {p["员工"]: p["销售单"] for p in cash["staff"]}
            # 仅 26 日的差额已核实，待复核单和盘点差异均不直接算到员工头上。
            mistakes = Counter(t["员工"] for t in cash["receipts"] if i == 2 and t["差异"])
            for n, (who, member) in enumerate(staff.items()):
                worked = len(plan["shifts"][who])
                assigned = int((n + i + store_no) % 2 == 0)
                completed = int(assigned and (n + i * 2 + store_no) % 5 != 0)
                ledger.append([day, who, member["hours"], worked, sales.get(who, 0), mistakes[who], assigned, completed])
            monthly = month.encode(month.MONTH_FIELDS, ledger)
            totals = month.aggregate(monthly, day, staff)
            files = {
                "经营": {"分时客流": flow_csv, "收银小票": receipts, "库存快照": stock, "月度台账": monthly},
                "参考": _reference(day, label, plan, cash, totals, store_no, i),
            }
            for group, contents in files.items():
                folder = root / shop / day.isoformat() / group
                folder.mkdir(parents=True, exist_ok=True)
                for filename, payload in contents.items():
                    (folder / f"{filename}.csv").write_bytes(payload)
