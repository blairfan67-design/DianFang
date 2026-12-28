import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import model as M

A = M.KINDS[0]


def out(text, *facts):
    return [{"id": "x", "text": text}], {"kinds": {"x": A}, "facts": [
        {"source": "x", "quote": q, "state": s, "quote_ok": q in text} for q, s in facts]}


def check():
    full = "先问最晚收货日，再列两种可按时送到的替代品"
    assert M.warnings(*out(full, ("先问最晚收货日", "做了"), ("再列两种可按时送到的替代品", "做了"))) == []
    assert "漏了动作" in M.warnings(*out(full, ("先问最晚收货日", "做了")))[0]
    assert "像是计划" in M.warnings(*out("我等下去查", ("我等下去查", "做了")))[0]
    assert "含否定" in M.warnings(*out("没问时间", ("没问时间", "做了")))[0]
    assert M.warnings(*out("没问时间", ("没问时间", "明确没做"))) == []
    assert any("找不到" in w for w in M.warnings(*out("没问时间", ("问过时间", "做了"))))


check()
print("程序提醒测试通过")
