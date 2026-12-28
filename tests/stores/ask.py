"""用两批模拟案例出题，看题目有没有跟着案例变、有没有泄露答案。用法：python tests/stores/ask.py 输出.json"""
import concurrent.futures, json, pathlib, re, sys
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[2]), str(pathlib.Path(__file__).resolve().parent)]
import day_audio as A, retail_skills as K, scenes, scenes_final

def one(s):
    raw = "".join(t for _, t in s[4]); rows = [{"id": n, "text": p} for n, p in enumerate(re.split(r"(?<=[。？！；])", raw)) if p]
    scene, act, _, _ = A.write(rows); cue = A.cues(rows)[0]
    ask = K.questions(s[1], scene, cue, act, raw)
    return dict(号=s[0], 类=s[1], 看到=cue, 做法=act, **ask)

jobs = [s for m in (scenes, scenes_final) for v in m.SCENES.values() for s in v if s[2] == "做了" and s[1] in K.PRACTICES]
if "少量" in sys.argv: jobs = jobs[::4]
with concurrent.futures.ThreadPoolExecutor(2) as p: got = list(p.map(one, jobs))
pathlib.Path(sys.argv[1]).write_text(json.dumps(got, ensure_ascii=False, indent=1))
print("案例", len(got), "第一题说出答案", sum(K.leaks(g["hire"][0], g["做法"]) for g in got), "和旧模板一样", sum(g["hire"][0] == K.PRACTICES[g["类"]]["hire"][0] for g in got), "用通用物品名", sum(K.THING[g["类"]] in g["hire"][1] for g in got), "第一题各不相同", len({g["hire"][0] for g in got}), "第二题各不相同", len({g["hire"][1] for g in got}))
for g in got: print(g["号"], g["类"], "｜", g["看到"], "｜", g["做法"], *("\n   " + t for t in g["hire"] + g["train"]))
