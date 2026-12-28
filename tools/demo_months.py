"""生成五个月的店有方模拟月报。命令行参数为存放四家店的上级目录。"""
import argparse
from calendar import monthrange
from datetime import date
from pathlib import Path
from random import Random

import retail_month as month
import retail_shops as shops

# 模拟每位有收银资格的员工平均每小时经手的单数。只用于构造数值，不代表实际门店。
ORDERS = {"巫造非遗体验中心": 4, "明日之门AI未来馆": 5, "飞虎博物馆和文创店": 6, "咖啡研究院": 17}
# 暑期、平峰、秋季活动与回落。每份台账从当月 1 日单独起算。
SEASON = {7: 1.1, 8: 1.25, 9: 0.85, 10: 1.15, 11: 0.95}


def ledger(shop, staff, end):
    rows = []
    rng = Random(f"店有方/{shop}/{end}")
    for number, (who, person) in enumerate(staff.items()):
        days = [end.replace(day=d) for d in range(1, end.day + 1)]
        working = [day for day in days if (day.toordinal() + number) % 7 < 5]
        # 预留一个月没有课程的情形。应修与完成记在同一天，符合应用的逐日校验规则。
        course_count = 0 if end.month == 9 and number == 1 else 2 + (number + end.month) % 3
        lessons = rng.sample(working, course_count)
        pending = int(course_count > 0 and (number + end.month) % 3 != 0)
        if end.month == 7 and number == 0:
            pending = 2
        if end.month == 11 and number == 0:
            pending = 0
        completed = set(lessons[pending:])
        leave = rng.choice(working) if (number + end.month) % 3 == 1 else None
        for day in days:
            planned = person["hours"] if day in working else 0
            hours = planned - int(day == leave)
            sales = errors = 0
            if hours and person["cashier"]:
                rate = ORDERS[shop] * SEASON[end.month] * (1.35 if day.weekday() >= 5 else 1)
                sales = round(hours * rate * rng.uniform(0.70, 1.25))
                errors = int(rng.random() < min(0.35, sales / 400))
            rows.append([day, who, planned, hours, sales, errors, int(day in lessons), int(day in completed)])
    return month.encode(month.MONTH_FIELDS, sorted(rows))


def generate(root: Path):
    for shop, cfg in shops.SHOPS.items():
        staff = cfg["staff"]
        for m in SEASON:
            end = date(2026, m, monthrange(2026, m)[1])
            data = ledger(shop, staff, end)
            totals = month.aggregate(data, end, staff)
            summary = [[end, who, *(row[k] for k in month.METRICS),
                        month.ratio(row["核实差错单数"], row["收银单数"]),
                        month.ratio(row["已完成课程"], row["应修课程"])] for who, row in totals.items()]
            folder = root / shop / end.isoformat()
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "月度台账.csv").write_bytes(data)
            (folder / "员工月报.csv").write_bytes(month.encode(
                ["统计至", "员工", *month.METRICS, "收银差错率", "课程完成率"], summary))
    (root / "说明.md").write_text("""# 四店五个月的月度考核模拟数据

每家店各有 2026 年 7–11 月的五份完整自然月台账。每月底独立汇总，全套覆盖 153 个自然日。休息日保留记录并记零工时，员工代号只在本店内比较。数据按模拟名册、收银资格、轮休和不同时段单量构造，未使用真实人员或经营记录。

1. 在隔离的演示环境中选择对应门店和目录所示的月末营业日。请保留默认名册。
2. 选“月度台账”，仅上传该月的《月度台账.csv》。打开“月度考核”，与同目录下的《员工月报.csv》逐人核对。员工月报是参考结果，不能用于上传。
3. 在同一门店可比较 M01 从 7 月到 11 月的完课变化。9 月 M02 没有应修课，非收银员工没有收银单，相关比例应显示“无可比数据”。

本系列与 12 月的五日经营演示分别生成，不修改演示数据库。各月收银差错和培训完成情况均为模拟，只用于校验统计。完课不等同于已经独立掌握。""", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="输出目录")
    generate(parser.parse_args().root)
