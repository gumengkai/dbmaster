#!/usr/bin/env bash
# ============================================================
# DBMaster Agent 安装管理脚本（Go 二进制版）
# ============================================================
# 用法:
#   ./install.sh install [选项]   写配置并启动 Agent
#   ./install.sh start            启动 Agent
#   ./install.sh stop             停止 Agent
#   ./install.sh restart          重启 Agent
#   ./install.sh status           查看运行状态
#   ./install.sh uninstall        停止并删除安装目录
#
# install 选项:
#   --mysql-host      MySQL 主机地址 (默认: 127.0.0.1)
#   --mysql-port      MySQL 端口     (默认: 3306)
#   --mysql-user      MySQL 用户名   (默认: root)
#   --mysql-password  MySQL 密码
#   --listen-port     Agent HTTP 监听端口 (默认: 9877)
#   --slow-log        慢日志路径 (可选)
# ============================================================

set -e

AGENT_DIR="$(cd "$(dirname "$0")" && pwd)"
PID_FILE="$AGENT_DIR/agent.pid"
LOG_FILE="$AGENT_DIR/agent.log"
CONFIG_FILE="$AGENT_DIR/agent_config.yml"
BINARY="$AGENT_DIR/dbmaster-agent"

# ── 颜色输出 ──────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
BLUE='\033[0;34m'; BOLD='\033[1m'; NC='\033[0m'
info()    { echo -e "${BLUE}[INFO]${NC} $*"; }
success() { echo -e "${GREEN}[OK]${NC}   $*"; }
warn()    { echo -e "${YELLOW}[WARN]${NC} $*"; }
error()   { echo -e "${RED}[ERR]${NC}  $*"; exit 1; }

# ── 确认可执行文件存在 ────────────────────────────────────────
check_binary() {
    if [ ! -f "$BINARY" ]; then
        # 尝试找同目录下的架构命名二进制
        local arch candidate
        arch=$(uname -m)
        case "$arch" in
            x86_64|amd64)    candidate="$AGENT_DIR/dbmaster-agent-linux-amd64" ;;
            aarch64|arm64)   candidate="$AGENT_DIR/dbmaster-agent-linux-arm64" ;;
            *)               candidate="" ;;
        esac
        if [ -n "$candidate" ] && [ -f "$candidate" ]; then
            cp "$candidate" "$BINARY"
            chmod +x "$BINARY"
        else
            echo ""
            echo "  当前架构: $arch"
            echo "  查找路径: $AGENT_DIR"
            echo "  目录内容:"
            ls -la "$AGENT_DIR" 2>/dev/null | sed 's/^/    /' || true
            error "未找到 dbmaster-agent 可执行文件，请确认安装包完整"
        fi
    fi
    chmod +x "$BINARY"
}

# ── 获取当前监听端口（从配置文件读取） ──────────────────────────
get_listen_port() {
    if [ -f "$CONFIG_FILE" ]; then
        grep -E '^listen_port' "$CONFIG_FILE" | awk '{print $2}' | tr -d ' \r'
    else
        echo "9877"
    fi
}

# ── 获取 PID ─────────────────────────────────────────────────
get_pid() {
    if [ -f "$PID_FILE" ]; then
        local pid
        pid=$(cat "$PID_FILE" 2>/dev/null)
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            echo "$pid"
        fi
    fi
}

# ── 写配置文件 ────────────────────────────────────────────────
write_config() {
    local mysql_host="$1" mysql_port="$2" mysql_user="$3"
    local mysql_password="$4" listen_port="$5" slow_log="$6"

    cat > "$CONFIG_FILE" << YAML
listen_port: ${listen_port}
collect_interval: 30
mysql:
  host: ${mysql_host}
  port: ${mysql_port}
  user: ${mysql_user}
  password: '${mysql_password}'
slow_log_path: '${slow_log}'
YAML
    success "配置文件已写入: $CONFIG_FILE"
}

# ── 启动 ─────────────────────────────────────────────────────
do_start() {
    local pid
    pid=$(get_pid)
    if [ -n "$pid" ]; then
        warn "Agent 已在运行 (PID: $pid)"
        return 0
    fi

    if [ ! -f "$CONFIG_FILE" ]; then
        error "未找到配置文件 $CONFIG_FILE，请先执行 install"
    fi

    check_binary

    cd "$AGENT_DIR"
    nohup "$BINARY" -config "$CONFIG_FILE" >> "$LOG_FILE" 2>&1 &
    local new_pid=$!
    echo "$new_pid" > "$PID_FILE"
    sleep 1

    if kill -0 "$new_pid" 2>/dev/null; then
        local port
        port=$(get_listen_port)
        success "Agent 已启动 (PID: $new_pid，端口: $port)"
        success "健康检查: curl http://localhost:$port/health"
    else
        rm -f "$PID_FILE"
        error "Agent 启动失败，请查看日志: $LOG_FILE"
    fi
}

# ── 停止 ─────────────────────────────────────────────────────
do_stop() {
    local pid
    pid=$(get_pid)
    if [ -z "$pid" ]; then
        warn "Agent 未在运行"
        return 0
    fi
    kill "$pid" 2>/dev/null || true
    rm -f "$PID_FILE"

    local i=0
    while kill -0 "$pid" 2>/dev/null && [ $i -lt 10 ]; do
        sleep 0.5; i=$((i+1))
    done
    success "Agent 已停止"
}

# ── 状态 ─────────────────────────────────────────────────────
do_status() {
    local pid
    pid=$(get_pid)
    local port
    port=$(get_listen_port)

    if [ -n "$pid" ]; then
        echo -e "${GREEN}● Agent 运行中${NC} (PID: $pid，端口: $port)"
        if command -v curl &>/dev/null; then
            local resp
            resp=$(curl -sf "http://localhost:$port/health" 2>/dev/null || echo "")
            if [ -n "$resp" ]; then
                echo "  HTTP /health: $resp"
            else
                warn "  HTTP 健康检查无响应（Agent 可能正在启动）"
            fi
        fi
    else
        echo -e "${RED}● Agent 未运行${NC}"
    fi
}

# ── 卸载 ─────────────────────────────────────────────────────
do_uninstall() {
    do_stop || true
    info "卸载完成。如需彻底删除安装目录，请手动执行: rm -rf $AGENT_DIR"
}

# ── install 子命令 ────────────────────────────────────────────
do_install() {
    local mysql_host="127.0.0.1"
    local mysql_port="3306"
    local mysql_user="root"
    local mysql_password=""
    local listen_port="9877"
    local slow_log=""

    while [ $# -gt 0 ]; do
        case "$1" in
            --mysql-host)     mysql_host="$2";     shift 2 ;;
            --mysql-port)     mysql_port="$2";     shift 2 ;;
            --mysql-user)     mysql_user="$2";     shift 2 ;;
            --mysql-password) mysql_password="$2"; shift 2 ;;
            --listen-port)    listen_port="$2";    shift 2 ;;
            --slow-log)       slow_log="$2";        shift 2 ;;
            *) error "未知参数: $1" ;;
        esac
    done

    if [ -z "$mysql_password" ]; then
        error "--mysql-password 不能为空"
    fi

    echo ""
    echo -e "${BOLD}DBMaster Agent 安装${NC}"
    echo "================================"
    info "MySQL: $mysql_user@$mysql_host:$mysql_port"
    info "Agent 监听端口: $listen_port"
    echo ""

    check_binary
    write_config "$mysql_host" "$mysql_port" "$mysql_user" \
                 "$mysql_password" "$listen_port" "$slow_log"
    do_start

    echo ""
    echo -e "${GREEN}================================${NC}"
    echo -e "${GREEN}  安装完成！${NC}"
    echo -e "${GREEN}================================${NC}"
    echo ""
    echo "  管理命令（在 $AGENT_DIR 目录下执行）:"
    echo "    ./install.sh status    查看状态"
    echo "    ./install.sh stop      停止 Agent"
    echo "    ./install.sh restart   重启 Agent"
    echo "    ./install.sh uninstall 卸载"
    echo ""
}

# ── 主入口 ────────────────────────────────────────────────────
CMD="${1:-}"
[ -z "$CMD" ] && { echo "用法: $0 {install|start|stop|restart|status|uninstall}"; exit 1; }
shift || true

case "$CMD" in
    install)   do_install "$@" ;;
    start)     do_start ;;
    stop)      do_stop ;;
    restart)   do_stop; do_start ;;
    status)    do_status ;;
    uninstall) do_uninstall ;;
    *) error "未知命令: $CMD。可用: install|start|stop|restart|status|uninstall" ;;
esac
