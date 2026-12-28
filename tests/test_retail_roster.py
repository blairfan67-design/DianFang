"""验证排班口径与所有请假组合。只用内置的虚构门店数据。"""
import itertools
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from retail_roster import FLOW, HOURS, STAFF, plan


def verify(result, absent):
    rows = result["rows"]
    assert tuple(row["hour"] for row in rows) == HOURS
    working = STAFF.keys() - set(absent)
    assert set(result["shifts"]) == working
    assert result["fixed_hours"] == result["hours"] == sum(STAFF[p]["hours"] for p in working)
    for field, prefix in (("staff", ""), ("fixed", "fixed_")):
        for row in rows:
            scheduled = row[field]
            assert len(set(scheduled)) == len(scheduled) and set(scheduled) <= working
            cashier = row[prefix + "cashier"]
            available = [p for p in scheduled if STAFF[p]["cashier"]]
            assert (cashier in available) if available else (cashier is None)
            assert row[prefix + "gap"] == max(0, row["need"] - len(scheduled))
        assert result[prefix + "gap"] == sum(r[prefix + "gap"] for r in rows)
        assert result[prefix + "cashier_gap"] == sum(r[prefix + "cashier"] is None for r in rows)
        for p in working:
            hours = tuple(r["hour"] for r in rows if p in r[field])
            person = STAFF[p]
            assert hours == (person["fixed"] if field == "fixed" else result["shifts"][p])
            assert person["start"] <= hours[0] and hours[-1] < person["end"]
            assert len(hours) == person["hours"]
            assert hours[-1] - hours[0] + 1 == (7 if len(hours) == 6 else 4)
            assert all(b - a > 4 for a, b in zip(hours, hours[4:]))
    assert result["cashier_gap"] <= result["fixed_cashier_gap"]


base = plan()
assert base["hours"] == 32 and base["fixed_gap"] == 3 and base["gap"] == base["cashier_gap"] == 0
assert base["shifts"]["M06"] == (15, 16, 17, 18) and "M06" in base["suggestions"][0]
assert [r["hour"] for r in base["rows"] if r["cashier"] == "M01"] == [9, 10, 11, 12, 14, 15]
for n in range(len(STAFF) + 1):
    for leave in itertools.combinations(STAFF, n):
        verify(plan(absent=leave), leave)

assert all(r["need"] == 2 for r in plan([0] * 10)["rows"])
edges = plan([19, 20, 21, 39, 40, 41, 0, 59, 60, 61], minimum=1)
assert [r["need"] for r in edges["rows"]] == [1, 1, 2, 2, 2, 3, 1, 3, 3, 4]
assert plan(capacity=15)["gap"] > 0
leave = plan(absent="M01")
assert leave["gap"] == 5 and leave["cashier_gap"] == 2 and "收银" in leave["suggestions"][0]
assert all(r["staff"] for r in leave["rows"])
assert plan(absent=("M01", "M03", "M05"))["cashier_gap"] == 10
matched = plan([20 * len(row["fixed"]) for row in base["rows"]], minimum=1)
assert matched["fixed_gap"] == matched["gap"] == 0
assert all(row["fixed"] == row["staff"] for row in matched["rows"])
for bad in (dict(flow=FLOW[:-1]), dict(flow=[-1] * 10), dict(flow=[1.1] * 10), dict(minimum=0),
            dict(capacity=0), dict(capacity=True), dict(absent=["M88"])):
    try:
        plan(**bad)
    except ValueError:
        continue
    raise AssertionError(bad)
assert base == plan()
print("模拟门店排班通过，64 种请假组合、资质、工时、休息、客流边界和缺岗提示均已核对")
