"""店长核实当班记录，通过同一版做法组织面试和带教。"""
import hashlib

import streamlit as st

import model
import retail_skills as skills

SECTIONS = ("提炼标准", "招聘实操", "举一反三")


def render(day, db_path):
    ss = st.session_state
    if active := ss.get("skill_live"):
        # 作答中隐藏示范、观察点和其他模块，并固定出题时的版本。
        practice(db_path, *active)
        return
    if ss.get("skill_open") in SECTIONS:
        ss.skill_section = ss.pop("skill_open")
    section = st.radio("收银服务岗", SECTIONS, horizontal=True, key="skill_section")
    release = skills.current(db_path)
    if note := ss.pop("skill_note", None):
        st.success(note)
    if release:
        sample = " · 含模拟记录" if release["sample"] else ""
        st.caption(f"收银服务岗 · 试行第 {release['version']} 版 · {release['day']} 当班记录{sample} · 单日示范，仍需跨班次验证")
    if section == SECTIONS[0]:
        if release:
            with st.expander("查看当前试行标准和逐字依据"):
                st.text(f"店长代号　{release['manager']}　·　草稿来源　{release['origin']}")
                for item in release["items"]:
                    st.markdown(f"**{item['kind']}**")
                    st.text(item["action"])
                    st.text(f"{item['source']}　“{item['quote']}”\n理由待核实　{item['reason']}")
                    if other := item.get("contrast"):
                        st.text(f"{other} 对照　{release['contrasts'][other]}")
            if logs := skills.recent(db_path):
                with st.expander("回看最近的实操与带教复核"):
                    for log in logs:
                        label = "面试" if log["mode"] == "hire" else "带教"
                        st.markdown(f"**{label} #{log['id']}　·　{log['kind']}　·　第 {log['version']} 版**")
                        st.text(f"当时的做法　{log['action']}")
                        for prompt, answer, verdict in zip(log["prompts"], log["answers"], log["verdicts"]):
                            st.text(f"{prompt}\n{verdict}　{answer}")
                        st.text(f"复核人 {log['reviewer']}　{log['note']}")
        build(day, db_path)
    elif not release:
        st.info("请先在“提炼标准”里核对并发布至少一条做法。")
    else:
        practice(db_path, release, "hire" if section == SECTIONS[1] else "train")


def build(day, db_path):
    ss = st.session_state
    st.subheader("从一个班次找出可教的做法", anchor=False)
    sample = st.radio("记录来源", ("模拟当班", "粘贴脱敏记录"), horizontal=True,
                      key="skill_source", label_visibility="collapsed") == "模拟当班"
    a, b = st.columns([3, 2])
    if sample:
        text, other = skills.EXAMPLE, skills.COMPARE
        a.markdown("**M01　优秀员工示范 · 模拟**")
        a.text(text)
        b.markdown("**M03　相似情境对照 · 模拟**")
        b.text(other)
    else:
        st.caption("仅粘贴同一门店、同一天、获授权的记录。每件一行，去除姓名、联系方式和交易号码。发布后记录保存在本机。")
        text = a.text_area("示范记录 · 每件一行", height=155, key=f"skill_text_{day}")
        other = b.text_area("对照记录 · 可留空", height=155, key=f"skill_other_{day}")
    records, contrasts = skills.lines(text), skills.lines(other, "C")
    usable = {k: v for k, v in records.items() if not skills.status(v)}
    excluded = [k for k in records if k not in usable]
    if excluded:
        st.caption(f"{'、'.join(excluded)} 只有登记状态，未作依据。请向当事人核实做法和结果。")
    if not usable:
        st.info("还缺可以核对的动作。请补充员工当时看到了什么、做了什么。")
        return
    key = hashlib.sha256(repr((day, text, other)).encode()).hexdigest()[:16]
    if ss.get("skill_input") != key:
        ss.skill_input = key
        ss.skill_draft = (skills.preset(), "预设模拟示例", []) if sample else ([], "人工填写", [])
        ss.skill_round = ss.get("skill_round", 0) + 1
    with st.container(horizontal=True):
        if st.button("本机 AI 提炼", key="skill_extract", icon=":material/auto_awesome:"):
            try:
                with st.spinner("在本机整理并核对原文…"):
                    drafts, notes = skills.extract(text, other)
            except (model.ModelUnavailable, ValueError) as e:
                st.warning(f"{e}。保留当前草稿，可人工填写。")
            else:
                ss.skill_draft = (drafts, "本机 AI 提炼", notes)
                ss.skill_round += 1
        if sample and st.button("恢复模拟草稿", key="skill_reset"):
            ss.skill_draft = (skills.preset(), "预设模拟示例", [])
            ss.skill_round += 1
    drafts, origin, notes = ss.skill_draft
    st.caption(f"草稿来源　{origin} · 仅核对高峰分流和收银复核。对照仅供比较，不能用一天的数据给员工定级。")
    for note in notes:
        st.warning(note)
    if not drafts:
        st.caption("暂无通过核对的草稿，可展开下方主题，手工选原文并填写做法。")
    selected = []
    for i, kind in enumerate(skills.KINDS):
        draft = next((d for d in drafts if d["kind"] == kind), {})
        prefix = f"skill_{ss.skill_round}_{i}"
        with st.expander(kind, expanded=bool(draft)):
            original = draft.get("source", next(iter(usable)))
            ids = list(usable)
            src = st.selectbox("原文", ids, index=ids.index(original), key=prefix+"_source",
                               format_func=lambda n: f"{n}　{usable[n]}")
            args = prefix + src
            base = draft if src == original else {}
            quote = st.text_input("动作原话", base.get("quote", usable[src]), key=args+"_quote")
            cf = {"": "没有可比记录", **{k: v for k, v in contrasts.items() if not skills.status(v)}}
            contrast = st.selectbox("相似情境", list(cf), index=list(cf).index(base.get("contrast", "")),
                                    key=args+"_other", format_func=lambda n: f"{n}　{cf[n]}")
            action = st.text_input("员工遇到类似情况应如何处理", base.get("action", ""), key=args+"_action")
            reason = st.text_input("为什么这样做 · 待验证", base.get("reason", ""), key=args+"_reason")
            if st.checkbox(f"已核对“{kind}”的动作和适用情境", key=args+"_ok"):
                selected.append(dict(kind=kind, source=src, quote=quote, contrast=contrast,
                                     action=action.strip(), reason=reason.strip()))
    manager = st.text_input("店长代号", placeholder="例 M09", key="skill_manager", max_chars=32)
    if st.button("发布试行标准", key="skill_publish", type="primary"):
        try:
            v = skills.publish(db_path, day, manager, text, other, selected, origin)
        except ValueError as e:
            st.error(str(e))
        else:
            ss.skill_note = f"已发布试行第 {v} 版，可以用这版做招聘实操和培训。"
            ss.skill_round += 1
            st.rerun()


def practice(db_path, release, mode, locked_kind=None):
    ss, v = st.session_state, release["version"]
    kinds = [x["kind"] for x in release["items"]]
    focus = ss.pop("skill_focus", None)
    key = f"skill_kind_{v}_{mode}"
    if focus in kinds:
        ss[key] = focus
    elif focus:
        st.info("本版尚未覆盖指定行为，请先核对可用的练习。")
    kind = locked_kind or st.radio("选择观察项", kinds, key=key, horizontal=True)
    exercise = skills.exercise(release, kind, mode)
    training = mode == "train"
    name = f"skill_run_{v}_{mode}_{kind}"
    run = ss.setdefault(name, {"answers": [], "started": False, "n": 1})
    prefix = name + str(run["n"])
    answers = run["answers"]
    if not run["started"]:
        if training:
            st.subheader("先看示范，再换个情境", anchor=False)
            st.text(f"{exercise['source']}　“{exercise['example']}”")
            st.text(f"遇到类似情况　{exercise['criteria'][0]}\n可能的原因　{exercise['reason']}")
            st.caption("开始后收起示范。先写处理办法，条件变化后再独立调整一次。")
        else:
            st.subheader("门店应变实操", anchor=False)
            st.write("先问如何处理，再改变一个条件。两轮完成后，由面试官结合原话核对。")
        if st.button("开始独立练习" if training else "开始实操", key=prefix+"_start", type="primary"):
            run["started"] = True
            ss.skill_live = (release, mode, kind)
            st.rerun()
        return
    if len(answers) < 2:
        n = len(answers)
        st.subheader(("第一轮 · 现场处理", "第二轮 · 条件变化")[n], anchor=False)
        st.text(exercise["prompts"][0])
        if n:
            st.text(f"刚才的回答　{answers[0]}")
            st.text(exercise["prompts"][1])
        response = st.text_area("你会先做什么，为什么？", key=prefix+f"_answer_{n}", max_chars=1000)
        if st.button("提交本轮回答", key=prefix+f"_send_{n}", type="primary"):
            if not response.strip():
                st.error("请写下具体做法。")
            else:
                answers.append(response.strip())
                st.rerun()
        if st.button("放弃本次作答", key=prefix+"_cancel", type="tertiary"):
            ss[name] = {"answers": [], "started": False, "n": run["n"] + 1}
            ss.pop("skill_live", None)
            ss.skill_open = "举一反三" if training else "招聘实操"
            st.rerun()
        return
    if not run.get("handed"):
        st.subheader("两轮已完成，请把设备交还店长", anchor=False)
        if st.button("店长开始复核", type="primary", key=prefix+"_review"):
            run["handed"] = True
            st.rerun()
        return
    if run.get("saved"):
        st.success(f"已在本机保存第 {run['saved']} 条复核 · 试行第 {v} 版")
        st.text(run["feedback"])
    else:
        st.subheader("带教复盘" if training else "面试官复核", anchor=False)
        st.caption("第一轮依据店长发布的做法。第二轮为情境题补充观察项。未提及可选择追问，结果不用于自动录用或月度打分。")
        verdicts = []
        for n, answer in enumerate(answers):
            with st.container(border=True):
                st.text(f"{exercise['prompts'][n]}\n回答　{answer}")
                st.text(f"观察要点　{exercise['criteria'][n]}")
                verdicts.append(st.radio(f"第 {n+1} 轮观察", skills.VERDICTS, index=None,
                                         horizontal=True, key=prefix+f"_result_{n}"))
        note = st.text_input("写下回答依据、追问或带教建议", key=prefix+"_note")
        reviewer = st.text_input("复核人代号", key=prefix+"_manager", max_chars=32)
        if st.button("保存复核", key=prefix+"_save", type="primary"):
            try:
                run["saved"] = skills.review(db_path, v, kind, mode, answers, verdicts, note, reviewer)
            except ValueError as e:
                st.error(str(e))
            else:
                run["feedback"] = f"首轮　{verdicts[0]}　·　变更后　{verdicts[1]}\n{note}"
                st.rerun()
    if st.button("换人重新开始", key=prefix+"_restart"):
        ss[name] = {"answers": [], "started": False, "n": run["n"] + 1}
        ss.pop("skill_live", None)
        ss.skill_open = "举一反三" if training else "招聘实操"
        ss.skill_focus = kind
        st.rerun()
    if run.get("saved") and st.button("返回店长工作台", key=prefix+"_back", type="tertiary"):
        ss[name] = {"answers": [], "started": False, "n": run["n"] + 1}
        ss.pop("skill_live", None)
        ss.shop_section = "overview"
        st.rerun()
