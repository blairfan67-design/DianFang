"""只供店有方模拟演示启动器使用。"""
import os
from pathlib import Path
import sys
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import retail_app


def main():
    folder = Path(os.environ.get("COGTRACE_DEMO_DIR", ""))
    if (not folder.is_absolute() or folder.name != "演示副本"
            or not (folder / "恢复点.csv").is_file()
            or os.environ.get("COGTRACE_RETAIL_DB") != str(folder / "retail.db")
            or os.environ.get("COGTRACE_DAY_DIR") != str(folder / "全天录音")
            or os.environ.get("COGTRACE_BACKUP_DIR")):
        st.error("没有独立的演示副本，请双击「店有方模拟演示.command」启动。")
        st.stop()
    st.info("模拟演示　·　四店五日均为虚构数据。关闭服务后更改会清除，请勿录入真实资料。")
    retail_app.main()


if __name__ == "__main__":
    main()
