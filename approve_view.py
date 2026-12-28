"""页面：用边界案例试判岗位做法，主管批准；停用证据后自动重算。"""
import json

import streamlit as st

import insight
import model
import store

NAMES = {"已批准": st.success, "已暂停，依据不足": st.error, "依据有变，需重新批准": st.warning, "草稿，待试判": st.info}


def render(con):
    st.subheader("这条做法站得住吗？")
    st.caption("先拿几句容易误判的话试一试，主管确认后再批准。批准后才能用来出面试题。")
    every = store.standards(con)
    if not every:
        st.info("还没有草稿。请先到“倒推关键一步”，把找到的做法存为草稿。")
        return
    versions = [r["version"] for r in every]
    target = st.session_state.pop("goto_version", None)
    if target in versions:
        st.session_state.approval_version = target
    v = st.selectbox("版本", versions, key="approval_version", format_func=lambda v: next(f"第 {v} 版 · {r['status']}" for r in every if r["version"] == v))
    r = next(x for x in every if x["version"] == v)
    NAMES[r["status"]](r["status"] + (f" · 批准人 {r['approved_by']} · {r['approved_at'][5:16]}" if r["status"] == store.OK else ""))
    evidence(con, r)
    if r["status"] == store.OK:
        st.text(f"不用做的情况：{r['not_needed']}\n不能答应的情况：{r['no_promise']}")
        with st.expander("批准时的试判记录"):
            st.dataframe(r["trials"], hide_index=True, width="stretch")
        return
    trials = try_out(r)
    approval(con, r, trials)


def evidence(con, r):
    off, segs = store.disabled(con), {s["id"]: s for s in store.rows(con)}
    st.markdown("**依据**")
    for s, alive in zip(r["steps"], r["live"]):
        with st.container(border=True):
            ids = [e for e in alive["support"]]
            made = sum(all(segs[x["source"]]["origin"] == "官方模拟" for x in alive["support"][e]) for e in ids)
            st.text(f"{s['kind']}：{s['action']}\n理由：{s['reason']}（{r['reason_origin']}）")
            line = f"有效支持 {len(ids)} 件（官方模拟 {made} 件，其他 {len(ids) - made} 件）；有效反例 {len(alive['counter'])} 件"
            (st.caption if len(ids) >= 2 else st.error)(line + ("" if len(ids) >= 2 else "。至少要 2 件，这一版暂停使用"))
            for side, tag in (("support", "支持"), ("counter", "反例")):
                for e, xs in s[side].items():
                    for x in xs:
                        a, b = st.columns([5, 1], vertical_alignment="center")
                        ok = x in alive[side].get(e, [])
                        a.text(f"{tag}　“{x['quote']}”　{x['source']}{'' if ok else '　（已停用或已失效）'}")
                        gone = x["source"] in off
                        if b.button("恢复" if gone else "停用", key=f"off_{r['version']}_{s['kind']}_{side}_{x['source']}_{x['quote']}", help="同一段原文支持的其他步骤也会一起变化"):
                            store.set_disabled(con, x["source"], not gone)
                            st.rerun()


def try_out(r):
    st.markdown("**试判**")
    kinds = [s["kind"] for s in r["steps"]]
    ss = st.session_state.setdefault("trials", {}).setdefault((r["version"], r["approved_at"]), {"自己写的": []})
    preset = json.loads((store.ROOT / "data/trials.json").read_text(encoding="utf-8"))["边界"]
    own = st.text_input("再加一句你想试的（没用来总结做法的新话）", key=f"own_{r['version']}_{len(ss['自己写的'])}")
    if st.button("加入试判", disabled=not own.strip()):
        ss["自己写的"].append({"text": own.strip(), "说明": "主管自己写的", "应为": {}})
        st.rerun()
    cases = preset + ss["自己写的"]
    if st.button("开始试判" if "结果" not in ss else "重新试判"):
        ss["结果"] = {}
    if "结果" not in ss:
        return []
    bar = st.empty()
    try:
        for n, c in enumerate(cases):
            if c["text"] not in ss["结果"]:
                bar.progress(n / len(cases), f"AI 正在试判第 {n + 1} 句…")
                ss["结果"][c["text"]] = insight.trial(kinds, [{"id": "新-1", "role": "记录", "text": c["text"]}])
    except model.ModelUnavailable as e:
        st.error(f"{e}。已完成的保留，恢复后点“重新试判”。")
        return []
    finally:
        bar.empty()
    st.caption("“看不出”不等于没做。AI 判错的，直接把“主管判断”改过来，改动会留下记录。")
    base = []
    for c in cases:
        for k in kinds:
            got, why = ss["结果"][c["text"]][k]
            want = c["应为"].get(k)
            base.append({"材料": c["text"], "步骤": k, "AI 判断": got, "预先定的答案": want or "没有", "主管判断": want or None, "AI 依据": why, "说明": c["说明"]})
    wrong = sum(b["预先定的答案"] not in ("没有", b["AI 判断"]) for b in base)
    (st.warning if wrong else st.success)(f"有 {wrong} 处和预先定的答案不同，请核对" if wrong else "AI 判断和预先定的答案全部一致")
    got = st.data_editor(base, key=f"trial_{r['version']}_{r['approved_at']}_{len(cases)}", hide_index=True, width="stretch",
                         disabled=["材料", "步骤", "AI 判断", "预先定的答案", "AI 依据", "说明"],
                         column_config={"主管判断": st.column_config.SelectboxColumn(options=insight.VERDICTS, required=True)})
    return got


def approval(con, r, trials):
    st.markdown("**批准**")
    again = bool(r["approved_at"])
    key = f"{r['version']}_{r['approved_at']}"
    if again:
        st.text(f"不用做的情况：{r['not_needed']}\n不能答应的情况：{r['no_promise']}")
        st.caption("内容已经固定。要改内容，请在“倒推关键一步”另存一版。")
        known = limit = ""
    else:
        known = st.text_input("什么情况下不用做这一步", r["not_needed"] or "", key=f"known_{key}", placeholder="由主管填写")
        limit = st.text_input("什么情况下不能答应客户", r["no_promise"] or "", key=f"limit_{key}", placeholder="由主管填写")
    who = st.text_input("批准人代号", key=f"who_{key}", placeholder="用代号，不写真实姓名")
    if not trials:
        st.caption("完成试判后才能批准。")
    if st.button("重新批准" if again else "批准这一版", type="primary", disabled=not trials or not r["enough"]):
        try:
            store.approve(con, r["version"], who, known, limit, trials)
        except ValueError as e:
            st.error(f"没有批准：{e}")
        else:
            st.session_state.note = f"第 {r['version']} 版已批准，可以用来出面试题"
            st.rerun()
