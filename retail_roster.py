"""一家模拟门店的一日排班。每行从整点开始，结束时刻不在班内。"""
from itertools import product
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


def _choices(person):
    """四小时短班连续上岗，六小时长班工作 2–4 小时后休息一小时。"""
    hours = person["hours"]
    rests = (2, 3, 4) if hours == 6 else (None,)
    span = hours + int(hours == 6)
    for start in range(person["start"], person["end"] - span + 1):
        for rest in rests:
            shift = tuple(start + offset for offset in range(span) if offset != rest)
            yield shift, sum(1 << (h - HOURS[0]) for h in shift), int(shift != person["fixed"])


def _best(team, need, flow):
    """穷举六人的可行班次。先保收银和开门，再减缺口、覆盖高峰，最后少调人。"""
    best = picked = None
    qualified = [i for i, p in enumerate(team) if STAFF[p]["cashier"]]
    for shifts in product(*(_choices(STAFF[p]) for p in team)):
        covered = 0
        for i in qualified:
            covered |= shifts[i][1]
        missed = len(HOURS) - covered.bit_count()
        if best and missed > best[0]:
            continue
        counts = [0] * len(HOURS)
        for slots, _, _ in shifts:
            for h in slots:
                counts[h - HOURS[0]] += 1
        gap = peak = 0
        for n, count, guests in zip(need, counts, flow):
            if n > count:
                gap += n - count
                peak += (n - count) * guests
        score = missed, counts.count(0), gap, peak, sum(s[2] for s in shifts)
        if best is None or score < best:
            best = score
            picked = {p: s[0] for p, s in zip(team, shifts)}
    return picked


def _periods(slots):
    runs = []
    for h in slots:
        if runs and runs[-1][1] == h:
            runs[-1][1] += 1
        else:
            runs.append([h, h + 1])
    return "、".join(f"{a:02d}:00–{b:02d}:00" for a, b in runs)


def _suggest(rows, shifts):
    notes = []
    missing = [r["hour"] for r in rows if not r["cashier"]]
    if missing:
        notes.append(f"{_periods(missing)} 缺收银员，请店长安排有收银资格的人员支援。")
    gaps = [r for r in rows if r["gap"]]
    if gaps:
        high = max(gaps, key=lambda r: (r["gap"], r["flow"]))
        notes.append(f"{len(gaps)} 个时段人手不足，优先为 {high['hour']:02d}:00–{high['hour']+1:02d}:00 补 {high['gap']} 人。")
    for p, slots in shifts.items():
        if slots != STAFF[p]["fixed"]:
            notes.append(f"{p} 从 {_periods(STAFF[p]['fixed'])} 调至 {_periods(slots)}，工时不变。")
    return notes or ["固定班次已能覆盖客流和收银需求，建议维持原班次。"]


def plan(flow=FLOW, capacity=20, absent=(), minimum=2):
    """按整点客流生成建议班表。gap 只计缺少的人时，收银资质缺失另计，不重复相加。"""
    flow = tuple(flow)
    if len(flow) != len(HOURS) or any(isinstance(v, bool) or not isinstance(v, Integral) or v < 0 for v in flow):
        raise ValueError("请提供 09 至 18 点共 10 个非负整数客流量")
    if any(isinstance(v, bool) or not isinstance(v, Integral) or v < 1 for v in (capacity, minimum)):
        raise ValueError("每小时人均接待量和最低在岗人数都应为正整数")
    absent = {absent} if isinstance(absent, str) else set(absent)
    if absent.difference(STAFF):
        raise ValueError("请假名单中有未知员工")
    team = [p for p in STAFF if p not in absent]
    demand = [max(minimum, (n + capacity - 1) // capacity) for n in flow]
    shifts = _best(team, demand, flow)
    rows = []
    for h, guests, need in zip(HOURS, flow, demand):
        staff = [p for p in team if h in shifts[p]]
        fixed = [p for p in team if h in STAFF[p]["fixed"]]
        rows.append(dict(hour=h, flow=guests, need=need, staff=staff, fixed=fixed,
                         cashier=next((p for p in staff if STAFF[p]["cashier"]), None),
                         fixed_cashier=next((p for p in fixed if STAFF[p]["cashier"]), None),
                         gap=max(0, need - len(staff)), fixed_gap=max(0, need - len(fixed))))
    return dict(rows=rows, shifts=shifts, suggestions=_suggest(rows, shifts),
                hours=sum(len(r["staff"]) for r in rows), fixed_hours=sum(len(r["fixed"]) for r in rows),
                gap=sum(r["gap"] for r in rows), fixed_gap=sum(r["fixed_gap"] for r in rows),
                cashier_gap=sum(r["cashier"] is None for r in rows),
                fixed_cashier_gap=sum(r["fixed_cashier"] is None for r in rows))
