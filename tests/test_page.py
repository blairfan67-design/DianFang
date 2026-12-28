"""S2 页面流程，不调用模型。"""
import os, pathlib, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
tmp = tempfile.TemporaryDirectory()
os.environ["COGTRACE_DB"] = os.path.join(tmp.name, "t.db")
from streamlit.testing.v1 import AppTest

a = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30); a.session_state["page"] = "detail"; a.run()
assert not a.exception, a.exception
box = lambda label: next(x for x in a.selectbox if x.label == label)
press = lambda label: next(x for x in a.button if x.label == label).click().run()
assert len(a.dataframe[0].value) == 7
box("选一件事").select("E04").run()
shown = [m.value for m in a.markdown]
assert sum(t in s for s in shown for t in ("换货已处理", "那就第二款吧", "您最晚周几需要", "你应该先查库存")) == 4

def save(text, src, use="案例"):
    box("用途").select(use); a.text_input[0].input(src); next(x for x in a.text_area if x.label == "原文").input(text); press("保存")
    assert not a.exception, a.exception
    return [s.value for s in a.success] + [e.value for e in a.error]

assert save("<b>换货</b>已处理", "台账第 8 行") == ["已保存为 录-1，归到 E05"]
assert save("换货已处理", "台账第 9 行") == ["已保存为 录-2，归到 E06"]
assert "不参与提取" in save("练习一句", "题库", "练习")[0]
assert save("缺出处", "") == ["原文和出处都要填写"]
box("片段").select("录-2").run(); box("改到").select("E05").run(); press("确认改动")
assert [s.value for s in a.success] == ["录-2 已改到 E05"] and "E06" not in box("选一件事").options
box("选一件事").select("E05").run()
assert not a.exception and any("&lt;b&gt;" in m.value for m in a.markdown)  # 材料里的标签按文字显示
tmp.cleanup(); print("S2 页面流程测试通过")
