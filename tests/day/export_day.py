"""把一份处理完的模拟录音存成演示数据。用法：COGTRACE_DAY_DIR=… python tests/day/export_day.py 编号"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import day_audio as A

d = A.get(int(sys.argv[1]))
assert d["state"] == "完成"
out = {k: d[k] for k in ("day", "shop", "begin", "total", "talk", "spent")}
out["说明"] = "合成声音和编的对话，结果由本机模型跑出，未修改"
out["lines"] = [{k: r[k] for k in ("id", "at", "text")} for r in d["lines"]]
out["moments"] = [{k: m[k] for k in ("at", "first", "last", "line", "kind", "state", "scene", "action", "reason", "note", "cue", "why", "proof", "ask")} for m in d["moments"]]
p = ROOT / "data/samples" / f"模拟全天_{d['shop']}.json"
p.write_text(json.dumps(out, ensure_ascii=False, indent=1))
print(p.name, len(out["lines"]), len(out["moments"]))
