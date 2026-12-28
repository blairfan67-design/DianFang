"""用真模型测倒推用到的两个判断。答案在运行前写好；“留出”没有参与调试。"""
import json, pathlib, sys
R = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R))
import insight as I
D = json.load(open(R / "data/expected_insight.json", encoding="utf-8"))
for name, fn in (("结果", I.guess_outcomes), ("类别", I.classify)):
    for part, want in D[name].items():
        got, s = fn({f"T{n}": x for n, x in enumerate(want)})
        bad = [f"{x}→{got[f'T{n}']}" for n, (x, w) in enumerate(want.items()) if got[f"T{n}"] not in (w if isinstance(w, list) else [w])]
        print(f"{name}·{part} {len(want) - len(bad)}/{len(want)}，{s} 秒", bad or "")
