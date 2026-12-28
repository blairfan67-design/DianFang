"""只测判断：把 64 段对话的文字直接交给本机 AI。用法：python tests/stores/judge.py 输出.json"""
import concurrent.futures, json, pathlib, re, sys, time
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[2]), str(pathlib.Path(__file__).resolve().parent)]
import day_audio as A
from scenes import GAP, NEW, SCENES, digest
import scenes_final
if "第二批" in sys.argv:
    SCENES = scenes_final.SCENES
if "旧规则" in sys.argv:
    NEW = {}


def one(job):
    shop, (i, kind, state, need, talk) = job
    kind = NEW.get(i, kind)
    rows, n = [], 0
    for who, t in talk:
        for p in re.split(r"(?<=[。？！；])", t):
            if p.strip():
                n += 1
                rows.append({"id": n, "at": n, "text": p})
    t0 = time.time()
    got, st, line = A.sort(rows)
    st = A.settle(st, next(r["text"] for r in rows if r["id"] == line), rows)
    kept = got != "其他" and st == "做了"
    act = A.write(rows) if kept else ("", "", "", "")
    return dict(店=shop, 号=i, 应=kind, 应情况=state, 得=got, 得情况=st, 留下=kept, 做法=act[1], 提醒=act[3], 步骤命中=[bool(re.search("|".join(g), act[1])) for g in need], 秒=round(time.time() - t0, 2))


def score(rows):
    std = [r for r in rows if r["应情况"] == "做了" and r["应"] != GAP]
    bad = [r for r in rows if r["应情况"] == "不该学"]
    gap = [r for r in rows if r["应"] == GAP]
    hit = [r for r in std if r["留下"]]
    right = [r for r in hit if r["得"] == r["应"]]
    steps = [h for r in right for h in r["步骤命中"]]
    print(f"该学的 {len(std)}：挑出 {len(hit)}，类别也对 {len(right)}")
    print(f"不该学的 {len(bad)}：误挑 {sum(r['留下'] for r in bad)}")
    print(f"六类装不下的 {len(gap)}：被硬塞进别的类 {sum(r['留下'] for r in gap)}，没留下 {sum(not r['留下'] for r in gap)}")
    print(f"做法要点写到 {sum(steps)}/{len(steps)}；没整理好留空 {sum(not r['做法'] for r in hit)}；加了原文没有的数字 {sum('数字' in r['提醒'] for r in hit)}")


if __name__ == "__main__":
    t0 = time.time()
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(one, [(s, x) for s, v in SCENES.items() for x in v]))
    pathlib.Path(sys.argv[1]).write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    print(digest(), f"{time.time() - t0:.0f} 秒")
    for s in SCENES:
        print("——", s); score([r for r in rows if r["店"] == s])
    print("—— 合计"); score(rows)
    for r in rows:
        ok = (r["留下"] and r["得"] == r["应"]) if r["应情况"] == "做了" and r["应"] != GAP else not r["留下"]
        print("✓" if ok else "✗", r["号"], r["应"] or "不该学", "→", r["得"], r["得情况"], r["做法"], r["提醒"])
