"""CogTrace 单店工作台。独立于接待案例库，所有外部数据按日、按来源切换。"""
from datetime import date
from hashlib import sha256
from html import escape
from pathlib import Path

import streamlit as st

import retail_month as month
import retail_pos as pos
import retail_roster as roster
import retail_skills as skills
import retail_skills_view as teaching

SECTIONS = {"overview": ("门店总览", "space_dashboard"), "schedule": ("潮汐排班", "calendar_month"),
            "talent": ("招聘与培养", "school"), "month": ("月度考核", "fact_check"),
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
    axis = "".join(f"<span>{h:02d}</span>" for h in roster.HOURS)
    msg = (f"{peak['hour']}:00 客流最高，预计 {peak['flow']} 人次，建议至少 {peak['need']} 人在岗。"
           if peak["flow"] else "各时段客流为零，仍按最低在岗人数排班。")
    st.html('<div class="shopheading">分时客流预测<div class="shoplegend"><i></i>人次<i></i>高峰</div></div>'
            + '<div class="shopplot">' + "".join(bars) + '</div><div class="shopaxis">' + axis
            + '</div><div class="shopnote">' + msg + '</div>')


def alert_list(items):
    content = ""
    for title, text, warn in items:
        content += (f'<div class="shopitem"><i class="shopdot{"" if warn else " good"}"></i><div>'
                    f'<b>{escape(title)}</b><small>{escape(text)}</small></div></div>')
    st.html(content)


def home(plan, cash, release, logs):
    total = sum(r["flow"] for r in plan["rows"])
    states = {r["item"]:r["state"] for r in logs}
    pending = [a for i,a in enumerate(cash["alerts"]) if states.get(i) != "已核对"]
    issues = len(pending)
    tickets = [a for a in pending if a["类型"] == "小票应实差"]
    mismatch = sum(a["类型"] == "盘点差异" for a in pending)
    low = issues - mismatch - len(tickets)
    metrics([("预计进店客流", f"{total:,}", "人次  ·  09:00 – 19:00"),
             ("排班缺口 · 人时", f"{plan['fixed_gap']} → {plan['gap']}", f"固定班 → 潮汐班  ·  共 {plan['hours']} 人时", plan["gap"]),
             ("当日净实收 · 元", f"{cash['net']:,.2f}", f"{cash['sales']} 笔销售  ·  {cash['returns']} 笔退货"),
             ("待核对提醒", issues, f"收银 {len(tickets)}   ·   盘差 {mismatch}   ·   补货 {low}", issues)])
    left, right = st.columns([1.55, 1], gap="medium")
    with left, st.container(key="shop_card_chart"):
        plot(plan)
        jump("查看班表与调整建议", "schedule", "home_shifts")
    with right, st.container(key="shop_card_todo"):
        st.subheader("店长待办", anchor=False)
        notes = [("收银时段缺人" if plan["cashier_gap"] else "确认排班建议", plan["suggestions"][0], plan["gap"] or plan["cashier_gap"])]
        if tickets:
            item = tickets[0]
            notes.append((f"核对小票 {item['对象']}", item["情况"] + "，请查支付流水。", True))
        if mismatch or low:
            notes.append(("复盘库存", f"还有 {mismatch} 种商品待复盘，{low} 种待确认补货。", True))
        if not issues:
            notes.append(("收银与库存", "本批已无待核对事项，原始差异仍可回看。", False))
        notes.append(("复盘收银服务", f"第 {release['version']} 版可用于练习，实际表现另行观察。" if release
                      else "待核对高峰分流和异常支付的处理记录。", False))
        alert_list(notes)
        jump("核对原单与商品", "cash", "home_cash")
    with st.container(key="shop_card_people"):
        a, b, c = st.columns([3, 1, 1], vertical_alignment="center")
        a.subheader("收银服务岗 · 胜任力标准", anchor=False)
        if not release:
            a.caption("待店长核对 · 用同一天的当班记录和对照案例，提炼高峰分流与收银复核的做法。")
        else:
            a.caption(f"第 {release['version']} 版 · {'含模拟记录' if release['sample'] else '单日记录'} · " +
                      "、".join(i["kind"] for i in release["items"]))
        with b:
            jump("招聘实操" if release else "提炼标准", "talent", "home_job", "招聘实操" if release else "提炼标准")
        with c:
            jump("月度复核", "month", "home_month")


def grid(plan, fixed):
    staff, till, gap = ("fixed", "fixed_cashier", "fixed_gap") if fixed else ("staff", "cashier", "gap")
    rows = plan["rows"]
    table = '<div class="shopgrid"><table><tr><th>时段</th>' + "".join(f"<th>{h:02d} 时</th>" for h in roster.HOURS) + '</tr>'
    for label, values in (("预计客流", [r["flow"] for r in rows]), ("所需人数", [r["need"] for r in rows])):
        table += f"<tr><th>{label}</th>" + "".join(f"<td>{n}</td>" for n in values) + "</tr>"
    for name in roster.STAFF:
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


def schedule(day, plan):
    with st.container(key="shop_card_controls"):
        a, b, c = st.columns([1, 1, 1.5])
        cap = a.number_input("人均每小时接待量", 1, 500, ss.capacity, key="s_cap")
        minimum = b.number_input("最低在岗人数", 1, 6, ss.minimum, key="s_min")
        off = c.multiselect("本日请假", list(roster.STAFF), default=ss.away, key="s_off", placeholder="选择请假员工")
        if (cap, minimum, off) != (ss.capacity, ss.minimum, ss.away):
            ss.update(capacity=cap, minimum=minimum, away=off)
            st.rerun()
        st.caption("每小时所需人数取客流除以接待量后向上取整，与最低人数取较大值。每小时至少一名有收银资格的人在岗。")
    metrics([("总工时", f"{plan['hours']} 人时", f"固定班 {plan['fixed_hours']} 人时"),
             ("固定班缺口", f"{plan['fixed_gap']} 人时", "各时段缺人数量之和"),
             ("潮汐班缺口", f"{plan['gap']} 人时", "未被当前班次覆盖的需求", plan["gap"]),
             ("收银空档", f"{plan['cashier_gap']} 小时", "单独提示，不与缺岗相加", plan["cashier_gap"])])
    with st.container(key="shop_card_roster"):
        a, b = st.columns([3, 2])
        a.subheader("逐时班表", anchor=False)
        mode = b.radio("方案", ["潮汐班", "固定班"], horizontal=True, label_visibility="collapsed")
        grid(plan, mode == "固定班")
        st.caption("深绿为主收银岗，浅绿为其他在岗人员。横线表示未排班或休息。橙色时段缺人或缺收银资格。")
        st.markdown("**潮汐班调整建议**")
        for tip in plan["suggestions"]:
            st.write(tip)
        rows = [[day, r["hour"], r["flow"], r["need"], "、".join(r["staff"]), r["cashier"] or "缺岗", r["gap"]] for r in plan["rows"]]
        st.download_button("导出潮汐班建议表", month.encode(["日期","小时","客流","所需人数","在岗","主收银","缺口"], rows),
                           f"潮汐班建议_{day}.csv", "text/csv")
    with st.expander("查看可用时段与排班约束"):
        st.write("本次采用模拟名册，固定每人当班工时。六小时班中间休息一小时，四小时短班连续上岗。优先保障收银，再减少缺岗。方案供店长确认。")
        st.dataframe([{"员工": k, "可用时段": f"{r['start']:02d}–{r['end']:02d}", "工时": r["hours"],
                       "可收银": "是" if r["cashier"] else "否"} for k,r in roster.STAFF.items()], hide_index=True, width="stretch")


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
        pool = [p for p in totals if roster.STAFF[p]["cashier"]]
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
    stats = {r["员工"]: r["销售单"] for r in pos.analyze(day)["staff"]}
    return month.sample(day, roster.STAFF, stats)


def change_date():
    if ss.shop_date:
        ss.business_day = ss.shop_date
        ss.imports = {}
        ss.away = []
        ss.upload_n += 1


def data_sources(day):
    n = ss.upload_n
    st.caption("每组独立替换，未替换的模块仍显示模拟数据。请使用获授权的脱敏 CSV，文件只在当前会话中读取。")
    st.date_input("营业日期", value=day, key="shop_date", on_change=change_date,
                  help="更换日期会清除本次导入的文件和请假设置。已保存的标准和月度复核仍在本机。")
    samples = [month.encode(month.FLOW_FIELDS, [(day,h,f) for h,f in zip(roster.HOURS, roster.FLOW)]),
               *pos.samples(day), default_month(day)]
    names = ("分时客流", "收银小票", "库存快照", "月度台账")
    for col, label, sample in zip(st.columns(4), names, samples):
        col.download_button(label+"样表", sample, f"模拟_{label}_{day}.csv", "text/csv", width="stretch")
    opt = st.radio("要替换的数据", ("客流", "收银与库存", "月度台账"), horizontal=True, key="file_kind")
    indexes = {"客流":[0], "收银与库存":[1,2], "月度台账":[3]}[opt]
    files = [st.file_uploader(names[i], type="csv", key=f"input_{n}_{i}") for i in indexes]
    st.caption("客流覆盖 09 至 18 点。小票与库存必须同日成对导入。月度表每人每天一行，工时按整小时填，员工编号 M01–M06。")
    a,b = st.columns(2)
    if a.button("核对并应用", key="apply_source", type="primary", disabled=not all(files)):
        try:
            values = [file.getvalue() for file in files]
            if opt == "客流":
                result = month.flow_input(values[0], day)
            elif opt == "收银与库存":
                result = pos.analyze(day, *values)
            else:
                result = month.aggregate(values[0], day, roster.STAFF)
                ss.month_batch = sha256(values[0]).hexdigest()
        except ValueError as e:
            st.error(f"没有替换原数据。{e}")
        else:
            ss.imports[opt] = result
            ss.upload_n += 1
            ss.shop_message = f"{opt}已通过格式核对，当前会话使用本次文件。"
            st.rerun()
    if b.button("恢复模拟数据", key="clear_imports"):
        ss.imports = {}
        ss.upload_n += 1
        ss.shop_message = "已恢复模拟客流、小票、库存和月度台账。保留店长已发布的标准和复核。"
        st.rerun()


def main():
    st.set_page_config(page_title="CogTrace · 店长工作台", layout="wide")
    st.html(Path(__file__).with_name("retail_style.css"))
    for k,v in dict(shop_section="overview", business_day=DEFAULT_DATE, capacity=20, minimum=2,
                    away=[], imports={}, upload_n=0).items():
        ss.setdefault(k,v)
    section, day, inputs = ss.shop_section, ss.business_day, ss.imports
    db = month.location()
    if ss.get("skill_live"):
        with st.container(key="shop_card_assess"):
            teaching.render(day,db)
        return
    release = skills.current(db)
    mode = "模拟经营数据" if not inputs else "部分导入" if len(inputs)<3 else "文件导入"
    st.html(f"""<div class="shopbar"><div class="shopname"><span class="shoplogo">CT</span>
    CogTrace <small>店长工作台</small></div><div class="shopdate"><b>{mode}</b>示范门店 01　·　{day:%Y 年 %m 月 %d 日}</div></div>""")
    with st.container(key="shop_nav"):
        for col, (key,(label, icon)) in zip(st.columns(len(SECTIONS)),SECTIONS.items()):
            col.button(label, key=f"nav_{key}", on_click=navigate, args=(key,), width="stretch",
                       type="primary" if key==section else "secondary", icon=f":material/{icon}:")
    if section != "overview":
        st.title(SECTIONS[section][0], anchor=False)
    if msg := ss.pop("shop_message",None):
        st.success(msg)
    if inputs:
        st.caption("　·　".join(f"{key} {'已导入' if key in inputs else '模拟'}" for key in ("客流","收银与库存","月度台账"))
                   + "　·　员工名册与可用班次为模拟")
    if section in ("overview","schedule"):
        plan = roster.plan(inputs.get("客流", roster.FLOW), ss.capacity, ss.away, ss.minimum)
    if section in ("overview","cash"):
        cash = inputs.get("收银与库存") or pos.analyze(day)
        logs = pos.handovers(db,cash)
    if section == "overview":
        home(plan,cash,release,logs)
        if ("客流" in inputs) == ("收银与库存" in inputs):
            with st.expander("分时对照 · 预计进店、建议排班与实际小票"):
                st.caption("小票按销售单号去重。预计进店量和实际购买笔数口径不同，不用小票量推算进店人数。")
                st.dataframe([{"时段":f"{r['hour']:02d}:00","预计进店":r["flow"],"销售单数":n,
                               "所需人数":r["need"], "建议人数":len(r["staff"]), "建议主收银":r["cashier"] or "缺岗"}
                              for r,n in zip(plan["rows"],cash["hourly"])], hide_index=True, width="stretch")
    elif section == "schedule":
        schedule(day,plan)
    elif section == "cash":
        cash_view(db,cash,logs)
    elif section == "talent":
        with st.container(key="shop_card_talent"):
            teaching.render(day,db)
    elif section == "month":
        totals = inputs.get("月度台账") or month.aggregate(default_month(day),day,roster.STAFF)
        performance(day,totals,db,release,"月度台账" not in inputs)
    if section != "talent":
        with st.expander("切换营业日 · 下载样表与导入数据"):
            data_sources(day)
    st.caption("单店本机试用　·　排班待店长确认　·　收银与库存只读核对　·　未接入企业系统")


if __name__ == "__main__":
    main()
