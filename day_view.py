"""全天录音的页面：导入或现场录 → 后台处理 → 按时间看这一天 → 送去提炼标准。"""
import json
import pathlib
from datetime import date, time

import streamlit as st

import asr
import day_audio as audio
import day_proof
import retail_data as data
import retail_month as month

DEMOS = {s: pathlib.Path(__file__).parent / "data/samples" / f"模拟全天_{s}.json" for s in audio.SHOPS}


def span(s):
    """时长：27 秒、4 分 10 秒、40 分钟、1.5 小时、8 小时。"""
    s = round(s)
    if s < 60:
        return f"{s} 秒"
    if s < 600:
        return f"{s // 60} 分 {s % 60} 秒" if s % 60 else f"{s // 60} 分钟"
    if s < 3570:
        return f"{round(s / 60)} 分钟"
    return f"{s / 3600:.1f}".removesuffix(".0") + " 小时"


def render(day, go, shop):
    ss = st.session_state
    st.subheader("从优秀员工的一天里找出好做法", anchor=False)
    all_days = [d for d in audio.days() if d["shop"] == shop]
    names = {d["id"]: f"{d['day']} · {d['who']} · {'模拟录音' if d['source'] == '模拟录音' else d['state']}{' · ' + span(d['total']) if d['total'] else ''}" for d in all_days}
    if ss.get("day_pick") not in (*names, 0):
        ss.day_pick = next(iter(names), 0)
    pick = st.selectbox("看哪一天", [*names, 0], key="day_pick", format_func=lambda i: names.get(i, "＋ 加一天新的录音"))
    if not pick:
        new(day, shop)
        return
    d = audio.get(pick)
    if d["state"] in ("处理中", "等待"):
        working(pick)
    elif d["state"] == "完成":
        show(d, go)
    else:
        st.warning(d["note"] or f"处理到 {span(d['heard'])} 时停下了。已经整理好的都保留着。")
        if d["state"] != "没听到" and st.button("接着处理", type="primary", key="day_resume"):
            audio.start(pick)
            st.rerun()
        if d["moments"]:
            show(d, go)
    with st.popover("删掉这一天"):
        st.write("录音、文字和归类都会删掉，不能恢复。已经发布的标准不受影响。")
        if st.button("确认删掉", key="day_drop"):
            audio.drop(pick)
            ss.pop("day_pick", None)
            st.rerun()


def sample(shop):
    """把一份处理好的模拟录音结果放进来，马上能看。结果是本机真跑出来的，声音和对话是编的。"""
    s = json.loads(DEMOS[shop].read_text())
    i = audio.add(date.fromisoformat(s["day"]), shop, "M01", s["begin"])
    with audio.closing(audio.connect()) as con, con:
        ids = {r["id"]: con.execute("INSERT INTO lines(day_id,at,text) VALUES(?,?,?)", (i, r["at"], r["text"])).lastrowid for r in s["lines"]}
        for m in s["moments"]:
            con.execute("INSERT INTO moments(day_id,at,first,last,line,kind,state,scene,action,reason,note,cue,why,proof,ask) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (i, m["at"], ids[m["first"]], ids[m["last"]], ids[m["line"]], *(m[k] for k in ("kind", "state", "scene", "action", "reason", "note")), *(m.get(k, "") for k in ("cue", "why", "proof", "ask"))))
        con.execute("UPDATE days SET state='完成', source='模拟录音', heard=?, total=?, talk=?, spent=? WHERE id=?", (s["total"], s["total"], s["talk"], s["spent"], i))
    audio.shutil.rmtree(audio.place() / f"音频{i}", ignore_errors=True)
    return i


def new(day, shop):
    ss = st.session_state
    if shop in DEMOS and DEMOS[shop].exists() and st.button(f"先看{shop}模拟的一天", key="day_demo"):
        ss.pop("day_pick", None)
        sample(shop)
        st.rerun()
    if why := asr.missing():
        st.warning(f"{why}，这台电脑暂时不能转写录音。")
        return
    st.markdown("**加一天自己的录音**")
    b, c = st.columns(2)
    who = b.text_input("员工代号", "M01", max_chars=24, key="day_who")
    begin = c.time_input("几点开始录的", time(9, 0), key="day_begin")
    words = st.text_input("店里常说的词 · 写上后不容易听错", audio.SHOPS.get(shop, ""), key="day_words", max_chars=120)
    way = st.radio("录音从哪里来", ("录音笔或手机里的文件", "现在用麦克风录"), horizontal=True, key="day_way")
    ok = st.checkbox("店里同意录音，也已告诉员工和顾客", key="day_ok")
    base = begin.hour * 3600 + begin.minute * 60
    if way == "录音笔或手机里的文件":
        files = st.file_uploader("把录音拖到这里，分成几段的可以一起拖", type=audio.TYPES, accept_multiple_files=True, max_upload_size=1000, key="day_files")
        if st.button("开始整理", type="primary", disabled=not (files and ok and who.strip()), key="day_import"):
            i = audio.add(day, shop, who.strip(), base, [(f.name, f) for f in sorted(files, key=lambda f: f.name)], words)
            audio.start(i)
            ss.pop("day_pick", None)
            st.rerun()
        return
    found = audio.mics()
    if not found:
        st.info("没找到麦克风。插上 USB 麦克风或连好蓝牙后，刷新页面。")
        return
    mic = st.selectbox("用哪个麦克风", found, format_func=lambda m: m[1], key="day_mic")
    st.caption("建议用别在员工衣领上的无线麦克风。电脑要插着电、开着盖，每 5 分钟自动保存一次。")
    if st.button("开始录音", type="primary", disabled=not (ok and who.strip()), key="day_rec"):
        now = audio.time.localtime()
        i = audio.add(day, shop, who.strip(), now.tm_hour * 3600 + now.tm_min * 60, words=words)
        p = audio.record(i, mic[0])
        audio.time.sleep(2)
        if p.poll() is not None:
            audio.drop(i)
            st.error("录不了音。请到“系统设置 → 隐私与安全性 → 麦克风”里，允许启动本程序的那个应用使用麦克风，再试一次。")
            return
        audio.start(i)
        ss.pop("day_pick", None)
        st.rerun()


@st.fragment(run_every=3)
def working(i):
    d = audio.get(i)
    if not d or d["state"] not in ("处理中", "等待"):
        st.rerun()
    taping = audio.alive(d["rec"])
    if not audio.alive(d["pid"]):
        if d["state"] == "等待" and any(x["state"] == "处理中" and audio.alive(x["pid"]) for x in audio.days()):
            st.info("前面还有录音在听，这一份在排队，轮到了会自动开始。")
            return
        st.warning("处理停下了，已经整理好的都保留着。")
        if st.button("接着处理", key="day_again", type="primary"):
            audio.start(i)
            st.rerun()
        return
    good = sum(m["state"] == "做了" for m in d["moments"])
    if taping:
        st.markdown(f"**正在录音** · 已整理到 {audio.clock(d, d['heard'])} · 找到 {good} 段做法")
        st.caption("一边录一边整理，会晚几分钟。")
        if st.button("停止录音", key="day_stop", type="primary"):
            audio.hush(i)
            st.rerun(scope="fragment")
    else:
        st.progress(min(1.0, d["heard"] / d["total"]) if d["total"] else 0.0, f"听到 {span(d['heard'])} / {span(d['total'])} · 找到 {good} 段做法")
        st.caption("可以先去看别的页面，后台会继续。")
        if st.button("先暂停", key="day_pause"):
            audio.stop(i)
            st.rerun()
    for m in d["moments"][-4:]:
        st.text(f"{audio.clock(d, m['at'])}　{m['kind']}　{m['action'] or m['state']}")


def _save_confirmation(day_id, moment_id, key, choice=None):
    ss = st.session_state
    value = ss[key] if choice is None else choice
    audio.edit_proof(day_id, moment_id, value.strip())
    ss[key] = value.strip()


def _proof_editor(d, m, scene, inputs):
    """确认可以留空。店长编辑始终和机器选出的原话分开保存。"""
    info = json.loads(m["proof_info"] or "{}")
    choices = info.get("choices", [])
    quote = m["proof"] or ""
    if not info and not day_proof.eligible(quote):
        quote = ""
    current = m["proof_edit"] if m["proof_edit"] is not None else quote
    key = f"confirm_{d['id']}_{m['id']}_{int(bool(info))}"
    ss = st.session_state
    ss.setdefault(key, current)
    source = "转写原话" if info.get("replayed") else "已有转写，未复听"
    if quote:
        label = source if info else "旧版摘录，建议复查"
        st.text(f"确认 · {label}　“{quote}”")
    elif info:
        st.text("确认 · 暂无可靠结果")
    if pending := info.get("pending"):
        st.text(f"{info.get('reason') or '转写待核实'}，请核对原话　“{pending}”")
    for note in day_proof.business(d, m, scene, inputs, ss.cfg):
        st.caption(f"经营参考 · {d['day']}　{note}")

    with st.expander("修改确认或留空" if quote else "补充确认 · 可留空", expanded=not quote):
        if pending:
            st.button("核实后使用这句转写", key=key+"_pending", on_click=_save_confirmation,
                      args=(d["id"], m["id"], key, pending))
        if choices:
            st.caption("AI 建议的是核实方法。选一项后可以修改，核实后再用于标准。")
            for n, choice in enumerate(choices):
                st.button(choice, key=f"{key}_option_{n}", on_click=_save_confirmation,
                          args=(d["id"], m["id"], key, choice))
        elif not quote and info:
            if st.button("本机 AI 生成核实方法", key=key+"_generate"):
                try:
                    with st.spinner("正在本机生成…"):
                        audio.suggest_proof(d["id"], m, scene)
                except audio.model.ModelUnavailable:
                    st.warning("本机 AI 暂时不可用，可手动补充或留空。")
                else:
                    st.rerun()
        value = st.text_input("怎么确认有效", key=key, placeholder="没把握可留空",
                              on_change=_save_confirmation, args=(d["id"], m["id"], key)).strip()
        if value:
            st.button("留空", key=key+"_blank", type="tertiary", on_click=_save_confirmation,
                      args=(d["id"], m["id"], key, ""))
        if quote and value != quote:
            st.button("恢复原话", key=key+"_reset", type="tertiary", on_click=_save_confirmation,
                      args=(d["id"], m["id"], key, quote))
    if not value:
        origin = ""
    elif value == quote:
        origin = source if info else "旧版摘录"
    elif value == pending:
        origin = "店长核实的转写"
    elif value in choices:
        origin = "店长选用的 AI 核实方法"
    else:
        origin = "店长补充"
    if value != quote:
        st.text(f"用于提炼 · {origin or '留空'}　{value}")
    return value, origin


def show(d, go):
    ss = st.session_state
    text = {r["id"]: r["text"] for r in d["lines"]}
    said = lambda m: [r for r in d["lines"] if m["first"] <= r["id"] <= m["last"]]
    good = [m for m in d["moments"] if m["state"] == "做了"]
    ask = [m for m in d["moments"] if m["state"] == "只说已处理"]
    miss = [m for m in d["moments"] if m["state"] == "漏做了"]
    cols = st.columns(4)
    for c, (label, value) in zip(cols, (("录音", span(d['total'])), ("有人说话", span(d['talk'])), ("值得学的做法", f"{len(good)} 段"), ("要问一下员工", f"{len(ask) + len(miss)} 段"))):
        c.metric(label, value)
    if d["total"] > 600 and d["talk"] / d["total"] > .6:
        st.warning("录音里几乎一直有人声，可能录进了旁边的人聊天，容易漏掉做法。建议把麦克风夹在员工衣领上再录。")
    st.markdown("**这一天值得学的**")
    if not good:
        st.info("这一天没有找到写得清楚的做法。可以换一天，或者直接粘贴记录。")
    else:
        st.caption("“确认”看的是做完后发生了什么变化。没有可靠反馈时，可以选一种核实方法，也可以留空，照常采用这段做法。")
    if any(not m["ask"] for m in good):
        st.info("这一天是旧版本整理的，还没有判断依据和考题。")
        if st.button("补上判断依据和考题", key="day_more"):
            try:
                with st.spinner("在本机补上，每段约 4 秒…"):
                    audio.catch_up(d["id"])
            except audio.model.ModelUnavailable as e:
                st.warning(f"{e}。已经补好的都保留着。")
                return
            st.rerun()
    if any(m["proof_info"] is None for m in good):
        st.caption("旧记录可从已保存的转写中提取确认。这一步不复听音频，保留店长的修改。")
        if st.button("从已有转写提取确认", key="day_confirm"):
            try:
                with st.spinner("正在逐段核对原话…"):
                    audio.catch_up(d["id"], confirmations_only=True)
            except audio.model.ModelUnavailable as e:
                st.warning(f"{e}。已处理的段落会保留。")
            else:
                st.rerun()
    inputs = {}
    if good and not ss.get("preview_demo") and d["source"] != "模拟录音" and d["shop"] == ss.cfg["name"]:
        # 录音和经营看板可以分别选日期，不复用看板当前营业日的数字。
        inputs, _, errors = data.load(month.location(d["shop"]), date.fromisoformat(d["day"]), ss.cfg)
        if "收银与库存" in errors:
            st.caption("录音当天的小票或库存未通过校验，暂时无法辅助核对。")
    picked = []
    for m in good:
        with st.container(border=True, key=f"glass_day_{m['id']}"):
            a, b = st.columns([6, 1], vertical_alignment="center")
            a.markdown(f"**{audio.clock(d, m['at'])}　{m['kind']}**")
            a.text(f"看到　{m['cue'] or '未提取到现场线索'}\n做法　{m['action'] or 'AI 没写出来，请看原话'}")
            with a:
                value, origin = _proof_editor(d, m, said(m), inputs)
            if b.checkbox("采用", key=f"day_use_{m['id']}"):
                picked.append(dict(m, proof=value, proof_source=origin))
            if m["note"]:
                a.caption(m["note"])
            if any("否定" in asr.risky(r["text"]) for r in said(m)):
                a.caption("原话里有“没”或“不”，听错一个字意思就反了，请看一眼原话。")
            with a.expander("看原话"):
                for r in said(m):
                    st.text(f"{audio.clock(d, r['at'])}　{r['text']}")
    if ask or miss:
        with st.expander(f"要问一下员工的 {len(ask) + len(miss)} 段"):
            st.caption("只说“处理了”的，问清楚怎么做的。说漏了一步的，可以当作对照，不用来给员工打分。")
            for m in ask + miss:
                st.text(f"{audio.clock(d, m['at'])}　{m['kind']}　{m['state']}　“{text[m['line']]}”")
    double = len({m["kind"] for m in picked}) < len(picked)
    if double:
        st.warning("同一类只能选一段，请留下最能说明问题的那段。")
    if st.button("用勾选的提炼标准", type="primary", disabled=not picked or double, key="day_send"):
        line = lambda m: f"{audio.clock(d, m['at'])} " + "".join(r["text"] for r in said(m))
        other = [m for m in miss if m["kind"] in {x["kind"] for x in picked}]
        ss.skill_day = dict(day=date.fromisoformat(d["day"]), who=d["who"], shop=d["shop"], sample=d["source"] == "模拟录音",
                            text="\n".join(map(line, picked)), other="\n".join(map(line, other)),
                            drafts=[dict(kind=m["kind"], source=f"R{n}", quote=text[m["line"]], action=m["action"], reason="", scene=m["scene"],
                                         cue=m["cue"], why=m["why"], proof=m["proof"], proof_source=m["proof_source"], ask=json.loads(m["ask"] or "null"),
                                         contrast=next((f"C{k}" for k, x in enumerate(other, 1) if x["kind"] == m["kind"]), "")) for n, m in enumerate(picked, 1)])
        ss.skill_source = "全天录音"
        go("talent", "提炼标准")
        st.rerun()
    with st.expander(f"看整天的文字，共 {len(d['lines'])} 句"):
        find = st.text_input("找一个词", key="day_find")
        rows = [r for r in d["lines"] if find.strip() in r["text"]]
        st.dataframe([{"时间": audio.clock(d, r["at"]), "说的话": r["text"]} for r in rows], hide_index=True, width="stretch")
