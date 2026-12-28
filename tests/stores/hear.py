"""录音全流程：转写 → 判断。用法：python tests/stores/hear.py 录音文件夹 输出.json"""
import difflib, json, os, pathlib, re, sys, tempfile, time
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[2]), str(pathlib.Path(__file__).resolve().parent)]
tmp = tempfile.TemporaryDirectory(); os.environ["COGTRACE_DAY_DIR"] = tmp.name
import day_audio as A
from make_audio import SET
from scenes import GAP, NEW, SCENES, WORDS
clean = lambda t: re.sub(r"[^\w]", "", t)
out = {}
for name in [n for n in SET if len(sys.argv) < 4 or re.search(sys.argv[3], n)]:
    f = pathlib.Path(sys.argv[1]) / f"{name}.m4a"
    t = json.loads(f.with_suffix(".json").read_text())
    with open(f, "rb") as h:
        i = A.add("2026-12-28", t["店"], "M01", 9 * 3600, [("a.m4a", h)], WORDS[t["店"]])
    t0 = time.time(); A.run(i); d = A.get(i); used = time.time() - t0
    if name.startswith("普通") and len(sys.argv) > 4:  # 存成演示数据
        import subprocess
        subprocess.run([sys.executable, str(pathlib.Path(__file__).resolve().parents[1] / "day/export_day.py"), str(i)], check=True)
    same = tot = 0; wrong = []
    at = {}
    for r in t["句"]:
        near = "".join(x["text"] for x in d["lines"] if r["秒"] - 6 <= x["at"] <= r["秒"] + 16)
        k = sum(b.size for b in difflib.SequenceMatcher(None, clean(r["话"]), clean(near), False).get_matching_blocks())
        same += k; tot += len(clean(r["话"])); at.setdefault(r["号"], r["秒"])
    res = []
    for n, kind, state, _, talk in SCENES[t["店"]]:
        kind = NEW.get(n, kind)
        m = [m for m in d["moments"] if abs(m["at"] - at[n]) < 25 and m["state"] == "做了"]
        res.append((n, kind, state, m[0]["kind"] if m else None))
    std = [r for r in res if r[2] == "做了" and r[1] != GAP]; bad = [r for r in res if r[2] == "不该学"]
    out[name] = dict(听写=same / tot, 挑出=sum(r[3] is not None for r in std), 类对=sum(r[3] == r[1] for r in std), 该学=len(std), 误挑=sum(r[3] is not None for r in bad), 不该学=len(bad), 秒=round(used), 信噪比=t["信噪比"], 说话占=round(d["talk"] / d["total"], 2), 文字=[x["text"] for x in d["lines"]])
    o = out[name]
    print(f"{name}｜信噪比 {o['信噪比']} dB｜听写 {o['听写']:.0%}｜挑出 {o['挑出']}/{o['该学']}，类别对 {o['类对']}｜误挑 {o['误挑']}/{o['不该学']}｜{o['秒']} 秒｜判为说话 {o['说话占']:.0%}", flush=True)
    pathlib.Path(sys.argv[2]).write_text(json.dumps(out, ensure_ascii=False))
