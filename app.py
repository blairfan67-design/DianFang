"""CogTrace 单页：导入片段、按事件归并、提取动作，每条都能对回原文和出处。"""
import csv
import hashlib
import html

import streamlit as st

import approve_view
import check_view
import hire_view
import home_view
import train_view
import ingest
import logic
import model
import quick_view
import store
import trace_view

STATE_LABEL = {"做了": "✓ 做了", "明确没做": "✗ 明确没做", "计划": "… 只是计划", "指导": "→ 主管指导", "自述": "“ 自述"}

st.set_page_config(page_title="CogTrace", layout="wide")
st.html("""<style>
.stMainBlockContainer{max-width:1040px;padding-top:3.5rem}
[class*="st-key-door_"]:not(.st-key-door_detail) button{min-height:210px;justify-content:flex-start;align-items:flex-start;text-align:left;padding:1.5rem;border-radius:14px}
[class*="st-key-door_"]:not(.st-key-door_detail) button:hover:enabled{background:#eef4f3}
[class*="st-key-door_"] button strong{font-size:1.45rem}
[class*="st-key-door_"] button p:last-child:not(:first-child){font-size:.85rem;opacity:.7;margin-top:2.2rem}
.st-key-door_detail button{min-height:0}
[class*="st-key-quick_"] [data-testid="stFileUploaderDropzone"]{min-height:240px;align-items:center;justify-content:center;border:2px dashed #7fa5a1;border-radius:14px}
[class*="st-key-door_"]:not(.st-key-door_detail) button *{white-space:normal!important;overflow:visible!important;text-overflow:clip!important}
[class*="st-key-door_"]:not(.st-key-door_detail) button [data-testid="stMarkdownContainer"]{display:block!important;width:100%}
[class*="st-key-door_"]:not(.st-key-door_detail) button>*,[class*="st-key-door_"]:not(.st-key-door_detail) button>*>*{width:100%;justify-content:flex-start;text-align:left}
[class*="st-key-door_"]:not(.st-key-door_detail) button p{display:block!important;margin:0 0 .5rem}
[class*="st-key-quick_"] [data-testid="stFileUploaderDropzone"]{flex-direction:column;gap:1rem}
[class*="st-key-quick_"] [data-testid="stFileUploaderDropzone"]::before{content:"把文件拖到这里";font-size:1.5rem;font-weight:600}
[class*="st-key-quick_"] [data-testid="stFileUploaderDropzone"]>*:not(:has(button)):not(button):not(input){display:none}
[class*="st-key-quick_"] [data-testid="stFileUploaderDropzone"] button p{font-size:0}
[class*="st-key-quick_"] [data-testid="stFileUploaderDropzone"] button p::after{content:"或者点这里选文件";font-size:1rem}
[data-testid="InputInstructions"]{display:none}
.bar{display:flex;height:14px;border-radius:7px;overflow:hidden;background:#e6ebea;margin:.4rem 0 .6rem}.bar i{display:block}
mark{background:#ffe9a8;padding:0 .15em}
</style>""")
con = store.connect()
store.seed(con)

page = st.session_state.setdefault("page", "home")
if page not in ("home", "answer", "result", "practice", "learned"):
    st.button("← 回首页", type="tertiary", key="back", on_click=home_view.go, args=("home",))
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


if page != "detail":
    {"home": home_view.render, "check": check_view.render, "hire": hire_view.render, "answer": hire_view.answer, "result": hire_view.result, "train": train_view.render, "practice": train_view.practice, "learned": train_view.learned, "learn": quick_view.render}[page](con)
    con.close()
    st.stop()

st.title("记录和依据")
st.caption("需要逐条核对或修改时才用。平时从首页进就够了。")
view = st.radio("页面", ["整理记录", "倒推关键一步", "试判与批准"], horizontal=True, label_visibility="collapsed", key="view")
if view != "整理记录":
    (trace_view if view == "倒推关键一步" else approve_view).render(con)
    con.close()
    st.stop()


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
    shown = [{**{k: v for k, v in r.items() if not k.startswith("_")}, "事件": f"新事件 {r['事件']}"} for r in rows]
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

def review_facts(event, out, seconds):
    """模型结果做成可勾选、可修改的表。引用对不上原文的不能采用。"""
    items = [{**f, "found_by": "AI 提取", "note": "" if f["quote_ok"] else "原文里找不到这句，不能采用"} for f in out["facts"]]
    for f in items:
        f["note"] = f["note"] or "；".join(w.split("：", 1)[1] for w in out["warnings"] if f["quote"] and f"“{f['quote']}”" in w)
    items += [{**m, "quote_ok": True, "found_by": "程序补列", "note": "AI 漏了，请核对"} for m in out["missed"]]
    st.subheader("提取到的动作")
    for u in out["unclear"]:
        st.warning(f"{u['source']}：“{u['quote']}”只说明登记过，员工做了什么还不知道。请在下面补充。")
    picked = []
    if items:
        st.caption("请主管核对：勾选要采用的，状态和动作可以直接改。")
        base = [{"采用": f["quote_ok"] and f["found_by"] == "AI 提取", "状态": f["state"], "动作": f["action"],
                 "原文引用": f["quote"], "请核对": f["note"], "片段": f["source"]} for f in items]
        edited = st.data_editor(base, key=f"facts_{event}_{out['run']}", hide_index=True, width="stretch",
                                disabled=["原文引用", "请核对", "片段"],
                                column_order=["采用", "状态", "动作", *(["请核对"] if any(f["note"] for f in items) else []), "原文引用", "片段"], column_config={
            "采用": st.column_config.CheckboxColumn(width=60),
            "状态": st.column_config.SelectboxColumn(options=store.STATES, required=True, width=95),
            "动作": st.column_config.TextColumn(required=True, width=170), "原文引用": st.column_config.TextColumn(width=170),
            "请核对": st.column_config.TextColumn(width=170)})
        picked = [{**f, "action": e["动作"] or "", "state": e["状态"], "model_action": f["action"], "model_state": f["state"]}
                  for f, e in zip(items, edited) if e["采用"]]
    else:
        st.info("没有找到可引用的动作。")
    if out["corrected"]:
        with st.expander(f"程序改正了 AI 的 {len(out['corrected'])} 处判断"):
            for c in out["corrected"]:
                st.text(c)
    st.caption(f"用时 {seconds} 秒 · {model.MODEL} · 本机")
    if items and st.button(f"确认采用 {len(picked)} 条", type="primary", disabled=not picked):
        try:
            store.confirm(con, event, picked)
        except ValueError as e:
            st.error(f"没有保存：{e}")
        else:
            del st.session_state.runs[event]
            st.session_state.note = f"{event} 已确认 {len(picked)} 条动作"
            st.rerun()


def show_confirmed(event):
    facts, stale = store.facts(con, event)
    if not facts:
        return
    st.subheader("主管已确认的动作")
    if stale:
        st.warning("确认之后材料有改动，这些结论可能不成立。请重新提取并确认。")
    for f in facts:
        with st.container(border=True):
            st.markdown(f"**{STATE_LABEL[f['state']]}**")
            st.text(f["action"])
            changed = f["found_by"] == "AI 提取" and (f["action"], f["state"]) != (f["model_action"], f["model_state"])
            st.caption(f"{f['id']} · {f['source']}：“{f['quote']}” · {f['found_by']}{'，主管改过' if changed else ''}")


def supplement_panel(event, ask):
    """先让主管自由回答，想不起来再看可能的措施。补充和原始证据分开放。"""
    done = store.supplements(con, event)
    if not (ask or done):
        return
    st.subheader("主管补充")
    for s in done:
        with st.container(border=True):
            st.text(s["text"] if s["basis"] != "不清楚" else "主管也不清楚，缺口保留")
            st.caption({"仅为建议": "只是建议，不代表员工做过", "不清楚": "暂存，不能用来归纳规则"}.get(s["basis"], f"依据：{s['basis']}") + " · 不算原始证据")
            if st.button("撤回", key=f"undo_{s['id']}"):
                store.withdraw(con, s["id"])
                st.rerun()
    if not ask:
        return
    st.markdown("**想请你补一句**")
    st.text(ask)
    turn = f"{event}_{len(done)}"
    answer = st.text_area("你的回答", key=f"answer_{turn}", placeholder="写你知道的具体做法。不知道就空着，下面选“不清楚”")
    options = st.session_state.setdefault("options", {})
    chosen = []
    if turn not in options and st.button("想不起来？查看可能措施", key=f"hint_{turn}"):
        try:
            with st.spinner("本机模型分析中…"):
                options[turn] = model.suggest(store.segments(con, event))[0]
            st.rerun()
        except model.ModelUnavailable as e:
            st.error(str(e))
    if turn in options:
        st.caption("以下是 AI 猜的，不是证据。做过的才勾选，文字可以改。没勾选不等于没做。")
        table = st.data_editor([{"做过": False, "措施": o} for o in options[turn]], key=f"options_{turn}", hide_index=True, width="stretch")
        chosen = [r["措施"] for r in table if r["做过"]]
    basis = st.selectbox("你是怎么知道的", store.BASES, index=None, placeholder="请选择", key=f"basis_{turn}")
    if st.button("提交补充", key=f"submit_{turn}"):
        try:
            store.supplement(con, event, ask, [answer, *chosen], basis)
        except ValueError as e:
            st.error(str(e))
        else:
            st.session_state.note = "已记下，缺口保留" if basis == "不清楚" else "补充已保存，和原始证据分开存放"
            st.rerun()


runs = st.session_state.setdefault("runs", {})
left, right = st.columns([2, 3], gap="large")
with left:
    events = store.event_ids(con)
    titles = {}
    for e in events:
        rs = store.rows(con, e)
        titles[e] = f"{e} · {len(rs)} 段 · {'、'.join(dict.fromkeys(r['channel'] for r in rs))}"
    event = st.selectbox("选一件事", events, format_func=lambda e: titles.get(e, e), key="event")
    go = st.button("提取动作", type="primary")
    originals = st.container()

segs, mark_now = store.segments(con, event), store.fingerprint(con, event)
if go:
    with right, st.spinner("本机模型分析中…"):
        try:
            got, timing = model.extract(segs)
            st.session_state.count = st.session_state.get("count", 0) + 1
            runs[event] = {**got, "run": st.session_state.count, "秒": timing["秒"], "材料": mark_now}
        except model.ModelUnavailable as e:
            st.error(str(e))
if event in runs and runs[event]["材料"] != mark_now:  # 材料变了，旧结果作废
    del runs[event]
out = runs.get(event)
confirmed, _ = store.facts(con, event)

with originals:
    shown = out["facts"] if out else confirmed
    for r in store.rows(con, event):
        quotes = [f["quote"] for f in shown if f.get("quote_ok", True) and f["source"] == r["id"]]
        with st.container(border=True):
            st.markdown(f"**{html.escape(r['role'])}**　{mark(r['text'], quotes)}", unsafe_allow_html=True)
            if r["result"]:
                st.write("结果：", r["result"])
            st.caption(f"{r['id']} · {r['channel']} · {r['origin']} · 出处：{r['source'].split('｜')[0]}")

with right:
    if out:
        review_facts(event, out, out["秒"])
    else:
        show_confirmed(event)
    # 问题由材料决定：没跑过模型时，程序也能指出“只写了已处理”这类缺口
    gap = [{"source": s["id"], "quote": c} for s in segs if logic.who(s) != "客户" for c in logic.vague(s["text"])]
    ask = out["question"] if out else logic.question(confirmed, gap, None) if confirmed or gap else None
    supplement_panel(event, ask)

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
