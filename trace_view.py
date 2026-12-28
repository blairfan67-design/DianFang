"""页面：从做成的结果倒推，找出几件事共同做对的那一步。"""
import hashlib
import html

import streamlit as st

import insight
import logic
import model
import store


def draft_facts(con, event, cache):
    """优先用主管确认过的动作；没有就当场提取，标明未确认。按原文先后排序。"""
    saved, stale = store.facts(con, event)
    segs = store.segments(con, event)
    if saved and not stale:
        got = [{**f, "confirmed": True} for f in saved]
    else:
        key = (event, store.fingerprint(con, event))
        if key not in cache:
            out, _ = model.extract(segs)
            cache[key] = [{**f, "found_by": "AI 提取", "model_action": f["action"], "model_state": f["state"]} for f in out["facts"] if f["quote_ok"]] \
                + [{**m, "found_by": "程序补列", "model_action": None, "model_state": None} for m in out["missed"]]
        got = [{**f, "confirmed": False} for f in cache[key]]
    text = {s["id"]: (n, s["text"]) for n, s in enumerate(segs)}
    got.sort(key=lambda f: (text[f["source"]][0], text[f["source"]][1].find(f["quote"])))
    return [{**f, "id": f"{event}-C{n}"} for n, f in enumerate(got, 1)]


def describe(con, event):
    """这件事表面上是什么：客户的话，或者第一段记录。"""
    segs = [s for s in store.segments(con, event) if s["role"] != "结果"]
    first = next((s for s in segs if logic.who(s) == "客户" or s["text"].startswith(("客户", "租客", "访客", "住户"))), segs[0])
    return first["text"]


def last_result(con, event):
    return next((r["result"] for r in reversed(store.rows(con, event)) if r["result"]), "")


def quote(name, f):
    st.markdown(f"{f'<b>{html.escape(name)}</b>　' if name else ''}<mark>{html.escape(f['quote'])}</mark>　<small>{html.escape(f['source'])}"
                f"{'' if f['confirmed'] else ' · 待主管确认'}</small>", unsafe_allow_html=True)


def prepare(con, events, box):
    """跑模型的部分全部在这里，结果都有缓存；改结果或归类时不会重跑已有的事。"""
    ss = st.session_state
    guess, facts, kinds = ss.setdefault("t_guess", {}), ss.setdefault("t_facts", {}), ss.setdefault("t_kinds", {})
    results = {e: last_result(con, e) for e in events}
    new = {e: r for e, r in results.items() if (e, r) not in guess}
    if new:
        box.progress(0.05, "AI 正在看每件事的结果…")
        for e, o in insight.guess_outcomes(new)[0].items():
            guess[e, results[e]] = o
    told = store.outcomes(con)
    cases = [{"id": e, "result": results[e], "about": describe(con, e), "told": e in told,
              "outcome": told.get(e) or guess[e, results[e]], "facts": []} for e in events]
    use = [c for c in cases if c["outcome"] != "不清楚"]
    for n, c in enumerate(use):
        box.progress(0.1 + 0.7 * n / len(use), f"AI 正在提取 {c['id']} 的动作（{n + 1}/{len(use)}）…")
        c["facts"] = draft_facts(con, c["id"], facts)
    bare = lambda f: insight.bare(f["action"])
    todo = list(dict.fromkeys(bare(f) for c in use for f in c["facts"] if bare(f) not in kinds))
    for a in range(0, len(todo), 12):
        box.progress(0.85, "AI 正在给每一步归类…")
        part = todo[a:a + 12]
        got, _ = insight.classify({f"S{n}": x for n, x in enumerate(part)})
        kinds.update({x: got[f"S{n}"] for n, x in enumerate(part)})
    fixed = ss.setdefault("t_fixed", {})
    for c in use:
        for f in c["facts"]:
            f["kind"] = fixed.get((c["id"], f["source"], f["quote"]), kinds[bare(f)])
    return cases


def outcome_editor(con, cases):
    with st.expander("每件事最后做成了吗？（AI 先猜，你来定）", expanded=any(not c["told"] and c["outcome"] == "不清楚" for c in cases)):
        for c in cases:
            a, b = st.columns([3, 1], vertical_alignment="center")
            a.text(f"{c['id']}　{c['about']}\n结果：{c['result'] or '没有写结果，请你选'}")
            got = b.selectbox("结果", insight.OUTCOMES, index=insight.OUTCOMES.index(c["outcome"]), key=f"o_{c['id']}_{c['outcome']}", label_visibility="collapsed")
            if got != c["outcome"]:
                store.set_outcome(con, c["id"], got)
                st.rerun()


def kind_editor(cases):
    rows = [(c["id"], f) for c in cases for f in c["facts"]]
    with st.expander("每一步是怎么归类的（AI 判断，可改）"):
        base = [{"事件": e, "状态": f["state"], "动作": f["action"], "类别": f["kind"], "原文": f["quote"]} for e, f in rows]
        sig = hashlib.sha256(repr(base).encode()).hexdigest()[:10]
        got = st.data_editor(base, key=f"k_{sig}", hide_index=True, width="stretch", disabled=["事件", "状态", "动作", "原文"],
                             column_config={"类别": st.column_config.SelectboxColumn(options=list(insight.KINDS), required=True)})
        changed = [(e, f, g["类别"]) for (e, f), g in zip(rows, got) if g["类别"] != f["kind"]]
        for e, f, k in changed:
            st.session_state.t_fixed[e, f["source"], f["quote"]] = k
        if changed:
            st.rerun()


def explain(step):
    """给一步配上 AI 写的做法、理由和追问。同样的依据只写一次。"""
    said = st.session_state.setdefault("t_said", {})
    key = repr([(step["kind"], sorted((e, f["action"]) for d in (step["support"], step["counter"]) for e, fs in d.items() for f in fs))])
    if key not in said:
        said[key] = insight.explain(step)[0]
    step["said"], step["key"] = said[key], hashlib.sha256(key.encode()).hexdigest()[:10]


def evidence_of(steps, does, whys):
    cite = lambda d: {e: [{"source": f["source"], "quote": f["quote"]} for f in fs] for e, fs in d.items()}
    return [{"kind": s["kind"], "action": do, "reason": why, "support": cite(s["support"]), "counter": cite(s["counter"])} for s, do, why in zip(steps, does, whys)]


def unconfirmed(cases, used):
    return {c["id"]: c["facts"] for c in cases if c["id"] in used and not all(f["confirmed"] for f in c["facts"])}


def show_step(step, cases):
    by = {c["id"]: c for c in cases}
    name = lambda e: by[e]["about"]
    for e, fs in step["support"].items():
        for f in fs:
            quote(name(e), f)
    if len(step["after"]) == len(step["support"]) and all(step["after"].values()):
        st.markdown("**做完这一步，才去做后面的：**")
        for e, f in step["after"].items():
            st.text(f"{name(e)}　{f['action']}")
    for e, fs in step["counter"].items():
        st.markdown("**没做成的那件事，正好写明漏了这一步：**")
        for f in fs:
            quote(name(e), f)
        st.text(f"结果：{by[e]['result']}")
    if step["also"]:
        st.warning(f"“{'”“'.join(map(name, step['also']))}”没做成，但也做了这一步。它可能不是关键。")
    if step["silent"]:
        st.caption(f"“{'”“'.join(map(name, step['silent']))}”没做成，记录里没提这一步。没写不等于没做。")


def render(con):
    st.subheader("事情做成了，是因为哪一步做对了？")
    st.caption("从结果往回找：几件看起来不同的事，做成之前是不是都做了同一步。")
    if st.button("从结果倒推", type="primary"):
        st.session_state.traced = True
    if not st.session_state.get("traced"):
        show_saved(con)
        return
    box = st.empty()
    try:
        cases = prepare(con, store.event_ids(con), box)
    except model.ModelUnavailable as e:
        box.empty()
        st.error(str(e))
        return
    box.empty()
    steps = insight.compare(cases)
    shared = [s for s in steps if s["shared"]]
    won = [c for c in cases if c["outcome"] == "做成了"]
    if not shared:
        st.info(f"现在有 {len(won)} 件做成的事，还没有找到它们共同做对的一步。可以多导入几件，或者在下面改结果和归类。")
    else:
        top = shared[0]
        st.markdown(f"**表面上是 {len(top['support'])} 件不同的事**")
        for col, e in zip(st.columns(min(len(top["support"]), 4)), top["support"]):
            c = next(c for c in won if c["id"] == e)
            with col.container(border=True):
                st.text(c["about"])
                st.caption(f"结果：{c['result'] or '由主管判断为做成'}")
        for n, s in enumerate(shared):
            with st.container(border=True):
                st.markdown(f"### {'它们都做对了同一步：' if n == 0 else '另外也都做了：'}{s['kind']}")
                show_step(s, cases)
                try:
                    with st.spinner("AI 正在概括…"):
                        explain(s)
                except model.ModelUnavailable as e:
                    st.error(str(e))
                    return
                st.markdown("**为什么可能有用（AI 推测，待核实）**")
                st.text(s["said"]["理由"])
                st.caption(f"可以问当事人：{s['said']['追问']}")
        st.caption(f"只有 {len(top['support'])} 件事支持，而且只看到阶段结果。这说明它们有共同点，不能证明就是这一步带来了结果。")
    outcome_editor(con, cases)
    kind_editor(cases)
    if shared:
        save_form(con, shared, cases)
    show_saved(con)


def save_form(con, shared, cases):
    st.subheader("写成岗位做法")
    with st.container(border=True):
        steps = []
        for n, s in enumerate(shared):
            if st.checkbox(f"写进去：{s['kind']}（{len(s['support'])} 件支持）", value=n == 0, key=f"use_{s['key']}"):
                steps.append((s, st.text_input("做法", s["said"]["做法"], key=f"do_{s['key']}"), st.text_input("理由", s["said"]["理由"], key=f"why_{s['key']}")))
        origin = st.selectbox("理由是谁说的", store.REASONS, help="没人确认过就保留“推测待核实”")
        known = st.text_input("什么情况下不用做这一步", placeholder="由主管填写")
        limit = st.text_input("什么情况下不能答应客户", placeholder="由主管填写")
        st.caption("保存时，上面引用到的动作会一起记为“主管已确认”。请先核对原话。")
        if st.button("确认并存为草稿", type="primary", disabled=not steps):
            used = {e for s, _, _ in steps for d in (s["support"], s["counter"]) for e in d}
            try:
                store.save_standard(con, evidence_of(*zip(*steps)), origin, known, limit, unconfirmed(cases, used),
                                    {c["id"]: c["outcome"] for c in cases if c["id"] in used})
            except ValueError as e:
                st.error(f"没有保存：{e}")
            else:
                st.session_state.note = "已存为草稿。下一步去“试判与批准”"
                st.rerun()


def show_saved(con):
    for r in store.standards(con):
        with st.expander(f"岗位做法 第 {r['version']} 版 · {r['status']} · {r['created_at'][5:16]}"):
            for s in r["steps"]:
                st.text(f"{s['kind']}：{s['action']}\n理由：{s['reason']}（{r['reason_origin']}）\n支持：{'、'.join(s['support'])}　反例：{'、'.join(s['counter']) or '没有'}")
            st.text(f"不用做的情况：{r['not_needed'] or '还没填'}\n不能答应的情况：{r['no_promise'] or '还没填'}")
