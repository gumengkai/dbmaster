#!/bin/bash
set -e

################################################################################
# DBMaster Collection Agent 一键部署脚本
# 用途：在目标 MySQL 主机上快速部署监控采集 Agent
# 系统要求：Linux (Ubuntu/CentOS) 或 macOS
################################################################################

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 配置项（可通过环境变量覆盖）
INSTALL_DIR="${DBMASTER_INSTALL_DIR:-/opt/dbmaster/collection_agent}"
PYTHON_VERSION="${PYTHON_VERSION:-3.10}"
DBMASTER_BACKEND_URL="${DBMASTER_BACKEND_URL:-http://localhost:5001}"
MYSQL_HOST="${MYSQL_HOST:-localhost}"
MYSQL_PORT="${MYSQL_PORT:-3306}"
MYSQL_USER="${MYSQL_USER:-dbmaster_monitor}"
MYSQL_PASSWORD="${MYSQL_PASSWORD:-}"
SERVICE_NAME="dbmaster-collector"

# 日志函数
log_info()    { echo -e "${BLUE}[INFO]${NC} $1"; }
log_success() { echo -e "${GREEN}[OK]${NC} $1"; }
log_warn()    { echo -e "${YELLOW}[WARN]${NC} $1"; }
log_error()   { echo -e "${RED}[ERROR]${NC} $1"; }

# 检查是否以 root 运行（Linux 需要）
check_root() {
    if [[ "$OSTYPE" == "linux-gnu"* ]] && [ "$EUID" -ne 0 ]; then
        log_error "Linux 系统需要以 root 或 sudo 运行"
        echo "请使用：sudo $0 或切换到 root 用户"
        exit 1
    fi
    log_success "权限检查通过"
}

# 检查并安装 Python
check_python() {
    log_info "检查 Python 环境..."
    
    if ! command -v python3 &> /dev/null; then
        log_error "未找到 Python3，请先安装 Python 3.10+"
        echo "Ubuntu/Debian: sudo apt install python3 python3-pip python3-venv"
        echo "CentOS/RHEL: sudo yum install python3 python3-pip"
        echo "macOS: brew install python@3.10"
        exit 1
    fi
    
    PYTHON_VER=$(python3 --version | cut -d' ' -f2)
    log_success "Python 版本：$PYTHON_VER"
}

# 检查 MySQL 连接
check_mysql() {
    log_info "检查 MySQL 连接配置..."
    
    if [ -z "$MYSQL_PASSWORD" ]; then
        log_warn "未设置 MYSQL_PASSWORD，将在交互模式中提示输入"
        read -sp "请输入 MySQL 密码：" MYSQL_PASSWORD
        echo
    fi
    
    export MYSQL_PASSWORD
}

# 创建安装目录
create_dirs() {
    log_info "创建安装目录：$INSTALL_DIR"
    mkdir -p "$INSTALL_DIR"
    mkdir -p "$INSTALL_DIR/logs"
    mkdir -p "$INSTALL_DIR/data"
    log_success "目录创建完成"
}

# 复制文件
copy_files() {
    log_info "复制文件到 $INSTALL_DIR"
    
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    SOURCE_DIR="$SCRIPT_DIR/collection_agent"
    
    if [ ! -d "$SOURCE_DIR" ]; then
        log_error "未找到源目录：$SOURCE_DIR"
        exit 1
    fi
    
    # 复制所有文件
    cp -r "$SOURCE_DIR"/* "$INSTALL_DIR/"
    cp "$SCRIPT_DIR/deploy/deploy_agent.sh" "$INSTALL_DIR/" 2>/dev/null || true
    
    log_success "文件复制完成"
}

# 创建虚拟环境并安装依赖
setup_venv() {
    log_info "创建 Python 虚拟环境..."
    
    cd "$INSTALL_DIR"
    python3 -m venv .venv
    source .venv/bin/activate
    
    log_info "安装依赖包..."
    pip install --upgrade pip
    pip install -r requirements.txt
    
    deactivate
    log_success "虚拟环境配置完成"
}

# 创建配置文件
create_config() {
    log_info "创建配置文件..."
    
    cat > "$INSTALL_DIR/config.yml" <<EOF
# DBMaster Collection Agent 配置文件
# 生成时间：$(date -Iseconds)

# DBMaster 后端地址
dbmaster_backend:
  url: "${DBMASTER_BACKEND_URL}"
  timeout: 30
  retry_count: 3

# MySQL 连接配置
mysql:
  host: "${MYSQL_HOST}"
  port: ${MYSQL_PORT}
  username: "${MYSQL_USER}"
  password: "${MYSQL_PASSWORD}"

# 采集配置
collect:
  interval: 30  # 采集间隔（秒）
  batch_size: 100  # 批量上报数量

# 日志配置
logging:
  level: INFO
  format: "%(asctime)s %(name)s %(levelname)s %(message)s"
  file: "logs/collector.log"
  max_size_mb: 100
  backup_count: 7
EOF

    chmod 600 "$INSTALL_DIR/config.yml"
    log_success "配置文件创建完成"
}

# 创建环境变量文件
create_env() {
    log_info "创建环境变量文件..."
    
    cat > "$INSTALL_DIR/.env" <<EOF
DBMASTER_BACKEND_URL=${DBMASTER_BACKEND_URL}
MYSQL_HOST=${MYSQL_HOST}
MYSQL_PORT=${MYSQL_PORT}
MYSQL_USER=${MYSQL_USER}
MYSQL_PASSWORD=${MYSQL_PASSWORD}
EOF

    chmod 600 "$INSTALL_DIR/.env"
    log_success "环境变量文件创建完成"
}

# 创建 MySQL 监控用户（可选交互）
create_mysql_user() {
    log_info "是否需要创建 MySQL 监控用户？"
    echo "1) 是 - 自动创建用户和权限（需要 MySQL root 密码）"
    echo "2) 否 - 手动创建（推荐生产环境）"
    echo "3) 已创建 - 跳过"
    echo
    
    read -p "请选择 (1-3): " choice
    
    case $choice in
        1)
            log_info "创建 MySQL 监控用户..."
            read -sp "请输入 MySQL root 密码：" MYSQL_ROOT_PASSWORD
            echo
            
            mysql -u root -p"$MYSQL_ROOT_PASSWORD" <<EOF
-- 创建监控用户
CREATE USER IF NOT EXISTS '${MYSQL_USER}'@'%' IDENTIFIED BY '${MYSQL_PASSWORD}';
CREATE USER IF NOT EXISTS '${MYSQL_USER}'@'localhost' IDENTIFIED BY '${MYSQL_PASSWORD}';

-- 授予最小权限
GRANT PROCESS, REPLICATION CLIENT ON *.* TO '${MYSQL_USER}'@'%';
GRANT PROCESS, REPLICATION CLIENT ON *.* TO '${MYSQL_USER}'@'localhost';
GRANT SELECT ON performance_schema.* TO '${MYSQL_USER}'@'%';
GRANT SELECT ON performance_schema.* TO '${MYSQL_USER}'@'localhost';
GRANT SHOW VIEW, PROCESS ON *.* TO '${MYSQL_USER}'@'%';
GRANT SHOW VIEW, PROCESS ON *.* TO '${MYSQL_USER}'@'localhost';

FLUSH PRIVILEGES;
EOF
            log_success "MySQL 用户创建完成"
            ;;
        2|3)
            log_info "请参考以下 SQL 手动创建用户："
            cat <<EOF

CREATE USER '${MYSQL_USER}'@'localhost' IDENTIFIED BY '你的密码';
GRANT PROCESS, REPLICATION CLIENT ON *.* TO '${MYSQL_USER}'@'localhost';
GRANT SELECT ON performance_schema.* TO '${MYSQL_USER}'@'localhost';
GRANT SHOW VIEW, PROCESS ON *.* TO '${MYSQL_USER}'@'localhost';
FLUSH PRIVILEGES;

EOF
            ;;
        *)
            log_warn "跳过 MySQL 用户创建"
            ;;
    esac
}

# 创建 systemd 服务（Linux）
create_systemd_service() {
    if [[ "$OSTYPE" == "linux-gnu"* ]]; then
        log_info "创建 systemd 服务配置..."
        
        cat > "/etc/systemd/system/${SERVICE_NAME}.service" <<EOF
[Unit]
Description=DBMaster Collection Agent
Documentation=https://github.com/dbmaster/dbmaster
After=network.target mysql.service

[Service]
Type=simple
User=root
Group=root
WorkingDirectory=${INSTALL_DIR}
Environment="PATH=${INSTALL_DIR}/.venv/bin"
EnvironmentFile=${INSTALL_DIR}/.env
ExecStart=${INSTALL_DIR}/.venv/bin/python ${INSTALL_DIR}/agent.py
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal
SyslogIdentifier=dbmaster-collector

# 安全加固
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ReadWritePaths=${INSTALL_DIR}/logs ${INSTALL_DIR}/data

[Install]
WantedBy=multi-user.target
EOF

        systemctl daemon-reload
        systemctl enable "$SERVICE_NAME"
        log_success "systemd 服务配置完成"
    fi
}

# 创建 launchd 服务（macOS）
create_launchd_service() {
    if [[ "$OSTYPE" == "darwin"* ]]; then
        log_info "创建 launchd 服务配置..."
        
        PLIST_FILE="$HOME/Library/LaunchAgents/${SERVICE_NAME}.plist"
        mkdir -p "$(dirname "$PLIST_FILE")"
        
        cat > "$PLIST_FILE" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${SERVICE_NAME}</string>
    
    <key>ProgramArguments</key>
    <array>
        <string>${INSTALL_DIR}/.venv/bin/python</string>
        <string>${INSTALL_DIR}/agent.py</string>
    </array>
    
    <key>WorkingDirectory</key>
    <string>${INSTALL_DIR}</string>
    
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/usr/local/bin:/opt/homebrew/bin:${INSTALL_DIR}/.venv/bin</string>
        <key>DGURU_BACKEND_URL</key>
        <string>${DBMASTER_BACKEND_URL}</string>
    </dict>
    
    <key>RunAtLoad</key>
    <true/>
    
    <key>KeepAlive</key>
    <true/>
    
    <key>StandardOutPath</key>
    <string>${INSTALL_DIR}/logs/collector.log</string>
    
    <key>StandardErrorPath</key>
    <string>${INSTALL_DIR}/logs/collector.error.log</string>
</dict>
</plist>
EOF

        launchctl load "$PLIST_FILE"
        log_success "launchd 服务配置完成"
    fi
}

# 测试运行
test_run() {
    log_info "测试运行采集 Agent..."
    echo ""
    
    cd "$INSTALL_DIR"
    source .venv/bin/activate
    
    # 测试运行 10 秒
    timeout 10 python agent.py || true
    
    deactivate
    echo ""
    log_success "测试完成"
}

# 启动服务
start_service() {
    log_info "启动服务..."
    
    if [[ "$OSTYPE" == "linux-gnu"* ]]; then
        systemctl start "$SERVICE_NAME"
        systemctl status "$SERVICE_NAME" --no-pager
    elif [[ "$OSTYPE" == "darwin"* ]]; then
        launchctl start "$SERVICE_NAME"
        echo "macOS launchd 服务已启动"
    else
        log_warn "未知操作系统，手动启动："
        echo "cd $INSTALL_DIR && source .venv/bin/activate && python agent.py"
        return
    fi
    
    log_success "服务启动完成"
}

# 显示帮助
show_help() {
    cat <<EOF
DBMaster Collection Agent 一键部署脚本

用法：$0 [选项]

选项:
  -h, --help              显示帮助信息
  -u, --uninstall         卸载已安装的 Agent
  -t, --test-only         仅测试，不安装
  --backend-url URL       DBMaster 后端地址 (默认：http://localhost:5001)
  --mysql-host HOST       MySQL 主机地址 (默认：localhost)
  --mysql-port PORT       MySQL 端口 (默认：3306)
  --mysql-user USER       MySQL 用户名 (默认：dbmaster_monitor)
  --mysql-pass PASS       MySQL 密码 (默认：交互式输入)
  --install-dir DIR       安装目录 (默认：/opt/dbmaster/collection_agent)

示例:
  # 使用默认配置安装
  sudo $0
  
  # 指定后端地址和 MySQL 连接
  sudo $0 --backend-url http://192.168.1.100:5001 --mysql-host 10.0.0.50
  
  # 卸载
  sudo $0 --uninstall

文档:
  完整文档：https://github.com/dbmaster/dbmaster/tree/main/docs
  问题反馈：https://github.com/dbmaster/dbmaster/issues

EOF
}

# 卸载
uninstall() {
    log_info "开始卸载..."
    
    # 停止服务
    if [[ "$OSTYPE" == "linux-gnu"* ]]; then
        systemctl stop "$SERVICE_NAME" 2>/dev/null || true
        systemctl disable "$SERVICE_NAME" 2>/dev/null || true
        rm -f "/etc/systemd/system/${SERVICE_NAME}.service"
        systemctl daemon-reload
    elif [[ "$OSTYPE" == "darwin"* ]]; then
        launchctl unload "$HOME/Library/LaunchAgents/${SERVICE_NAME}.plist" 2>/dev/null || true
        rm -f "$HOME/Library/LaunchAgents/${SERVICE_NAME}.plist"
    fi
    
    # 删除安装目录
    if [ -d "$INSTALL_DIR" ]; then
        rm -rf "$INSTALL_DIR"
        log_success "已删除安装目录：$INSTALL_DIR"
    fi
    
    log_success "卸载完成"
}

# 主函数
main() {
    echo "============================================"
    echo "  DBMaster Collection Agent 一键部署脚本"
    echo "  版本：1.0.0"
    echo "============================================"
    echo ""
    
    # 解析参数
    while [[ $# -gt 0 ]]; do
        case $1 in
            -h|--help)
                show_help
                exit 0
                ;;
            -u|--uninstall)
                check_root
                uninstall
                exit 0
                ;;
            -t|--test-only)
                TEST_ONLY=1
                shift
                ;;
            --backend-url)
                DBMASTER_BACKEND_URL="$2"
                shift 2
                ;;
            --mysql-host)
                MYSQL_HOST="$2"
                shift 2
                ;;
            --mysql-port)
                MYSQL_PORT="$2"
                shift 2
                ;;
            --mysql-user)
                MYSQL_USER="$2"
                shift 2
                ;;
            --mysql-pass)
                MYSQL_PASSWORD="$2"
                shift 2
                ;;
            --install-dir)
                INSTALL_DIR="$2"
                shift 2
                ;;
            *)
                log_error "未知选项：$1"
                show_help
                exit 1
                ;;
        esac
    done
    
    # 执行部署步骤
    check_root
    check_python
    check_mysql
    
    if [ "${TEST_ONLY:-0}" == "1" ]; then
        test_run
        exit 0
    fi
    
    create_mysql_user
    create_dirs
    copy_files
    setup_venv
    create_config
    create_env
    create_systemd_service
    create_launchd_service
    test_run
    start_service
    
    echo ""
    echo "============================================"
    log_success "DBMaster Collection Agent 部署完成！"
    echo "============================================"
    echo ""
    echo "安装目录：$INSTALL_DIR"
    echo "配置文件：$INSTALL_DIR/config.yml"
    echo "日志目录：$INSTALL_DIR/logs"
    echo ""
    echo "服务管理:"
    if [[ "$OSTYPE" == "linux-gnu"* ]]; then
        echo "  启动：sudo systemctl start $SERVICE_NAME"
        echo "  停止：sudo systemctl stop $SERVICE_NAME"
        echo "  重启：sudo systemctl restart $SERVICE_NAME"
        echo "  状态：sudo systemctl status $SERVICE_NAME"
        echo "  日志：journalctl -u $SERVICE_NAME -f"
    elif [[ "$OSTYPE" == "darwin"* ]]; then
        echo "  启动：launchctl start $SERVICE_NAME"
        echo "  停止：launchctl stop $SERVICE_NAME"
        echo "  重启：launchctl stop $SERVICE_NAME && launchctl start $SERVICE_NAME"
        echo "  日志：tail -f $INSTALL_DIR/logs/collector.log"
    fi
    echo ""
    echo "验证部署:"
    echo "  1. 检查服务状态（见上方）"
    echo "  2. 查看日志：tail -f $INSTALL_DIR/logs/collector.log"
    echo "  3. 访问 DBMaster 前端：http://your-server:3000"
    echo ""
    echo "============================================"
}

# 执行主函数
main "$@"