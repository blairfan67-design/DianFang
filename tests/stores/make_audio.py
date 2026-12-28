"""把四家店的对话做成录音，并做几种困难条件。用法：python tests/stores/make_audio.py 输出文件夹"""
import concurrent.futures, json, pathlib, random, subprocess, sys, tempfile, wave
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[1] / "day"), str(pathlib.Path(__file__).resolve().parent)]
import numpy as np
from make_day import CHAT, RATE
from scenes import SCENES
STD = {"店": "Tingting", "客": "Grandpa (Chinese (China mainland))", "同": "Meijia"}
# 名字: (店, 分钟, 店员声音, 语速, 底噪, 说话音量, 附加)
SET = {f"普通_{s}": (s, 40, "Tingting", None, 330, .45, "") for s in SCENES}
K = "咖啡研究院"
SET |= {"很吵": (K, 25, "Tingting", None, 2600, .45, ""), "有背景音乐": (K, 25, "Tingting", None, 330, .45, "音乐"), "旁边有人聊天": (K, 25, "Tingting", None, 330, .45, "人声"),
        "说得快": (K, 25, "Tingting", 300, 330, .45, ""), "离得远声音小": (K, 25, "Tingting", None, 330, .06, ""), "台湾口音": (K, 25, "Meijia", None, 330, .45, "")}


def speak(voice, rate, text, f):
    subprocess.run(["/usr/bin/say", "-v", voice, *(["-r", str(rate)] if rate else []), "-o", str(f), "--data-format=LEI16@16000", text], check=True)
    with wave.open(str(f)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32)


def build(name, folder):
    shop, minutes, staff, rate, noise, gain, extra = SET[name]
    rng, npr = random.Random(name), np.random.default_rng(5)
    total = minutes * 60 * RATE
    x = np.convolve(npr.normal(0, 1, total + 7), np.ones(8) / 8, "valid").astype(np.float32) * noise
    truth, voices = [], {**STD, "店": staff}
    with tempfile.TemporaryDirectory() as d:
        say = lambda who, t: speak(voices[who], rate, t, pathlib.Path(d) / "x.wav")
        slots = np.linspace(20, minutes * 60 - 70, len(SCENES[shop]))
        spoken = np.zeros(total, np.float32)
        for at, (i, _, _, _, talk) in zip(slots, SCENES[shop]):
            p = int(at * RATE)
            for who, t in talk:
                c = say(who, t)
                spoken[p:p + len(c)] += c[:max(0, total - p)]
                truth.append(dict(秒=round(p / RATE, 1), 号=i, 话=t))
                p += len(c) + int(rng.uniform(.4, 1) * RATE)
        if extra == "音乐":
            n = np.arange(total) / RATE
            for k, f in enumerate((262, 330, 392, 523)):
                x += 700 * np.sin(2 * np.pi * f * n) * (np.floor(n * 2).astype(int) % 4 == k)
        if extra == "人声":
            t = "今天天气不错，我们等一下去公园走走，然后回家做饭，晚上还要看电视，明天早点起来。"
            c = speak("Grandma (Chinese (China mainland))", None, t, pathlib.Path(d) / "y.wav") * .15
            for p in range(0, total - len(c), len(c) + 3 * RATE):
                x[p:p + len(c)] += c
    x += spoken * gain
    p = subprocess.Popen([str(pathlib.Path.home() / ".local/bin/ffmpeg"), "-v", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-b:a", "32k", f"{folder}/{name}.m4a"], stdin=subprocess.PIPE)
    p.communicate(np.clip(x, -32768, 32767).astype("<i2").tobytes())
    rms = lambda v: float(np.sqrt((v ** 2).mean()))
    loud = spoken[np.abs(spoken) > 200] * gain
    pathlib.Path(f"{folder}/{name}.json").write_text(json.dumps(dict(店=shop, 分钟=minutes, 信噪比=round(20 * np.log10(rms(loud) / rms(x - spoken * gain)), 1), 句=truth), ensure_ascii=False))
    return name


if __name__ == "__main__":
    pathlib.Path(sys.argv[1]).mkdir(exist_ok=True)
    with concurrent.futures.ProcessPoolExecutor(3) as pool:
        for n in pool.map(build, SET, [sys.argv[1]] * len(SET)):
            print("好了", n, flush=True)
