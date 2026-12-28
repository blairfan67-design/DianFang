"""本地转写。借用这台电脑上已有的 MLX Whisper 环境，单独开一个被系统禁止联网的进程；音频用完就删。"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import wave
from array import array

TYPES = ["wav", "mp3", "m4a", "aac", "webm", "ogg"]
MAX_SECONDS = 300
NO_NET = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]
WORKER = """import json, sys, mlx_whisper
r = mlx_whisper.transcribe(sys.argv[1], path_or_hf_repo=sys.argv[2], language="zh", temperature=0.0, condition_on_previous_text=False, initial_prompt="以下是普通话的句子，用简体中文。")
print("@@" + json.dumps([[s["start"], s["end"], s["text"], s["no_speech_prob"], s["avg_logprob"]] for s in r["segments"]], ensure_ascii=False))"""


class Unheard(ValueError):
    pass


def python():
    return pathlib.Path(os.environ.get("COGTRACE_ASR_PYTHON") or pathlib.Path.home() / "edit-study/.venv/bin/python")


def weights():
    """含 config.json 和 weights.safetensors 的本机文件夹；没有就返回 None，不去下载。"""
    if os.environ.get("COGTRACE_ASR_MODEL"):
        found = [pathlib.Path(os.environ["COGTRACE_ASR_MODEL"])]
    else:
        found = (pathlib.Path.home() / ".cache/huggingface/hub/models--mlx-community--whisper-large-v3-turbo/snapshots").glob("*")
    return next((p for p in found if (p / "config.json").is_file() and (p / "weights.safetensors").is_file()), None)


def ffmpeg():
    p = shutil.which("ffmpeg") or pathlib.Path.home() / ".local/bin/ffmpeg"
    return str(p) if os.access(p, os.X_OK) else None


def missing():
    """缺什么。空字符串表示可以转写。"""
    for ok, what in ((python().exists(), "转写环境"), (weights(), "语音模型"), (ffmpeg(), "ffmpeg"), (os.path.exists(NO_NET[0]), "系统的断网隔离工具")):
        if not ok:
            return f"没找到{what}"
    return ""


def _run(cmd, timeout):
    env = {"PATH": f"{pathlib.Path(ffmpeg()).parent}:/usr/bin:/bin", "HOME": str(pathlib.Path.home()), "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"}
    try:
        return subprocess.run([*NO_NET, *cmd], capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired as e:
        raise Unheard("转写太久，已停止。请剪短一些，或者直接拖文字稿") from e


def tidy(text):
    """只统一标点，不改字。"""
    text = re.sub(r"(?<=[^\x00-\x7f]),|,(?=[^\x00-\x7f])", "，", text.strip())
    return re.sub(r"(?<=[^\x00-\x7f])\?", "？", re.sub(r"(?<=[^\x00-\x7f])!", "！", text))


def real(segs):
    """同一句连着出现三次以上，是模型对着噪音编的，整串去掉；提示语被念出来也去掉。"""
    out, i = [], 0
    while i < len(segs):
        j = i
        while j < len(segs) and segs[j]["text"] == segs[i]["text"]:
            j += 1
        if j - i < 3 and not re.fullmatch(r"(.{2,}?)[，。！？]?(\1[，。！？]?){2,}", segs[i]["text"]) and "以下是普通话的句子" not in segs[i]["text"]:
            out += segs[i:j]
        i = j
    return out


def clock(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}"


def listen(data, folder):
    """返回 (可播放的 wav, [{start, end, text}])。临时文件放在 folder 里，结束时删除。"""
    if why := missing():
        raise Unheard(f"{why}，不能转写。请直接拖文字稿")
    with tempfile.TemporaryDirectory(dir=folder, prefix="录音-") as d:
        src, wav = pathlib.Path(d) / "in", pathlib.Path(d) / "a.wav"
        src.write_bytes(data)
        r = _run([ffmpeg(), "-v", "error", "-nostdin", "-y", "-i", str(src), "-vn", "-ar", "16000", "-ac", "1", "-t", str(MAX_SECONDS + 1), str(wav)], 60)
        if r.returncode or not wav.exists():
            raise Unheard("录音打不开，可能已损坏")
        with wave.open(str(wav)) as w:
            seconds, loud = w.getnframes() / w.getframerate(), array("h", w.readframes(w.getnframes()))
        if seconds > MAX_SECONDS:
            raise Unheard(f"录音超过 {MAX_SECONDS // 60} 分钟，请剪短后再试")
        if seconds < .5 or max(map(abs, loud), default=0) < 300:
            raise Unheard("没听到声音，请检查麦克风")
        r = _run([str(python()), "-I", "-c", WORKER, str(wav), str(weights())], 180)
        line = next((x for x in r.stdout.splitlines() if x.startswith("@@")), None)
        if r.returncode or not line:
            raise Unheard("转写没有成功，请直接拖文字稿")
        segs = [{"start": round(a, 1), "end": round(min(b, seconds), 1), "text": tidy(t)} for a, b, t, quiet, sure in json.loads(line[2:]) if t.strip() and not (quiet > .6 and sure < -.8)]
        segs = real(segs)
        if not segs:
            raise Unheard("没听清有人说话")
        return wav.read_bytes(), segs


RISK = {"否定": r"没|不|别|未|无", "时间": r"[\d一二两三四五六七八九十几]+\s*(点|号|日|天|周|月|分钟|小时)|周[一二三四五六日天]|今天|明天|后天|上午|下午",
        "承诺": r"一定|肯定|保证|答应|没问题|马上"}


def risky(text):
    """听错一个字意思就反过来的地方。"""
    return [k for k, p in RISK.items() if re.search(p, text)]
