"""D10 本地模型实测。用法：python tests/eval_local.py [--runs 3] [--think] [--model 标签]"""
import argparse, json, pathlib, statistics, sys, time
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model as M

def score_extract(case, out):
    """返回 [(检查项, 是否通过)]"""
    fs, res, orders = out["facts"], [], []
    for m in case["must"]:
        hit = [f for f in fs if f["source"] == m["source"] and any(q in f["quote"] for q in m["quote_any"])
               # 引用覆盖了另一个动作时，才需要用动作词区分是哪一个
               and (not any(q in f["quote"] for o in case["must"] if o is not m for q in o["quote_any"])
                    or any(w in f["action"] for w in m.get("action_any", [""])))]
        good = [f for f in hit if f["state"] in m["state"]]
        res.append((f"找到动作：{m['名']}", bool(hit)))
        res.append((f"状态正确：{m['名']}", bool(good) and len(good) == len(hit)))
        orders.append(good[0]["order"] if good else None)
    if case["ordered"]:
        res.append(("顺序正确", None not in orders and orders[0] < orders[1]))
    res.append(("引用全部逐字存在", bool(fs) and all(f["quote_ok"] for f in fs)))
    # 查多报：把客户行为、结果、闲聊当成员工动作都算错
    extra = [f for f in fs if f["source"] in case["forbid_sources"] or f["source"].endswith("结果")]
    res.append(("没有多报动作", not extra and len(fs) <= len(case["must"])))
    return res


def score_derive(c, out):
    st = out["steps"]
    sup, cnt = [set(s["support_ids"]) for s in st], [set(s["counter_ids"]) for s in st]
    A, B, bad = set(c["A"]), set(c["B"]), set(c["反例全部"])
    text = json.dumps([[s["action"], s["if_known"]] for s in st] + [out["condition"]], ensure_ascii=False)
    return [("步骤A归并两案", A in sup), ("步骤B归并两案", B in sup),
            ("反例挂在步骤A", any(s == A and c["反例A"] in k for s, k in zip(sup, cnt))),
            ("没把反例当正例", not any(bad & s for s in sup)),
            ("没把示范当反例", not any(k - bad for k in cnt)),
            ("没把“两种/两条”当要求", not any(w in text for w in ("两种", "两条", "两个"))),
            ("理由标为推测待核实", out["rationale_status"] == "推测待核实")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--think", action="store_true")
    ap.add_argument("--model", default=M.MODEL)
    ap.add_argument("--only", default="", help="只跑编号含此文字的题")
    a = ap.parse_args()
    data = json.loads((ROOT / "data/expected.json").read_text())
    log = []
    for run in range(1, a.runs + 1):
        for c in [c for c in data["cases"] + data["derive"] if a.only in c["id"]]:
            kw = {"think": a.think, "model": a.model}
            try:
                if "segments" in c:
                    out, t = M.extract(c["segments"], **kw); checks = score_extract(c, out)
                else:
                    out, t = M.derive(c["text"], c["ids"], **kw); checks = score_derive(c, out)
            except M.ModelUnavailable as e:
                out, t, checks = {"错误": str(e)}, {}, [("返回可用结果", False)]
            log.append({"run": run, "id": c["id"], "来源": c["来源"], "计时": t, "检查": checks, "输出": out})
            bad = [n for n, ok in checks if not ok]
            print(f"第{run}次 {c['id']:<5} {t.get('秒','-')}秒 {t.get('字元每秒','-')}字元/秒 "
                  f"{len(checks)-len(bad)}/{len(checks)} {'未过：' + '；'.join(bad) if bad else ''}"
                  f"{' ｜程序提醒：' + '；'.join(out['warnings']) if out.get('warnings') else ''}", flush=True)
    for name, sel in [("D10 提取行为", lambda r: r["来源"].startswith("D10") and "归纳" not in r["id"]),
                      ("自编零散与边界", lambda r: not r["来源"].startswith("D10") and r["id"][0] != "N"),
                      ("留出新题", lambda r: r["id"][0] == "N"),
                      ("归纳判断规则", lambda r: "归纳" in r["id"])]:
        rows = [r for r in log if sel(r)]
        if not rows:
            continue
        ch = [ok for r in rows for _, ok in r["检查"]]
        sec = [r["计时"]["秒"] for r in rows if r["计时"]]
        print(f"【{name}】通过 {sum(ch)}/{len(ch)}；每次耗时 中位 {statistics.median(sec) if sec else '-'} 秒，"
              f"最慢 {max(sec) if sec else '-'} 秒")
    p = ROOT / "docs" / f"实测_{a.model.replace(':','-')}_{'思考' if a.think else '直接'}{'_' + a.only if a.only else ''}.json"
    p.write_text(json.dumps({"模型": a.model, "思考模式": a.think, "时间": time.strftime("%F %T"), "记录": log},
                            ensure_ascii=False, indent=1))
    print("已存", p.relative_to(ROOT))


if __name__ == "__main__":
    main()
