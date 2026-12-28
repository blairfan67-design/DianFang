"""真转写。用系统合成的声音，转写进程被禁止联网。只看意思会反过来的关键词有没有听对。"""
import pathlib, subprocess, sys, tempfile, time
R = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R))
import asr
CASES = [("Tingting", 0, "员工没有答应客户，先问最晚几点要。", ["没有答应", "最晚几点"]),
         ("Eddy (Chinese (China mainland))", 0, "主管说，以后不要直接承诺当天送到。", ["不要", "承诺", "当天"]),
         ("Shelley (Chinese (China mainland))", 0, "客户周五前必须收到，原款最早下周一到货。", ["周五前", "下周一"]),
         ("Grandpa (Chinese (China mainland))", 0, "二零一现在还没验收，不能保证四点前入住。", ["没验收", "不能保证"]),
         ("Tingting", .02, "他没问时间，就说明天一定到。", ["没问", "明天一定"]),
         ("Reed (Chinese (China mainland))", .05, "员工查了库存，发现不够，就没给客户下单。", ["不够", "没给"])]
ok = n = 0
with tempfile.TemporaryDirectory() as d:
    f = lambda *a: subprocess.run([asr.ffmpeg(), "-v", "error", "-y", *a], check=True)
    for k, (voice, noise, text, keys) in enumerate(CASES):
        a, w = f"{d}/{k}.aiff", f"{d}/{k}.m4a"
        subprocess.run(["say", "-v", voice, "-o", a, text], check=True)
        f("-i", a, "-f", "lavfi", "-i", f"anoisesrc=a={noise or .0001}:d=30", "-filter_complex", "amix=inputs=2:duration=first:normalize=0", w)
        t = time.time(); _, s = asr.listen(pathlib.Path(w).read_bytes(), d); said = "".join(x["text"] for x in s)
        good = sum(x in said for x in keys); ok += good; n += len(keys)
        print(f"   {good}/{len(keys)} {voice}{' 加噪音' if noise else ''} {time.time() - t:.1f} 秒 | {said}")
    f("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "3", f"{d}/q.wav"); f("-f", "lavfi", "-i", "anoisesrc=a=0.05:d=4", f"{d}/n.wav")
    for name, data in (("静音", pathlib.Path(f"{d}/q.wav").read_bytes()), ("只有噪音", pathlib.Path(f"{d}/n.wav").read_bytes()), ("坏文件", b"not audio")):
        try: print(f"   {name} → 听成了 {[x['text'] for x in asr.listen(data, d)[1]]}")
        except asr.Unheard as e: print(f"   {name} → {e}")
    assert not list(pathlib.Path(d).glob("录音-*"))
print(f"关键词听对 {ok}/{n}；临时录音已删除")
