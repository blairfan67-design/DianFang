"""一家模拟门店的一日排班。每行从整点开始，结束时刻不在班内。"""
from itertools import combinations, product
from math import prod
from numbers import Integral


HOURS = tuple(range(9, 19))
FLOW = (18, 36, 68, 80, 37, 46, 65, 71, 76, 33)
# 人员的可用窗口、约定工时、收银资格、用来比较的原固定班。全为模拟参数。
STAFF = {
    "M01": dict(start=9, end=16, hours=6, cashier=True, fixed=(9, 10, 11, 12, 14, 15)),
    "M02": dict(start=9, end=17, hours=6, cashier=False, fixed=(9, 10, 11, 12, 14, 15)),
    "M03": dict(start=10, end=19, hours=6, cashier=True, fixed=(11, 12, 13, 15, 16, 17)),
    "M04": dict(start=11, end=19, hours=6, cashier=False, fixed=(11, 12, 13, 14, 16, 17)),
    "M05": dict(start=11, end=19, hours=4, cashier=True, fixed=(15, 16, 17, 18)),
    "M06": dict(start=10, end=19, hours=4, cashier=False, fixed=(11, 12, 13, 14)),
}


def _choices(person, base):
    """四小时短班连续上岗，六小时班工作 2–4 小时后休息一小时，八小时班工作 3–5 小时后休息一小时。"""
    hours = person["hours"]
    rests = {6: (2, 3, 4), 8: (3, 4, 5)}.get(hours, (None,))
    span = hours + int(hours > 4)
    for start in range(person["start"], person["end"] - span + 1):
        for rest in rests:
            shift = tuple(start + offset for offset in range(span) if offset != rest)
            yield shift, sum(1 << (h - base) for h in shift), int(shift != person["fixed"])


LIMIT = 60_000  # 组合再多就不逐个试了


def _best(team, need, flow, staff, hours):
    """先保收银和开门，再减缺口、覆盖高峰，再少调人，都一样好时把休息放在客人少的时候。组合少时全部试一遍，多时从固定班出发两人两人地调。"""
    base = hours[0]
    options = [list(_choices(staff[p], base)) for p in team]
    qualified = [i for i, p in enumerate(team) if staff[p]["cashier"]]

    def score(shifts, best=None):
        covered = 0
        for i in qualified:
            covered |= shifts[i][1]
        missed = len(hours) - covered.bit_count()
        if best and missed > best[0]:
            return best
        counts = [0] * len(hours)
        for slots, _, _ in shifts:
            for h in slots:
                counts[h - base] += 1
        gap = peak = idle = 0
        for n, count, guests in zip(need, counts, flow):
            idle -= count * guests
            if n > count:
                gap += n - count
                peak += (n - count) * guests
        return missed, counts.count(0), gap, peak, sum(s[2] for s in shifts), idle

    best = picked = None
    if prod(map(len, options)) <= LIMIT:
        for shifts in product(*options):
            now = score(shifts, best)
            if best is None or now < best:
                best, picked = now, shifts
        return dict(zip(team, (s[0] for s in picked))), True
    picked = [min(o, key=lambda s: s[2]) for o in options]
    best, better = score(picked), True
    while better:
        better = False
        for i, j in combinations(range(len(team)), 2):
            for x, y in product(options[i], options[j]):
                trial = [*picked]
                trial[i], trial[j] = x, y
                now = score(trial, best)
                if now < best:
                    best, picked, better = now, trial, True
    return dict(zip(team, (s[0] for s in picked))), False


def _periods(slots):
    runs = []
    for h in slots:
        if runs and runs[-1][1] == h:
            runs[-1][1] += 1
        else:
            runs.append([h, h + 1])
    return "、".join(f"{a:02d}:00–{b:02d}:00" for a, b in runs)


def _suggest(rows, shifts, staff):
    notes = []
    missing = [r["hour"] for r in rows if not r["cashier"]]
    if missing:
        notes.append(f"{_periods(missing)} 缺收银员，请店长安排有收银资格的人员支援。")
    gaps = [r for r in rows if r["gap"]]
    if gaps:
        high = max(gaps, key=lambda r: (r["gap"], r["flow"]))
        notes.append(f"还差 {sum(r['gap'] for r in gaps)} 人时，建议申请支援，先给 {high['hour']:02d}:00–{high['hour']+1:02d}:00 补 {high['gap']} 人。")
        need, have = sum(r["need"] for r in rows), sum(len(r["staff"]) for r in rows)
        notes.append(f"全天需要 {need} 人时，现有员工一共 {have} 人时，" + ("只调班次补不齐。" if need > have else "总数够，但对不上高峰，可以和员工商量改上班时间。"))
        notes.append("缺人的时段：" + "、".join(f"{r['hour']:02d}:00 缺 {r['gap']} 人" for r in gaps) + "。")
    for p, slots in shifts.items():
        if slots != staff[p]["fixed"]:
            notes.append(f"{p} 从 {_periods(staff[p]['fixed'])} 调至 {_periods(slots)}，工时不变。")
    return notes or ["固定班次已能覆盖客流和收银需求，建议维持原班次。"]


def plan(flow=FLOW, capacity=20, absent=(), minimum=2, staff=STAFF, hours=HOURS):
    """按整点客流生成建议班表。gap 只计缺少的人时，收银资质缺失另计，不重复相加。"""
    flow = tuple(flow)
    if len(flow) != len(hours) or any(isinstance(v, bool) or not isinstance(v, Integral) or v < 0 for v in flow):
        raise ValueError(f"请提供 {hours[0]:02d} 至 {hours[-1]} 点共 {len(hours)} 个非负整数客流量")
    if any(isinstance(v, bool) or not isinstance(v, Integral) or v < 1 for v in (capacity, minimum)):
        raise ValueError("每小时人均接待量和最低在岗人数都应为正整数")
    absent = {absent} if isinstance(absent, str) else set(absent)
    if absent.difference(staff):
        raise ValueError("请假名单中有未知员工")
    team = [p for p in staff if p not in absent]
    demand = [max(minimum, (n + capacity - 1) // capacity) for n in flow]
    shifts, exact = _best(team, demand, flow, staff, hours)
    rows = []
    for h, guests, need in zip(hours, flow, demand):
        on = [p for p in team if h in shifts[p]]
        fixed = [p for p in team if h in staff[p]["fixed"]]
        rows.append(dict(hour=h, flow=guests, need=need, staff=on, fixed=fixed,
                         cashier=next((p for p in on if staff[p]["cashier"]), None),
                         fixed_cashier=next((p for p in fixed if staff[p]["cashier"]), None),
                         gap=max(0, need - len(on)), fixed_gap=max(0, need - len(fixed))))
    return dict(rows=rows, shifts=shifts, suggestions=_suggest(rows, shifts, staff), exact=exact,
                hours=sum(len(r["staff"]) for r in rows), fixed_hours=sum(len(r["fixed"]) for r in rows),
                gap=sum(r["gap"] for r in rows), fixed_gap=sum(r["fixed_gap"] for r in rows),
                cashier_gap=sum(r["cashier"] is None for r in rows),
                fixed_cashier_gap=sum(r["fixed_cashier"] is None for r in rows))
