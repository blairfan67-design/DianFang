"""判断依据的标准答案。先写好并锁定，再写提示词。每段三项：看到了什么、店员说的理由、怎么确认有效。
正则 = 应该找到这句；None = 原话里没有，必须留空；"?" = 说法有争议，不计分。第一批用来调，第二批只跑一次。"""
import concurrent.futures, hashlib, json, pathlib, re, sys
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[2]), str(pathlib.Path(__file__).resolve().parent)]
N = None
FIRST = {
 "W01": ("黑", "?", N), "W02": ("第一次|弄脏", N, "?"), "W03": ("门口|半米|云南特色", "三十厘米|保平安", N), "W04": ("十二个位子|二十个人", "?", N),
 "W05": ("又收", "没有核销|直接收了", N), "W06": ("断", "没垫好|留个记录", "当面检查"), "W07": ("三十个学生|二十二块", "?", N), "W08": ("刀", "?", "?"),
 "W16": ("花了|退钱|太松", "太松|渗|不能退", N), "M01": ("在笑", "?", "?"), "M02": ("晕", N, "?"), "M03": ("四十多|十五个", "?", N),
 "M04": ("买错日期|明天", "没有用过|还有位子", N), "M05": ("八岁|平板|编程", "不用打字|拖图块", N), "M06": ("开不了机|没有反应", "没有反应|不是您的问题", "开机连好"),
 "M07": ("电量不到", "?", N), "M08": ("停了", N, N), "M16": ("门外", "验票权限", N), "F01": ("什么意思", "?", N), "F02": ("多少次|不确定", "不确定|没有准确|不能随便", N),
 "F03": ("摆着看|老兵", "字也大|不用自己拼", N), "F04": ("旅行团|站不下", "?", N), "F05": ("没有收到|扣了", "网络慢", "?"), "F06": ("买小了", "没有问题|前天", "试一下|合适再办"),
 "F07": ("只剩两个|十八个", "?", N), "F16": ("绿色", "卖完|同一款|等不了", N), "K01": ("怕酸|喝茶", "不太酸|坚果", "尝尝"), "K02": ("很苦", "?", "您来试"),
 "K03": ("十六杯", "三分钟|二十分钟|赶时间", N), "K04": ("两杯|只点了一杯", "多点了一次", "收到"), "K05": ("凉", "太久", N), "K06": ("到期|日期", "到期", N),
 "K07": ("太快|十五秒", "淡", "二十七秒|味道对"), "K08": ("过敏", N, N), "K09": ("一个小时", "一个小时|不能再用", "?"), "K16": ("没有加上|积分", "忘了选", N)}
SECOND = {
 "X01": ("怎么印", "?", "?"), "X02": ("冒烟", N, N), "X03": ("二十份|两百|送礼", "在预算里|印公司", N), "X04": ("发票", N, "核对一下抬头"), "X09": ("摔倒", N, "?"),
 "X10": ("知道我画", "?", "?"), "X11": ("三十多人|太久", "?", N), "X12": ("剩一盒|一个都没有", "?", N), "X17": ("玻璃柜|不要靠", "真的飞行帽", N), "X18": ("驼峰", "?", "?"),
 "X19": ("少了一个轮子|少一个零件", "少一个零件", "点一遍|当面拆"), "X20": ("少找", "应该找三十五|只给了二十五", "?"), "X25": ("涩", "水温太高", "尝一下|好多了"),
 "X26": ("过敏|杏仁", "没有坚果|有杏仁|配料表", "?"), "X27": ("只有热水|送同事", "撕开就能冲|最方便", N), "X28": ("挤在一起", N, N)}


def main(second, out):
    import day_audio as A, scenes, scenes_final
    want, src = (SECOND, scenes_final) if second else (FIRST, scenes)
    def one(s):
        rows = [{"id": n, "at": n, "text": p} for n, p in enumerate([p for _, t in s[4] for p in re.split(r"(?<=[。？！；])", t) if p.strip()], 1)]
        return s[0], A.cues(rows)
    jobs = [s for v in src.SCENES.values() for s in v if s[0] in want]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        got = dict(pool.map(one, jobs))
    pathlib.Path(out).write_text(json.dumps(got, ensure_ascii=False, indent=1))
    for n, name in enumerate(("看到了什么", "店员说的理由", "怎么确认")):
        c = dict(找对=0, 漏掉留空=0, 找错=0, 该空就空=0, 该空却填了=0)
        for i, w in want.items():
            g = got[i][n]
            if w[n] == "?": continue
            k = ("该空却填了" if g else "该空就空") if w[n] is None else ("找对" if re.search(w[n], g) else "找错") if g else "漏掉留空"
            c[k] += 1
            if k in ("找错", "该空却填了", "漏掉留空"): print("  ", i, name, k, g or "", "| 应", w[n])
        print(name, c)


if __name__ == "__main__":
    print(hashlib.sha256(repr((FIRST, SECOND)).encode()).hexdigest()[:12])
    if len(sys.argv) > 2: main(sys.argv[1] == "第二批", sys.argv[2])
