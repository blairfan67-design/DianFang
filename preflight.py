"""开场检查：用刚编的新句子把每个功能真跑一遍，不只看文件在不在。检查用的句子不入库。"""
import os
import pathlib
import random
import re
import subprocess
import tempfile
import time

import asr
import lesson
import model
import store
import task

GO, TODO, STOP = "好了", "要处理", "不能用"


def _out(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def online():
    return "interface:" in _out("/sbin/route", "-n", "get", "default")


def leaks(text):
    """lsof 输出里，连到这台电脑以外的连接。"""
    return [m[1] for m in re.finditer(r"->(\S+) \(ESTABLISHED\)", text) if not re.match(r"127\.|\[::1\]|localhost", m[1])]


def _pids():
    got = _out("/usr/sbin/lsof", "-nP", "-t", "-iTCP:11434", "-sTCP:LISTEN").split()
    kids = [k for p in got for k in _out("/usr/bin/pgrep", "-P", p).split()]
    return [str(os.getpid()), *got, *kids]


def data_ok(con):
    p = store.db_path().resolve()
    if store.ROOT.resolve() in p.parents or "Mobile Documents" in str(p) or "CloudStorage" in str(p):
        return STOP, "记录存在了代码文件夹或网盘里，请换地方"
    con.execute("BEGIN IMMEDIATE")
    con.rollback()
    n = sum(r["origin"] == "官方模拟" for r in store.rows(con))
    return (GO, "能读能写，不在网盘里") if n == 7 else (STOP, f"官方材料应有 7 行，现在 {n} 行")


def model_ok(con):
    d = random.randint(11, 28)
    text = f"先问客户{d}号之前要不要用，再查仓库"
    out, t = model.extract([{"id": "检-1", "role": "记录", "text": text}])
    good = [f for f in out["facts"] if f["quote_ok"] and f["state"] == "做了"]
    if not good or str(d) not in " ".join(f["quote"] for f in good):
        return STOP, f"能回答，但新句子“{text}”没读对"
    return GO, f"刚编的一句话，{t['秒']:.0f} 秒读对了"


def hire_ok(con):
    if task.available(task.ROOMS) != {"201"} or task.available(task.ROOMS3):
        return STOP, "换房题的答案算错了"
    a, _ = task.read_reply(1, "您最晚几点要住进来？")
    b, _ = task.read_reply(2, "给您换到 201，三点半能住")
    if a["问了最晚时间"] != "是" or b["答应的房间"] != "201":
        return STOP, "换房题的回答没读对"
    return GO, "三轮选房答案正确，回答能读懂"


def train_ok(con):
    a, _ = lesson.read(1, "好的，马上给您换一个。")
    b, _ = lesson.read(3, "您想改到哪天住进去？我查一下那天有没有房。")
    if not lesson.needs_hint("好的，马上给您换一个。", a) or b["问时间"] != "是" or b["直接答应"] != "否":
        return STOP, "练习题的回答没读对"
    return GO, "该提示时会提示，第二题能读懂"


def standard_ok(con):
    r = store.active_standard(con)
    return (GO, f"第 {r['version']} 版，{r['approved_by']} 批准") if r else (TODO, "还没有能用的做法。先去“我要总结经验”批准一次，招人和带新人才能开始")


def net_ok(con):
    pids = ",".join(_pids())
    got = leaks(_out("/usr/sbin/lsof", "-nP", "-a", "-iTCP", "-p", pids))
    listen = _out("/usr/sbin/lsof", "-nP", "-iTCP:11434", "-sTCP:LISTEN")
    if got:
        return STOP, "有连到外面的连接：" + "、".join(sorted(set(got)))
    if "127.0.0.1:11434" not in listen or "*:11434" in listen:
        return STOP, "模型没有只对本机开放，请用“启动.command”重开"
    return GO, "此刻没有连到外面。" + ("电脑还连着网，关掉 Wi-Fi 和 VPN 再查一次，才能证明不靠网" if online() else "电脑现在就是断网的")


def voice_ok(con):
    if why := asr.missing():
        return TODO, f"{why}。不影响其他功能，用文字稿就行"
    with tempfile.TemporaryDirectory(dir=store.db_path().parent, prefix="录音-") as d:
        p = pathlib.Path(d) / "a.aiff"
        subprocess.run(["/usr/bin/say", "-v", "Tingting", "-o", str(p), "员工没有答应客户，先问最晚几点要。"], capture_output=True, timeout=20)
        if not p.exists():
            return TODO, "没能合成测试语音，请自己录一句试试"
        t = time.time()
        try:
            _, segs = asr.listen(p.read_bytes(), store.db_path().parent)
        except asr.Unheard as e:
            return TODO, f"{e}。不影响其他功能"
    said = "".join(s["text"] for s in segs)
    return (GO, f"合成的一句话，{time.time() - t:.0f} 秒听对了。麦克风要自己录一句试") if "没有答应" in said and "几点" in said else (TODO, f"听成了“{said}”，先用文字稿")


# 名称、做什么、出错算不算拦路
CHECKS = [("记录能不能存", data_ok, True), ("AI 能不能用", model_ok, True), ("招人", hire_ok, True), ("带新人", train_ok, True),
          ("有没有批准过的做法", standard_ok, False), ("有没有往外连", net_ok, True), ("录音转文字", voice_ok, False)]


def run(con, tell=lambda n, name: None):
    """依次检查。AI 不能用时，后面靠它的不再等；文字流程有问题时，录音不查。"""
    out = []
    for n, (name, f, must) in enumerate(CHECKS):
        tell(n, name)
        dead = any(x["name"] == "AI 能不能用" and x["state"] == STOP for x in out)
        if (dead and f in (hire_ok, train_ok)) or (f is voice_ok and any(x["state"] == STOP for x in out)):
            out.append({"name": name, "state": TODO, "note": "前面的修好再查"})
            continue
        try:
            state, note = f(con)
        except model.ModelUnavailable:
            state, note = STOP, "本地模型没开。双击项目里的“启动.command”"
        except Exception as e:  # 检查本身出错也要说出来，不能当作通过
            state, note = STOP, f"检查时出错：{e}"
        out.append({"name": name, "state": state, "note": note})
    return out
