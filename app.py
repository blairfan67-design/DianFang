"""CogTrace 单页：导入片段、按事件归并、提取动作，每条都能对回原文和出处。"""
import csv
import html

import hashlib

import streamlit as st

import ingest
import model
import store

STATE_LABEL = {"做了": "✓ 做了", "明确没做": "✗ 明确没做", "计划": "… 只是计划", "指导": "→ 主管指导", "自述": "“ 自述"}

st.set_page_config(page_title="CogTrace", layout="wide")
con = store.connect()
store.seed(con)

st.title("这件事里，他到底做了什么？")
st.caption("模拟数据 · 模型只在本机运行 · 结果须由主管核实")
if note := st.session_state.pop("note", None):
    st.success(note)
if goto := st.session_state.pop("goto", None):
    st.session_state.event = goto


def mark(text, quotes):
    """高亮引用。先在原文上定位再转义，避免破坏页面。"""
    hit = [False] * len(text)
    for q in quotes:
        i = text.find(q)
        if q and i >= 0:
            hit[i:i + len(q)] = [True] * len(q)
    return "".join(f"<mark>{html.escape(c)}</mark>" if h else html.escape(c) for c, h in zip(text, hit)).replace("</mark><mark>", "")


def organise(files):
    """读文件并让模型整理。结果按文件内容缓存，改表格时不会重跑模型。"""
    cache = st.session_state.setdefault("ingest", {})
    out, room, base = [], ingest.MAX_SEGMENTS, 0
    known = {r["text"] for r in store.rows(con)}
    for f in files:
        data = f.getvalue()
        key = hashlib.sha256(f.name.encode() + data).hexdigest()[:16]
        try:
            raw = ingest.read(f.name, data)
        except ingest.Unreadable as e:
            st.error(f"{f.name}：{e}")
            continue
        table, failed = "header" in raw, None
        if raw.get("note"):
            st.warning(f"{f.name}：{raw['note']}")
        if table:
            if ("列", key) not in cache:
                try:
                    with st.spinner(f"正在看懂 {f.name} 的表头…"):
                        cache["列", key] = ingest.guess_columns(raw)[0]
                except model.ModelUnavailable:
                    st.error(f"{f.name}：本地模型不可用，请自己指定每一列的含义。")
            guess = cache.get(("列", key), {})
            with st.expander(f"{f.name}：各列的含义（AI 判断，可改）", expanded=not guess):
                cols, options = {}, [*raw["header"], ingest.NONE]
                for box, k in zip(st.columns(4), ("原文", "结果", "事件", "说话人")):
                    opts = raw["header"] if k == "原文" else options
                    first = guess.get(k, opts[0] if k == "原文" else ingest.NONE)
                    cols[k] = box.selectbox(f"{k}在哪一列", opts, index=opts.index(first), key=f"col_{k}_{key}")
            segs = ingest.split_table(raw, cols)
        else:
            cols, segs = None, ingest.split_lines(raw["lines"])
        if len(segs) > room:
            st.warning(f"{f.name} 有 {len(segs)} 段，一次最多整理 {ingest.MAX_SEGMENTS} 段，这里只取前 {room} 段。其余请拆成另一个文件再拖进来。")
            segs = segs[:room]
        if not segs:
            continue
        room -= len(segs)
        k = ("类", key, str(cols), len(segs))
        if k not in cache:
            bar = st.progress(0.0, f"AI 正在整理 {f.name}…")
            try:
                cache[k] = ingest.label(segs, lambda n: bar.progress(n / len(segs), f"AI 正在整理 {f.name}：{n}/{len(segs)} 段"))
            except model.ModelUnavailable:
                failed = True
            bar.empty()
        if failed:
            st.error(f"{f.name}：本地模型不可用。原文已照抄到下表，请自己填写分类。")
        rows = ingest.draft(f.name, segs, cache[k][0] if k in cache else None, table, known)
        for r in rows:
            r["事件"] += base
        base = max(r["事件"] for r in rows)
        out += rows
    return out


def import_panel():
    n = st.session_state.setdefault("drop", 0)
    files = st.file_uploader("把工作记录拖到这里，AI 会自动整理成材料（Excel、CSV、Word、TXT）", type=ingest.TYPES,
                             accept_multiple_files=True, key=f"files_{n}", help="文件只在这台电脑上处理。先去掉客户姓名和电话。")
    if not files:
        return
    rows = organise(files)
    if not rows:
        return
    st.markdown("**AI 整理好的草稿。直接点格子修改，确认后才会保存**")
    count = max(r["事件"] for r in rows)
    shown = [{**{k: v for k, v in r.items() if k != "_原文"}, "事件": f"新事件 {r['事件']}"} for r in rows]
    choice = lambda opts, **kw: st.column_config.SelectboxColumn(options=opts, required=True, **kw)
    sig = hashlib.sha256(repr([(r["出处"], r["_原文"], r["结果"]) for r in rows]).encode()).hexdigest()[:12]
    edited = st.data_editor(shown, key=f"draft_{n}_{sig}", hide_index=True, width="stretch", disabled=["请核对", "出处"],
                            column_order=["保存", "事件", "说话人", "原文", "请核对", "用途", "结果", "渠道", "出处"], column_config={
        "事件": choice([f"新事件 {i}" for i in range(1, count + 4)] + store.event_ids(con), help="同一件事选同一个事件，也可以并入已有事件"),
        "说话人": choice(store.ROLES), "用途": choice(store.USES), "渠道": choice(store.CHANNELS),
        "保存": st.column_config.CheckboxColumn(width=75), "原文": st.column_config.TextColumn(width=300, required=True), "请核对": st.column_config.TextColumn(width=220)})
    picked = [{**e, "_原文": r["_原文"]} for e, r in zip(edited, rows) if e["保存"]]
    if st.button(f"确认并保存 {len(picked)} 段", type="primary", disabled=not picked):
        try:
            saved = store.add_draft(con, picked)
        except ValueError as e:
            st.error(f"没有保存：{e}")
            return
        made = list(dict.fromkeys(e for _, e in saved if e))
        skipped = len(picked) - len(saved)
        st.session_state.note = f"已保存 {len(saved)} 段" + (f"，归到 {'、'.join(made)}" if made else "") + (f"。{skipped} 段以前存过，已跳过" if skipped else "")
        if made:
            st.session_state.goto = made[0]
        st.session_state.drop = n + 1  # 换一个空的上传框
        st.rerun()


import_panel()

left, right = st.columns(2, gap="large")
with left:
    events = store.event_ids(con)
    titles = {}
    for e in events:
        rs = store.rows(con, e)
        titles[e] = f"{e} · {len(rs)} 段 · {'、'.join(dict.fromkeys(r['channel'] for r in rs))}"
    event = st.selectbox("选一件事", events, format_func=lambda e: titles.get(e, e), key="event")
    go = st.button("提取动作", type="primary")
    originals = st.container()

out = None
if go:
    with right, st.spinner("本机模型分析中…"):
        try:
            out, timing = model.extract(store.segments(con, event))
        except model.ModelUnavailable as e:
            st.error(str(e))

with originals:
    for r in store.rows(con, event):
        quotes = [f["quote"] for f in out["facts"] if f["quote_ok"] and f["source"] == r["id"]] if out else []
        with st.container(border=True):
            st.markdown(f"**{html.escape(r['role'])}**　{mark(r['text'], quotes)}", unsafe_allow_html=True)
            if r["result"]:
                st.write("结果：", r["result"])
            st.caption(f"{r['id']} · {r['channel']} · {r['origin']} · 出处：{r['source'].split('｜')[0]}")

if out:
    with right:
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

st.divider()
a, b = st.columns(2, gap="large")
with a, st.expander("手工添加一段材料"):
    with st.form("add", clear_on_submit=True):
        NEW = "新的一件事"
        target = st.selectbox("属于哪件事", [NEW, *events], help="由你判断。程序不会因为内容相似就自动合并。")
        c1, c2, c3 = st.columns(3)
        channel, role, use = c1.selectbox("渠道", store.CHANNELS), c2.selectbox("说话人", store.ROLES), c3.selectbox("用途", store.USES)
        source = st.text_input("出处", placeholder="例如：接待台账第 8 行 / 12 月 28 日微信")
        text = st.text_area("原文", placeholder="照原话粘贴。先去掉客户姓名和电话。")
        if st.form_submit_button("保存"):
            try:
                e = store.next_event(con) if target == NEW else target
                sid = store.add(con, e, channel, role, use, text, source)
            except ValueError as err:
                st.error(str(err))
            else:
                st.session_state.note = (f"已保存为 {sid}" + (f"，归到 {e}" if use == "案例" else f"，用途为{use}，不参与提取")
                                         if sid else "这段材料已经存过，没有重复添加")
                st.rerun()
with b, st.expander("改归并：这段其实属于另一件事"):
    cases = {r["id"]: r for r in store.rows(con) if r["use"] == "案例"}
    sid = st.selectbox("片段", list(cases), format_func=lambda i: f"{i} · 现在属于 {cases[i]['event_id']} · {cases[i]['text']}")
    dest = st.selectbox("改到", [e for e in events if e != cases[sid]["event_id"]] + ["新的一件事"])
    if st.button("确认改动"):
        dest = store.next_event(con) if dest == "新的一件事" else dest
        store.move(con, sid, dest)
        st.session_state.note = f"{sid} 已改到 {dest}"
        st.rerun()

with st.expander("查 D10 原始七行"):
    with open(store.ROOT / "data/official.csv", encoding="utf-8", newline="") as f:
        raw = list(csv.DictReader(f))
    now = {r["source"]: r for r in store.rows(con)}
    for i, r in enumerate(raw, 1):
        s = now[f"official.csv 第 {i} 行（{r['材料']} 第 {r['段落']} 段）"]
        r["现在归到"] = s["event_id"] or f"不归入（{s['use']}）"
    st.dataframe(raw, hide_index=True, width="stretch")
con.close()
