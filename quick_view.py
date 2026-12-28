"""总结经验：拖进来 → 看一页结论 → 点一次批准。能自动的都自动，拿不准的才问，最多三个问题。"""
import hashlib
import html
import json
import time

import streamlit as st

import asr
import ingest
import insight
import model
import role_scope
import store
import trace_view

MAX_ASK = 3
KNOWN = "客户已经说清楚的，不再重复问"
LIMIT = "还没核实能不能做到之前，不答应客户"


def reset():
    for k in ("q", "q_drop_n"):
        st.session_state[k] = {} if k == "q" else st.session_state.get(k, 0) + 1


def render(con):
    q = st.session_state.setdefault("q", {})
    st.title("哪一步做对了？")
    if "events" not in q:
        if "heard" in q:
            check_heard(con, q)
            return
        if "rows" not in q:
            st.caption("把工作记录拖进来，剩下的交给 AI。Excel、CSV、Word、TXT、录音都可以。")
            take_files(con, q)
            return
        if not ask_people(con, q):
            return
    if ask_outcomes(con, q):
        conclude(con, q)


def take_files(con, q):
    n = st.session_state.get("q_drop_n", 0)
    files = st.file_uploader("工作记录", type=ingest.TYPES + asr.TYPES, accept_multiple_files=True, label_visibility="collapsed", key=f"quick_{n}")
    st.caption("只在这台电脑上处理。请先去掉客户姓名和电话。")
    voice = st.audio_input("懒得写？直接说一段，五分钟以内", key=f"voice_{n}") if not asr.missing() else None
    if not asr.missing():
        st.caption("录到别人说话，要先征得同意。录音用完就删，只留文字。")
    if not files and not voice:
        if st.button("没有文件？先用示例看看"):
            q["events"], q["note"], q["asked"] = ["E01", "E02", "E03"], ["用的是官方模拟记录，不是真实案例"], 0
            st.rerun()
        return
    box, parts, notes = st.empty(), [], []
    todo = [(f.name, f) for f in files] + ([(f"录音 {time.strftime('%m-%d %H:%M')}.wav", voice)] if voice else [])
    for name, f in todo:
        box.progress(0.1, f"正在{'听' if is_audio(name) else '读'} {name}…")
        try:
            if is_audio(name):
                wav, segs = asr.listen(f.getvalue(), store.db_path().parent)
                parts.append({"name": name, "wav": wav, "segs": segs})
                continue
            raw = ingest.read(name, f.getvalue())
        except (ingest.Unreadable, asr.Unheard) as e:
            notes.append(f"{name} 没有读取：{e}")
            continue
        if raw.get("note"):
            notes.append(raw["note"])
        table = "header" in raw
        try:
            if table:
                cols, _ = ingest.guess_columns(raw)
                notes.append(f"{name}：把“{cols['原文']}”当作经过，" + (f"“{cols['结果']}”当作结果" if cols["结果"] != ingest.NONE else "没找到写结果的列"))
        except model.ModelUnavailable as e:
            box.empty()
            st.error(f"{e}。文件没有保存。")
            return
        parts.append({"name": name, "table": table, "segs": ingest.split_table(raw, cols) if table else ingest.split_lines(raw["lines"])})
    box.empty()
    if any("wav" in p for p in parts):  # 听出来的字要先核对，才能当证据
        q.update(heard=parts, note=notes)
        st.rerun()
    if arrange(con, q, parts, notes):
        st.rerun()


def is_audio(name):
    return name.rsplit(".", 1)[-1].lower() in asr.TYPES


def check_heard(con, q):
    """录音转出来的字，回听一遍再用。否定、时间、承诺听错一个字，意思就反了，所以每句都标出来。"""
    st.subheader("听对了吗？")
    st.caption("标黄的几类词听错一个字，意思就变了，重点听。不对就直接改。")
    parts = []
    for k, p in enumerate(q["heard"]):
        if "wav" not in p:
            parts.append(p)
            continue
        st.markdown(f"**{html.escape(p['name'])}**")
        st.audio(p["wav"], format="audio/wav")
        talk = st.radio("这段录音是", ["一个人在讲经过", "几个人的对话"], horizontal=True, key=f"talk_{k}", label_visibility="collapsed") != "一个人在讲经过"
        segs = []
        for n, s in enumerate(p["segs"]):
            why = asr.risky(s["text"])
            a, b, c = st.columns([1.1, 5, 1.4] if talk else [1.1, 6.4, .01], vertical_alignment="center")
            at = f"{asr.clock(s['start'])}–{asr.clock(s['end'])}"
            a.markdown(f"<small>{at}{f'<br><mark>{chr(12289).join(why)}</mark>' if why else ''}</small>", unsafe_allow_html=True)
            text = b.text_area(f"第 {n + 1} 句", s["text"], key=f"heard_{k}_{n}", height="content", label_visibility="collapsed")
            who = c.selectbox("谁说的", ["员工", "客户", "主管"], index=None, placeholder="谁说的", key=f"who_{k}_{n}", label_visibility="collapsed") if talk else ""
            if text.strip():
                segs.append({"line": n + 1, "at": at, "speaker": who, "text": text.strip(), "result": "", "group": "", "heard": s["text"]})
        parts.append({"name": p["name"] if "录音" in p["name"] else f"录音 {p['name']}", "table": False, "segs": segs})
    a, b = st.columns([1, 3])
    if a.button("听过了，继续", type="primary"):
        if any(s["speaker"] is None for p in parts for s in p["segs"]):
            st.error("还有几句没选是谁说的")
        elif arrange(con, q, parts, q["note"]):
            del q["heard"]
            st.rerun()
    if b.button("不用这段录音", type="tertiary"):
        reset()
        st.rerun()


def arrange(con, q, parts, notes):
    """把各份材料理成草稿行。成功返回 True。"""
    box, rows, base, notes = st.empty(), [], 0, list(notes)
    try:
        for p in parts:
            name, segs, room = p["name"], p["segs"], ingest.MAX_SEGMENTS - len(rows)
            if len(segs) > room:
                notes.append(f"{name} 太长，只用了前 {room} 段，还有 {len(segs) - room} 段没有用")
                segs = segs[:room]
            if not segs:
                continue
            labels, _ = ingest.label(segs, lambda n: box.progress(0.2 + 0.7 * n / len(segs), f"AI 正在看 {name}…"))
            part = ingest.draft(name, segs, labels, p["table"])
            for r in part:
                r["事件"] += base
            base = max(r["事件"] for r in part)
            rows += part
    except model.ModelUnavailable as e:
        box.empty()
        st.error(f"{e}。文件没有保存。")
        return False
    box.empty()
    if not rows:
        for n in notes or ["没有可用的内容"]:
            st.error(n)
        return False
    q.update(rows=rows, note=notes, asked=0)
    return True


def ask_people(con, q):
    """名字对应的身份只问一次，AI 先勾好，对的话点一下就行。返回是否已经入库。"""
    guess = {}
    for r in q["rows"]:
        if r["_说话人"] and "身份是 AI 猜的" in r["请核对"]:
            guess[r["_说话人"]] = r["说话人"]
    if guess and "people" not in q:
        st.subheader("哪些是自己人？")
        st.caption("AI 先猜好了，不对就点一下改掉。没选的当作客户。")
        mine = st.pills("自己人", list(guess), selection_mode="multi", default=[n for n, r in guess.items() if r in ("员工", "主管")], label_visibility="collapsed")
        if st.button("对，继续", type="primary"):
            q["people"], q["asked"] = mine, q["asked"] + 1
            st.rerun()
        return False
    for r in q["rows"]:
        if r["_说话人"] in guess:
            r["说话人"] = (guess[r["_说话人"]] if guess[r["_说话人"]] == "主管" else "员工") if r["_说话人"] in q["people"] else "客户"
    save_batch(con, q)
    return True


def save_batch(con, q):
    """只用这次的材料。重复上传按出处和原文核对，不用一句相同的话关联旧工单。"""
    old, batch, known = {}, {}, set()
    for r in store.rows(con):
        known.add(r["source"])
        if r["event_id"]:
            old.setdefault(r["event_id"], []).append((r["source"], r["text"], r["result"] or ""))
    for r in q["rows"]:
        batch.setdefault(r["事件"], []).append(r)

    new, reused, skipped = [], [], 0
    seen = {tuple(x[1] for x in event) for event in old.values()}
    for num, group in batch.items():
        items = []
        for r in group:
            if r["用途"] != "案例":
                continue
            text = r["原文"].strip()
            key = f"{r['出处'].strip()}｜{r['渠道']}｜{r['说话人']}：{text}"
            items.append((key, text, (r["结果"] or "").strip()))
        same = next((e for e, event in old.items() if event == items), None)
        contents = tuple(x[1] for x in items)
        if same:
            reused.append(same)
        elif items and (contents in seen or any(x[0] in known for x in items)):
            # 原件有变化、仅上传片段或整份改名，不能自动拼接或重复计算。
            skipped += 1
        else:
            new += [{**r, "事件": f"新事件 {num}"} for r in group]
            seen.add(contents)
    q["saved"] = store.add_draft(con, new)
    q["events"] = list(dict.fromkeys(reused + [e for _, e in q["saved"] if e]))
    if reused:
        q["note"].append(f"{len(reused)} 件以前存过，没有重复保存")
    if skipped:
        q["note"].append(f"{skipped} 件与原记录有重叠，未采用。请到“整理记录”核对。")


def ask_outcomes(con, q):
    """只问没写结果的事，一次一件。问满了就不再打扰，剩下的不采用。"""
    told, skipped = store.outcomes(con), q.setdefault("skipped", [])
    todo = [e for e in q["events"] if e not in told and e not in skipped and not trace_view.last_result(con, e)]
    if not todo or q["asked"] >= MAX_ASK:
        return True
    e = todo[0]
    st.subheader("这件事最后做成了吗？")
    for r in store.rows(con, e)[-4:]:
        st.text(f"{r['role']}：{r['text']}")
    for col, o in zip(st.columns(3), ("做成了", "没做成", "不知道")):
        if col.button(o, key=f"ask_{e}_{o}", width="stretch"):
            q["asked"] += 1
            if o == "不知道":
                skipped.append(e)
            else:
                store.set_outcome(con, e, o)
            st.rerun()
    return False


def conclude(con, q):
    box = st.empty()
    try:
        cases = trace_view.prepare(con, q["events"], box)
        steps = [s for s in insight.compare(cases) if s["shared"] and not s["also"]][:2]
        for n, s in enumerate(steps):
            box.progress(0.9, "AI 正在写结论…")
            trace_view.explain(s)
        tried = try_all(steps, box) if steps else []
    except model.ModelUnavailable as e:
        box.empty()
        st.error(f"{e}。材料已保存，恢复后刷新即可继续。")
        return
    box.empty()
    name = {c["id"]: c["about"] for c in cases}
    won = [c for c in cases if c["outcome"] == "做成了"]
    unused = [c for c in cases if c["outcome"] == "不清楚"]
    if not steps:
        st.subheader("还没找到共同做对的一步")
        st.write(f"有 {len(won)} 件做成的事。至少要有两件做了同一步，才敢下结论。多拖几份记录进来试试。")
    else:
        top = steps[0]
        st.subheader(f"{len(top['support'])} 件做成的事，都做了同一步：{top['kind']}")
        for e, fs in top["support"].items():
            nxt = top["after"].get(e)
            with st.container(border=True):
                said(name[e], fs[0]["quote"])
                st.caption((f"然后：{nxt['quote']} → " if nxt else "") + f"结果：{next(c['result'] for c in cases if c['id'] == e) or '你判断为做成了'}")
        for e, fs in top["counter"].items():
            with st.container(border=True):
                st.markdown("**没做成的这件，正好漏了它**")
                said(name[e], fs[0]["quote"])
                st.caption(f"结果：{next(c['result'] for c in cases if c['id'] == e) or '你判断为没做成'}")
        approve_box(con, cases, steps, tried)
    for n in q["note"]:
        st.caption(n)
    if unused:
        with st.expander(f"{len(unused)} 件结果待核实，未计入正反例", expanded=True):
            for c in unused:
                left, right = st.columns([4, 1], vertical_alignment="center")
                left.caption(f"没有采用：{c['about']}（{c['result'] or '未写结果'}，不知道最后做成没有）")
                if right.button("核对原文", key=f"missing_{c['id']}"):
                    st.session_state.update(page="detail", view="整理记录", goto=c["id"])
                    st.rerun()
    with st.expander("看依据"):
        for s in steps:
            st.markdown(f"**{s['kind']}**")
            trace_view.show_step(s, cases)
            st.caption(f"为什么可能有用（AI 推测，待核实）：{s['said']['理由']}")
        if tried:
            wrong = sum(t["预先定的答案"] not in ("没有", t["AI 判断"]) for t in tried)
            st.caption(f"批准前已用 {len({t['材料'] for t in tried})} 句容易误判的话试过，" + (f"AI 判错 {wrong} 处" if wrong else "没有判错"))
        if steps:
            st.caption("这些事有共同点，不能证明就是这一步带来了结果。")
    a, b = st.columns(2)
    if a.button("再拖一份记录", width="stretch"):
        reset()
        st.rerun()
    if q.get("saved") and b.button(f"撤销这次导入（{len(q['saved'])} 段）", width="stretch"):
        store.remove(con, [s for s, _ in q["saved"]])
        reset()
        st.session_state.note = "已撤销这次导入"
        st.rerun()


def said(about, quote):
    """这件事是什么，以及当时的原话。原话已经在里面时，只标出来，不写两遍。"""
    q = f"<mark>{html.escape(quote)}</mark>"
    st.markdown(html.escape(about).replace(html.escape(quote), q, 1) if quote in about else f"{html.escape(about)}<br>{q}", unsafe_allow_html=True)


def try_all(steps, box):
    """批准前自动试判。同一组步骤只跑一次。"""
    kinds, cache = [s["kind"] for s in steps], st.session_state.setdefault("q_trials", {})
    preset, rows = json.loads((store.ROOT / "data/trials.json").read_text(encoding="utf-8"))["边界"], []
    for n, c in enumerate(preset):
        key = (tuple(kinds), c["text"])
        if key not in cache:
            box.progress(0.92 + 0.02 * n, "正在用容易误判的话检查一遍…")
            cache[key] = insight.trial(kinds, [{"id": "新-1", "role": "记录", "text": c["text"]}])
        for k in kinds:
            want = c["应为"].get(k)
            rows.append({"材料": c["text"], "步骤": k, "AI 判断": cache[key][k][0], "预先定的答案": want or "没有",
                         "主管判断": want or "未逐条判断", "AI 依据": cache[key][k][1], "说明": "一次批准，主管没有逐条修改"})
    return rows


def approve_box(con, cases, steps, tried):
    sig = hashlib.sha256(repr([(s["kind"], sorted(s["support"])) for s in steps]).encode()).hexdigest()[:8]
    with st.container(border=True):
        st.markdown("**以后就按这个做**")
        lines = st.container()
        with st.expander("改几个字"):
            does = [st.text_input(f"第 {n} 步", s["said"]["做法"], key=f"qa_{sig}_{n}") for n, s in enumerate(steps, 1)]
            known = st.text_input("什么时候不用做", KNOWN, key=f"qk_{sig}")
            limit = st.text_input("什么时候不能答应", LIMIT, key=f"ql_{sig}")
        for n, d in enumerate(does, 1):
            lines.text(f"{n}. {d}")
        lines.text(f"不用做：{known}\n不能答应：{limit}")
        lines.caption("前面是 AI 从记录里总结的，后两条是系统建议的，批准后算你补充的。")
        last = next((r["approved_by"] for r in store.standards(con) if r["approved_by"]), "")
        who = st.text_input("你的代号", last, key=f"qw_{sig}", placeholder="例如 M1，不用写真名")
        if st.button("批准", type="primary", width="stretch"):
            if not (who.strip() and known.strip() and limit.strip() and all(d.strip() for d in does)):
                st.error("还差你的代号，或者有一格是空的")
                return
            used = {e for s in steps for d in (s["support"], s["counter"]) for e in d}
            try:
                v = store.save_standard(con, trace_view.evidence_of(steps, does, [s["said"]["理由"] for s in steps]), "推测待核实", known, limit,
                                        trace_view.unconfirmed(cases, used), {c["id"]: c["outcome"] for c in cases if c["id"] in used})
                store.approve(con, v, who, known, limit, tried)
            except ValueError as e:
                st.error(f"没有批准：{e}")
                return
            matched = role_scope.interview({"steps": steps})
            st.session_state.note = "已批准，可以开始换房实操" if matched else "已批准。换房题与本版做法不匹配，暂不开题。"
            reset()
            st.session_state.page = "hire" if matched else "home"
            st.rerun()
