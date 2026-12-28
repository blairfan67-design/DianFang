"""用真模型测试判。答案在运行前写好；“留出”没有参与调试。"""
import json, pathlib, sys, time
R = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R))
import insight as I
for part, cs in json.load(open(R / "data/trials.json", encoding="utf-8")).items():
    ok = n = 0; t = time.time()
    for c in cs:
        got = I.trial(list(c["应为"]), [{"id": "新-1", "role": "记录", "text": c["text"]}])
        for k, w in c["应为"].items():
            n += 1; ok += got[k][0] == w
            if got[k][0] != w: print(f"   {c['text']} {k} 应为 {w}，得到 {got[k]}")
    print(f"{part} {ok}/{n}，共 {time.time() - t:.1f} 秒")
