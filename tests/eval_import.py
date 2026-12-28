"""用真模型测自动整理。答案在运行前写好，见 data/expected_import.json。"""
import json, pathlib, sys, time
R = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R))
import ingest as I
tot = {}
for name, want in json.load(open(R / "data/expected_import.json", encoding="utf-8")).items():
    p = R / "data" / name if name == "official.csv" else R / "data/samples" / name
    t, raw, table = time.time(), I.read(name, p.read_bytes()), "列" in want
    if table:
        cols, _ = I.guess_columns(raw); segs = I.split_table(raw, cols)
        if cols != want["列"]: print("  列判断错", cols)
        tot.setdefault("列", []).extend(cols[k] == v for k, v in want["列"].items())
    else: segs = I.split_lines(raw["lines"])
    rows = I.draft(name, segs, I.label(segs)[0], table)
    print(f"{name}：{len(rows)} 段，{time.time() - t:.1f} 秒")
    for k in ("事件", "说话人", "用途"):
        for r, w in zip(rows, want[k], strict=True):
            if w is None: continue
            tot.setdefault(k, []).append(r[k] == w)
            if r[k] != w: print(f"  {k} 应为 {w}，得到 {r[k]}：{r['原文']}｜{r['请核对']}")
for k, v in tot.items(): print(k, f"{sum(v)}/{len(v)}")
