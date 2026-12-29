"""每个人今天的安排：接待先留够、高峰不排杂事、排不下的要说出来。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import retail_roster as roster
import retail_shops as shops
import retail_tasks as tasks

stock = [dict(品名="甲", 实盘=2, 预警线=4, 差异=0), dict(品名="乙", 实盘=9, 预警线=4, 差异=-2), dict(品名="丙", 实盘=9, 预警线=4, 差异=0)]
jobs = tasks.chores(stock, ["退换货", "讲解体验"], "贴价签，布置活动、")
assert [j[:2] for j in jobs] == [("店长安排", "贴价签"), ("店长安排", "布置活动"), ("补货", "甲"), ("复盘", "乙"), ("练习", "退换货"), ("练习", "讲解体验"), ("陈列", "整理陈列和清洁")]
assert [j[0] for j in tasks.chores()] == ["陈列"]

for shop, cfg in shops.SHOPS.items():
    hours = shops.hours(cfg)
    for scale in (0, .4, 1, 2.5):
        flow = [int(n * scale) for n in cfg["flow"]]
        plan = roster.plan(flow, cfg["capacity"], staff=cfg["staff"], hours=hours)
        got = tasks.arrange(plan, jobs)
        for r in plan["rows"]:
            now = {p: got["cells"][p][r["hour"]] for p in r["staff"]}
            serving = [p for p, k in now.items() if k in (tasks.SERVE, tasks.TILL)]
            assert len(serving) >= min(r["need"], len(r["staff"]))  # 接待先留够
            assert (list(now.values()).count(tasks.TILL) == 1) == bool(r["cashier"])
            if flow and max(flow) and r["flow"] >= .8 * max(flow):  # 高峰不排杂事
                assert set(now.values()) <= {tasks.SERVE, tasks.TILL, tasks.SPARE}
        assert sorted(got["left"] + [d[2] for d in got["done"]]) == sorted(jobs)  # 一件不多一件不少
        assert len({(h, w) for h, w, _ in got["done"]}) == len(got["done"]) <= got["free"]
        for p in got["people"]:
            assert len(got["cells"][p["who"]]) == p["hours"] == cfg["staff"][p["who"]]["hours"]
            assert p["end"] - p["start"] == p["hours"] + len(p["rest"]) and len(p["rest"]) == (p["hours"] > 4)
            assert sum(w == p["who"] and j[0] == "练习" for _, w, j in got["done"]) <= 1
        if scale == 2.5:
            assert got["left"]

# 八小时班：连同休息占九小时，工作 3–5 小时后休息
long = shops.person(10, 20, 8, True, 10)
assert long["fixed"] == (10, 11, 12, 13, 15, 16, 17, 18)
for slots, _, _ in roster._choices(long, 10):
    rest = set(range(slots[0], slots[-1] + 1)) - set(slots)
    assert len(slots) == 8 and len(rest) == 1 and 3 <= rest.pop() - slots[0] <= 5
for bad in ((10, 18, 8, True, 10), (10, 20, 8, True, 12), (10, 20, 5, True, 10)):
    try:
        shops.person(*bad)
    except ValueError:
        continue
    raise AssertionError(bad)
print("每人安排通过：四家店四种客流，接待、收银、高峰、休息和排不下的事都核对过")
