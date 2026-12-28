"""把四店五日的文件装入独立演示库。使用 python -m tools.demo_pack 资料根目录。"""
import csv
from datetime import date
import json
import os
from pathlib import Path
import sys
import tempfile

import retail_backup as backup
import retail_data as data
import retail_month as month
import retail_pos as pos
import retail_roster as roster
import retail_shops as shops
import retail_skills as skills
from tools.demo_voice import tasks


def read_csv(file):
    with file.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def examples(root, shop, day, case, cfg, plan):
    folder = root / "招聘与培养"
    folder.mkdir(exist_ok=True)
    item = case["item"]
    label = f"模拟案例  /  {shop}  /  {day}  /  {case['title']}\n"
    raw = " ".join(f"{person}说“{words}”" for person, words in case["turns"])
    docs = {
        "当班记录": raw,
        "胜任力标准": label + f"""
观察项    {item['kind']}
现场线索  {item['cue']}
员工原话  {item['quote']}
具体做法  {item['action']}
参考理由  {item['reason']}
现场反馈  {item['proof']}

本版按模拟脚本编写，须经店长核实，并结合其他班次验证。""",
        "月度观察": label + f"""
M01  /  {item['kind']}  /  独立做到
{case['observation']}

下次带教
{case['next_action']}

本条只用于练习如何记录在岗行为。面试和练习结果不计入绩效。""",
    }
    for mode, title in (("hire", "情景面试"), ("train", "举一反三培训")):
        q, a = item["ask"][mode], case[mode]
        docs[title] = label + f"""
第一轮    {q[0]}
条件变化  {q[1]}

—— 练习结束后再看以下参考 ——

回答一    {a[0]}
回答二    {a[1]}

复核要点  {item['reason']}  请结合实际动作和调整理由判断，其他合理做法也可接受。"""
    # 短记录入口仅支持高峰分流、收银复核，另备独立的正反例，不冒充录音转写。
    i = day.day - 24
    peak = max(plan["rows"], key=lambda r:r["flow"])
    goods = cfg["goods"][i % len(cfg["goods"])][0]
    waiting = max(5, peak["flow"] // 4)
    queue = ["按取货和付款分队", "先安排只取货的顾客到取货区", "请已预约的顾客按时段等候",
             "安排同事到队尾提示等候时间", "请已付款的顾客在取货区等候"][i]
    pay = ["屏幕一直在转圈","查不到付款回执","顾客说已扣款","收银机掉线","付款码提示超时"][i]
    docs["示范短记录"] = (f"{peak['hour']:02d}:10 有{waiting}人在排队，我呼叫有收银权限的同事开备用台，{queue}，五分钟后只剩两人。\n"
                     f"{peak['hour']:02d}:30 顾客购买{goods}，{pay}，我暂停再次收款，按原订单核对支付流水，确认到账后补打小票。\n"
                     f"{peak['hour']:02d}:50 客诉已处理。")
    docs["对照短记录"] = (f"有{waiting}人排队，没叫支援，直到有人催促才开始分队。\n"
                     f"顾客购买{goods}，{pay}，没查订单就请顾客再付一次，后来需要核对两笔款项。")
    for name, content in docs.items():
        (folder / f"{name}.txt").write_text(content.strip()+"\n", encoding="utf-8")
    (folder / "案例.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    return raw


def load_one(db, cfg, day, root):
    folder = root / "经营"
    groups = (("分时客流",), ("收银小票", "库存快照"), ("月度台账",))
    for kind, names in zip(data.GROUPS, groups, strict=True):
        data.save(db, day, cfg, kind, [(folder / f"{name}.csv").read_bytes() for name in names])
    inputs, saved, errors = data.load(db, day, cfg)
    assert not errors and len(saved) == 3, errors
    plan = roster.plan(inputs["客流"], cfg["capacity"], staff=cfg["staff"], hours=shops.hours(cfg))
    cash = inputs["收银与库存"]
    ref = root / "参考"
    summary, = read_csv(ref / "门店总览.csv")
    assert int(summary["预计客流"]) == sum(inputs["客流"])
    assert int(summary["潮汐班缺口人时"]) == plan["gap"]
    assert str(cash["net"]) == summary["净实收"]
    for r in read_csv(ref / "员工月报.csv"):
        for key in month.METRICS:
            assert inputs["月度台账"][r["员工"]][key] == int(r[key])
    for r, a in zip(read_csv(ref / "交班核对.csv"), cash["alerts"], strict=True):
        assert all(a[k] == r[k] for k in ("类型", "对象", "情况"))
        pos.handovers(db, cash, (int(r["序号"]), r["状态"], r["备注"], r["店长代号"]))
    rows = [[who, x["start"], x["end"], x["hours"], "是" if x["cashier"] else "否",
             x["begin"], "、".join(str(h) for h in plan["shifts"][who])] for who, x in cfg["staff"].items()]
    (ref / "员工名册与班次.csv").write_bytes(month.encode(
        ("员工","最早上班","最晚下班","工时","可收银","固定班开始","建议在岗小时"), rows))
    return plan


def package(base):
    dest = base / "05_演示库"
    dest.mkdir(exist_ok=True, parents=True)
    if any(dest.glob("retail*.db")) or (dest/"backups").exists():
        raise FileExistsError("已有演示库。请另选新的资料目录，避免覆盖已保存的记录。")
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        stage = Path(tmp)
        os.environ["COGTRACE_RETAIL_DB"] = str(stage / "retail.db")
        os.environ["COGTRACE_DAY_DIR"] = str(stage / "全天录音")
        os.environ.pop("COGTRACE_BACKUP_DIR", None)
        points = []
        for shop, ds, folder, case, _ in tasks(base):
            day = date.fromisoformat(ds)
            db = month.location(shop)
            assert db.parent == stage
            data.prepare(db, shop)
            cfg = shops.load(db, shop)
            plan = load_one(db, cfg, day, folder.parent)
            raw = examples(folder.parent, shop, day, case, cfg, plan)
            item, manager = case["item"], "模拟店长"
            v = skills.publish(db, day, manager, raw, "", [item], "模拟脚本参考", sample=True)
            release = skills.current(db)
            for mode in ("hire", "train"):
                assert skills.exercise(release, item["kind"], mode)["prompts"] == item["ask"][mode]
                skills.review(db, v, item["kind"], mode, case[mode], ["有行为依据"] * 2,
                              "模拟复核，参考理由为“" + item["reason"] + "”", manager)
            month.save(db, "sample", day, "M01", release, item["kind"], "独立做到",
                       case["observation"], case["next_action"], manager)
            assert len(month.reviews(db, "sample", day, "M01")) == v == day.day - 23
            assert len(skills.recent(db)) == 2 * v
            point = backup.manual(db, shop)
            count, _, last = backup.inspect(db, shop, point)
            assert last == ds and count == v
            points.append((shop, ds, count, v, case["title"], point.label, str(point.file.relative_to(stage))))
        (stage / "恢复点.csv").write_bytes(month.encode(
            ("模拟门店", "截止营业日", "累计天数", "标准版本", "对应案例", "备份名称", "演示库内相对路径"), points))
        for f in stage.iterdir():
            if not f.name.endswith(".lock"):
                f.rename(dest / f.name)
    print(f"{len(points)} 份门店营业日数据已导入并回读，手动恢复点全部通过检查。")


if __name__ == "__main__":
    os.umask(0o077)
    package(Path(sys.argv[1]).resolve())
