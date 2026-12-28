"""把全天录音的处理结果和事先写好的答案对照。用法：COGTRACE_DAY_DIR=… python tests/day/score_day.py 天数编号 答案.json"""
import difflib
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import day_audio as A
from make_day import DAYS

d = A.get(int(sys.argv[1]))
truth = json.loads(pathlib.Path(sys.argv[2]).read_text())
clean = lambda t: re.sub(r"[^\w]", "", t)
want, got = clean("".join(r["话"] for r in truth)), clean("".join(r["text"] for r in d["lines"]))
same = heard = 0
for r in truth:
    near = clean("".join(x["text"] for x in d["lines"] if r["秒"] - 8 <= x["at"] <= r["秒"] + 14))
    k = sum(b.size for b in difflib.SequenceMatcher(None, clean(r["话"]), near, False).get_matching_blocks())
    same += k
    heard += k >= .6 * len(clean(r["话"]))
print(f"{d['state']} {d['note']} | 录音 {d['total']/3600:.1f} 小时，判为说话 {d['talk']/60:.0f} 分钟，用时 {d['spent']/60:.1f} 分钟")
print(f"转写：{len(truth)} 句里听到 {heard} 句；字对上 {same}/{len(want)} = {same/len(want):.0%}；多出来的字约 {max(0, len(got)-len(want))}")
hours, hit = d["total"], 0
used = set()
day = DAYS[d["shop"]]
for at, kind, talk in day:
    m = next((m for m in d["moments"] if abs(m["at"] - at * hours) < 45), None)
    if m:
        used.add(m["id"])
    ok = bool(m) and m["kind"] == kind and m["state"] == "做了" if kind else (not m or m["state"] != "做了")
    hit += ok
    print("✓" if ok else "✗", A.clock(d, at * hours), kind or "不该学", "→", (m["kind"], m["state"], m["action"], m["note"]) if m else "没有挑出")
extra = [m for m in d["moments"] if m["id"] not in used]
print(f"关键时刻 {hit}/{len(day)}；从闲聊里误挑 {sum(m['state'] == '做了' for m in extra)} 段")
text = {x["id"]: x["text"] for x in d["lines"]}
for m in extra[:12]:
    print("  误挑", A.clock(d, m["at"]), m["kind"], m["state"], text[m["line"]])
