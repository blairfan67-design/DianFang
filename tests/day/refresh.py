"""用四份模拟录音已有的文字，补上判断依据和考题。转写和归类不变。本机模型真实跑出，不手改。"""
import json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import day_audio as A
for p in sorted((ROOT / "data/samples").glob("模拟全天_*.json")):
    if sys.argv[1:] and sys.argv[1] not in p.name: continue
    d = json.loads(p.read_text())
    for m in d["moments"]:
        got = A.deepen(m["kind"], [r for r in d["lines"] if m["first"] <= r["id"] <= m["last"]], m["scene"], m["action"]) if m["state"] == "做了" else ("",) * 4
        m.update(zip(("cue", "why", "proof", "ask"), got))
        if got[3]: print(d["shop"], m["kind"], "｜", got[0], "｜", got[2], "\n  ", "\n   ".join(json.loads(got[3])["hire"]))
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1))
