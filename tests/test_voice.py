"""S9：预检和录音入口。模型和转写都用固定回答代替；真跑见 eval_voice.py。"""
import os, pathlib, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
tmp = tempfile.TemporaryDirectory(); os.environ["COGTRACE_DB"] = os.path.join(tmp.name, "t.db")
import asr, model as M, preflight as P, store as S
from streamlit.testing.v1 import AppTest

assert asr.tidy("客户说,下午4点之前,行吗? OK, fine") == "客户说，下午4点之前，行吗？ OK, fine"
assert asr.risky("没有答应") and asr.risky("四点前") == ["时间"] and not asr.risky("客户想换房") and asr.clock(65.4) == "1:05"
s = lambda *t: [{"text": x} for x in t]
assert asr.real(s("我会说的，我会说的，我会说的。")) == [] and asr.real(s("好，好，我先查一下。"))
assert asr.real(s("甲", "乙", "乙", "乙", "丙", "丙")) == s("甲", "丙", "丙") and asr.real(s("以下是普通话的句子，用简体中文。")) == []
assert P.leaks("x TCP 127.0.0.1:1->127.0.0.1:2 (ESTABLISHED)\ny TCP [::1]:1->[::1]:2 (ESTABLISHED)") == [] and P.leaks("a TCP 192.168.1.2:5->1.2.3.4:443 (ESTABLISHED)") == ["1.2.3.4:443"]
old = os.environ.get("COGTRACE_ASR_MODEL"); os.environ["COGTRACE_ASR_MODEL"] = tmp.name
assert "语音模型" in asr.missing()
try: asr.listen(b"x", tmp.name); raise AssertionError
except asr.Unheard: pass
os.environ.pop("COGTRACE_ASR_MODEL")

import ingest
g = lambda *t: [r["事件"] for r in ingest.draft("x.txt", [{"line": i, "speaker": "", "text": x, "result": "", "group": ""} for i, x in enumerate(t)], [{"说话人": "记录", "用途": "案例", "新事": False}] * len(t), False)]
assert g("客户说门坏了", "员工先问时间", "另一位客户想换房", "还有一位客户要加急") == [1, 1, 2, 3] and g("第二件事是换房", "另外一位顾客来了", "客户又来了一次") == [1, 2, 2]
con = S.connect(); S.seed(con); before = len(S.rows(con))
# 预检：AI 停掉时说清楚，靠它的不算通过，录音不查；检查出错也不当作通过
url, M.URL = M.URL, "http://127.0.0.1:9/"
got = {x["name"]: x for x in P.run(con)}
assert got["AI 能不能用"]["state"] == P.STOP and "启动.command" in got["AI 能不能用"]["note"] and got["招人"]["state"] == got["录音转文字"]["state"] == P.TODO
assert got["记录能不能存"]["state"] == P.GO and got["有没有批准过的做法"]["state"] == P.TODO and len(S.rows(con)) == before
checks, P.CHECKS = P.CHECKS, [("坏的", lambda c: 1 / 0, True)]; assert P.run(con)[0]["state"] == P.STOP; P.CHECKS = checks

# 录音 → 核对 → 入库
asr.missing = lambda: ""
asr.listen = lambda data, folder: (b"RIFF", [{"start": 0.0, "end": 2.8, "text": "客户问今天能不能换房"}, {"start": 3.2, "end": 6.1, "text": "员工答应了，先问最晚几点要"}])
M.ask = lambda prompt, text, schema, **k: ({i: {"说话人": "记录", "用途": "案例", "新事": i == "1"} for i in schema["properties"]}, {"秒": 1})
a = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
def ok(): assert not a.exception, a.exception
def press(l): next(b for b in a.button if b.label.startswith(l)).click().run(); ok()
assert any(b.label == "开场检查" for b in a.button)
press("**我要总结经验**")
import quick_view as Q
a.file_uploader[0].upload("接待.m4a", b"xx", "audio/mp4").run(); ok()
assert a.subheader[0].value == "听对了吗？" and len(S.rows(con)) == before  # 没核对前不入库
assert sum("<mark>" in m.value for m in a.markdown) == 2
a.radio[0].set_value("几个人的对话").run(); press("听过了"); assert any("没选是谁说的" in e.value for e in a.error) and len(S.rows(con)) == before
a.radio[0].set_value("一个人在讲经过").run()
a.text_area[1].input("员工没有答应，先问最晚几点要").run(); press("听过了")
new = S.rows(con)[before:]
assert [r["origin"] for r in new] == ["录音转写，已人工核对", "录音转写，经人工改过，原来听成：员工答应了，先问最晚几点要"], new
assert new[1]["text"] == "员工没有答应，先问最晚几点要" and "0:03–0:06" in new[1]["source"] and {r["channel"] for r in new} == {"录音稿"}
S.remove(con, [r['id'] for r in new]); assert len(S.rows(con)) == before
assert not list(pathlib.Path(tmp.name).glob("录音-*"))
con.close(); tmp.cleanup(); print("S9 预检与录音测试通过")
