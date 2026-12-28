"""门店小票和盘点快照的只读核对。无模型、网络或数据库依赖。"""
import pathlib
import sys
from datetime import date
from decimal import Decimal

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import retail_pos as pos


day = date(2026, 12, 28)
demo = pos.analyze(day)
assert demo["demo"]
assert (demo["sales"], demo["returns"], demo["due"], demo["net"], demo["gap"]) == (96, 1, 1392, 1390, -2)
assert (demo["low"], demo["mismatch"], demo["cash_alerts"]) == (2, 1, 1)
assert sum(demo["hourly"]) == 96 and len(demo["hourly"]) == 10
assert len(demo["alerts"]) == 4
assert sum(row["净实收"] for row in demo["staff"]) == demo["net"]
assert {s["员工"] for s in demo["staff"]} == {"M01", "M03", "M05"}
receipt = next(t for t in demo["receipts"] if t["小票号"] == "S1505")
assert receipt["员工"] == "M01" and receipt["时间"] == "15:20:00" and receipt["实收"] == receipt["应收"] == 18
copy = pos.analyze(day, *pos.samples(day))
assert copy["batch"] != demo["batch"]
assert copy == {**demo, "demo": False, "batch": copy["batch"]}
for sku in demo["stock"]:
    assert sum(x["净售"] for x in demo["details"] if x["SKU"] == sku["SKU"]) == sku["净售"]

header = ",".join(pos.RECEIPT_FIELDS) + "\n"
stock = (",".join(pos.STOCK_FIELDS) + "\n2026-12-28,001,钢笔,5,1,4,2\n2026-12-28,002,铅笔,1,0,0,1\n")
lines = header + """A,1,2026-12-28 09:00,销售,M11,001,2,0.10,0.10
A,2,2026-12-28 09:00,销售,M11,002,1,0.20,0.20
B,1,2026-12-28 18:59:59,退货,M12,001,1,0.10,0.09
"""
test = pos.analyze(day, lines.encode(), stock.encode())
assert not test["demo"] and test["sales"] == test["returns"] == 1
assert test["net"] == Decimal("0.21") and test["gap"] == Decimal("0.01")
assert test["due"] == Decimal("0.20") and test["receipts"][1]["实收"] == Decimal("-0.09")
assert test["hourly"] == [1] + [0]*9
assert test["stock"][0]["净售"] == 1 and test["stock"][0]["差异"] == -1
assert test["stock"][1]["状态"] == "缺货"
# 未发生交易也可对比库存，不能悄悄补入模拟数据。
empty = pos.analyze(day, header.encode(), stock.encode())
assert empty["net"] == 0 and not empty["receipts"] and not empty["demo"]


def invalid(part, sales=lines, inventory=stock):
    encode = lambda s: s.encode() if isinstance(s, str) else s
    try:
        pos.analyze(day, encode(sales), encode(inventory))
    except ValueError as exc:
        assert part in str(exc), str(exc)
    else:
        raise AssertionError(part)


invalid("同时", None)
invalid("同时", inventory=None)
invalid("缺少列", b"")
invalid("缺少列", lines.replace("应收", "价格"))
invalid("重复的列名", lines.replace("实收", "应收"))
invalid("列数", lines + "C,3\n")
invalid("UTF-8", b"\xff")
invalid("重复", lines + lines.splitlines()[1])
invalid("重复", lines.replace("A,2,", "A,01,"))
invalid("重复", inventory=stock + stock.splitlines()[1])
invalid("日期", inventory=stock.replace("12-28", "12-29"))
invalid("营业时段", lines.replace("12-28", "12-27"))
invalid("营业时段", lines.replace("18:59:59", "19:00"))
invalid("时间", lines.replace("09:00", "25:50"))
invalid("不一致", lines.replace("M11,002", "M20,002"))
invalid("不存在", lines.replace("M11,002", "M11,099"))
invalid("类型", lines.replace("销售", "撤销"))
invalid("正整数", lines.replace("001,2,", "001,0,"))
invalid("非负整数", inventory=stock.replace("钢笔,5,", "钢笔,-5,"))
invalid("非负金额", lines.replace("0.09", "-0.09"))
invalid("非负金额", lines.replace("0.09", "1.001"))
invalid("非负金额", lines.replace("0.09", "NaN"))
print("门店小票和库存测试通过，覆盖退货、多行小票、金额精度和异常文件")
