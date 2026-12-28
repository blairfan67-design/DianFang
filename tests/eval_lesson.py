"""用真模型读新人的回答。答案在运行前写好；“留出”没有参与调试。"""
import json, pathlib, sys
R = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R))
import lesson as L
for part, cs in json.load(open(R / "data/lesson_samples.json", encoding="utf-8")).items():
    ok = n = flags = silent = hint = hints = 0; secs = []
    for c in cs:
        got, s = L.read(c["步"], c["话"]); secs.append(s)
        for (p, g), w in zip(L.judge(c["话"], got, L.POINTS).items(), c["应为"]):
            n += 1; good = g["verdict"] == w; ok += good; flags += not g["sure"]; silent += not good and g["sure"]
            if not good or not g["sure"]: print(f"   {'对' if good else '错'} 第{c['步']}步「{c['话'][:16]}…」{p} 应为 {w}，得到 {g['verdict']}｜{'没有提醒' if g['sure'] else '交给人'}")
        if "提示" in c: hints += 1; hint += L.needs_hint(c["话"], got) == c["提示"]
    print(f"{part} {ok}/{n}，请人看 {flags} 处，判错又没提醒 {silent} 处；该不该提示 {hint}/{hints}；每次 {sum(secs) / len(cs):.1f} 秒")
