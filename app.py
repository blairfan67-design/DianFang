"""CogTrace S1 单页：输入一件事的记录，本机模型提取动作，每条都能对回原文。"""
import csv
import html
import pathlib

import streamlit as st

import model

ROOT = pathlib.Path(__file__).parent
STATE_LABEL = {"做了": "✓ 做了", "明确没做": "✗ 明确没做", "计划": "… 只是计划", "指导": "→ 主管指导", "自述": "“ 自述"}

st.set_page_config(page_title="CogTrace", layout="wide")
st.title("这件事里，他到底做了什么？")
st.caption("模拟数据 · 模型只在本机运行 · 结果须由主管核实")


@st.cache_data
def official():
    events = {}
    with open(ROOT / "data/official.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["材料"].startswith("练习"):  # 练习题不参与提取
                continue
            sid = f"{r['材料'][-1]}-{r['段落']}"
            events.setdefault(r["材料"], []).extend(
                [f"{sid}｜记录｜{r['模拟记录']}", f"{sid}结果｜结果｜{r['结果']}"])
    return {k: "\n".join(v) for k, v in events.items()}


def parse(text):
    segs = []
    for i, line in enumerate(filter(None, map(str.strip, text.splitlines())), 1):
        p = [x.strip() for x in line.split("｜")]
        segs.append({"id": p[0], "role": p[1], "text": "｜".join(p[2:])} if len(p) >= 3
                    else {"id": f"新-{i}", "role": "记录", "text": line})
    return segs


events = official()
left, right = st.columns(2, gap="large")
with left:
    pick = st.selectbox("选一份材料，或自己写", [*events, "自己写一条"])
    text = st.text_area("记录（可直接改，每行一段）", events.get(pick, "我没问时间，就答应明天到"), height=190, key=f"t_{pick}")
    go = st.button("提取动作", type="primary")

if go and text.strip():
    segs = parse(text)
    with right, st.spinner("本机模型分析中…"):
        try:
            out, timing = model.extract(segs)
        except model.ModelUnavailable as e:
            st.error(str(e))
            st.stop()
        st.subheader("提取到的动作")
        if not out["facts"]:
            st.info("没有找到可引用的动作。")
        for f in out["facts"]:
            with st.container(border=True):
                st.markdown(f"**{STATE_LABEL[f['state']]}**　{f['action']}")
                st.caption(f"{f['source']}：“{f['quote']}”" if f["quote_ok"] else "引用未通过：原文里找不到这句话，请人工核对")
        for w in out["warnings"]:
            st.warning(w)
        st.write("最终是否送达：", out["final_delivery"] or "没有记录")
        if out["question"]:
            st.write("建议追问：", out["question"])
        st.caption(f"用时 {timing['秒']} 秒 · {model.MODEL} · 本机")
    with left:
        st.markdown("**原文对照**")
        for s in segs:
            t = html.escape(s["text"])
            for q in sorted({f["quote"] for f in out["facts"] if f["quote_ok"] and f["source"] == s["id"]}, key=len, reverse=True):
                t = t.replace(html.escape(q), f"<mark>{html.escape(q)}</mark>")
            st.markdown(f"<small>{html.escape(s['id'])}</small>　{t}", unsafe_allow_html=True)
