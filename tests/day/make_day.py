"""造一段模拟的门店全天录音。全部是合成声音和编的对话，不含真人。
用法：python tests/day/make_day.py 输出.m4a [小时数=8] [文创店|非遗店|科技馆]。答案写在下面 DAYS 里，同时存到 输出.json。"""
import concurrent.futures
import json
import pathlib
import random
import subprocess
import sys
import tempfile
import wave

import numpy as np

RATE = 16000
# 其余系统声音发音不准（同一句话干净录音也只能听对八成），所以店员用 Tingting，顾客用 Grandpa，同事用 Meijia。
S, C, D = "Tingting", "Grandpa (Chinese (China mainland))", "Meijia"
E = C
# (开始时间占全天的比例, 应该归到哪类；None 表示没有可学的做法, 对话)
DAY = [
    (.03, "补货陈列", [(S, "昨天帆布袋卖掉二十个，货架上只剩三个了。我先对一下库存数，再把后仓那箱搬出来补上。"), (S, "好，数对上了，帆布袋已经补满，放在进门第一排。")]),
    (.10, "推荐销售", [(C, "你好，我想买个礼物，不知道选什么。"), (S, "您是送给谁的？大概想花多少钱？"), (C, "送外地朋友，一百块以内吧。"), (S, "那这两样比较合适，一个是扎染方巾，一个是冰箱贴套装，都好带上飞机。"), (C, "方巾挺好的，就要这个。")]),
    (.22, "高峰分流", [(S, "现在排了九个人了。小周，你有收银权限，麻烦去开二号台。"), (D, "好，我马上过去。"), (S, "只买一件的顾客请跟我到二号台，这边会快一点。"), (S, "好了，现在队伍只剩三个人了。")]),
    (.34, "收银复核", [(C, "我这边已经扣款了，你们机器怎么没反应？"), (S, "您先别再付了，我用订单号查一下到账没有。"), (S, "查到了，钱已经到账，我给您补打一张小票。")]),
    (.47, "退换货", [(C, "这个杯子我昨天买的，回去发现有个裂口，能换吗？"), (S, "可以的，我先看一下小票和杯子的裂口。"), (S, "确实是我们的问题，我给您换一个新的，您当面检查一下。"), (C, "好的，这个没问题，谢谢。")]),
    (.58, None, [(C, "可以退这个本子吗？"), (S, "退货的事已经处理了。")]),
    (.66, "推荐销售", [(E, "有没有适合小朋友的？"), (S, "小朋友多大了？平时喜欢画画还是拼东西？"), (E, "六岁，喜欢画画。"), (S, "那您看看这个填色明信片，六岁可以自己完成。")]),
    (.74, None, [(S, "刚才那单机器没反应，我没查订单，直接让顾客又付了一次。")]),
    (.83, None, [(S, "晚点人多的话，我打算叫小周来开二号台。")]),
]
# 下面两天在规则定好以后才第一次跑，成绩见 docs/全天录音实测.md
CRAFT = [
    (.05, "讲解体验", [(C, "这个黑色的铜盒子上面怎么有银色的花？"), (S, "这叫乌铜走银，是云南的老手艺。师傅先在铜上刻花纹，再把银水填进去。"), (S, "您可以用手摸一下，花纹和铜面是平的。")]),
    (.15, "讲解体验", [(C, "我想试试扎染，但是我不会。"), (S, "没关系，我先扎一个给您看。布这样对折，再用皮筋绑紧。"), (S, "现在您自己绑一个，绑得越紧，白色的花纹越清楚。")]),
    (.27, "推荐销售", [(C, "我想送给外国朋友，选哪个好？"), (S, "他平时喜欢摆在家里，还是喜欢能用的东西？"), (C, "能用的吧。"), (S, "那推荐这条手工围巾，盒子里有英文介绍，朋友能看懂。")]),
    (.38, "退换货", [(C, "这个瓦猫的耳朵磕掉了一点，能退吗？"), (S, "我先核对一下您的小票，再拍张照片登记。"), (S, "好，确认是运输时碰坏的，钱已经原路退给您了。")]),
    (.50, "高峰分流", [(S, "体验桌已经坐满了，后面还有两家人在等。"), (S, "我先给每家发一个号，等的时候可以去看刺绣，到号了我来叫你们。"), (S, "小李，你去把里面那张空桌子也打开。")]),
    (.60, None, [(D, "上午那个投诉怎么样了？"), (S, "已经解决了。")]),
    (.70, "补货陈列", [(S, "扎染的蓝布只剩两块，下午还有一场体验。"), (S, "我数了一下，后仓还有十块，先拿六块出来放到体验桌旁边。")]),
    (.80, None, [(S, "刚才那位客人要退货，我忘了看小票就直接退了。")]),
    (.90, None, [(S, "下次再来团队，我计划先给他们分成两组。")]),
]
TECH = [
    (.04, "补货陈列", [(S, "开馆前我检查一下货架，机器人模型缺了四个。"), (S, "我从后仓拿四个补上，再把价格牌摆正。")]),
    (.14, "高峰分流", [(S, "两个旅行团一起到了，体验区门口全是人。"), (S, "我请一团先去二楼看展品，二团留在这里体验，二十分钟后两边交换。"), (S, "小张，麻烦你带一团上楼。")]),
    (.26, "讲解体验", [(C, "这个机器人为什么会躲开我的手？"), (S, "它前面有一个传感器，能量出您的手离它多远，太近了就会转弯。"), (S, "您把手慢慢靠近，看看它在哪里停下来。")]),
    (.37, "收银复核", [(C, "我买了两张票，手机上扣了两次钱。"), (S, "您把付款记录给我看一下，我在后台查一下这两笔。"), (S, "确实多扣了一笔，我现在帮您申请退回，单子您拿好。")]),
    (.48, "推荐销售", [(C, "孩子看完很喜欢，有没有能带回家玩的？"), (S, "孩子几年级了？以前拼过电路吗？"), (C, "三年级，没有拼过。"), (S, "那先从这个小风扇套装开始，不用焊接，半小时就能拼好。")]),
    (.58, None, [(C, "刚才的机器坏了。"), (S, "嗯，那个弄好了。")]),
    (.68, "退换货", [(C, "这个小车打开就不会动，我想换一个。"), (S, "我先装上新电池试一下。"), (S, "还是不动，确实有问题，我给您换一个，当面试好了您再走。")]),
    (.79, None, [(S, "刚才人太多，我没通知二楼的同事，结果两个团撞在一起了。")]),
    (.90, None, [(S, "如果明天还是这么多人，我准备要多放两条隔离带。")]),
]
DAYS = {"文创店": DAY, "非遗店": CRAFT, "科技馆": TECH}
CHAT = [[(C, "请问洗手间在哪里？"), (S, "出门右转，走到头就是。")], [(D, "中午吃什么？"), (S, "随便吧，昨天那家米线还不错。")],
        [(C, "这个多少钱？"), (S, "三十八块。"), (C, "好的，我再看看。")], [(S, "欢迎光临，随便看看。")],
        [(E, "你们几点关门？"), (S, "晚上七点。")], [(D, "今天外面好热啊。"), (S, "是啊，下午可能要下雨。")],
        [(C, "可以拍照吗？"), (S, "可以拍，不要开闪光灯就行。")], [(D, "你周末去哪里玩了？"), (S, "去滇池边上走了走，人特别多。"), (D, "我在家睡了一整天，哪里都没去。")],
        [(C, "麻烦给我一个袋子。"), (S, "好的，袋子在这里。"), (C, "谢谢。"), (S, "慢走，欢迎下次再来。")]]


def speak(job):
    voice, text, folder, n = job
    out = pathlib.Path(folder) / f"{n}.wav"
    subprocess.run(["/usr/bin/say", "-v", voice, "-o", str(out), "--data-format=LEI16@16000", text], check=True)
    with wave.open(str(out)) as w:
        return (voice, text), np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32)


def main(out, hours=8.0, shop="文创店"):
    day = DAYS[shop]
    rng = random.Random(7)
    total = int(hours * 3600 * RATE)
    said = sorted({x for _, _, talk in day for x in talk} | {x for talk in CHAT for x in talk})
    with tempfile.TemporaryDirectory() as d, concurrent.futures.ThreadPoolExecutor(4) as pool:
        clip = dict(pool.map(speak, [(v, t, d, n) for n, (v, t) in enumerate(said)]))
    events = [(int(at * total), kind, talk) for at, kind, talk in day]
    busy = [(a - 90 * RATE, a + 120 * RATE) for a, _, _ in events]
    for _ in range(int(hours * 45)):  # 每小时约 45 段闲聊和问路
        a = rng.randrange(0, total - 60 * RATE)
        if all(not lo < a < hi for lo, hi in busy):
            events.append((a, "闲聊", rng.choice(CHAT)))
            busy.append((a - 25 * RATE, a + 25 * RATE))
    events.sort(key=lambda e: e[0])
    marks, truth = [], []
    for a, kind, talk in events:
        p = a
        for who in talk:
            marks.append((p, clip[who]))
            truth.append({"秒": round(p / RATE, 1), "类": kind, "话": who[1], "店员": who[0] == S})
            p += len(clip[who]) + int(rng.uniform(.4, 1.2) * RATE)
    enc = subprocess.Popen([str(pathlib.Path.home() / ".local/bin/ffmpeg"), "-v", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-b:a", "32k", out], stdin=subprocess.PIPE)
    noise, block, i = np.random.default_rng(7), 60 * RATE, 0
    for at in range(0, total, block):
        n = min(block, total - at)
        w = noise.normal(0, 1, n + 7).astype(np.float32)
        x = np.convolve(w, np.ones(8) / 8, "valid")[:n] * 330 * (1 + .5 * np.sin(at / total * 12))  # 忽大忽小的店内底噪
        for p, c in marks:
            if p < at + n and p + len(c) > at:
                lo, hi = max(p, at), min(p + len(c), at + n)
                x[lo - at:hi - at] += c[lo - p:hi - p] * .45
        enc.stdin.write(np.clip(x, -32768, 32767).astype("<i2").tobytes())
    enc.stdin.close()
    assert enc.wait() == 0
    pathlib.Path(out).with_suffix(".json").write_text(json.dumps(truth, ensure_ascii=False, indent=1))
    print(f"{hours} 小时，{len(events)} 段对话，说话 {sum(len(c) for _, c in marks) / RATE / 60:.1f} 分钟")


if __name__ == "__main__":
    main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 8.0, *sys.argv[3:4])
