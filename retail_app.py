"""店有方 · 店长工作台。所有外部数据按日、按来源切换。"""
import sqlite3
from datetime import date
from hashlib import sha256
from html import escape
from pathlib import Path

import streamlit as st

import day_view
import retail_ask as ask
import retail_backup as backup
import retail_data as data
import retail_intake as intake
import retail_month as month
import retail_pos as pos
import retail_roster as roster
import retail_shops as shops
import retail_skills as skills
import retail_skills_view as teaching
import retail_tasks as tasks

SECTIONS = {"overview": ("门店总览", "space_dashboard"), "schedule": ("潮汐排班", "calendar_month"),
            "day": ("全天录音", "mic"), "talent": ("招聘与培养", "school"), "month": ("月度考核", "fact_check"),
            "cash": ("收银与库存", "point_of_sale")}
DEFAULT_DATE = date(2026, 12, 28)
ss = st.session_state


def navigate(section, lesson=None, kind=None):
    ss.shop_section = section
    if lesson:
        ss.skill_open = lesson
        ss.skill_focus = kind


def jump(title, section, key, lesson=None, kind=None):
    st.button(title, key=key, on_click=navigate, args=(section, lesson, kind),
              icon=":material/arrow_forward:", type="tertiary")


def metrics(items):
    cards = []
    for item in items:
        label, value, note = map(lambda x: escape(str(x)), item[:3])
        warn = " warn" if len(item) == 4 and item[3] else ""
        cards.append(f'<div class="shopmetric{warn}"><small>{label}</small><strong>{value}</strong><span>{note}</span></div>')
    st.html('<div class="shopsum">' + "".join(cards) + '</div>')


def plot(plan):
    peak = max(plan["rows"], key=lambda r: r["flow"])
    bars = []
    for r in plan["rows"]:
        ratio = 85 * r["flow"] / max(peak["flow"], 1)
        state = " peak" if r["flow"] and r["flow"] >= .8 * peak["flow"] else ""
        tip = f"{r['hour']:02d} 点预计 {r['flow']} 人次，需 {r['need']} 人，建议排 {len(r['staff'])} 人"
        bars.append(f'<div title="{tip}"><div class="shopbarval{state}" style="height:{ratio}%"><span>{r["flow"]}</span></div></div>')
    axis = "".join(f"<span>{h:02d}</span>" for h in shops.hours(ss.cfg))
    msg = (f"{peak['hour']}:00 客流最高，预计 {peak['flow']} 人次，建议至少 {peak['need']} 人在岗。"
           if peak["flow"] else "各时段客流为零，仍按最低在岗人数排班。")
    st.html('<div class="shopheading">分时客流预测<div class="shoplegend"><i></i>人次<i></i>高峰</div></div>'
            + '<div class="shopplot">' + "".join(bars) + '</div><div class="shopaxis">' + axis
            + '</div><div class="shopnote">' + msg + '</div>')


def tick(db, day, item, key):
    if ss.preview_demo:  # 看模拟数据时打的勾不写进本店记录
        (ss.demo_done.add if ss[key] else ss.demo_done.discard)(item)
    else:
        data.tick(db, day, item, ss[key])


def todo_list(db, day, items):
    """打勾就收起。按标题加内容记，数字变了算新的一件，会重新出现。"""
    ss.setdefault("demo_done", set())
    done = ss.demo_done if ss.preview_demo else data.ticked(db, day)
    rows = [(f"{title}｜{text}", title, text, warn) for title, text, warn in items]

    def row(item, title, text, warn, on):
        key = f"todo_{'on' if on else 'warn' if warn else 'off'}_{sha256(f'{db}{day}{item}'.encode()).hexdigest()[:10]}"
        with st.container(key=f"row_{key}", gap=None):
            st.checkbox(title, value=on, key=key, on_change=tick, args=(db, day, item, key))
            st.html(f'<div class="shoptodo">{escape(text)}</div>')

    left = [r for r in rows if r[0] not in done]
    for r in left[:5]:
        row(*r, False)
    if len(left) > 5:
        st.caption(f"还有 {len(left) - 5} 件，打勾后接着出现。")
    if not left:
        st.write("待办都打勾了。")
    if finished := [r for r in rows if r[0] in done]:
        with st.expander(f"已打勾 {len(finished)} 件"):
            for r in finished:
                row(*r, True)


def home(db, day, plan, cash, release, logs):
    states = {r["item"]:r["state"] for r in logs}
    pending = [a for i,a in enumerate(cash["alerts"] if cash else []) if states.get(i) != "已核对"]
    issues = len(pending)
    tickets = [a for a in pending if a["类型"] == "小票应实差"]
    mismatch = sum(a["类型"] == "盘点差异" for a in pending)
    low = issues - mismatch - len(tickets)
    if not plan or not cash:  # 只拖了一部分文件，没有的就写待导入，不拿模拟数字顶替
        wait = lambda label, what: (label, "—", f"等你拖入{what}")
        metrics([("预计进店客流", f"{sum(r['flow'] for r in plan['rows']):,}", "人次") if plan else wait("预计进店客流", "分时客流"),
                 ("排班缺口 · 人时", f"{plan['fixed_gap']} → {plan['gap']}", "固定班 → 潮汐班", plan["gap"]) if plan else wait("排班缺口 · 人时", "分时客流"),
                 ("当日净实收 · 元", f"{cash['net']:,.2f}", f"{cash['sales']} 笔销售") if cash else wait("当日净实收 · 元", "小票和库存"),
                 ("待核对提醒", len(cash["alerts"]), "小票、盘点和补货", len(cash["alerts"])) if cash else wait("待核对提醒", "小票和库存")])
        if plan:
            with st.container(key="shop_card_chart"):
                plot(plan)
                jump("查看班表与调整建议", "schedule", "home_shifts")
        if cash:
            jump("核对原单与商品", "cash", "home_cash")
        return
    total = sum(r["flow"] for r in plan["rows"])
    metrics([("预计进店客流", f"{total:,}", f"人次  ·  {ss.cfg['open']:02d}:00 – {ss.cfg['close']}:00"),
             ("排班缺口 · 人时", f"{plan['fixed_gap']} → {plan['gap']}", f"固定班 → 潮汐班  ·  共 {plan['hours']} 人时", plan["gap"]),
             ("当日净实收 · 元", f"{cash['net']:,.2f}", f"{cash['sales']} 笔销售  ·  {cash['returns']} 笔退货"),
             ("待核对提醒", issues, f"收银 {len(tickets)}   ·   盘差 {mismatch}   ·   补货 {low}", issues)])
    left, right = st.columns([1.55, 1], gap="medium")
    with left, st.container(key="shop_card_chart"):
        plot(plan)
        jump("看每个人今天做什么", "schedule", "home_shifts")
    with right, st.container(key="shop_card_todo"):
        st.subheader("店长待办", anchor=False)
        notes = [("收银时段缺人" if plan["cashier_gap"] else "确认排班建议", plan["suggestions"][0], plan["gap"] or plan["cashier_gap"])]
        for item in tickets:
            notes.append((f"核对小票 {item['对象']}", item["情况"] + "，请查支付流水。", True))
        if mismatch or low:
            notes.append(("复盘库存", f"还有 {mismatch} 种商品待复盘，{low} 种待确认补货。", True))
        if not issues:
            notes.append(("收银与库存", "本批已无待核对事项，原始差异仍可回看。", False))
        notes.append(("复盘收银服务", f"第 {release['version']} 版可用于练习，实际表现另行观察。" if release
                      else "待核对高峰分流和异常支付的处理记录。", False))
        todo_list(db, day, notes)
        jump("核对原单与商品", "cash", "home_cash")
    with st.container(key="shop_card_people"):
        a, b, c = st.columns([3, 1, 1], vertical_alignment="center")
        a.subheader("优秀员工 · 胜任力标准", anchor=False)
        if not release:
            a.caption("还没有标准 · 从优秀员工一天的录音里找出做法，店长核对后用来招聘和带教。")
        else:
            a.caption(f"第 {release['version']} 版 · {'含模拟记录' if release['sample'] else '单日记录'} · " +
                      "、".join(i["kind"] for i in release["items"]))
        with b:
            if release:
                jump("招聘实操", "talent", "home_job", "招聘实操")
            else:
                jump("从录音提炼", "day", "home_job")
        with c:
            jump("月度复核", "month", "home_month")


def grid(plan, fixed):
    staff, till, gap = ("fixed", "fixed_cashier", "fixed_gap") if fixed else ("staff", "cashier", "gap")
    rows = plan["rows"]
    table = '<div class="shopgrid"><table><tr><th>时段</th>' + "".join(f"<th>{h:02d} 时</th>" for h in shops.hours(ss.cfg)) + '</tr>'
    for label, values in (("预计客流", [r["flow"] for r in rows]), ("所需人数", [r["need"] for r in rows])):
        table += f"<tr><th>{label}</th>" + "".join(f"<td>{n}</td>" for n in values) + "</tr>"
    for name in ss.cfg["staff"]:
        table += f"<tr><th>{name}</th>"
        for r in rows:
            table += ('<td class="till">收银</td>' if r[till] == name else
                      '<td class="work">在岗</td>' if name in r[staff] else '<td>—</td>')
        table += "</tr>"
    table += "<tr><th>排 / 需</th>"
    for r in rows:
        css = "short" if r[gap] or not r[till] else "work"
        table += f'<td class="{css}">{len(r[staff])} / {r["need"]}</td>'
    st.html(table + "</tr></table></div>")


def day_jobs(db, day, history):
    """补货和复盘看前一天闭店的盘点，当天晚上的盘点那时还没有。"""
    if ss.preview_demo:
        return "模拟盘点", pos.analyze(day, shop=ss.cfg)["stock"]
    for d in history:
        if d < day and (cash := data.load(db, d, ss.cfg)[0].get("收银与库存")):
            return f"{d:%m 月 %d 日}闭店盘点", cash["stock"]
    return None, ()


def today(db, day, plan, history):
    """每个人一行，每小时做什么。"""
    source, stock = day_jobs(db, day, history)
    with st.container(key="shop_card_today"):
        st.subheader("每个人今天的安排", anchor=False)
        wrote = ss.setdefault("jobs", {})
        extra = wrote[day] = st.text_input("今天还有别的事要做吗", wrote.get(day, ""), key=f"s_jobs_{day}", max_chars=120, placeholder="例：布置周末活动、贴新价签。每件事占一个人一小时")
        got = tasks.arrange(plan, tasks.chores(stock, [r[4]["kind"] for r in skills.kept(db)], extra))
        said = f"店里一共上 {got['hours']} 人时，接待需要 {got['need']} 人时。"
        if got["free"]:
            said += f"客人少的时候能空出 {got['free']} 人时，排进了 {len(got['done'])} 件事" + (f"，还有 {got['free'] - len(got['done'])} 人时机动。" if got["free"] > len(got["done"]) else "。")
        else:
            said += "今天没有空出来的时间。"
        if plan["gap"]:
            said += f"客人多的时候还缺 {plan['gap']} 人时，要另外找人支援。"
        st.write(said)
        first, last = plan["rows"][0]["hour"], plan["rows"][-1]["hour"]
        tone = {tasks.TILL: "till", tasks.SERVE: "work", tasks.SPARE: "spare"}
        table = '<div class="shopgrid shoptoday"><table><tr><th>员工</th>' + "".join(f"<th>{r['hour']:02d} 时</th>" for r in plan["rows"]) + "</tr>"
        table += "<tr><th>预计客流</th>" + "".join(f"<td>{r['flow']}</td>" for r in plan["rows"]) + "</tr>"
        for p in got["people"]:
            table += f"<tr><th>{escape(p['who'])}<small>{p['hours']} 小时</small></th>"
            for r in plan["rows"]:
                h = r["hour"]
                what = got["cells"][p["who"]].get(h)
                more = "<small>开门准备</small>" if what and h == first else "<small>收尾交班</small>" if what and h == last else ""
                table += (f'<td class="{tone.get(what, "job")}">{escape(what)}{more}</td>' if what else
                          '<td class="rest">休息</td>' if h in p["rest"] else "<td>—</td>")
            table += "</tr>"
        st.html(table + "</table></div>")
        for hour, who, (kind, what, why) in got["done"]:
            st.text(f"{hour:02d}:00　{who}　{kind} · {what}（{why}）")
        for kind, what, _ in got["left"]:
            if kind == "店长安排":  # 店长自己写的，没有空档也要看得到
                st.text(f"随时安排　{what}")
        if not source:
            st.caption("没有前一天的库存盘点，所以没有安排补货和复盘。")
        elif got["done"]:
            st.caption(f"补货和复盘来自{source}。练习来自店长已发布的标准。")
        rows = [[day, p["who"], f"{h:02d}:00", got["cells"][p["who"]].get(h, "休息"),
                 "、".join(j[1] for hh, w, j in got["done"] if (hh, w) == (h, p["who"]))]
                for p in got["people"] for h in range(p["start"], p["end"])]
        st.download_button("导出今天的安排", month.encode(["日期", "员工", "时段", "做什么", "具体内容"], rows), f"今天的安排_{day}.csv", "text/csv")
        jump("去练习", "talent", "today_practice", "举一反三")


def schedule(day, plan, db, history):
    with st.container(key="shop_card_controls"):
        a, b, c = st.columns([1, 1, 1.5])
        cap = a.number_input("人均每小时接待量", 1, 500, ss.capacity, key="s_cap")
        minimum = b.number_input("最低在岗人数", 1, 6, ss.minimum, key="s_min")
        off = c.multiselect("本日请假", list(ss.cfg["staff"]), default=ss.away, key="s_off", placeholder="选择请假员工")
        if (cap, minimum, off) != (ss.capacity, ss.minimum, ss.away):
            ss.update(capacity=cap, minimum=minimum, away=off)
            st.rerun()
        st.caption("每小时所需人数取客流除以接待量后向上取整，与最低人数取较大值。每小时至少一名有收银资格的人在岗。")
    metrics([("总工时", f"{plan['hours']} 人时", f"固定班 {plan['fixed_hours']} 人时"),
             ("固定班缺口", f"{plan['fixed_gap']} 人时", "各时段缺人数量之和"),
             ("潮汐班缺口", f"{plan['gap']} 人时", "未被当前班次覆盖的需求", plan["gap"]),
             ("收银空档", f"{plan['cashier_gap']} 小时", "单独提示，不与缺岗相加", plan["cashier_gap"])])
    today(db, day, plan, history)
    with st.container(key="shop_card_roster"):
        a, b = st.columns([3, 2])
        a.subheader("逐时班表", anchor=False)
        mode = b.radio("方案", ["潮汐班", "固定班"], horizontal=True, label_visibility="collapsed")
        grid(plan, mode == "固定班")
        if not plan["exact"]:
            st.caption("员工较多，这份班表是逐步调整出来的，不保证是最优的一份。")
        st.caption("深绿为主收银岗，浅绿为其他在岗人员。横线表示未排班或休息。橙色时段缺人或缺收银资格。")
        st.markdown("**潮汐班调整建议**")
        for tip in plan["suggestions"]:
            st.write(tip)
        rows = [[day, r["hour"], r["flow"], r["need"], "、".join(r["staff"]), r["cashier"] or "缺岗", r["gap"]] for r in plan["rows"]]
        st.download_button("导出潮汐班建议表", month.encode(["日期","小时","客流","所需人数","在岗","主收银","缺口"], rows),
                           f"潮汐班建议_{day}.csv", "text/csv")
    with st.expander("查看可用时段与排班约束"):
        st.write("每人当班工时固定。六小时和八小时班中间休息一小时，四小时短班连续上岗。优先保障收银，再减少缺岗。方案供店长确认。")
        st.dataframe([{"员工": k, "可用时段": f"{r['start']:02d}–{r['end']:02d}", "工时": r["hours"],
                       "可收银": "是" if r["cashier"] else "否"} for k,r in ss.cfg["staff"].items()], hide_index=True, width="stretch")


def handover_view(db, cash, logs):
    states = {r["item"]:r["state"] for r in logs}
    alerts = [dict(a,交班状态=states.get(i,"待核对")) for i,a in enumerate(cash["alerts"])]
    st.dataframe(alerts, hide_index=True, width="stretch")
    sig = sha256(cash["batch"].encode()).hexdigest()[:16]
    idx = st.selectbox("选择待办，查看关联交易", list(range(len(alerts))),
                       format_func=lambda i: f"{alerts[i]['类型']} · {alerts[i]['对象']}", key=f"issue_{sig}")
    item = alerts[idx]
    if item["类型"] == "小票应实差":
        rows = [r for r in cash["details"] if r["小票号"] == item["对象"]]
    else:
        rows = [r for r in cash["details"] if f"{r['SKU']} · {r['品名']}" == item["对象"]]
    if rows:
        with st.expander(f"查看关联的 {len(rows)} 条商品明细"):
            st.dataframe(rows, hide_index=True, width="stretch")
    with st.form(f"issue_note_{sig}_{idx}_{len(logs)}"):
        a, b = st.columns([2,1])
        status = a.radio("交班状态", pos.STATES, horizontal=True, index=pos.STATES.index(item["交班状态"]))
        manager = b.text_input("店长代号", max_chars=24)
        note = st.text_input("核对依据或交班事项", max_chars=240, placeholder="核对了什么、还需谁跟进。请勿填写顾客信息。")
        if st.form_submit_button("记录交班", type="primary"):
            try:
                pos.handovers(db, cash, (idx, status, note, manager))
            except ValueError as e:
                st.error(str(e))
            else:
                ss.shop_message = "本机已记录交班。原始收银金额与库存保持不变。"
                st.rerun()
    if logs:
        with st.expander("本批交班历史"):
            st.dataframe([{"时间":r["changed"],"事项":alerts[r["item"]]["对象"],"状态":r["state"],
                           "记录":r["evidence"],"店长":r["manager"]} for r in reversed(logs)], hide_index=True, width="stretch")


def cash_view(db, cash, logs):
    metrics([("净实收 · 元", f"{cash['net']:,.2f}", f"净应收 {cash['due']:,.2f} 元"),
             ("小票应实差 · 元", f"{cash['gap']:+,.2f}", f"{cash['cash_alerts']} 张存在差异", cash['cash_alerts']),
             ("销售单", cash["sales"], f"另有 {cash['returns']} 笔退货"),
             ("实盘与补货", f"{cash['mismatch']} 种盘差", f"{cash['low']} 种达到预警线", cash["mismatch"])])
    with st.container(key="shop_card_pos"):
        st.subheader("交班核对", anchor=False)
        st.caption(pos.NOTE)
        if cash["alerts"]:
            handover_view(db, cash, logs)
        else:
            st.success("未触发收银和库存提醒。")
        st.subheader("商品库存", anchor=False)
        st.caption("账面数 = 期初 + 入库 − 净售。差异 = 实盘 − 账面。")
        st.dataframe(cash["stock"], hide_index=True, width="stretch")
        with st.expander("按员工和小票回看收银明细"):
            st.dataframe(cash["staff"], hide_index=True, width="stretch")
            query = st.text_input("按小票号筛选", placeholder="输入部分或完整小票号")
            data = [r for r in cash["receipts"] if query.strip().lower() in r["小票号"].lower()]
            if data:
                st.dataframe(data, hide_index=True, width="stretch")
            else:
                st.info("没有匹配的小票。")
        st.caption("这里只提供复核线索。未核实的应实差不会写入月度员工差错。")
        jump("查看收银复核练习", "talent", "cash_practice", "举一反三", "收银复核")


def performance(day, totals, db, release, demo):
    scope = "sample" if demo else "imported_" + ss.month_batch
    with st.container(key="shop_card_month"):
        st.subheader(f"{day.month} 月门店表现", anchor=False)
        st.caption(f"统计至 {day} · 按员工汇总原始数量，差错仅计已核实单据。未收银或未分配课程时保留空缺。")
        table = []
        for member, row in sorted(totals.items()):
            plan, actual, sales, mistakes, assigned, done = (row[k] for k in month.METRICS)
            table.append({"员工":member, "出勤 / 计划工时":f"{actual} / {plan}", "收银单数":sales,
                          "核实差错单": mistakes, "收银差错率":month.ratio(mistakes, sales),
                          "完课 / 应修":f"{done} / {assigned}", "课程完成率":month.ratio(done, assigned)})
        st.dataframe(table, hide_index=True, width="stretch")
        if not release:
            st.info("已有月度数量。店长发布试行标准后，可以记录对应的在岗表现。")
            jump("从当班记录提炼标准", "talent", "month_build", "提炼标准")
            return
        if not demo and release["sample"]:
            st.warning("本版标准含模拟记录，不能用于导入的月度台账。请用已授权的脱敏记录另行核对。")
            jump("重新核对标准", "talent", "month_real", "提炼标准")
            return
        if release["day"] > day.isoformat():
            st.info("当前标准的示范记录晚于统计日，请先核对日期。")
            return
    with st.container(key="shop_card_review"):
        st.subheader("店长行为复核", anchor=False)
        st.caption("收银服务岗 · 试行标准仅辅助带教。请单独核对当月在岗证据，面试与练习结果不计入绩效。")
        a, b = st.columns(2)
        cash_only = all(x["kind"] in skills.KINDS for x in release["items"])
        pool = [p for p in totals if ss.cfg["staff"][p]["cashier"] or not cash_only]
        if not pool:
            st.info("本批没有收银服务岗的月度数据。")
            return
        member = a.selectbox("收银服务岗员工", sorted(pool), key="review_member")
        items = {x["kind"]: x for x in release["items"]}
        kind = b.selectbox("观察行为", list(items), key="review_kind")
        st.text(f"第 {release['version']} 版 · {items[kind]['action']}")
        history = month.reviews(db, scope, day, member)
        current = next((r for r in history if r["kind"] == kind and r["version"] == release["version"]), {})
        token = f"{scope}_{day:%Y%m}_{member}_{release['version']}_{kind}"
        with st.form(f"review_{token}"):
            state = st.radio("当月观察结果", month.STATES, horizontal=True,
                             index=month.STATES.index(current.get("state", "证据不足")))
            evidence = st.text_input("脱敏事例与依据", value=current.get("evidence",""), max_chars=400,
                                     placeholder="例如班次、任务、员工的具体操作和结果。缺证时写明原因。")
            x, y = st.columns([3,1])
            action = x.text_input("下一步带教或观察安排", value=current.get("next_action",""), max_chars=200)
            manager = y.text_input("店长代号", value=current.get("manager",""), max_chars=24)
            st.caption("同月同人同版本的同一行为再次保存会更新本条记录。")
            if st.form_submit_button("保存月度复核", type="primary"):
                try:
                    month.save(db, scope, day, member, release, kind, state, evidence, action, manager)
                    history = month.reviews(db, scope, day, member)
                    st.success("已保存在本机。")
                except ValueError as e:
                    st.error(str(e))
        if history:
            st.dataframe([{"版本":r["version"],"行为":r["kind"],"结果":r["state"],"依据":r["evidence"],
                           "下一步":r["next_action"],"店长":r["manager"]} for r in history], hide_index=True, width="stretch")
        jump("按这条做法练习", "talent", "review_training", "举一反三", kind)


def default_month(day):
    stats = {r["员工"]: r["销售单"] for r in pos.analyze(day, shop=ss.cfg)["staff"]}
    return month.sample(day, ss.cfg["staff"], stats)


def switch(source="shop_pick"):
    """换店时清掉上一家店的页面缓存、草稿和作答。"""
    keep = {"shop_pick": ss[source], "shop_section": ss.shop_section, "business_day": ss.business_day}
    ss.clear()
    ss.update(keep)


def shop_settings(db):
    cfg = ss.cfg
    st.caption("下面是这家店自己的，和别的店互不影响。" + ("现在用的是店长填的名册。" if cfg["own"] else "现在用的是模拟名册，请改成真实情况。"))
    a, b, c = st.columns(3)
    opening = a.number_input("几点开门", 0, 23, cfg["open"], key="set_open")
    closing = b.number_input("几点关门", 1, 24, cfg["close"], key="set_close")
    cap = c.number_input("每人每小时能接待几人", 1, 500, cfg["capacity"], key="set_cap")
    num = lambda label: st.column_config.NumberColumn(label, min_value=0, max_value=24, step=1, required=True)
    rows = st.data_editor([{"员工": k, "最早几点": v["start"], "最晚几点": v["end"], "工时": v["hours"], "可收银": v["cashier"], "固定几点上班": v["begin"]} for k, v in cfg["staff"].items()],
                          num_rows="dynamic", hide_index=True, width="stretch", key=f"set_staff_{ss.set_n}",
                          column_config={"员工": st.column_config.TextColumn("员工", required=True, max_chars=16), "最早几点": num("最早几点"), "最晚几点": num("最晚几点"),
                                         "工时": st.column_config.SelectboxColumn("工时", options=[4, 6, 8], required=True), "可收银": st.column_config.CheckboxColumn("可收银", default=False), "固定几点上班": num("固定几点上班")})
    x, y = st.columns(2)
    done = None
    if x.button("保存这家店的设置", key="set_save", type="primary"):
        try:
            shops.save(db, opening, closing, cap, [tuple(r.get(k) for k in ("员工", "最早几点", "最晚几点", "工时", "可收银", "固定几点上班")) for r in rows])
        except ValueError as e:
            st.error(f"没有保存。{e}")
        else:
            done = f"已保存{cfg['name']}的营业时间和员工。"
    if cfg["own"] and y.button("恢复模拟名册", key="set_reset"):
        shops.reset(db)
        done = "已恢复模拟名册。"
    if done:
        ss.shop_message = done
        st.rerun()


def pick_day():
    if ss.day_top:
        ss.shop_date = ss.day_top
        change_date()


def change_date(history=False):
    if history:
        ss.shop_date = ss.saved_day
        ss.saved_day = None
    if ss.shop_date:
        ss.business_day = ss.shop_date
        ss.preview_demo = False
        for k in ("drop_bad", "drop_sound"):
            ss.pop(k, None)
        ss.away = []
        ss.pop("s_off", None)
        ss.upload_n += 1


def drop_zone(db, day, first):
    """所有文件一起拖进来，自动认出是哪一种。"""
    with st.container(key="shop_card_drop"):
        st.subheader("把当天的文件拖进来" if first else "拖入新一天的文件", anchor=False)
        st.caption("分时客流、收银小票、库存快照、月度台账和录音可以一起拖，不用分类。支持 CSV、Excel 和常见录音。日期看文件里写的，几天的一起拖也会分开存。")
        files = st.file_uploader("把文件拖到这里", type=intake.TYPES, accept_multiple_files=True, max_upload_size=1000,
                                 key=f"drop_{ss.upload_n}", label_visibility="collapsed") or []
        sounds = [f for f in files if intake.is_sound(f.name)]
        agree = not sounds or st.checkbox("录音已经告诉员工和顾客", key="drop_ok")
        why = intake.audio.asr.missing() if sounds else ""
        if why:
            st.warning(f"{why}，录音暂时不能转写，其他文件照常分析。")
        a, b = st.columns([1, 3], vertical_alignment="center")
        if a.button("开始分析", key="drop_go", type="primary", width="stretch", disabled=not files or not agree):
            good, bad = [], []
            try:
                good, bad = intake.take(db, ss.cfg, [(f.name, f.getvalue()) for f in files if f not in sounds])
            except (sqlite3.Error, OSError) as e:
                bad.append(f"没有存好，请重试。{e}")
            if good:
                ss.business_day = good[-1][1]
                ss.pop("shop_date", None)
                ss.away = []
                ss.pop("s_off", None)
            if sounds and not why:
                ss.drop_sound = intake.hear(ss.cfg, ss.business_day, [(f.name, f.getvalue()) for f in sounds])
                ss.pop("day_pick", None)
            ss.update(preview_demo=False, upload_n=ss.upload_n + 1, drop_bad=bad)
            if good:
                ss.shop_message = "已导入 " + "、".join(f"{d:%m-%d}" for d in sorted({d for _, d in good})) + f"，现在看的是 {ss.business_day:%m-%d}。"
            st.rerun()
        if first and not files:
            b.button("手边没有文件，先看模拟数据", key="see_demo", type="tertiary", on_click=ss.update, kwargs={"preview_demo": True})


@st.fragment(run_every=3)
def sound_state(ids):
    every = [d for i in ids if (d := intake.audio.get(i))]
    if not every:
        return
    left = [d for d in every if d["state"] in ("处理中", "等待")]
    good = [(d, m) for d in every for m in d["moments"] if m["state"] == "做了"]
    many = f"（{len(every) - len(left)}/{len(every)} 天）" if len(every) > 1 else ""
    if left:
        st.markdown(f"**录音 → 员工做法**　本机 AI 正在听{many}，听到的话会一句句出来")
    else:
        st.markdown(f"**录音 → 员工做法**　听完了{many}，找到 {len(good)} 段值得学的做法")
    now = left[0] if left else every[-1]
    if now["note"]:
        st.warning(now["note"])
    if len(every) > 1:
        st.caption(now["day"])
    for r in now["lines"][-8:]:
        st.text(f"{intake.audio.clock(now, r['at'])}　{r['text']}")
    for d, m in good:
        st.success(f"{d['day'] + '　' if len(every) > 1 else ''}{m['kind']}　{m['action'] or '找到一段做法，请看原话'}")
    if st.button("去录音页核对", key="sound_open", icon=":material/arrow_forward:", type="tertiary"):
        navigate("day")
        st.rerun()


def data_sources(db, day, history):
    n = ss.upload_n
    a, b = st.columns(2)
    a.date_input("营业日期", value=day, key="shop_date", on_change=change_date,
                 help="换日后自动读取本店当天的记录。本日请假设置仅在当前页面临时使用。")
    b.selectbox("已保存的营业日", history, index=None, placeholder="选择日期查看历史数据",
                key="saved_day", disabled=not history, on_change=change_date, args=(True,))
    if ss.saved:
        st.caption("本店当天已保存　" + "　·　".join(f"{k} {ss.saved[k][0]}" for k in data.GROUPS if k in ss.saved))
    st.caption("请使用获授权的脱敏 CSV。核对成功后保存到本机，替换本店所选营业日的同组数据。")
    samples = [month.encode(month.FLOW_FIELDS, [(day,h,f) for h,f in zip(shops.hours(ss.cfg), ss.cfg["flow"])]),
               *pos.samples(day, ss.cfg), default_month(day)]
    names = ("分时客流", "收银小票", "库存快照", "月度台账")
    for col, label, sample in zip(st.columns(4), names, samples):
        col.download_button(label+"样表", sample, f"模拟_{label}_{day}.csv", "text/csv", width="stretch")
    opt = st.radio("要替换的数据", data.GROUPS, horizontal=True, key="file_kind")
    indexes = {"客流":[0], "收银与库存":[1,2], "月度台账":[3]}[opt]
    files = [st.file_uploader(names[i], type="csv", key=f"input_{n}_{i}") for i in indexes]
    st.caption(f"客流覆盖 {ss.cfg['open']} 至 {ss.cfg['close'] - 1} 点。小票与库存必须同日成对导入。月度表每人每天一行，工时按整小时填，员工编号要和本店名册一致。")
    a,b = st.columns(2)
    if a.button("核对并应用", key="apply_source", type="primary", disabled=not all(files)):
        try:
            changed = data.save(db, day, ss.cfg, opt, [file.getvalue() for file in files])
        except (ValueError, sqlite3.Error, OSError) as e:
            st.error(f"没有替换原数据。{e}")
        else:
            ss.preview_demo = False
            ss.upload_n += 1
            ss.shop_message = (f"{day} · {opt}已保存到本店数据库。" if changed else f"{opt}与已存文件一致，没有重复写入。")
            st.rerun()
    if b.button("关掉模拟数据" if ss.preview_demo else "查看模拟数据", key="clear_imports"):
        ss.preview_demo = not ss.preview_demo
        ss.upload_n += 1
        st.rerun()
    if ss.saved:
        with st.popover("清空这一天导入的数据"):
            st.write(f"会清掉本店 {day} 的客流、小票、库存和台账，页面回到刚打开的样子，可以重新拖一遍。标准、复核和录音不受影响。")
            if st.button("确认清空", key="day_clear"):
                data.clear(db, day)
                for k in ("drop_bad", "drop_sound"):
                    ss.pop(k, None)
                ss.upload_n += 1
                ss.shop_section = "overview"
                ss.shop_message = f"已清空 {day} 导入的数据。"
                st.rerun()


def protection(db, shop):
    """每天首次打开和数据变更后自动备份，平时不显示。没备份成才提醒店长。"""
    try:
        backup.ensure(db, shop)
    except backup.ERRORS as exc:
        st.warning(f"本店自动备份未完成。已提交的数据仍保存在本机，请检查备份目录和可用空间。{exc}")
        if st.button("重试自动备份", key="backup_retry"):
            st.rerun()


def restore_control(db, shop):
    """数据库缺失或损坏时才用到。"""
    items = {item.file.name: item for item in backup.history(db)}
    if not items:
        st.warning("未找到本店可供恢复的备份。请核对备份盘和备份目录。")
        return
    if ss.get("backup_pick") not in items:
        ss.pop("backup_pick", None)
    selected = st.selectbox("选择要恢复的备份", list(items), format_func=lambda key: items[key].label,
                            index=None, placeholder="按时间选择，先查看备份范围", key="backup_pick")
    if not selected:
        return
    item = items[selected]
    try:
        count, first, last = backup.inspect(db, shop, item)
    except backup.ERRORS as exc:
        st.error(f"无法恢复。{exc}")
        return
    span = f"共 {count} 个有导入记录的营业日，{first} 至 {last}" if count else "没有经营导入记录"
    st.write(f"校验通过 · {span}")
    st.warning("将使用所选备份重建整家店的数据库。如果损坏的原文件还在，会另外保留。")
    confirmed = st.checkbox(f"我确认将{shop}整库恢复到所选时间", key=f"confirm_{selected}")
    if st.button("恢复本店数据", key=f"restore_{selected}", disabled=not confirmed) and confirmed:
        try:
            original = backup.recover(db, shop, item)
            note = f"损坏库保留在 {original}" if original else ""
        except backup.ERRORS as exc:
            st.error(f"恢复未完成。{exc}")
        else:
            ss.clear()
            ss.shop_message = f"已恢复{shop}。{note}"
            st.rerun()


def emergency(db, shop):
    st.title(f"{shop} · 数据恢复")
    st.error("本店数据库缺失或损坏，已停止加载业务页面。请在下方选择此前的备份。")
    try:
        restore_control(db, shop)
    except backup.ERRORS as exc:
        st.error(f"无法访问备份。{exc}")
    st.selectbox("切换其他门店", list(shops.SHOPS), index=list(shops.SHOPS).index(shop),
                 key="repair_shop", on_change=switch, args=("repair_shop",))


def main():
    st.set_page_config(page_title="店有方 · 店长工作台", layout="wide")
    st.html(Path(__file__).with_name("retail_style.css"))
    known = st.query_params.get("shop")  # 刷新页面后还是这家店
    ss.setdefault("shop_pick", known if known in shops.SHOPS else next(iter(shops.SHOPS)))
    shop = ss.shop_pick = ss.shop_pick
    st.query_params["shop"] = shop
    db = month.location(shop)
    ss.setdefault("shop_section", "overview")
    ss.setdefault("business_day", None)
    try:
        if (not db.exists() or not db.stat().st_size) and backup.history(db):
            emergency(db, shop)
            return
        workbench(db, shop)
    except sqlite3.DatabaseError as exc:
        if backup.damaged(exc):
            emergency(db, shop)
        else:
            st.error(f"无法访问本店数据库，请检查文件权限或稍后重试。{exc}")
    except (OSError, ValueError) as exc:
        st.error(f"未能加载本店数据。{exc}")


def workbench(db, shop):
    revision = data.prepare(db, shop)
    cfg = shops.load(db, shop)
    if ss.get("cfg") and ss.cfg != cfg:
        # 其他页面可能已更新名册或恢复备份，旧请假人员不能带入新的班表。
        for key in ("s_cap", "s_off", "set_open", "set_close", "set_cap"):
            ss.pop(key, None)
        ss.update(away=[], capacity=cfg["capacity"], set_n=ss.get("set_n", 0) + 1)
    ss.cfg = cfg
    history = data.dates(db)
    if ss.business_day is None:
        ss.business_day = history[0] if history else DEFAULT_DATE
    for k,v in dict(capacity=ss.cfg["capacity"], minimum=2,
                    away=[], preview_demo=False, upload_n=0, set_n=0).items():
        ss.setdefault(k,v)
    section, day = ss.shop_section, ss.business_day
    if ss.get("skill_live"):
        with st.container(key="shop_card_assess"):
            teaching.render(day,db,shop)
        return
    view = (shop, day, revision, ss.preview_demo)
    if ss.get("loaded_view") != view:
        inputs, ss.saved, ss.load_errors = data.load(db, day, ss.cfg)
        ss.imports = {} if ss.preview_demo else inputs
        ss.month_batch = ss.saved.get("月度台账", ("",""))[1]
        ss.loaded_view = view
    inputs, errors = ss.imports, ss.load_errors
    release = skills.current(db)
    demo = ss.preview_demo
    mode = "模拟数据" if demo else "等待导入" if not inputs else "部分导入" if len(inputs)<3 else "文件导入"
    st.html(f"""<div class="shopbar"><div class="shopname"><span class="shoplogo">方</span>
    店有方 <small>店长工作台</small></div><div class="shopdate"><b>{mode}</b>{day:%Y 年 %m 月 %d 日}</div></div>""")
    with st.container(key="shop_switch", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.selectbox("门店", list(shops.SHOPS), key="shop_pick", on_change=switch, label_visibility="collapsed", width=300, help="点开选门店，也可以打字查找")
        if len(history) > 1 and not demo:
            ss.day_top = day if day in history else None
            st.selectbox("看哪一天", history, key="day_top", on_change=pick_day, label_visibility="collapsed", width=190,
                         placeholder="看哪一天", format_func=lambda d: f"{d:%Y-%m-%d}")
        ask.render(db, ss.cfg, (inputs.get("收银与库存") or {}).get("stock"))
    with st.container(key="shop_nav"):
        for col, (key,(label, icon)) in zip(st.columns(len(SECTIONS)),SECTIONS.items()):
            col.button(label, key=f"nav_{key}", on_click=navigate, args=(key,), width="stretch",
                       type="primary" if key==section else "secondary", icon=f":material/{icon}:")
    if section != "overview":
        st.title(SECTIONS[section][0], anchor=False)
    if msg := ss.pop("shop_message",None):
        st.success(msg)
    if ss.preview_demo:
        st.info("正在查看模拟数据，不是你导入的。在门店总览最下面可以关掉。")
    elif errors:
        for kind, error in errors.items():
            st.error(f"{kind}仍在本机，但无法使用。{error}")
    if inputs:
        st.caption("　·　".join(f"{key} {'已导入' if key in inputs else '待导入'}" for key in ("客流","收银与库存","月度台账"))
                   + "　·　员工名册为" + ("店长填写" if ss.cfg["own"] else "模拟") + "")
    flow = inputs.get("客流", ss.cfg["flow"] if demo else None)
    plan = cash = None
    logs = []
    if section in ("overview","schedule") and flow:
        plan = roster.plan(flow, ss.capacity, ss.away, ss.minimum, ss.cfg["staff"], shops.hours(ss.cfg))
    if section in ("overview","cash") and (demo or "收银与库存" in inputs):
        cash = inputs.get("收银与库存") or pos.analyze(day, shop=ss.cfg)
        logs = pos.handovers(db,cash)
    if section == "overview":
        if not inputs and not demo:
            drop_zone(db, day, True)
        if ss.get("drop_sound"):
            with st.container(key="shop_card_sound"):
                sound_state(ss.drop_sound)
        for line in ss.get("drop_bad") or ():
            st.error(line)
        if inputs:
            with st.expander("拖入新一天的文件", icon=":material/upload_file:"):
                drop_zone(db, day, False)
        if plan or cash:
            home(db,day,plan,cash,release,logs)
        elif inputs:
            st.info("台账已导入，点“月度考核”查看。客流、小票和库存还没有拖进来。")
        if plan and cash:
            with st.expander("分时对照 · 预计进店、建议排班与实际小票"):
                st.caption("小票按销售单号去重。预计进店量和实际购买笔数口径不同，不用小票量推算进店人数。")
                st.dataframe([{"时段":f"{r['hour']:02d}:00","预计进店":r["flow"],"销售单数":n,
                               "所需人数":r["need"], "建议人数":len(r["staff"]), "建议主收银":r["cashier"] or "缺岗"}
                              for r,n in zip(plan["rows"],cash["hourly"])], hide_index=True, width="stretch")
    elif section == "schedule" and plan:
        schedule(day, plan, db, history)
    elif section == "cash" and cash:
        cash_view(db,cash,logs)
    elif section in ("schedule", "cash") or section == "month" and not demo and "月度台账" not in inputs:
        with st.container(key="shop_card_empty"):
            st.write({"schedule": "还没有当天的分时客流，排不出班。", "cash": "还没有当天的小票和库存。", "month": "还没有这个月的台账。"}[section])
            jump("去拖入文件", "overview", "go_drop")
    elif section == "talent":
        with st.container(key="shop_card_talent"):
            teaching.render(day,db,shop)
    elif section == "day":
        with st.container(key="shop_card_day"):
            day_view.render(day, navigate, shop)
    elif section == "month":
        totals = inputs.get("月度台账") or month.aggregate(default_month(day),day,ss.cfg["staff"])
        performance(day,totals,db,release,"月度台账" not in inputs)
    if section in ("overview", "schedule"):
        with st.expander("这家店的营业时间和员工"):
            shop_settings(db)
    if section not in ("talent", "day"):
        with st.expander("切换营业日 · 下载样表与导入数据"):
            data_sources(db,day,history)
    protection(db, shop)


if __name__ == "__main__":
    main()
