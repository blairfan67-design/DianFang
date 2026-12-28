"""开场检查：点一次，全部真跑一遍。"""
import streamlit as st

import preflight

COLOR = {preflight.GO: "#17605B", preflight.TODO: "#C98A1B", preflight.STOP: "#C4573A"}


def render(con):
    st.title("开场检查")
    st.caption("用刚编的新句子把每个功能真跑一遍，约半分钟。不会存进记录。")
    if st.button("开始检查", type="primary"):
        box = st.empty()
        st.session_state.checked = preflight.run(con, lambda n, name: box.progress((n + .5) / len(preflight.CHECKS), f"正在检查：{name}"))
        box.empty()
    got = st.session_state.get("checked")
    if not got:
        return
    stop, todo = [x for x in got if x["state"] == preflight.STOP], [x for x in got if x["state"] == preflight.TODO]
    st.subheader(f"{len(stop)} 项不能用，先修好" if stop else f"能用，还有 {len(todo)} 件事要处理" if todo else "都好了，可以开始")
    for x in sorted(got, key=lambda x: list(COLOR).index(x["state"]), reverse=True):
        with st.container(border=True):
            st.html(f"<span style='color:{COLOR[x['state']]};font-weight:600'>● {x['state']}</span>　<b>{x['name']}</b>")
            st.caption(x["note"])
