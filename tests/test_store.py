"""S2 验收：不调用模型。用临时数据库，不碰正式数据。"""
import csv, os, pathlib, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
tmp = tempfile.TemporaryDirectory()
os.environ["COGTRACE_DB"] = os.path.join(tmp.name, "t.db")
import store as S

con = S.connect()
assert S.seed(con) == 11
with open(S.ROOT / "data/official.csv", encoding="utf-8") as f: raw = list(csv.DictReader(f))
off = [r for r in S.rows(con) if r["origin"] == "官方模拟"]
assert [(r["text"], r["result"]) for r in off] == [(r["模拟记录"], r["结果"]) for r in raw] and len(off) == 7
assert [(r["id"], r["event_id"], r["use"]) for r in off] == [
    ("甲-1", "E01", "案例"), ("甲-2", "E01", "案例"), ("乙-3", "E02", "案例"), ("乙-4", "E02", "案例"),
    ("丙-1", "E03", "案例"), ("丙-2", None, "排除"), ("丁-1", None, "练习")]

e4 = S.rows(con, "E04")
assert [r["id"] for r in e4] == ["L04", "W04", "R04-1", "R04-2"] and S.event_ids(con) == ["E01", "E02", "E03", "E04"]
assert {r["channel"] for r in e4} == {"台账", "微信", "录音稿"} and len({r["source"] for r in e4}) == 4
assert [r["role"] for r in e4] == ["登记", "客户", "员工", "主管"]

sent = str([S.segments(con, e) for e in S.event_ids(con)])
assert "看电影" not in sent and "能给我换一个吗" not in sent  # 闲聊和练习不会交给模型

# 两行都写"已处理"也不合并；同一出处重复提交不新增
x = S.add(con, S.next_event(con), "台账", "登记", "案例", "换货已处理", "台账第 8 行")
y = S.add(con, S.next_event(con), "台账", "登记", "案例", "换货已处理", "台账第 9 行")
ev = {r["id"]: r["event_id"] for r in S.rows(con)}
assert ev[x] == "E05" and ev[y] == "E06"
assert S.add(con, "E05", "台账", "登记", "案例", "换货已处理", "台账第 8 行") is None

# 人工改归并后，重启不会改回去
assert S.move(con, y, "E05") and S.move(con, "W04", "E01") and not S.move(con, "丁-1", "E01")
con.close(); con = S.connect()
assert S.seed(con) == 0 and len(S.rows(con)) == 13
assert {r["id"]: r["event_id"] for r in S.rows(con)}["W04"] == "E01"
for bad in [("E01", "台账", "登记", "案例", " ", "a"), ("E01", "台账", "登记", "案例", "a", ""), (None, "台账", "登记", "案例", "a", "b"), ("E01", "邮件", "登记", "案例", "a", "b")]:
    try: S.add(con, *bad)
    except ValueError: pass
    else: raise AssertionError(bad)
assert oct(os.stat(os.environ["COGTRACE_DB"]).st_mode)[-3:] == "600"
con.close(); tmp.cleanup()
print("S2 导入与归并测试通过")
