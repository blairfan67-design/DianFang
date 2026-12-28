"""用真模型走一遍：拖入 → 结论 → 批准。用临时库。参数是文件路径；聊天类文件按参数回答问题。"""
import os, pathlib, sys, tempfile, time
R = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R))
tmp = tempfile.TemporaryDirectory(); os.environ["COGTRACE_DB"] = tmp.name + "/t.db"
import store as S
from streamlit.testing.v1 import AppTest
a = AppTest.from_file(str(R / "app.py"), default_timeout=180).run()
clicks, t = 0, time.time()
def press(label):
    global clicks; clicks += 1
    next(b for b in a.button if b.label.startswith(label)).click().run(); assert not a.exception, a.exception
next(b for b in a.button if b.key == "door_learn").click().run(); clicks += 1
files = [pathlib.Path(p) for p in sys.argv[1:] if not p.startswith("--")]
if files: a.file_uploader[0].set_value([(p.name, p.read_bytes(), "text/plain") for p in files]).run(); clicks += 1
else: press("没有文件")
assert not a.exception, a.exception
for ans in [x[2:] for x in sys.argv[1:] if x.startswith("--")]: print("问：", [s.value for s in a.subheader], [x.value for x in a.text][-3:]); press(ans)
print(f"出结论 {time.time() - t:.0f} 秒"); print([s.value for s in a.subheader])
print([m.value.replace("<mark>", "【").replace("</mark>", "】").split("　<small")[0] for m in a.markdown]); print([c.value for c in a.caption])
if any(b.label == "批准" for b in a.button):
    print([(x.label, x.value) for x in a.text_input])
    next(x for x in a.text_input if x.label == "你的代号").input("M1"); press("批准")
    con = S.connect(); r = S.active_standard(con); print("已批准" if r else "没有批准", [e.value for e in a.error], [s["kind"] for s in r["steps"]] if r else "", [x.value for x in a.title]); con.close()
print(f"点击 {clicks} 次"); tmp.cleanup()
