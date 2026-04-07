#!/usr/bin/env bash
# DBMaster 开发模式启动/重启脚本
# 用法:
#   ./scripts/dev.sh          # 启动前后端
#   ./scripts/dev.sh restart  # 重启前后端
#   ./scripts/dev.sh stop     # 停止前后端
#   ./scripts/dev.sh backend  # 仅重启后端
#   ./scripts/dev.sh frontend # 仅重启前端
#   ./scripts/dev.sh logs     # 实时查看日志

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND_LOG="/tmp/dbmaster_backend.log"
FRONTEND_LOG="/tmp/dbmaster_frontend.log"
BACKEND_PORT=5001
FRONTEND_PORT=3000

# ─── 颜色 ──────────────────────────────────────────────────
GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
ok()   { echo -e "${GREEN}✓${NC} $*"; }
info() { echo -e "${YELLOW}→${NC} $*"; }
err()  { echo -e "${RED}✗${NC} $*"; }

# ─── 工具函数 ──────────────────────────────────────────────
kill_port() {
    local port=$1
    local pids
    pids=$(lsof -ti:"$port" 2>/dev/null || true)
    if [ -n "$pids" ]; then
        echo "$pids" | xargs kill -9 2>/dev/null || true
        info "已停止端口 $port 上的进程"
    fi
}

wait_port() {
    local port=$1 name=$2 timeout=${3:-20}
    local i=0
    while ! curl -s "http://localhost:$port" -o /dev/null 2>/dev/null; do
        sleep 1
        i=$((i+1))
        if [ $i -ge $timeout ]; then
            err "$name 启动超时（${timeout}s）"
            return 1
        fi
    done
    ok "$name 已就绪 → http://localhost:$port"
}

start_backend() {
    kill_port $BACKEND_PORT
    info "启动后端..."
    cd "$ROOT/backend"
    # 优先使用 backend/.venv，回退到项目根 .venv
    if [ -f "$ROOT/backend/.venv/bin/python" ]; then
        PYTHON="$ROOT/backend/.venv/bin/python"
    elif [ -f "$ROOT/.venv/bin/python" ]; then
        PYTHON="$ROOT/.venv/bin/python"
    else
        PYTHON="python3"
    fi
    nohup "$PYTHON" app.py > "$BACKEND_LOG" 2>&1 &
    echo $! > /tmp/dbmaster_backend.pid
    # 后端健康检查走 /api/health 而不是根路径
    local i=0
    while ! curl -s "http://localhost:$BACKEND_PORT/api/health" -o /dev/null 2>/dev/null; do
        sleep 1
        i=$((i+1))
        if [ $i -ge 20 ]; then
            err "后端启动超时，查看日志: tail -f $BACKEND_LOG"
            return 1
        fi
    done
    ok "后端已就绪 → http://localhost:$BACKEND_PORT  (日志: $BACKEND_LOG)"
}

start_frontend() {
    kill_port $FRONTEND_PORT
    info "启动前端..."
    cd "$ROOT/frontend"
    nohup npm run dev > "$FRONTEND_LOG" 2>&1 &
    echo $! > /tmp/dbmaster_frontend.pid
    wait_port $FRONTEND_PORT "前端" 30
}

stop_all() {
    kill_port $BACKEND_PORT
    kill_port $FRONTEND_PORT
    ok "前后端已停止"
}

# ─── 入口 ──────────────────────────────────────────────────
CMD="${1:-start}"

case "$CMD" in
    start|restart)
        echo ""
        info "=== DBMaster Dev 模式 ==="
        start_backend
        start_frontend
        echo ""
        ok "全部就绪 🚀"
        echo "  后端: http://localhost:$BACKEND_PORT"
        echo "  前端: http://localhost:$FRONTEND_PORT"
        echo "  日志: tail -f $BACKEND_LOG $FRONTEND_LOG"
        echo ""
        ;;
    stop)
        stop_all
        ;;
    backend)
        start_backend
        ;;
    frontend)
        start_frontend
        ;;
    logs)
        tail -f "$BACKEND_LOG" "$FRONTEND_LOG"
        ;;
    *)
        echo "用法: $0 [start|restart|stop|backend|frontend|logs]"
        exit 1
        ;;
esac
