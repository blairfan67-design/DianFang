#!/bin/zsh
# 没有模型也能核对台账和手工发布。
cd "${0:A:h}" || exit 1
if [[ ! -x .venv/bin/python ]]; then
  echo "缺少本地 Python 环境，请先按门店版说明安装依赖。"
  exit 1
fi
url=http://127.0.0.1:8503
show() {  # Safari 18.4 以前的版本打开是空白页，所以先找 Chrome 和 Edge
  open -a "Google Chrome" "$url" 2>/dev/null || open -a "Microsoft Edge" "$url" 2>/dev/null || {
    open "$url"
    echo "如果页面是空白的，请安装 Chrome，或把 Safari 更新到 18.4 以上。"
  }
}
if curl --noproxy '*' -fs -m 1 "$url/_stcore/health" >/dev/null; then
  show
  exit
fi
if ! curl --noproxy '*' -fs -m 2 http://127.0.0.1:11434/api/version >/dev/null; then
  ollama=$(command -v ollama || print -r -- ~/.local/bin/ollama)
  if [[ -x $ollama ]]; then
    OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 "$ollama" serve >/dev/null 2>&1 &
  else
    echo "没有找到 Ollama，启用手工核对。"
  fi
fi
echo "店有方 · 店长工作台  $url"
echo "请保留这个窗口，按 Control+C 结束页面服务。"
(for i in {1..20}; do
  if curl --noproxy '*' -fs -m 1 "$url/_stcore/health" >/dev/null; then
    show
    exit
  fi
  sleep 1
done) &
exec .venv/bin/python -B -m streamlit run retail_app.py --server.port 8503 --server.address 127.0.0.1 --server.headless true --browser.gatherUsageStats false
