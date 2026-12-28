"""店有方 · 店长工作台。所有外部数据按日、按来源切换。"""
import sqlite3
from datetime import date
from hashlib import sha256
from html import escape
from pathlib import Path

import streamlit as st

import day_view
import retail_backup as backup
import retail_data as data
import retail_month as month
import retail_pos as pos
import retail_roster as roster
import retail_shops as shops
import retail_skills as skills
import retail_skills_view as teaching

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
    metrics([("预计进店客流", f"{total:,}", f"人次  ·  {ss.cfg['open']:02d}:00 – {ss.cfg['close']}:00"),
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


def schedule(day, plan):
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
        st.write("每人当班工时固定。六小时班中间休息一小时，四小时短班连续上岗。优先保障收银，再减少缺岗。方案供店长确认。")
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
                                         "工时": st.column_config.SelectboxColumn("工时", options=[4, 6], required=True), "可收银": st.column_config.CheckboxColumn("可收银", default=False), "固定几点上班": num("固定几点上班")})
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


def change_date(history=False):
    if history:
        ss.shop_date = ss.saved_day
        ss.saved_day = None
    if ss.shop_date:
        ss.business_day = ss.shop_date
        ss.preview_demo = False
        ss.away = []
        ss.pop("s_off", None)
        ss.upload_n += 1


def data_sources(db, day, history):
    n = ss.upload_n
    a, b = st.columns(2)
    a.date_input("营业日期", value=day, key="shop_date", on_change=change_date,
                 help="换日后自动读取本店当天的记录。本日请假设置仅在当前页面临时使用。")
    b.selectbox("已保存的营业日", history, index=None, placeholder="选择日期查看历史数据",
                key="saved_day", disabled=not history, on_change=change_date, args=(True,))
    if ss.saved:
        st.caption("本店当天已保存　" + "　·　".join(f"{k} {ss.saved[k][0]}" for k in data.GROUPS if k in ss.saved))
    st.caption("请使用获授权的脱敏 CSV。核对成功后保存到本机，替换本店所选营业日的同组数据。未导入的模块显示模拟数据。")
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
    if b.button("回到已存数据" if ss.preview_demo else "查看模拟数据", key="clear_imports", disabled=not ss.saved):
        ss.preview_demo = not ss.preview_demo
        ss.upload_n += 1
        st.rerun()


def protection(db, shop, revision):
    """只有店长视图提供整库恢复入口，复核前先看备份范围。"""
    try:
        recent = backup.ensure(db, shop)
    except backup.ERRORS as exc:
        st.warning(f"本店自动备份未完成。已提交的数据仍保存在本机，请检查备份目录和可用空间。{exc}")
        if st.button("重试自动备份", key="backup_retry"):
            st.rerun()
        return
    if ss.shop_section != "overview":
        return
    with st.expander(f"数据备份与恢复 · 最近备份 {recent.when:%Y-%m-%d %H:%M:%S}"):
        st.write(f"**{shop}**　每天首次使用和数据变更后自动备份。保留最近 14 份每日、10 份写入后、5 份恢复前备份。手动备份长期保留。")
        st.caption("范围包括本店所有营业日的经营数据、员工设置、标准、交班与复核。独立的全天录音库不在此范围。")
        st.caption(f"备份目录　{backup.folder(db)}")
        st.caption("如果备份和数据库在同一块硬盘上，硬盘损坏时可能同时丢失。可在启动前设置独立备份盘。")
        if st.button("立即备份", key="backup_now", icon=":material/backup:"):
            try:
                item = backup.manual(db, shop)
            except backup.ERRORS as exc:
                st.error(f"手动备份未完成。{exc}")
            else:
                ss.shop_message = f"已创建并校验本店备份　{item.label}"
                st.rerun()
        restore_control(db, shop, revision)


def restore_control(db, shop, revision=None):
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
    if revision is None:
        st.warning("将使用所选备份重建整家店的数据库。如果损坏的原文件还在，会另外保留。")
    else:
        st.warning("恢复会将本店所有日期的数据和设置退回所选时间，并清空当前页面草稿。系统会先备份现状，可选“恢复前”版本撤回。")
    token = f"{revision}_{selected}"
    confirmed = st.checkbox(f"我确认将{shop}整库恢复到所选时间", key=f"confirm_{token}")
    if st.button("恢复本店数据", key=f"restore_{token}", disabled=not confirmed) and confirmed:
        try:
            if revision is None:
                original = backup.recover(db, shop, item)
                note = f"损坏库保留在 {original}" if original else ""
            else:
                undo = backup.restore(db, shop, item, revision)
                note = f"如需撤回，选择 {undo.label}。"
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
    mode = "模拟经营数据" if not inputs else "部分导入" if len(inputs)<3 else "文件导入"
    st.html(f"""<div class="shopbar"><div class="shopname"><span class="shoplogo">方</span>
    店有方 <small>店长工作台</small></div><div class="shopdate"><b>{mode}</b>{day:%Y 年 %m 月 %d 日}</div></div>""")
    st.segmented_control("门店", list(shops.SHOPS), key="shop_pick", on_change=switch, label_visibility="collapsed", required=True)
    with st.container(key="shop_nav"):
        for col, (key,(label, icon)) in zip(st.columns(len(SECTIONS)),SECTIONS.items()):
            col.button(label, key=f"nav_{key}", on_click=navigate, args=(key,), width="stretch",
                       type="primary" if key==section else "secondary", icon=f":material/{icon}:")
    if section != "overview":
        st.title(SECTIONS[section][0], anchor=False)
    if msg := ss.pop("shop_message",None):
        st.success(msg)
    if ss.preview_demo:
        st.info("正在查看模拟数据。已存数据仍在，展开下方导入区可切回。")
    elif errors:
        for kind, error in errors.items():
            st.error(f"{kind}仍在本机，但无法使用。{error} 当前该模块显示模拟数据。")
    if inputs:
        st.caption("　·　".join(f"{key} {'已导入' if key in inputs else '模拟'}" for key in ("客流","收银与库存","月度台账"))
                   + "　·　员工名册为" + ("店长填写" if ss.cfg["own"] else "模拟") + "")
    if section in ("overview","schedule"):
        plan = roster.plan(inputs.get("客流", ss.cfg["flow"]), ss.capacity, ss.away, ss.minimum, ss.cfg["staff"], shops.hours(ss.cfg))
    if section in ("overview","cash"):
        cash = inputs.get("收银与库存") or pos.analyze(day, shop=ss.cfg)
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
    protection(db, shop, revision)
    st.caption("四家店各用各的标准、时间和名册　·　本机试用　·　排班待店长确认　·　收银与库存只读核对　·　未接入企业系统")


if __name__ == "__main__":
    main()
