# 店有方模拟数据

本机数据目录是 `data/店有方模拟数据`。双击其中的「打开数据目录.html」浏览本地资料。演示和日常使用是同一个入口，双击项目根目录的「门店工作台.command」。`data/现场演示文件/店名` 里按日期分了三个文件夹：1 是先存进工作台的前几天，2 用来自己试，3 留给现场。把同一个文件夹里的文件一起拖进「门店总览」，点「开始分析」。想重来一遍，在页面底部「切换营业日 · 下载样表与导入数据」里清空这一天。请勿录入真实资料。

录音、汇总文件及 SQLite 库只在本地保存。Git 中只保留生成工具。完整档案可从桌面压缩包解压到项目的 data 目录。已有同名文件夹时请另存一份，避免覆盖。

## 在另一台 Mac 上生成新的四店样例

从项目根目录运行，使用空目录。需安装项目依赖、系统中文语音、ffmpeg 以及工作台的本地语音和文字模型。

```zsh
umask 077
export DEMO_ROOT="$(mktemp -d)"
.venv/bin/python -B -c 'from pathlib import Path; import os; from tools.demo_ops import generate; generate(Path(os.environ["DEMO_ROOT"]) / "01_四店五日")'
.venv/bin/python -B -m tools.demo_months "$DEMO_ROOT/06_五个月度考核"
.venv/bin/python -B -m tools.demo_voice "$DEMO_ROOT"
.venv/bin/python -B -m tools.demo_voice "$DEMO_ROOT" --analyze
.venv/bin/python -B -m tools.demo_pack "$DEMO_ROOT"
open "$DEMO_ROOT"
```

将生成好的 01、05、06 三个文件夹复制至新的本机数据目录即可浏览。这些命令只生成新样例与演示库。历史测试记录、当次模型输出、离线网页和清单请从完整档案中读取。模型转写和分类可能随本机环境而变化。
