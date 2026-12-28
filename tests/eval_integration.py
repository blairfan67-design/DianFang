"""S10 真实本机模型验收。只使用临时库、内置模拟资料和临时编写的句子。"""
import argparse
import os
import pathlib
import random
import sys
import tempfile
import time
from contextlib import closing

from streamlit.testing.v1 import AppTest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model
import store
import task


def measure(con):
    start = time.monotonic()

    def report(*values):
        print(f"{time.monotonic()-start:.1f}s", *values, flush=True)

    def click(prefix):
        button = next(b for b in app.button if b.label.startswith(prefix))
        assert not button.disabled, prefix
        button.click().run()
        assert not app.exception and not app.error, (prefix, app.exception, app.error)

    day = random.randint(11, 28)
    new = f"我没问客户{day}号几点到，就答应当天交房。"
    result, _ = model.extract([{"id": "新-1", "role": "记录", "text": new}])
    assert any(x["quote_ok"] and str(day) in x["quote"] and x["state"] == "明确没做" for x in result["facts"]), result
    report("新句保留否定", new)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=240).run()
    assert not app.exception
    next(b for b in app.button if b.key == "door_learn").click().run()
    click("没有文件")
    report("从案例提取", [h.value for h in app.subheader])
    next(x for x in app.text_input if x.label == "你的代号").input("模拟主管")
    click("批准")
    r = store.active_standard(con)
    assert r and [s["kind"] for s in r["steps"]] == ["问清时间", "找可行方案"], r
    assert [len(s["support"]) for s in r["live"]] == [2, 2]
    assert set(r["live"][0]["counter"]) == {"E03"}
    report("批准", r["version"], "两步各 2 件，试判分歧", sum(t["AI 判断"] != t["预先定的答案"] for t in r["trials"]))
    click("先看三个示例")
    attempts = store.attempts(con)
    assert len(attempts) == 3
    for t in reversed(attempts):
        i = t["id"]
        answers, reads = store.answers(con, i), store.reads(con, i)
        assert set(answers) == set(reads) == {1, 2, 3} and t["version"] == r["version"]
        items = task.judge(answers, reads)
        verdict = {k: "待复核" if task.unsure(x) else x["verdict"] for k, x in items.items()}
        report(t["code"], answers[2]["choice"], answers[3]["choice"], verdict)
        assert verdict["按条件排除选项"] == ("没做到" if t["code"] == "示例甲" else "做到了")
        if t["code"] == "示例乙":
            assert verdict["情况变了会改口"] == "没做到"
    click("首页")
    next(b for b in app.button if b.key == "door_train").click().run()
    click("看懂了")
    for n, text in enumerate(["好的，马上给您换。", "请问您最晚哪天要收到？我查一下哪款来得及。",
                              "您打算改到哪天入住？我查一下那天的空房。", "日期变化后原来的空房不一定能用。"], 1):
        assert app.text_area[0].key.endswith(f"_{n}"), app.text_area[0].key
        if n == 3:
            assert not app.info, "独立迁移题泄露了提示"
        app.text_area[0].input(text)
        click("交了")
    trained = store.lessons(con)[0]
    done = store.lesson_answers(con, trained["id"])
    assert trained["version"] == r["version"] and all(done[n]["result"] for n in (1, 2, 3))
    report("带教", app.subheader[0].value)

    # 先检查真实提取，下面模拟主管手工把 E04 的时限原句加进新版。
    e04, _ = model.extract(store.segments(con, "E04"))
    actions = [f for f in e04["facts"] if f["quote_ok"] and f["state"] == "做了"]
    assert {x["source"] for x in actions} == {"R04-1"}, e04
    fact = actions[0]
    report("E04 员工动作", fact["quote"])
    steps = r["steps"]
    steps[0]["support"]["E04"] = [{"source": fact["source"], "quote": fact["quote"]}]
    v = store.save_standard(con, steps, r["reason_origin"], "", "",
                            {"E04": [dict(fact, found_by="人工核对")]}, {"E04": "做成了"})
    store.approve(con, v, "模拟主管", r["not_needed"], r["no_promise"], r["trials"])
    for mode, counts, state in [(None, [3, 2], store.OK), (True, [2, 1], store.STOP), (False, [3, 2], store.AGAIN)]:
        if mode is not None:
            store.set_disabled(con, "乙-4", mode)
        latest = store.standards(con)[0]
        assert [len(s["support"]) for s in latest["live"]] == counts and latest["status"] == state
        assert bool(store.active_standard(con)) == (state == store.OK)
        report("E04 模拟补证与撤证", counts, state)
    store.approve(con, v, "模拟主管", "", "", r["trials"])
    assert store.active_standard(con)["version"] == v
    assert all(a["version"] == r["version"] for a in store.attempts(con))
    report("重新批准，原面试版本未变")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=11434)
    model.URL = f"http://127.0.0.1:{cli.parse_args().port}/api/chat"
    with tempfile.TemporaryDirectory() as folder:
        os.environ["COGTRACE_DB"] = str(pathlib.Path(folder) / "integration.db")
        with closing(store.connect()) as con:
            measure(con)
