"""为店有方四家模拟门店合成短对话和班次摘录。运行 python -m tools.demo_voice 输出目录。"""
import csv
import json
import os
import subprocess
import sys
import tempfile
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import asr
from tools.demo_cases import cases
from tools.demo_ops import PROFILES

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests/stores'))
import scenes
import scenes_final

RATE = 16000
VOICE = {"店员": "Tingting", "顾客": "Grandpa (Chinese (China mainland))", "同事": "Meijia"}
ROLE = {"客": "顾客", "店": "店员", "同": "同事"}


def speak(task):
    folder, j, (role, text) = task
    file = folder / f"{j}.wav"
    subprocess.run(["say", "-v", VOICE[role], "-o", file, "--data-format=LEI16@16000", text],
                   check=True, timeout=30)
    with wave.open(str(file)) as f:
        out = np.frombuffer(f.readframes(f.getnframes()), "<i2")
    assert len(out) and np.max(abs(out.astype(float))) > 400
    return out


def encode(file, wav):
    tmp = file.with_suffix(".part.m4a")
    subprocess.run([asr.ffmpeg(), "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(RATE),
                    "-ac", "1", "-i", "-", "-b:a", "48k", "-movflags", "+faststart", str(tmp)],
                   input=np.clip(wav, -32767, 32767).astype("<i2").tobytes(), check=True, timeout=90)
    tmp.replace(file)


def tasks(base):
    for no, shop in enumerate(PROFILES, 1):
        old = scenes.SCENES[shop] + scenes_final.SCENES[shop]
        for i, case in enumerate(cases(shop)):
            d = f"2026-12-{24+i}"
            folder = base / "01_四店五日" / shop / d / "录音"
            items = [(f"D{no}-{i+1}", case["turns"])]
            items.extend((c[0], [(ROLE[r], text) for r, text in c[4]]) for c in old[i::5])
            yield shop, d, folder, case, items


def record(task):
    shop, d, folder, case, items = task
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(sum(map(ord, shop+d)))
    lines = []
    # 重点对话在两种音频的开头，场景间留出比工作台 40 秒分段门槛更长的间隔。
    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        for i, (key, turns) in enumerate(items):
            if i:
                parts.append(np.zeros(46*RATE, dtype="int16"))
            else:
                parts.append(np.zeros(RATE, dtype="int16"))
            for role, text in turns:
                at = sum(map(len, parts))/RATE
                v = speak((Path(tmp), len(lines), (role, text)))
                lines.append((key, f"{at:.2f}", role, text))
                parts.extend((v, np.zeros(int(.55*RATE), dtype="int16")))
            if not i:
                encode(folder / "重点对话.m4a", np.concatenate(parts)*.70)
    voice = np.concatenate(parts)
    noisy = voice*.62 + rng.normal(0, 85, len(voice))
    encode(folder / "班次摘录.m4a", noisy)
    with (folder / "分角色脚本.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["场景编号", "起始秒", "角色", "原始台词"])
        w.writerows(lines)
    return (shop, d, len(lines), round(len(voice)/RATE, 2))


def analyze(base):
    """真转写、真提炼。只处理模拟重点对话，临时音频和数据库全部重定向。"""
    import day_audio as audio
    import retail_shops as shops
    out = base / "05_演示库" / "全天录音"
    os.environ['COGTRACE_DAY_DIR'] = str(out.resolve())
    for shop, d, folder, case, _ in tasks(base):
        clip = folder / "重点对话.m4a"
        target = folder / "本机实测.json"
        prior = next((s for s in audio.days() if s["day"] == d and s["shop"] == shop), None)
        if prior and prior["source"] != "模拟录音":
            raise ValueError("演示目录含其他来源的录音，已停止。请另选新的输出目录。")
        if prior and target.exists() and (folder / "本机转写.txt").exists():
            continue
        if prior:
            i = prior["id"]
        else:
            with clip.open("rb") as f:
                i = audio.add(d, shop, "M01", shops.SHOPS[shop]["open"]*3600, [(clip.name, f)])
            with audio.closing(audio.connect()) as con:
                audio.put(con, i, source="模拟录音")
        if not prior or prior['state'] != '完成':
            audio.run(i)
        result = audio.get(i)
        assert result["state"] == "完成" and result["lines"]
        target.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        (folder / "本机转写.txt").write_text("".join(
            f"{audio.clock(result, r['at'])}  {r['text']}\n" for r in result["lines"]))
        print(shop, d, len(result["lines"]), [m["kind"] for m in result["moments"]], flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    base = Path(sys.argv[1])
    if "--analyze" in sys.argv:
        analyze(base)
    else:
        with ThreadPoolExecutor(3) as pool:
            for r in pool.map(record, tasks(base)):
                print(r, flush=True)
