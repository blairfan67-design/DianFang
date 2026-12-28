"""我要招人：候选人做一道换房题，面试官看一页结果。"""
import html
import json

import streamlit as st

import model
import role_scope
import store
import task
from home_view import go

COLOR = {"做到了": "#17605B", "做到一半": "#7FB0AB", "没做到": "#C4573A", "没看到": "#B9C2C0", "请你判断": "#E0A93B"}


def render(con):
    st.title("招人")
    r = store.active_standard(con)
    past = store.attempts(con)
    if not r:
        st.write("还没有批准过的做法，不知道该考什么。拖一份工作记录进来，几分钟就能有。")
        st.button("去总结经验", type="primary", on_click=go, args=("learn",))
        history(con, past)
        return
    names = role_scope.interview(r)
    if not names:
        st.info("当前做法没有覆盖“问清时间”或“找可行方案”，换房题不适用。可以回看以前的面试。")
        history(con, past)
        return
    st.caption("一道换房题，约五分钟。把电脑交给候选人，做完再拿回来。")
    w = weights(names, r["version"])
    a, b = st.columns([1, 1])
    if a.button("开始面试", type="primary", width="stretch", disabled=not w):
        st.session_state.attempt = store.start_attempt(con, task.TASK, w)
        st.session_state.page = "answer"
        st.rerun()
    if b.button("先看三个示例", width="stretch", disabled=not w or any(t["demo"] for t in past)):
        for c in json.loads((store.ROOT / "data/task_samples.json").read_text(encoding="utf-8"))["候选人"]:
            i = store.start_attempt(con, task.TASK, w, c["名"], demo=True)
            for n, (room, text) in enumerate(c["答"], 1):
                store.submit(con, i, n, room or None, text)
        st.rerun()
    history(con, past)


def weights(names, version):
    """默认每项一样重。改分值要在面试前，开始后就固定。"""
    saved = st.session_state.get("weights", {}) if st.session_state.get("weights_version") == version else {}
    base = {a: 100 // len(names) + (n < 100 % len(names)) for n, a in enumerate(names)}
    now = {a: saved.get(a, base[a]) for a in names}
    with st.expander("考哪几项，各占多少分"):
        for a in names:
            src, what = task.ABILITIES[a]
            x, y = st.columns([4, 1], vertical_alignment="center")
            x.markdown(f"**{a}**　{what}")
            x.caption({"主管补充": "来自主管补充", "本题考察": "来自这道题，记录里没有依据"}.get(src, f"来自做成的事里的“{src}”"))
            now[a] = y.number_input(a, 0, 100, now[a], 5, key=f"w_{version}_{a}", label_visibility="collapsed")
        for a in task.ABILITIES:
            if a not in names:
                st.caption(f"不考“{a}”：批准的做法里没有这一步")
        st.caption("分值由你定，AI 不参与。默认每项一样重，因为现在还没有数据说明哪项更重要。")
        if sum(now.values()) != 100:
            st.error(f"现在加起来是 {sum(now.values())}，要等于 100")
            return None
    st.session_state.update(weights=now, weights_version=version)
    return now


def answer(con):
    """候选人看到的页面。只有题目，没有能力、分值和答案。"""
    i = st.session_state.get("attempt")
    done = store.answers(con, i) if i else {}
    if not i:
        go("home")
        st.rerun()
    n = len(done) + 1
    if n > 3:
        st.title("做完了，谢谢")
        st.write("请把电脑交还给面试官。")
        if st.button("我是面试官，看结果", type="primary"):
            st.session_state.update(page="result", show=i)
            st.rerun()
        return
    st.caption(f"第 {n} 步，共 3 步 · 交了就不能改")
    st.title("帮租客换房")
    for m in range(1, n):  # 之前的题面和自己的回答保留着，不用记
        with st.container(border=True):
            st.caption(task.ASK[m].split("\n")[0])
            st.text((f"选了 {done[m]['choice']}　" if done[m]["choice"] else "") + done[m]["text"])
    st.text(task.ASK[n])
    choice = None
    if n > 1:
        rooms = task.ROOMS if n == 2 else task.ROOMS3
        name = {r["id"]: f"{r['id']}　{r['type']}　{task.clock(r['ready'])} 可入住　{r['status']}" for r in rooms}
        choice = st.radio("选一间", [*name, task.NONE], index=None, format_func=lambda x: name.get(x, "暂时没有合适的"), key=f"room_{i}_{n}", label_visibility="collapsed")
    text = st.text_area("你会怎么说", key=f"say_{i}_{n}", height=130, placeholder="像平时说话那样写就行")
    if st.button("交了，下一步" if n < 3 else "交卷", type="primary"):
        try:
            store.submit(con, i, n, choice, text)
        except ValueError as e:
            st.error(str(e))
        else:
            st.rerun()


def load(con, i, box=None):
    """读候选人的话。读过的存着，不会因为刷新而变。模型不可用时返回缺的轮次，交给人工。"""
    ans, got, lost = store.answers(con, i), store.reads(con, i), None
    for n in ans:
        if n not in got and not lost:
            if box:
                box.progress(n / 4, "AI 正在读候选人写的话…")
            try:
                got[n], _ = task.read_reply(n, ans[n]["text"])
                store.save_read(con, i, n, got[n])
            except model.ModelUnavailable as e:
                lost = str(e)
    return ans, task.judge(ans, got), lost


def final(items, reviewed):
    return {a: reviewed[a]["verdict"] if a in reviewed else "请你判断" if task.unsure(x) else x["verdict"] for a, x in items.items()}


def result(con):
    i = st.session_state.get("show")
    t = next((x for x in store.attempts(con) if x["id"] == i), None)
    if not t:
        go("hire")
        st.rerun()
    st.button("← 回招人", type="tertiary", on_click=go, args=("hire",))
    box = st.empty()
    ans, items, lost = load(con, i, box)
    box.empty()
    items = {a: x for a, x in items.items() if a in t["weights"]}
    done = store.reviews(con, i)
    v = final(items, done)
    st.title(t["code"])
    if t["demo"]:
        st.caption("模拟候选人，不是真人")
    if lost:
        st.error(f"{lost}。选房结果照常计算，话术请人工判断。")
    good, bad, wait = [a for a in v if v[a] == "做到了"], [a for a in v if v[a] == "没做到"], [a for a in v if v[a] == "请你判断"]
    st.subheader("；".join(filter(None, [f"做到 {len(good)} 项" if good else "", f"没做到：{'、'.join(bad)}" if bad else "", f"{len(wait)} 项要你判断" if wait else ""])) or "还看不出来")
    seen = {a: ("没看到" if x == "请你判断" else x) for a, x in v.items()}
    s, w = task.score(seen, t["weights"]), t["weights"]
    st.markdown('<div class="bar">' + "".join(f'<i style="width:{w[a]}%;background:{COLOR[v[a]]}" title="{html.escape(a)}"></i>' for a in sorted(v, key=lambda a: list(COLOR).index(v[a]))) + "</div>", unsafe_allow_html=True)
    open_ = sum(w[a] for a in v if v[a] in ("没看到", "请你判断"))
    st.caption(f"得到 {s['得到']:g} 分" + (f"，另有 {open_} 分没看到或等你判断，不算没做到" if open_ else "") + "。每一分的来历都在下面。")
    for a, x in items.items():
        row(con, i, a, x, v[a], w[a], done.get(a))
    with st.expander("看他写的原话"):
        for n, r in ans.items():
            st.caption(task.ASK[n].split("\n")[0])
            st.text((f"选了 {r['choice']}　" if r["choice"] else "") + r["text"])
    if bad or any(x == "没看到" for x in v.values()):
        st.markdown("**可以接着问一句**")
        st.text("你的选择依据是什么？还有哪些条件需要确认？")
    st.caption(f"这道题只能看出他怎么处理换房，看不出长期表现，也不给录用建议。{t['task']} · 第 {t['version']} 版做法 · {t['created_at'][5:16]}")
    if st.button("删除这次记录", type="tertiary"):
        store.delete_attempt(con, i)
        go("hire")
        st.rerun()


def row(con, i, ability, x, verdict, weight, reviewed):
    with st.container(border=True):
        a, b = st.columns([5, 1], vertical_alignment="center")
        a.markdown(f"**{ability}**　<span style='color:{COLOR[verdict]};font-weight:600'>{verdict}</span>", unsafe_allow_html=True)
        b.markdown(f"**{weight * task.SHARE.get(verdict, 0):g}** / {weight}" if verdict in ("做到了", "做到一半", "没做到") else f"不计 / {weight}")
        if x["quote"]:
            st.markdown(f"<mark>{html.escape(x['quote'])}</mark>", unsafe_allow_html=True)
        st.caption(x["why"] + (f"。{x['check']}" if x["check"] and not task.unsure(x) else ""))
        if reviewed:
            st.caption(f"面试官改为“{reviewed['verdict']}”" + (f"：{reviewed['reason']}" if reviewed["reason"] else "") + f"（系统原判：{'拿不准' if task.unsure(x) else x['verdict']}）")
        if verdict == "请你判断":
            st.markdown("AI 和程序看法不同，看一眼原话，你来定：" if x["check"] != "请人工判断" else "AI 没读到这部分，你来定：")
            n = {"先找截止时间": 1, "记得客户说过的": 2}.get(ability)
            for m, r in store.answers(con, i).items():
                if n in (None, m) and not (n is None and m == 1):
                    st.text(r["text"])
            pick(con, i, ability)
        else:
            with st.popover("不同意？", type="tertiary"):
                why = st.text_input("理由", key=f"why_{i}_{ability}", placeholder="写一句就行")
                pick(con, i, ability, why, need=True)


def pick(con, i, ability, why="", need=False):
    for col, o in zip(st.columns(4), task.VERDICTS):
        if col.button(o, key=f"rv_{i}_{ability}_{o}", width="stretch"):
            if need and not why.strip():
                st.error("改系统的判断要写一句理由")
            else:
                store.review(con, i, ability, o, why)
                st.rerun()


def history(con, past):
    done = [t for t in past if len(store.answers(con, t["id"])) == 3]
    for t in [t for t in past if t not in done][:1]:  # 答题中途刷新了页面，可以接着做
        if st.button(f"{t['code']}还没做完，接着做", key="resume"):
            st.session_state.update(page="answer", attempt=t["id"])
            st.rerun()
    if not done:
        return
    st.subheader("面试过的人")
    st.caption("按时间排，不按分数排。")
    box = st.empty()
    for t in done:
        ans, items, _ = load(con, t["id"], box)
        v = final({a: x for a, x in items.items() if a in t["weights"]}, store.reviews(con, t["id"]))
        with st.container(border=True):
            a, b, c = st.columns([2, 9, 1.3], vertical_alignment="center")
            a.markdown(f"**{html.escape(t['code'])}**")
            b.markdown(" ".join(f"<small style='white-space:nowrap;margin-right:.6rem'><span style='color:{COLOR[x]}'>●</span> {k}</small>" for k, x in v.items()), unsafe_allow_html=True)
            if c.button("看", key=f"see_{t['id']}", width="stretch"):
                st.session_state.update(page="result", show=t["id"])
                st.rerun()
    box.empty()
    st.markdown("　".join(f"<small><span style='color:{c}'>●</span> {k}</small>" for k, c in COLOR.items()), unsafe_allow_html=True)
