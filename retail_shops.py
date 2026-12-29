"""四家店各自的营业时间、员工、接待量和商品。预置内容全是模拟的，店长改过以后以店长的为准，存在这家店自己的库里。"""
import json
import sqlite3
from contextlib import closing

import retail_backup as backup


def person(start, end, hours, cashier, begin):
    """begin 是原来固定几点上班。六小时和八小时班中间休息一小时。"""
    span = hours + int(hours > 4)
    if hours not in (4, 6, 8) or not start <= begin <= end - span:
        raise ValueError("工时填 4、6 或 8，固定上班时间要落在可上班的时段内（6 和 8 小时班另算 1 小时休息）。")
    return dict(start=start, end=end, hours=hours, cashier=bool(cashier), begin=begin,
                fixed=tuple(begin + n for n in range(span) if not (hours > 4 and n == hours // 2)))


def team(*rows):
    return {f"M{n:02d}": person(*r) for n, r in enumerate(rows, 1)}


# flow 从开门那一小时开始，每小时一个数
SHOPS = {
    "巫造非遗体验中心": dict(open=10, close=19, capacity=8, flow=(8, 14, 22, 12, 28, 34, 30, 16, 8),
                     staff=team((10, 19, 8, True, 10), (10, 19, 8, False, 10), (11, 19, 6, True, 12), (11, 19, 6, False, 11), (12, 19, 4, False, 12)),
                     goods=(("扎染围巾", 88), ("甲马木刻画", 58), ("扎染材料包", 36), ("瓦猫摆件", 128))),
    "明日之门AI未来馆": dict(open=10, close=20, capacity=15, flow=(24, 36, 30, 22, 52, 66, 60, 44, 24, 12),
                      staff=team((10, 20, 8, True, 10), (10, 20, 8, False, 11), (12, 20, 6, True, 13), (12, 20, 6, False, 12), (12, 20, 4, False, 12), (12, 20, 4, True, 16)),
                      goods=(("编程积木套装", 199), ("机器人钥匙扣", 25), ("体验场次票", 60), ("纪念卡片", 12))),
    "飞虎博物馆和文创店": dict(open=9, close=17, capacity=20, flow=(16, 72, 44, 26, 30, 78, 62, 24),
                     staff=team((9, 17, 6, True, 9), (9, 17, 6, False, 9), (9, 17, 6, True, 10), (9, 17, 4, False, 9), (9, 17, 4, False, 13)),
                     goods=(("飞虎帆布包", 68), ("鲨鱼嘴徽章", 18), ("战机模型", 158), ("纪念章册", 30))),
    "咖啡研究院": dict(open=8, close=20, capacity=18, flow=(38, 52, 40, 34, 56, 64, 48, 42, 36, 28, 20, 14),
                  staff=team((8, 17, 8, True, 8), (8, 15, 4, False, 8), (10, 17, 6, False, 10), (11, 20, 8, True, 11), (11, 20, 4, False, 11), (12, 20, 4, False, 16)),
                  goods=(("保山水洗豆", 78), ("挂耳咖啡", 58), ("美式", 18), ("手冲咖啡", 38))),
}


def hours(cfg):
    return tuple(range(cfg["open"], cfg["close"]))


def _db(path):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id=1), content TEXT)")
    return con


def load(path, name):
    base = SHOPS[name]
    with closing(_db(path)) as con:
        row = con.execute("SELECT content FROM settings").fetchone()
    if not row:
        return dict(base, name=name, own=False)
    mine = json.loads(row[0])
    flow = dict(zip(hours(base), base["flow"]))
    mine["staff"] = {k: person(*v) for k, v in mine["staff"].items()}
    return dict(base, name=name, own=True, **mine, flow=tuple(flow.get(h, 0) for h in range(mine["open"], mine["close"])))


def save(path, opening, closing_at, capacity, rows):
    """rows 是 [(员工, 最早, 最晚, 工时, 可收银, 固定几点上班)]。整张表核对通过才保存。"""
    if not 0 <= opening < closing_at <= 24 or closing_at - opening < 4:
        raise ValueError("营业时间至少 4 小时，关门要晚于开门。")
    staff = {}
    for who, *rest in rows:
        who = str(who or "").strip()
        if not who or who in staff or any(v is None for v in rest):
            raise ValueError("员工代号不能空、不能重复，每一格都要填。")
        start, end, work, cashier, begin = rest
        if start < opening or end > closing_at:
            raise ValueError(f"{who} 的可上班时段超出了营业时间。")
        try:
            person(start, end, work, cashier, begin)
        except ValueError as e:
            raise ValueError(f"{who}：{e}") from None
        staff[who] = [int(start), int(end), int(work), bool(cashier), int(begin)]
    if not staff:
        raise ValueError("至少要有一名员工。")
    with closing(_db(path)) as con, backup.write(con):
        con.execute("INSERT OR REPLACE INTO settings VALUES(1,?)", (json.dumps(dict(open=opening, close=closing_at, capacity=capacity, staff=staff), ensure_ascii=False),))


def reset(path):
    with closing(_db(path)) as con, backup.write(con):
        con.execute("DELETE FROM settings")
