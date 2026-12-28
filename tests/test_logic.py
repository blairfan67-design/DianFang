"""登记状态、说话人和追问的规则。不调用模型。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import logic as L

for t in ("换货已处理", "已处理", "已处理完毕", "问题已经解决了", "处理好了", "已登记"): assert L.VAGUE.match(t), t
for t in ("已登记房号", "先查库存", "打电话给被访人核实后才放行", "已经帮您约了周六上午", "没处理", "再约师傅上门"): assert not L.VAGUE.match(t), t

F = lambda s, q, st="做了": {"source": s, "quote": q, "state": st, "action": q, "quote_ok": True}
E04 = [{"id": "L04", "role": "台账", "text": "原款缺货，换货已处理"}, {"id": "W04", "role": "微信，客户", "text": "那就第二款吧"},
       {"id": "R1", "role": "录音稿，员工", "text": "您最晚周几需要？"}, {"id": "R2", "role": "录音稿，主管", "text": "你应该先查库存。"}]
kept, unclear, notes = L.guard(E04, [F("L04", "原款缺货"), F("L04", "换货已处理"), F("W04", "那就第二款吧"), F("R1", "您最晚周几需要？", "计划"), F("R2", "你应该先查库存")])
assert [(f["source"], f["state"]) for f in kept] == [("R1", "做了"), ("R2", "指导")] and len(notes) == 5
assert unclear == [{"source": "L04", "quote": "换货已处理"}]
assert L.guard(E04, [F("L04", "原款缺货，换货已处理")])[0] == []
assert L.guard(E04, [])[1] == unclear  # 模型自己没提到时，缺口仍会被标出
assert "具体做了什么" in L.question(kept, unclear, "别的问题") and "库存" not in L.question(kept, unclear, "")

# 同一条登记里写明了动作的，照样保留
s = [{"id": "a", "role": "台账", "text": "先查库存，换货已处理"}]
assert [f["quote"] for f in L.guard(s, [F("a", "先查库存"), F("a", "换货已处理")])[0]] == ["先查库存"]
# 漏掉的原句列为待选
s = [{"id": "甲-2", "role": "记录", "text": "先问最晚收货日，再列两种可按时送到的替代品"}]
m = L.missed(s, [F("甲-2", "先问最晚收货日")], {"甲-2"})
assert [(x["quote"], x["action"], x["state"]) for x in m] == [("再列两种可按时送到的替代品", "列两种可按时送到的替代品", "做了")]
assert L.missed(E04, [], {"L04", "W04"}) == []
assert "承诺之前" in L.question([F("丙-1", "直接答应明天一定到")], [], "x")
assert L.question([], [], "模型的问题") == "模型的问题"
assert L.guard([{"id": "b", "role": "录音稿，员工", "text": "我等下去查"}], [F("b", "我等下去查")])[0][0]["state"] == "计划"
print("登记与说话人规则测试通过")
