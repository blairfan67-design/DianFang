"""用真模型读候选人的话并计分。答案在运行前写好；“留出”没有参与调试。"""
import json, pathlib, sys
R = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R))
import task as T
for part, cs in json.load(open(R / "data/task_samples.json", encoding="utf-8")).items():
    ok = n = flags = missed = 0; secs = []
    for c in cs:
        ans = {i: {"choice": x[0] or None, "text": x[1]} for i, x in enumerate(c["答"], 1)}; reads = {}
        for i in ans: reads[i], s = T.read_reply(i, ans[i]["text"]); secs.append(s)
        got = T.judge(ans, reads)
        for k, w in c["应为"].items():
            g = got[k]; n += 1; good = g["verdict"] in w.split("|"); ok += good; flags += bool(g["check"])
            if not good: missed += not g["check"]; print(f"   {c['名']} {k} 应为 {w}，得到 {g['verdict']}｜{g['why']}｜{g['check'] or '没有提醒'}")
    print(f"{part} {ok}/{n}，请人看 {flags} 处，判错又没提醒 {missed} 处；每人 {sum(secs) / len(cs):.1f} 秒")
