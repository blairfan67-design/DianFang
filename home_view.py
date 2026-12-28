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
    state = "可以用了" if ready else "依据有变，要重新批准" if old else "先总结一次经验才能用"
    doors = [("hire", "我要招人", "一道实操题，看出五项能力", state),
             ("learn", "我要总结经验", "拖进工作记录，找出哪一步做对了", "随时可用"),
             ("train", "我要带新人", "看懂一件，自己做一件", state)]
    for col, (page, name, what, note) in zip(st.columns(3, gap="medium"), doors):
        with col:
            st.button(f"**{name}**\n\n{what}\n\n{note}", key=f"door_{page}", width="stretch", on_click=go, args=(page,))
    a, b, _ = st.columns([1, 1, 4])
    a.button("查记录和依据", key="door_detail", type="tertiary", on_click=go, args=("detail",))
    b.button("开场检查", key="check", type="tertiary", on_click=go, args=("check",))
