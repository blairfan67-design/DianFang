"""每个人这一天的安排：忙时接待，空出来的时间补货、复盘、练习。全部由规则排出，店长确认。"""
SERVE, TILL, SPARE = "接待", "收银", "机动"


def chores(stock=(), kept=(), extra=""):
    """[(短名, 具体做什么, 为什么)]，越靠前越先排。stock 是前一天闭店盘点，kept 是店长发布过的做法。"""
    out = [("店长安排", t.strip(), "店长写的") for t in extra.replace("，", "、").replace(",", "、").split("、") if t.strip()]
    for i in stock:
        if i["实盘"] <= i["预警线"]:
            out.append(("补货", i["品名"], f"前一天盘点剩 {i['实盘']} 件，预警线 {i['预警线']} 件"))
    for i in stock:
        if i["差异"]:
            out.append(("复盘", i["品名"], f"前一天实盘比账面{'多' if i['差异'] > 0 else '少'} {abs(i['差异'])} 件"))
    out += [("练习", kind, "店长发布的标准") for kind in kept]
    out.append(("陈列", "整理陈列和清洁", "每天都要做"))
    return out


def arrange(plan, jobs):
    """先留够接待的人，多出来的人才安排别的事。一件事占一个人一小时。高峰时段不安排杂事。"""
    top = max((r["flow"] for r in plan["rows"]), default=0)
    todo, done = list(jobs), []
    cells = {p: {} for p in plan["shifts"]}
    count = dict.fromkeys(cells, 0)
    spare = 0
    for r in plan["rows"]:
        for p in r["staff"]:
            cells[p][r["hour"]] = TILL if p == r["cashier"] else SERVE
        free = max(0, len(r["staff"]) - r["need"])
        spare += free
        busy = r["flow"] and r["flow"] >= .8 * top
        # 主收银不离岗。先轮到今天还没离开过接待的人，再看谁今天已经上得久。
        crew = sorted((p for p in r["staff"] if p != r["cashier"]), key=lambda p: (count[p], -len(cells[p])))
        for p in crew[:free]:
            job = None if busy else next((j for j in todo if not (j[0] == "练习" and any(d[1] == p and d[2][0] == "练习" for d in done))), None)
            cells[p][r["hour"]] = job[0] if job else SPARE
            if job:
                todo.remove(job)
                done.append((r["hour"], p, job))
                count[p] += 1
    people = []
    for p, slots in plan["shifts"].items():
        gaps = [h for h in range(slots[0], slots[-1] + 1) if h not in slots]
        people.append(dict(who=p, start=slots[0], end=slots[-1] + 1, hours=len(slots), rest=gaps))
    return dict(cells=cells, done=done, left=todo, people=people, free=spare, hours=plan["hours"], need=sum(r["need"] for r in plan["rows"]))
