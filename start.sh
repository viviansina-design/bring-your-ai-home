#!/bin/bash
# 启动 AI 伙伴本地服务（聊天App + 家长后台）。MacBook/mini 通用。
ROOT="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$ROOT/data"          # 数据库、日志、音频（已被 .gitignore 忽略）
cd "$ROOT/app"
export PATH="$ROOT/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
unset https_proxy http_proxy all_proxy HTTPS_PROXY HTTP_PROXY ALL_PROXY
export HF_HUB_OFFLINE=1        # 模型全部本地加载，不访问外网
export NO_PROXY="localhost,127.0.0.1"

# 确保 Ollama 引擎在跑（单槽位=缓存命中，回复快10倍）
if ! curl -s --max-time 2 http://127.0.0.1:11434/api/version > /dev/null; then
  OLLAMA_FLASH_ATTENTION=1 OLLAMA_NUM_PARALLEL=1 \
    nohup ollama serve > "$ROOT/data/ollama.log" 2>&1 &
  sleep 2
fi

# 语音依赖装了才激活（开源用户不一定装语音）
[ -f "$ROOT/voice/.venv/bin/activate" ] && source "$ROOT/voice/.venv/bin/activate"

# HTTPS（iPhone/iPad 麦克风需要安全连接）——只做加密转发，不另起大脑进程
if [ -f "$ROOT/certs/cert.pem" ]; then
  python "$ROOT/app/tls_proxy.py" >> "$ROOT/data/https.log" 2>&1 &
fi

# HTTP（本机和调试用）
exec uvicorn server:app --host 0.0.0.0 --port 8434
