#!/usr/bin/env bash
# OpenShorts 本地启动脚本（免 Docker）
# 用法：
#   bash start_local.sh          # 启动后端(8080) + 前端(5175)
#   bash start_local.sh stop     # 停止本脚本启动的进程
set -u

PROJECT_DIR="/Users/leon/Documents/DevProjects/openshorts"
BACKEND_PORT=8080
FRONTEND_PORT=5175
PID_FILE="/tmp/openshorts_pids"

cd "$PROJECT_DIR" || { echo "项目目录不存在: $PROJECT_DIR"; exit 1; }

if [ "${1:-}" = "stop" ]; then
  if [ -f "$PID_FILE" ]; then
    while read -r pid; do
      [ -n "$pid" ] && kill "$pid" 2>/dev/null && echo "killed $pid"
    done < "$PID_FILE"
    rm -f "$PID_FILE"
  fi
  echo "已发送停止信号。"
  exit 0
fi

# 后端：uvicorn（宿主端口 8080，避开被占用的 8000）
# 用 venv 里的绝对路径：`. activate` 在 `set -u` 下会静默失败，
# 表现为 uvicorn: command not found。
# 用 `python -m uvicorn` 而不是 bin/uvicorn：入口脚本的 shebang 常指向
# 已不存在的 .venv312，会报 "No such file or directory"。
VENV_BIN="$PROJECT_DIR/.venv/bin"
[ -x "$VENV_BIN/python" ] || { echo "缺少 $VENV_BIN/python，先建 venv"; exit 1; }
( cd "$PROJECT_DIR" && \
  env -u PYTHONPATH -u NODE_OPTIONS "$VENV_BIN/python" -m uvicorn app:app --host 0.0.0.0 --port "$BACKEND_PORT" ) \
  > /tmp/openshorts_backend.log 2>&1 &
BACKEND_PID=$!

# 前端：Vite dev server，代理 /api 等到本地后端
( cd "$PROJECT_DIR/dashboard" && \
  VITE_PROXY_TARGET="http://127.0.0.1:$BACKEND_PORT" \
  npx --yes vite --port "$FRONTEND_PORT" --host ) \
  > /tmp/openshorts_frontend.log 2>&1 &
FRONTEND_PID=$!

echo "$BACKEND_PID" > "$PID_FILE"
echo "$FRONTEND_PID" >> "$PID_FILE"

echo "后端已启动  : http://localhost:$BACKEND_PORT  (pid $BACKEND_PID)"
echo "前端已启动  : http://localhost:$FRONTEND_PORT  (pid $FRONTEND_PID)"
echo "访问 UI    : http://localhost:$FRONTEND_PORT"
echo "停止服务    : bash start_local.sh stop"
