"""排班、收银库存、月度台账、多店使用。只用临时库。答案由本文件另写的算法或手工埋的错给出。"""
import itertools, os, pathlib, random, sys, tempfile, time
from datetime import date
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
tmp = tempfile.TemporaryDirectory(); os.environ["COGTRACE_RETAIL_DB"] = tmp.name + "/s.db"
import retail_month as M, retail_pos as P, retail_roster as R, retail_skills as K
day = date(2026, 12, 28)
print("== 排班：四家店 × 四种日子")
FLOW = {  # 9 点到 18 点，每小时进店人数，模拟；接待量按店型假设
 "巫造非遗体验中心": (8, dict(平日=(4,8,12,10,6,14,18,16,10,4), 周末=(10,22,34,30,20,38,44,40,26,10), 学生团=(6,8,36,34,10,42,40,12,8,4), 淡季=(2,3,5,4,2,5,6,5,3,1))),
 "明日之门AI未来馆": (15, dict(平日=(10,24,36,28,18,40,46,42,30,12), 周末=(30,66,90,78,50,96,104,92,60,24), 学生团=(12,80,86,20,16,78,84,24,18,8), 淡季=(4,8,12,10,6,14,16,14,8,4))),
 "飞虎博物馆和文创店": (20, dict(平日=(16,30,44,26,18,40,52,46,28,10), 周末=(40,82,110,70,48,96,120,104,66,22), 旅行团=(12,96,24,18,14,88,92,22,16,6), 淡季=(4,10,14,8,6,12,16,14,8,2))),
 "咖啡研究院": (18, dict(平日=(46,38,30,52,58,44,40,32,24,18), 周末=(40,62,74,80,76,82,86,70,52,34), 活动日=(30,36,42,48,96,102,54,40,36,28), 淡季=(18,14,10,20,22,16,14,10,8,6)))}
worse = 0
for shop, (cap, days) in FLOW.items():
    for name, flow in days.items():
        t = time.time(); p = R.plan(flow, cap); s = time.time() - t
        for who, slots in p["shifts"].items():
            x = R.STAFF[who]; assert len(slots) == x["hours"] and slots[0] >= x["start"] and slots[-1] < x["end"], (who, slots)
        need = sum(r["need"] for r in p["rows"])
        assert p["gap"] == sum(max(0, max(2, -(-f // cap)) - sum(h in v for v in p["shifts"].values())) for h, f in zip(R.HOURS, flow))
        worse += p["gap"] > p["fixed_gap"]
        print(f"{shop}｜{name}｜一共要 {need} 人时，店里只有 {p['hours']}｜缺岗 {p['fixed_gap']} → {p['gap']}｜收银空 {p['fixed_cashier_gap']} → {p['cashier_gap']}｜{s:.1f} 秒")
print("潮汐班比固定班更差的次数", worse)
def tries(name, f):
    try:
        return f"{name}：接受"
    except ValueError as e:
        return f"{name}：拒绝"
for name, rows in (("咖啡店 8 点开门", [[day, h, 9] for h in range(8, 18)]), ("博物馆 9 到 17 点", [[day, h, 9] for h in range(9, 17)]), ("晚上开到 21 点", [[day, h, 9] for h in range(9, 21)])):
    try: M.flow_input(M.encode(M.FLOW_FIELDS, rows), day); print(name, "→ 能导入")
    except ValueError as e: print(name, "→ 不能导入：", e)
print("== 收银库存：每店埋错，看能不能找出来")
GOODS = {"巫造非遗体验中心": [("W1","扎染方巾",68),("W2","瓦猫",128),("W3","体验券",98)], "明日之门AI未来馆": [("A1","编程套装",299),("A2","门票",60),("A3","机器人",399)],
         "飞虎博物馆和文创店": [("F1","纪念章",25),("F2","战机模型",168),("F3","帆布包",59)], "咖啡研究院": [("C1","挂耳咖啡",48),("C2","美式",18),("C3","保山豆",88)]}
rng = random.Random(3); found = planted = extra = 0
for shop, goods in GOODS.items():
    for trial in range(25):
        lines, sold, bad = [], {g[0]: 0 for g in goods}, set()
        for n in range(60):
            g, q = rng.choice(goods), rng.choice((1, 1, 1, 2, 3)); due = g[2] * q; paid = due; kind = "退货" if rng.random() < .06 else "销售"
            if rng.random() < .05: paid = max(0, due - rng.choice((1, 5, 10))); bad.add(f"T{n}")
            sold[g[0]] += q if kind == "销售" else -q
            lines.append((f"T{n}", 1, f"{day} {rng.randrange(9, 19):02d}:{rng.randrange(60):02d}", kind, "M01", g[0], q, due, paid))
        stock, off = [], set()
        for g in goods:
            delta = rng.choice((0, 0, -1, 2)); off |= {g[0]} if delta else set()
            stock.append((day, g[0], g[1], 200, 0, 200 - sold[g[0]] + delta, 5))
        c = P.analyze(day, P._csv(P.RECEIPT_FIELDS, lines), P._csv(P.STOCK_FIELDS, stock))
        got = {a["对象"] for a in c["alerts"] if a["类型"] == "小票应实差"}; got2 = {a["对象"].split(" ")[0] for a in c["alerts"] if a["类型"] == "盘点差异"}
        planted += len(bad) + len(off); found += len(got & bad) + len(got2 & off); extra += len(got - bad) + len(got2 - off)
        assert c["net"] == sum((1 if l[3] == "销售" else -1) * l[8] for l in lines)
print(f"100 天模拟：埋了 {planted} 处差错，找到 {found}，多报 {extra}，金额全部对上")
base = lambda **k: P._csv(P.RECEIPT_FIELDS, [[{**dict(小票号="T1", 行号=1, 时间=f"{day} 10:00", 类型="销售", 员工="M01", SKU="C2", 数量=1, 应收=18, 实收=18), **k}[f] for f in P.RECEIPT_FIELDS]])
st = P._csv(P.STOCK_FIELDS, [(day, "C2", "美式", 100, 0, 99, 5)])
for name, r in (("早上 8 点的小票", base(时间=f"{day} 08:10")), ("没有库存的商品（体验课）", base(SKU="课程")), ("免单 0 元", base(实收=0)), ("半价退款", base(类型="退货", 应收=9, 实收=9)), ("重复导出的小票", base() + base().split(b"\r\n", 1)[1]), ("同一人一分钟内扣两次款（两张小票）", base() + base(小票号="T2").split(b"\r\n", 1)[1])):
    try: c = P.analyze(day, r, st); print(name, "→ 接受，提醒：", [a["类型"] for a in c["alerts"]])
    except ValueError as e: print(name, "→ 拒绝：", e)
print("== 月度台账")
rows = [[day, "M01", 6, 6, 100, 2, 2, 1], [day, "M02", 6, 6, 0, 0, 0, 0]]
t = M.aggregate(M.encode(M.MONTH_FIELDS, rows), day, R.STAFF); assert M.ratio(2, 100) == "2.0%" and M.ratio(0, 0) == "无可比数据"
for name, r in (("新员工 N07", [[day, "N07", 6, 6, 0, 0, 0, 0]]), ("半小时工时 6.5", [[day, "M01", 6.5, 6, 0, 0, 0, 0]]), ("差错比单数多", [[day, "M01", 6, 6, 1, 2, 0, 0]]), ("同一天两行", rows[:1] * 2)):
    try: M.aggregate(M.encode(M.MONTH_FIELDS, r), day, R.STAFF); print(name, "→ 接受")
    except ValueError as e: print(name, "→ 拒绝：", e)
print("== 多家店一起用")
for shop, kind, line in (("巫造", "讲解体验", "先示范再让顾客自己绑。"), ("咖啡", "推荐销售", "先问口味再推荐豆子。")):
    K.publish(M.location(shop), day, "店长", line, "", [dict(kind=kind, source="R1", quote=line, contrast="", action=line, reason="待核实")], "测试")
got = {shop: [i["kind"] for i in K.current(M.location(shop))["items"]] for shop in ("巫造", "咖啡")}
assert got == {"巫造": ["讲解体验"], "咖啡": ["推荐销售"]}
print("先后发布，各店各用各的：", got)
