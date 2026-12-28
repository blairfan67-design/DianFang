"""每次演示使用一份临时副本，正式库、留存数据及其备份都不会被演示修改。"""
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile

import retail_shops as shops

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "data" / "店有方模拟数据" / "05_演示库"


def configure(folder):
    for entry in [*(f"retail_{s}.db" for s in shops.SHOPS), "全天录音/days.db", "恢复点.csv"]:
        if not (PACK / entry).is_file():
            raise FileNotFoundError(f"演示资料缺少 {entry}，已停止。")
    shutil.copytree(PACK, folder)
    os.environ.update(COGTRACE_DEMO_DIR=str(folder),
                      COGTRACE_RETAIL_DB=str(folder / "retail.db"),
                      COGTRACE_DAY_DIR=str(folder / "全天录音"))
    os.environ.pop("COGTRACE_BACKUP_DIR", None)


def main():
    os.chdir(ROOT)
    with tempfile.TemporaryDirectory(prefix="dianyoufang-") as tmp:
        configure(Path(tmp) / "演示副本")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        print("店有方 · 模拟演示    http://127.0.0.1:" + port, flush=True)
        print("请勿录入真实资料。保留本窗口，按 Control+C 结束，演示期间的更改将清除。", flush=True)
        try:
            subprocess.run([sys.executable, "-B", "-m", "streamlit", "run", "tools/demo_view.py",
                            "--server.address=127.0.0.1", "--server.port=" + port,
                            "--server.headless=false", "--browser.gatherUsageStats=false"], check=True)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
