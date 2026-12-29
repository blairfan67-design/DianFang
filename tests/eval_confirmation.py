"""实际重听四店五日的 20 份 M4A，独立临时库。运行 python tests/eval_confirmation.py 新输出目录。"""
import csv
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import day_audio as audio
import day_proof as proof
import retail_data as data
import retail_shops as shops


def evaluate(base, output, tmp):
    output.mkdir(parents=True, exist_ok=False)
    with (base / "音频清单.csv").open(encoding="utf-8-sig") as f:
        hashes = {row["相对路径"]: row["SHA256"] for row in csv.DictReader(f)}
    clips = sorted(base.glob("01_四店五日/*/*/录音/重点对话.m4a"))
    assert len(clips) == 20
    adopted = suggested = business = missed = 0
    for file in clips:
        folder = file.parent
        shop, day = file.parents[2].name, file.parents[1].name
        assert sha256(file.read_bytes()).hexdigest() == hashes[str(file.relative_to(base))]
        with file.open("rb") as f:
            i = audio.add(day, shop, "M01", shops.SHOPS[shop]["open"] * 3600, [(file.name, f)])
        audio.run(i)
        result = audio.get(i)
        assert result["state"] == "完成" and result["lines"]
        path = tmp / f"{shop}.db"
        data.prepare(path, shop)
        cfg = shops.load(path, shop)
        stamp = date.fromisoformat(day)
        for group, files in (("客流", ("分时客流",)), ("收银与库存", ("收银小票", "库存快照"))):
            values = [(folder.parent / "经营" / f"{name}.csv").read_bytes() for name in files]
            data.save(path, stamp, cfg, group, values)
        inputs, _, errors = data.load(path, stamp, cfg)
        assert not errors, errors
        good = [m for m in result["moments"] if m["state"] == "做了"]
        for m in good:
            raw = [r for r in result["lines"] if m["first"] <= r["id"] <= m["last"]]
            assert not m["proof"] or any(m["proof"] in r["text"] for r in raw)
            assert m["proof_edit"] is None
            m["business"] = proof.business(result, m, raw, inputs, cfg)
        adopted += any(m["proof"] for m in good)
        suggested += any(json.loads(m["proof_info"])["choices"] for m in good)
        business += any(m["business"] for m in good)
        missed += not good
        (output / f"{shop}_{day}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
        print(shop, day, [(m["kind"], m["proof"], m["proof_info"]) for m in result["moments"]], flush=True)
    print(f"共 {len(clips)} 段，自动填入 {adopted} 段，有候选 {suggested} 段，未识别做法 {missed} 段，有经营参考 {business} 段。")
    print("逐字引用只能证明来自转写。还须对照原始脚本复核含义和听写错误。")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("用法 python tests/eval_confirmation.py 新输出目录")
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["COGTRACE_DAY_DIR"] = tmp
        os.environ.pop("COGTRACE_BACKUP_DIR", None)  # 备份也只放在临时库旁边
        evaluate(ROOT / "data/店有方模拟数据", Path(sys.argv[1]), Path(tmp))
