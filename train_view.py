"""我要带新人：看懂一件做成的事，做一题有提示的，再做一题没提示的。"""
import html

import streamlit as st

import lesson
import model
import store
from hire_view import COLOR
from home_view import go

DEMO = {1: "好的，马上给您换一个。", 2: "请问您最晚哪天要收到？我再看看哪款来得及。",
        3: "您想改到哪天住进去？我查一下那天有没有房，再看能不能改。", 4: "客户要的时间一变，之前能用的办法可能就来不及了，得重新选。"}


def points(r):
    kinds = {s["kind"] for s in r["steps"]}
    return [p for p, k in lesson.POINTS.items() if k in kinds]


def shown(con, r, kind):
    """批准做法里这一步此刻还有效的原话：[(这件事, 原话, 出处)]。"""
    s = next((x for x in r["live"] if x["kind"] == kind), None)
    segs = {x["id"]: x for x in store.rows(con)}
    first = {}
    for x in segs.values():
        if x["use"] == "案例":
            first.setdefault(x["event_id"], x["text"])
    return [(first[e], xs[0]["quote"], xs[0]["source"]) for e, xs in (s["support"] if s else {}).items()]


def show(cases):
    for about, quote, source in cases:
        with st.container(border=True):
            q = f"<mark>{html.escape(quote)}</mark>"
            st.markdown(html.escape(about).replace(html.escape(quote), q, 1) if quote in about else f"{html.escape(about)}<br>{q}", unsafe_allow_html=True)
            st.caption(source)


def render(con):
    st.title("带新人")
    r = store.active_standard(con)
    past = store.lessons(con)
    if not r:
        st.write("还没有批准过的做法，不知道该教什么。拖一份工作记录进来，几分钟就能有。")
        st.button("去总结经验", type="primary", on_click=go, args=("learn",))
        history(con, past)
        return
    ps = points(r)
    if "先问清时间" not in ps:
        st.write("现在批准的做法里没有“问清时间”这一步，这组练习用不上。")
        history(con, past)
        return
    st.caption("让新人看完这两件事，再做两道题，约五分钟。")
    st.subheader("他们为什么都先问时间？")
    show(shown(con, r, "问清时间")[:2])
    why = next(s["reason"] for s in r["steps"] if s["kind"] == "问清时间")
    st.markdown(f"<b>因为：</b>{html.escape(why)}", unsafe_allow_html=True)
    st.caption(f"理由：{r['reason_origin']}。第 {r['version']} 版做法，{r['approved_by']} 批准")
    a, b = st.columns(2)
    if a.button("看懂了，做题", type="primary", width="stretch"):
        st.session_state.update(lesson=store.start_lesson(con, ps), page="practice")
        st.rerun()
    if b.button("先看一个示例", width="stretch", disabled=any(t["demo"] for t in past)):
        i = store.start_lesson(con, ps, "示例新人", demo=True)
        for n, t in DEMO.items():
            store.submit_lesson(con, i, n, t)
        st.session_state.update(show_lesson=i, page="learned")
        st.rerun()
    history(con, past)


def load(con, i, box=None):
    """读还没读过的回答。模型不可用时不保存，之后可以再读。"""
    done, lost = store.lesson_answers(con, i), None
    for n in (1, 2, 3):
        if n in done and not done[n]["result"] and not lost:
            if box:
                box.caption("AI 正在读你写的话…")
            try:
                done[n]["result"], _ = lesson.read(n, done[n]["text"])
                store.save_lesson_read(con, i, n, done[n]["result"])
            except model.ModelUnavailable as e:
                lost = str(e)
    if box:
        box.empty()
    return done, lost


def practice(con):
    """新人看到的页面。做第二题时，示范、提示和第一题都不显示。"""
    i = st.session_state.get("lesson")
    if not i or i not in {t["id"] for t in store.lessons(con)}:
        go("home")
        st.rerun()
    done = store.lesson_answers(con, i)
    if set(done) == {1}:  # 只有第一题首答需要马上读，才知道要不要提示
        done, _ = load(con, i, st.empty())
    n = lesson.next_step(done, {k: x["result"] for k, x in done.items()})
    if n is None:
        st.session_state.update(page="learned", show_lesson=i)
        st.rerun()
    st.caption({1: "第一题，共两题", 2: "第一题，给你一个提示", 3: "第二题，这题没有提示", 4: "最后一句，不打分"}[n] + " · 交了就不能改")
    st.title({4: "说说你的理解"}.get(n, "你来处理"))
    if n == 2:
        st.text(lesson.ASK[1])
        with st.container(border=True):
            st.caption("你刚才写的")
            st.text(done[1]["text"])
        st.info(lesson.HINT)
    else:
        st.text(lesson.OWN if n == 4 else lesson.ASK[n])
    text = st.text_area("你会怎么说" if n < 4 else "你的理解", key=f"lesson_{i}_{n}", height=130, placeholder="像平时说话那样写就行")
    if st.button("交了，看结果" if n == 4 else "交了，下一步", type="primary"):
        try:
            store.submit_lesson(con, i, n, text)
        except ValueError as e:
            st.error(str(e))
        else:
            st.rerun()


def verdicts(t, done, reviewed):
    """返回 ({步: {要点: 判断细节}}, {步: {要点: 最终判断}})。"""
    items = {n: lesson.judge(done[n]["text"], done[n]["result"], t["points"]) for n in (1, 2, 3) if n in done}
    return items, {n: {p: reviewed[n, p]["verdict"] if (n, p) in reviewed else x["verdict"] if x["sure"] else "请你判断" for p, x in row.items()} for n, row in items.items()}


def learned(con):
    i = st.session_state.get("show_lesson")
    t = next((x for x in store.lessons(con) if x["id"] == i), None)
    if not t or 3 not in store.lesson_answers(con, i):
        go("train")
        st.rerun()
    st.button("← 回带新人", type="tertiary", on_click=go, args=("train",))
    done, lost = load(con, i, st.empty())
    reviewed = store.lesson_reviews(con, i)
    items, v = verdicts(t, done, reviewed)
    st.title(t["code"])
    if t["demo"]:
        st.caption("模拟新人，不是真人")
    if lost:
        st.error(f"{lost}。回答都存好了，请看原话判断。")
    st.subheader(lesson.summary(v))
    r = next(x for x in store.standards(con) if x["version"] == t["version"])
    for n in items:
        with st.container(border=True):
            st.caption(lesson.NAME[n])
            st.text(done[n]["text"])
            for p, x in items[n].items():
                line(con, i, n, p, x, v[n][p], reviewed.get((n, p)))
    missed = [p for p, x in v[3].items() if x in ("没做到", "没看到")]
    for p in missed:
        cases = shown(con, r, lesson.POINTS[p])[:1]
        if cases:
            st.markdown(f"**“{p}”，做成的人是这样做的**")
            show(cases)
    if 4 in done:
        st.markdown("**他自己的理解**")
        st.text(done[4]["text"])
    st.caption(f"两道题挨着做的，只说明今天会不会。真遇到时会不会做，要另外看。第 {t['version']} 版做法 · {t['created_at'][5:16]}")
    if st.button("删除这次记录", type="tertiary"):
        store.delete_lesson(con, i)
        go("train")
        st.rerun()


def line(con, i, n, p, x, verdict, reviewed):
    a, b = st.columns([5, 1.2], vertical_alignment="center")
    note = f"带教的人改为“{reviewed['verdict']}”" + (f"：{reviewed['reason']}" if reviewed["reason"] else "") + f"（系统原判：{x['verdict'] if x['sure'] else '拿不准'}）" if reviewed else \
        ("AI 没读到，请看原话" if "人工" in x["why"] else f"AI 觉得{x['verdict']}，程序不同意") if verdict == "请你判断" else x["why"]
    a.markdown(f"<span style='color:{COLOR[verdict]}'>●</span> **{p}**　<span style='color:{COLOR[verdict]};font-weight:600'>{verdict}</span>　<small>{html.escape(note)}</small>", unsafe_allow_html=True)
    with b.popover("你来定" if verdict == "请你判断" else "不同意？", type="secondary" if verdict == "请你判断" else "tertiary"):
        why = "" if verdict == "请你判断" else st.text_input("理由", key=f"lw_{i}_{n}_{p}", placeholder="写一句就行")
        for col, o in zip(st.columns(3), ("做到了", "没做到", "没看到")):
            if col.button(o, key=f"lv_{i}_{n}_{p}_{o}", width="stretch"):
                if verdict != "请你判断" and not why.strip():
                    st.error("改系统的判断要写一句理由")
                else:
                    store.review_lesson(con, i, n, p, o, why)
                    st.rerun()


def history(con, past):
    got = {t["id"]: store.lesson_answers(con, t["id"]) for t in past}
    for t in [t for t in past if not {3, 4} <= set(got[t["id"]])][:1]:
        if st.button(f"{t['code']}还没做完，接着做", key="resume_lesson"):
            st.session_state.update(page="practice", lesson=t["id"])
            st.rerun()
    full = [t for t in past if 4 in got[t["id"]]]
    if full:
        st.subheader("练过的人")
    for t in full:
        ready = all(got[t["id"]][n]["result"] for n in (1, 2, 3) if n in got[t["id"]])
        text = lesson.summary(verdicts(t, got[t["id"]], store.lesson_reviews(con, t["id"]))[1]) if ready else "还没读完"
        with st.container(border=True):
            a, b, c = st.columns([2, 9, 1.3], vertical_alignment="center")
            a.markdown(f"**{html.escape(t['code'])}**")
            b.text(text)
            if c.button("看", key=f"lsee_{t['id']}", width="stretch"):
                st.session_state.update(page="learned", show_lesson=t["id"])
                st.rerun()
