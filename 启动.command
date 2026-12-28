#!/bin/zsh
# 双击启动。模型和页面都只对这台电脑开放。已经开着的不会重复开。
cd "${0:A:h}" || exit 1
ollama=$(command -v ollama || print -r -- ~/.local/ollama-*/ollama(N[-1]))
if ! curl -s --noproxy '*' -o /dev/null http://127.0.0.1:11434/api/version; then
  [[ -x $ollama ]] || { echo "没找到 Ollama，请先安装"; exit 1 }
  OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 "$ollama" serve >/dev/null 2>&1 &
  echo "正在打开本地模型…"; sleep 3
fi
if curl -s --noproxy '*' -o /dev/null http://127.0.0.1:8501/; then
  echo "页面已经开着"; open http://127.0.0.1:8501
  wait
else
  (sleep 3; open http://127.0.0.1:8501) &
  echo "用的时候不要关这个窗口。"
  .venv/bin/python -m streamlit run app.py
fi
