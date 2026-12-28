"""首页：先问要做什么，只打开用得到的那一块。"""
import streamlit as st

import store


def go(page):
    st.session_state.page = page


def render(con):
    ready = store.active_standard(con)
    old = next((r for r in store.standards(con) if r["approved_at"]), None)
    st.title("今天要做什么？")
    st.caption("选一个就行，其他的不用管。")
    doors = [("hire", "我要招人", "看看该考哪几项能力", "可以用了" if ready else "依据有变，要重新批准" if old else "先总结一次经验才能用"),
             ("learn", "我要总结经验", "拖进工作记录，找出哪一步做对了", "随时可用"),
             ("train", "我要带新人", "用做成的事教新人", "还没做好")]
    for col, (page, name, what, state) in zip(st.columns(3, gap="medium"), doors):
        with col:
            st.button(f"**{name}**\n\n{what}\n\n{state}", key=f"door_{page}", width="stretch", disabled=page == "train", on_click=go, args=(page,))
    st.button("查记录和依据", key="door_detail", type="tertiary", on_click=go, args=("detail",))


def hire(con):
    st.title("面试考什么？")
    r = store.active_standard(con)
    if not r:
        st.write("还没有批准过的做法，不知道该考什么。拖一份工作记录进来，几分钟就能有。")
        st.button("去总结经验", type="primary", on_click=go, args=("learn",))
        return
    st.caption(f"来自第 {r['version']} 版做法 · {r['approved_by']} 批准 · {r['approved_at'][5:16]}")
    for s, alive in zip(r["steps"], r["live"]):
        with st.container(border=True):
            st.subheader(s["kind"])
            st.text(s["action"])
            st.caption(f"依据：{len(alive['support'])} 件做成的事" + (f"，{len(alive['counter'])} 件没做成的事漏了它" if alive["counter"] else ""))
    with st.container(border=True):
        st.subheader("还要看这两点")
        st.text(f"{r['not_needed']}\n{r['no_promise']}")
        st.caption("主管补充，不是从记录里总结的")
    st.info("候选人的换房实操题还没做好，现在只能看该考什么。")
