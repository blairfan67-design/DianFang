"""只在临时库验证门店月度复核和分时客流。"""
import sys
from pathlib import Path
from datetime import date
from tempfile import TemporaryDirectory
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import retail_month as m


def refuse(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(fn)


d = date(2026, 12, 28)
staff = {"M01": {"cashier": True}, "M02": {"cashier": False}}
t = m.aggregate(m.sample(d, staff), d, staff)
assert t["M01"]["收银单数"] > 0 and t["M02"]["收银单数"] == 0
assert m.ratio(0, 0) == "无可比数据"
f = [[d, i, i * 2] for i in range(9, 19)]
assert m.flow_input(m.encode(m.FLOW_FIELDS, reversed(f)), d)[-1] == 36
refuse(m.flow_input, m.encode(m.FLOW_FIELDS, f[:-1] + f[:1]), d)
r = [d, "M01", 6, 5, 4, 1, 1, 1]
for rows in [[r, r], [[d, "M01", 1, 2, 0, 1, 0, 0]], [[d, "M03", *r[2:]]], [[d.replace(month=11), *r[1:]]]]:
    refuse(m.aggregate, m.encode(m.MONTH_FIELDS, rows), d, staff)
s = dict(version=1, items=[{"kind": "高峰分流"}])
with TemporaryDirectory() as folder:
    p = Path(folder) / "retail.db"
    args = (p, "sample", d, "M01", s, "高峰分流")
    refuse(m.save, *args, "明确没做", "模拟记录", "", "D01")
    refuse(m.save, *args, "证据不足", "", "", "D01")
    m.save(*args, "证据不足", "没有当班说明", "", "D01")
    m.save(*args, "提醒后做到", "模拟记录甲", "下次独立演练", "D01")
    m.save(p, "sample", d, "M01", dict(s, version=2), "高峰分流", "独立做到", "模拟记录乙", "", "D01")
    assert [x["state"] for x in m.reviews(p, "sample", d, "M01")] == ["独立做到", "提醒后做到"]
    assert not m.reviews(p, "imported", d, "M01") and not m.reviews(p, "sample", d, "M02")
print("月度台账、分母、复核与版本隔离通过")
