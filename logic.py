"""不靠模型的规则：谁能产生动作、哪些话只是登记、缺口该怎么问。模型的判断要先过这一关。"""
import re

CLAUSE = "[，。；！？,;!?\n]"
# 只说“办了”，没说怎么办
VAGUE = re.compile(r"^.{0,8}?(已经?(处理|解决|完成|跟进|登记|办理|办|搞定)(完成|完毕|完|好)?了?|(处理|解决|搞定|办)(完|好)?了|处理(完毕|完成))$")
VERB = re.compile("问|查|核|确认|联系|约|列|答应|承诺|通知|安排|拍|量|打电话|道歉|推荐|登记|补发|退款|换成|派")
PROMISE = re.compile("答应|承诺|保证|肯定|一定")
SHOULD = re.compile("应该|应当|以后|记得|下次")


def clauses(text):
    return [c.strip() for c in re.split(CLAUSE, text) if c.strip()]


def vague(text):
    return [c for c in clauses(text) if VAGUE.match(c)]


def only_status(text):
    """空白、标点或单纯的办结状态都没有交代业务结果。"""
    return all(VAGUE.fullmatch(c) for c in clauses(text or ""))


def who(seg):
    r = seg.get("role", "记录")
    return next((w for w in ("客户", "员工", "主管") if w in r), "记录")


def guard(segments, facts):
    """按说话人和原文核对模型的结果。返回 (留下的动作, 动作未知的登记, 程序改了什么)。"""
    seg = {s["id"]: s for s in segments}
    unclear = [{"source": s["id"], "quote": c} for s in segments if who(s) != "客户" for c in vague(s["text"])]
    vague_ids = {u["source"] for u in unclear}
    kept, notes = [], []
    for f in facts:
        s, q, f = seg[f["source"]], f["quote"], dict(f)
        speaker = who(s)
        if speaker == "客户":
            notes.append(f"{f['source']}是客户说的，“{q}”不算员工动作")
            continue
        parts = clauses(q)
        if parts and all(VAGUE.match(c) for c in parts):
            notes.append(f"{f['source']}：“{q}”只说明登记过，不算动作")
            continue
        # 登记里“已处理”旁边的情况说明，如“原款缺货”，也不是动作
        if f["source"] in vague_ids and speaker == "记录" and not any(VERB.search(c) for c in parts if not VAGUE.match(c)):
            notes.append(f"{f['source']}：“{q}”是情况说明，不算动作")
            continue
        if speaker == "主管" and SHOULD.search(q) and f["state"] != "指导":
            notes.append(f"{f['source']}：主管说“应该”，已从“{f['state']}”改为“指导”")
            f["state"] = "指导"
        if f["state"] == "做了" and re.search("等下|等会|待会|打算|稍后", q):
            notes.append(f"{f['source']}：“{q}”是打算，已从“做了”改为“计划”")
            f["state"] = "计划"
        if speaker == "员工" and re.search(re.escape(q.rstrip("？?")) + "[？?]", s["text"]):
            if f["state"] != "做了":
                notes.append(f"{f['source']}：员工当时就在问，已从“{f['state']}”改为“做了”")
            f["state"], f["action"] = "做了", "询问客户：" + q
        kept.append(f)
    return kept, unclear, notes


def missed(segments, facts, action_ids):
    """模型认为有动作、却没有引用到的原句。列为待选，默认不采用。"""
    out = []
    for s in segments:
        if s["id"] not in action_ids or who(s) == "客户":
            continue
        quotes = [f["quote"] for f in facts if f["source"] == s["id"] and f["quote"]]
        has_vague = bool(vague(s["text"]))
        for c in clauses(s["text"]):
            if VAGUE.match(c) or (has_vague and not VERB.search(c)) or any(c in q or q in c for q in quotes):
                continue
            out.append({"source": s["id"], "quote": c, "action": re.sub("^(先|再|然后|并|又)", "", c),
                        "state": "明确没做" if re.match("(我|还)?(没|未|不)", c) else "指导" if SHOULD.search(c) else "做了"})
    return out


def question(facts, unclear, model_question):
    """只问材料里的缺口，不暗示答案。程序能确定的缺口优先。"""
    if unclear:
        return f"记录只写了“{unclear[0]['quote']}”。在这之前，员工具体做了什么？有什么依据？"
    if any(f["state"] == "做了" and PROMISE.search(f["quote"]) for f in facts):
        return "作出承诺之前，员工核实过哪些情况？有什么依据？"
    return model_question or None
