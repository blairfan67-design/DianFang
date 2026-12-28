"""整条链路用真模型跑一遍：提取 → 结果 → 归类 → 倒推。用临时库。"""
import os, pathlib, sys, tempfile, time
R = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R))
tmp = tempfile.TemporaryDirectory(); os.environ["COGTRACE_DB"] = tmp.name + "/t.db"
import store as S
from streamlit.testing.v1 import AppTest
con = S.connect(); S.seed(con)
if "--more" in sys.argv:  # 再加入报修单三件事
    import ingest as I
    p = R / "data/samples/新留出_报修.csv"; raw = I.read(p.name, p.read_bytes())
    segs = I.split_table(raw, {"原文": "详情", "结果": "处理结果", "事件": "单号", "说话人": I.NONE})
    S.add_draft(con, [{**r, "事件": f"新事件 {r['事件']}"} for r in I.draft(p.name, segs, [{"说话人": "记录", "用途": "案例", "新事": False}] * len(segs), True)])
a = AppTest.from_file(str(R / "app.py"), default_timeout=120); a.session_state["page"] = "detail"; a.run()
a.radio[0].set_value("倒推关键一步").run(); t = time.time()
next(b for b in a.button if b.label == "从结果倒推").click().run()
assert not a.exception, a.exception
print(f"用时 {time.time() - t:.1f} 秒")
for e in S.event_ids(con):
    o = next((x.value for x in a.selectbox if x.key and x.key.startswith(f"o_{e}_")), None); print(e, o)
k = a.session_state["t_kinds"]; print(k)
print([m.value for m in a.markdown if m.value.startswith("###")]); print(a.session_state["t_said"].values()); print([i.value for i in a.info], [w.value for w in a.warning])
con.close(); tmp.cleanup()
