"""在临时门店库中用真实本机模型跑一次，不写日常使用的数据库。"""
import os
from pathlib import Path
import sys
import tempfile
import time
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import retail_skills as skills


def run(db):
    os.environ["COGTRACE_RETAIL_DB"] = str(db)
    app = AppTest.from_file(str(ROOT / "retail_app.py"), default_timeout=70).run()

    def click(label):
        next(b for b in app.button if b.label == label).click().run()
        assert not app.exception and not app.error, (label, app.exception, app.error)

    click("招聘与培养")
    start = time.monotonic()
    click("本机 AI 提炼")
    drafts, origin, errors = app.session_state["skill_draft"]
    print(f"本机提炼 {time.monotonic() - start:.1f}s", origin, errors, flush=True)
    assert origin == "本机 AI 提炼" and not app.warning, [w.value for w in app.warning]
    assert {d["kind"]: d["source"] for d in drafts} == {"高峰分流":"R2", "收银复核":"R3"}
    for d in drafts:
        assert d["quote"] in skills.lines(skills.EXAMPLE)[d["source"]]
        print(d["kind"], d["source"], d["quote"])
    for x in app.checkbox:
        x.check()
    app.text_input(key="skill_manager").input("模拟店长")
    click("发布试行标准")
    release = skills.current(db)
    assert release["version"] == 1 and release["origin"] == origin and release["sample"]
    app.radio(key="skill_section").set_value("招聘实操").run()
    click("开始实操")
    for text in ["先看队伍和设备，确认同事收银权限后开备用台，再分流。", "不能代用权限，请他帮助引导，我协调有权限的支援。"]:
        assert not app.radio and not any(str(b.key).startswith("nav_") for b in app.button)
        app.text_area[0].input(text)
        click("提交本轮回答")
    click("店长开始复核")
    assert any(drafts[0]["action"] in t.value for t in app.text)
    print("模拟发布、两轮实操、按第 1 版查看观察点通过")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp) / "shop.db")
