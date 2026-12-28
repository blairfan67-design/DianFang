"""片段的保存与归并。每个片段都带来源；归到哪件事由人决定，程序不自动合并。"""
import csv
import hashlib
import json
import os
import pathlib
import re
import sqlite3
import time

ROOT = pathlib.Path(__file__).parent
CHANNELS = ["台账", "微信", "录音稿", "对话", "其他"]
ROLES = ["员工", "客户", "主管", "记录", "登记", "不清楚"]
USES = ["案例", "练习", "排除"]
STATES = ["做了", "明确没做", "计划", "指导", "自述"]
BASES = ["本人在场", "查阅资料", "员工说明", "仅为建议", "不清楚"]
REASONS = ["推测待核实", "员工本人解释", "主管制定"]
# D10 七行的归并结果，按方案 S2 人工核定
D10_EVENTS = {"台账甲": "E01", "对话乙": "E02", "对话丙": "E03"}


def db_path():
    """数据库放在仓库外，避免真实材料被提交。"""
    if os.environ.get("COGTRACE_DB"):
        return pathlib.Path(os.environ["COGTRACE_DB"])
    folder = pathlib.Path.home() / "Library/Application Support/CogTrace"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder / "cogtrace.db"


def connect():
    path = db_path()
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS events(
        id TEXT PRIMARY KEY, event_id TEXT, channel TEXT NOT NULL, role TEXT NOT NULL,
        text TEXT NOT NULL, result TEXT, use TEXT NOT NULL, origin TEXT NOT NULL,
        source TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL)""")
    # 主管确认过的原始证据。每条都必须能在原文里逐字找到
    con.execute("""CREATE TABLE IF NOT EXISTS facts(
        event_id TEXT NOT NULL, id TEXT NOT NULL, source TEXT NOT NULL, quote TEXT NOT NULL,
        action TEXT NOT NULL, state TEXT NOT NULL, found_by TEXT NOT NULL, model_action TEXT, model_state TEXT,
        materials TEXT NOT NULL, confirmed_at TEXT NOT NULL, PRIMARY KEY(event_id, id))""")
    # 主管补充单独存，永远不算原始证据
    con.execute("""CREATE TABLE IF NOT EXISTS supplements(
        id INTEGER PRIMARY KEY, event_id TEXT NOT NULL, question TEXT NOT NULL, text TEXT NOT NULL,
        basis TEXT NOT NULL, withdrawn INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)""")
    con.execute("CREATE TABLE IF NOT EXISTS outcomes(event_id TEXT PRIMARY KEY, outcome TEXT NOT NULL, created_at TEXT NOT NULL)")
    # 每次保存都是新版本，旧版本不改
    con.execute("""CREATE TABLE IF NOT EXISTS standards(
        version INTEGER PRIMARY KEY, status TEXT NOT NULL, steps TEXT NOT NULL, reason_origin TEXT NOT NULL,
        not_needed TEXT, no_promise TEXT, created_at TEXT NOT NULL)""")
    os.chmod(path, 0o600)
    return con


def _insert(con, **row):
    row["created_at"] = time.strftime("%F %T")
    cur = con.execute(f"INSERT OR IGNORE INTO events({','.join(row)}) VALUES({','.join('?' * len(row))})", [*row.values()])
    return cur.rowcount


def seed(con):
    """载入 D10 七行和自编 E04。可重复执行：已有片段不新增，也不覆盖人工改过的归并。"""
    n = 0
    with open(ROOT / "data/official.csv", encoding="utf-8", newline="") as f:
        for i, r in enumerate(csv.DictReader(f), 1):
            use = "练习" if r["材料"].startswith("练习") else "排除" if r["岗位"] == "闲聊" else "案例"
            n += _insert(con, id=f"{r['材料'][-1]}-{r['段落']}", event_id=D10_EVENTS.get(r["材料"]) if use == "案例" else None,
                         channel="台账" if r["材料"].startswith("台账") else "对话", role="记录",
                         text=r["模拟记录"], result=r["结果"], use=use, origin="官方模拟",
                         source=f"official.csv 第 {i} 行（{r['材料']} 第 {r['段落']} 段）")
    with open(ROOT / "data/e04.csv", encoding="utf-8", newline="") as f:
        for i, r in enumerate(csv.DictReader(f), 1):
            n += _insert(con, id=r["片段"], event_id="E04", channel=r["渠道"], role=r["角色"], text=r["原文"],
                         result=None, use="案例", origin="自编模拟", source=f"e04.csv 第 {i} 行")
    con.commit()
    return n


def next_event(con):
    nums = [int(m[1]) for (e,) in con.execute("SELECT DISTINCT event_id FROM events WHERE event_id IS NOT NULL")
            if (m := re.fullmatch(r"E(\d+)", e))]
    return f"E{max(nums, default=0) + 1:02d}"


def _add(con, event_id, channel, role, use, text, source, result=None, origin="手工录入"):
    text, source = text.strip(), source.strip()
    if not text or not source:
        raise ValueError("原文和出处都要填写")
    if channel not in CHANNELS or role not in ROLES or use not in USES:
        raise ValueError("渠道、说话人或用途不在可选范围内")
    if use == "案例" and not event_id:
        raise ValueError("案例必须选择属于哪件事")
    last = con.execute("SELECT max(CAST(substr(id, 3) AS INTEGER)) FROM events WHERE id LIKE '录-%'").fetchone()[0] or 0
    sid = f"录-{last + 1}"
    ok = _insert(con, id=sid, event_id=event_id if use == "案例" else None, channel=channel, role=role, text=text,
                 result=(result or "").strip() or None, use=use, origin=origin, source=f"{source}｜{channel}｜{role}：{text}")
    return sid if ok else None


def add(con, *args, **kw):
    """存一个手工录入的片段。同一出处的同一句话重复提交时返回 None。"""
    with con:
        return _add(con, *args, **kw)


def add_draft(con, rows):
    """存一批用户确认过的草稿。事件写“新事件 n”的，存的时候才分配编号。要么全部存入，要么都不存。"""
    new, saved = {}, []
    with con:
        for r in rows:
            e = r["事件"] if r["用途"] == "案例" else None
            if e and e.startswith("新事件"):
                if e not in new:
                    new[e] = next_event(con)
                e = new[e]
            origin = "文件导入" if r["原文"].strip() == r["_原文"] else "文件导入，原文经人工改过"
            if sid := _add(con, e, r["渠道"], r["说话人"], r["用途"], r["原文"], r["出处"], r["结果"], origin):
                saved.append((sid, e))
    return saved


def move(con, sid, event_id):
    """人工改归并。只有案例能归到事件，练习和排除的片段不能混入。"""
    n = con.execute("UPDATE events SET event_id=? WHERE id=? AND use='案例'", (event_id, sid)).rowcount
    con.commit()
    return bool(n)


def rows(con, event_id=None):
    where, args = ("WHERE event_id=?", [event_id]) if event_id else ("", [])
    return [dict(r) for r in con.execute(f"SELECT * FROM events {where} ORDER BY rowid", args)]


def event_ids(con):
    return [r[0] for r in con.execute("SELECT DISTINCT event_id FROM events WHERE event_id IS NOT NULL ORDER BY event_id")]


def segments(con, event_id):
    """交给模型的片段。练习和排除的内容在这里就被挡住。"""
    out = []
    for r in rows(con, event_id):
        if r["use"] != "案例":
            continue
        # 写法与 data/expected.json 一致，换写法会改变小模型的判断
        role = {"记录": "记录", "登记": r["channel"]}.get(r["role"], f"{r['channel']}，{r['role']}")
        out.append({"id": r["id"], "role": role, "text": r["text"]})
        if r["result"]:
            out.append({"id": f"{r['id']}结果", "role": "结果", "text": r["result"]})
    return out


def fingerprint(con, event_id):
    """材料的指纹。确认之后材料有增减或改动，就能发现确认已经过期。"""
    return hashlib.sha256(repr(segments(con, event_id)).encode()).hexdigest()[:16]


def _confirm(con, event_id, items):
    """保存主管勾选的动作，替换这件事上一次的确认。有一条不合格就全部不存。"""
    text = {r["id"]: r["text"] for r in rows(con, event_id) if r["use"] == "案例"}
    for f in items:
        if not f["quote"].strip() or f["quote"] not in text.get(f["source"], ""):
            raise ValueError(f"{f['source']} 的引用在原文里找不到：“{f['quote']}”")
        if not f["action"].strip():
            raise ValueError("动作不能为空")
        if f["state"] not in STATES:
            raise ValueError("状态不在可选范围内")
    mark, now = fingerprint(con, event_id), time.strftime("%F %T")
    con.execute("DELETE FROM facts WHERE event_id=?", (event_id,))
    con.executemany("INSERT INTO facts VALUES(?,?,?,?,?,?,?,?,?,?,?)", [
        (event_id, f"{event_id}-C{n}", f["source"], f["quote"], f["action"].strip(), f["state"], f["found_by"],
         f.get("model_action"), f.get("model_state"), mark, now) for n, f in enumerate(items, 1)])
    return len(items)


def confirm(con, event_id, items):
    with con:
        return _confirm(con, event_id, items)


def facts(con, event_id):
    """返回 (确认过的动作, 是否过期)。"""
    got = [dict(r) for r in con.execute("SELECT * FROM facts WHERE event_id=? ORDER BY rowid", (event_id,))]
    return got, bool(got) and got[0]["materials"] != fingerprint(con, event_id)


def supplement(con, event_id, question, texts, basis):
    """存主管补充。选“不清楚”时只记下问过，缺口保留。"""
    texts = [t.strip() for t in texts if t and t.strip()]
    if basis not in BASES:
        raise ValueError("请选择依据")
    if basis == "不清楚":
        texts = ["不清楚"]
    if not texts:
        raise ValueError("请写下员工做了什么；不知道就把依据选成“不清楚”")
    with con:
        con.executemany("INSERT INTO supplements(event_id, question, text, basis, created_at) VALUES(?,?,?,?,?)",
                        [(event_id, question, t, basis, time.strftime("%F %T")) for t in dict.fromkeys(texts)])


def supplements(con, event_id):
    return [dict(r) for r in con.execute("SELECT * FROM supplements WHERE event_id=? AND withdrawn=0 ORDER BY id", (event_id,))]


def withdraw(con, sid):
    with con:
        con.execute("UPDATE supplements SET withdrawn=1 WHERE id=?", (sid,))


def outcomes(con):
    """主管判断过的结果。没判断过的不在里面。"""
    return dict(con.execute("SELECT event_id, outcome FROM outcomes").fetchall())


def set_outcome(con, event_id, outcome):
    with con:
        con.execute("INSERT OR REPLACE INTO outcomes VALUES(?,?,?)", (event_id, outcome, time.strftime("%F %T")))


def save_standard(con, steps, reason_origin, not_needed, no_promise, unconfirmed):
    """存一版岗位做法草稿，并确认它引用的动作。每一步至少要有两件做成的事支持。"""
    if not steps:
        raise ValueError("至少选一步")
    for s in steps:
        if not s["action"].strip():
            raise ValueError(f"请写下“{s['kind']}”的做法")
        if len(s["support"]) < 2:
            raise ValueError(f"“{s['kind']}”只有 {len(s['support'])} 件事支持，至少要 2 件")
    if reason_origin not in REASONS:
        raise ValueError("请选择理由来源")
    with con:
        for e, facts_ in unconfirmed.items():
            _confirm(con, e, facts_)
        v = con.execute("SELECT coalesce(max(version), 0) + 1 FROM standards").fetchone()[0]
        con.execute("INSERT INTO standards VALUES(?,?,?,?,?,?,?)", (v, "草稿，待试判", json.dumps(steps, ensure_ascii=False), reason_origin,
                                                                   not_needed.strip() or None, no_promise.strip() or None, time.strftime("%F %T")))
    return v


def standards(con):
    return [{**dict(r), "steps": json.loads(r["steps"])} for r in con.execute("SELECT * FROM standards ORDER BY version DESC")]
