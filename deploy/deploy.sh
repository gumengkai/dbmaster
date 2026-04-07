#!/bin/bash
set -e

# =============================================================================
# DBMaster 一键部署脚本
# 支持：Docker Compose 部署 / 系统服务部署 (Linux systemd / macOS launchd)
# =============================================================================

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 脚本目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
DEPLOY_DIR="$SCRIPT_DIR"

# 默认配置
DEPLOY_MODE="docker"  # docker | systemd | launchd
ENV_FILE="$DEPLOY_DIR/.env"
BACKUP_DIR="/opt/dbmaster/backups"

# 日志函数
log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# 使用帮助
usage() {
    cat << EOF
DBMaster 一键部署脚本

使用方法:
    $0 [选项]

选项:
    -m, --mode <mode>      部署模式：docker(默认) | systemd | launchd
    -e, --env <file>       环境变量文件路径 (默认：deploy/.env)
    -b, --backup           部署前备份现有数据
    -r, --redeploy         重新部署 (先停止清理再部署)
    -h, --help             显示帮助信息

示例:
    # Docker 部署 (默认)
    $0

    # systemd 部署 (Linux)
    $0 -m systemd

    # launchd 部署 (macOS)
    $0 -m launchd

    # 使用自定义环境变量
    $0 -e /path/to/your.env

    # 备份后重新部署
    $0 -b -r

EOF
    exit 0
}

# 解析参数
while [[ $# -gt 0 ]]; do
    case $1 in
        -m|--mode)
            DEPLOY_MODE="$2"
            shift 2
            ;;
        -e|--env)
            ENV_FILE="$2"
            shift 2
            ;;
        -b|--backup)
            DO_BACKUP=true
            shift
            ;;
        -r|--redeploy)
            DO_CLEAN=true
            shift
            ;;
        -h|--help)
            usage
            ;;
        *)
            log_error "未知参数：$1"
            usage
            ;;
    esac
done

# 验证部署模式
if [[ ! "$DEPLOY_MODE" =~ ^(docker|systemd|launchd)$ ]]; then
    log_error "不支持的部署模式：$DEPLOY_MODE"
    log_info "可选模式：docker, systemd, launchd"
    exit 1
fi

# =============================================================================
# 准备工作
# =============================================================================

log_info "开始部署 DBMaster (模式：$DEPLOY_MODE)"
log_info "项目目录：$PROJECT_DIR"

# 加载环境变量
if [[ -f "$ENV_FILE" ]]; then
    log_info "加载环境变量：$ENV_FILE"
    set -a
    source "$ENV_FILE"
    set +a
else
    log_warning "环境变量文件不存在：$ENV_FILE"
    log_info "使用默认配置继续部署"
fi

# 备份现有数据 (如果需要)
if [[ "$DO_BACKUP" == true ]]; then
    log_info "备份现有数据..."
    "$DEPLOY_DIR/backup.sh" || {
        log_error "备份失败，终止部署"
        exit 1
    }
fi

# 清理旧部署 (如果需要)
if [[ "$DO_CLEAN" == true ]]; then
    log_info "清理旧部署..."
    case $DEPLOY_MODE in
        docker)
            docker-compose -f "$DEPLOY_DIR/docker-compose.yml" down || true
            ;;
        systemd)
            sudo systemctl stop dbmaster-backend dbmaster-frontend || true
            ;;
        launchd)
            launchctl unload /Library/LaunchDaemons/com.dbmaster.backend.plist 2>/dev/null || true
            launchctl unload /Library/LaunchDaemons/com.dbmaster.frontend.plist 2>/dev/null || true
            ;;
    esac
fi

# =============================================================================
# Docker Compose 部署
# =============================================================================

deploy_docker() {
    log_info "检测 Docker 环境..."
    
    if ! command -v docker &> /dev/null; then
        log_error "未检测到 Docker，请先安装 Docker"
        exit 1
    fi
    
    if ! command -v docker-compose &> /dev/null && ! docker compose version &> /dev/null; then
        log_error "未检测到 Docker Compose，请先安装"
        exit 1
    fi
    
    # 创建必要目录
    log_info "创建数据目录..."
    mkdir -p "$PROJECT_DIR/deploy/init"
    mkdir -p "$PROJECT_DIR/data"
    
    # 创建 .env 文件
    if [[ ! -f "$DEPLOY_DIR/.env" ]]; then
        log_info "创建默认环境变量文件..."
        cp "$DEPLOY_DIR/.env.example" "$DEPLOY_DIR/.env"
        log_warning "请修改 $DEPLOY_DIR/.env 文件配置生产环境参数"
    fi
    
    # 构建镜像
    log_info "构建 Docker 镜像..."
    if command -v docker-compose &> /dev/null; then
        docker-compose -f "$DEPLOY_DIR/docker-compose.yml" build
    else
        docker compose -f "$DEPLOY_DIR/docker-compose.yml" build
    fi
    
    # 启动服务
    log_info "启动服务..."
    if command -v docker-compose &> /dev/null; then
        docker-compose -f "$DEPLOY_DIR/docker-compose.yml" up -d
    else
        docker compose -f "$DEPLOY_DIR/docker-compose.yml" up -d
    fi
    
    # 检查服务状态
    sleep 10
    log_info "检查服务状态..."
    
    if command -v docker-compose &> /dev/null; then
        docker-compose -f "$DEPLOY_DIR/docker-compose.yml" ps
    else
        docker compose -f "$DEPLOY_DIR/docker-compose.yml" ps
    fi
    
    log_success "Docker 部署完成!"
    log_info ""
    log_info "访问地址:"
    log_info "  前端：http://localhost/"
    log_info "  后端 API: http://localhost/api/"
    log_info "  Grafana: http://localhost:3000 (admin/admin123)"
    log_info "  Prometheus: http://localhost:9090"
    log_info "  Alertmanager: http://localhost:9093"
    log_info ""
    log_info "查看日志: docker-compose -f $DEPLOY_DIR/docker-compose.yml logs -f"
}

# =============================================================================
# systemd 部署 (Linux)
# =============================================================================

deploy_systemd() {
    log_info "检测 systemd 环境..."
    
    if ! command -v systemctl &> /dev/null; then
        log_error "系统不支持 systemd"
        exit 1
    fi
    
    log_info "创建系统用户..."
    sudo useradd -r -s /bin/false dbmaster 2>/dev/null || true
    
    log_info "创建目录结构..."
    sudo mkdir -p /opt/dbmaster
    sudo mkdir -p /var/log/dbmaster
    sudo mkdir -p /etc/dbmaster
    sudo cp -r "$PROJECT_DIR"/* /opt/dbmaster/
    sudo chown -R dbmaster:dbmaster /opt/dbmaster /var/log/dbmaster
    
    log_info "安装 systemd 服务..."
    sudo cp "$DEPLOY_DIR/systemd/dbmaster-backend.service" /etc/systemd/system/
    sudo cp "$DEPLOY_DIR/systemd/dbmaster-frontend.service" /etc/systemd/system/
    sudo cp "$DEPLOY_DIR/systemd/dbmaster.env.example" /etc/dbmaster/dbmaster.env
    
    # 编辑环境变量文件
    log_warning "请编辑 /etc/dbmaster/dbmaster.env 配置生产环境参数"
    
    log_info "重载 systemd 并启动服务..."
    sudo systemctl daemon-reload
    sudo systemctl enable dbmaster-backend
    sudo systemctl enable dbmaster-frontend
    sudo systemctl start dbmaster-backend
    sudo systemctl start dbmaster-frontend
    
    sleep 5
    
    log_info "服务状态:"
    sudo systemctl status dbmaster-backend --no-pager
    sudo systemctl status dbmaster-frontend --no-pager
    
    log_success "systemd 部署完成!"
    log_info ""
    log_info "管理命令:"
    log_info "  查看状态：sudo systemctl status dbmaster-backend"
    log_info "  查看日志：sudo journalctl -u dbmaster-backend -f"
    log_info "  重启服务：sudo systemctl restart dbmaster-backend"
    log_info "  停止服务：sudo systemctl stop dbmaster-backend"
}

# =============================================================================
# launchd 部署 (macOS)
# =============================================================================

deploy_launchd() {
    log_info "检测 macOS 环境..."
    
    if [[ "$(uname)" != "Darwin" ]]; then
        log_error "launchd 仅在 macOS 上受支持"
        exit 1
    fi
    
    log_info "创建目录结构..."
    sudo mkdir -p /opt/dbmaster
    sudo mkdir -p /var/log/dbmaster
    sudo cp -r "$PROJECT_DIR"/* /opt/dbmaster/
    
    log_info "安装 launchd 配置..."
    sudo cp "$DEPLOY_DIR/launchd/com.dbmaster.backend.plist" /Library/LaunchDaemons/
    sudo cp "$DEPLOY_DIR/launchd/com.dbmaster.frontend.plist" /Library/LaunchDaemons/
    
    log_info "加载服务..."
    sudo launchctl load /Library/LaunchDaemons/com.dbmaster.backend.plist
    sudo launchctl load /Library/LaunchDaemons/com.dbmaster.frontend.plist
    
    sleep 5
    
    log_success "launchd 部署完成!"
    log_info ""
    log_info "管理命令:"
    log_info "  查看状态：sudo launchctl list | grep dbmaster"
    log_info "  查看详情：sudo launchctl print system/com.dbmaster.backend"
    log_info "  重启服务：sudo launchctl unload /Library/LaunchDaemons/com.dbmaster.backend.plist && sudo launchctl load /Library/LaunchDaemons/com.dbmaster.backend.plist"
    log_info "  停止服务：sudo launchctl unload /Library/LaunchDaemons/com.dbmaster.backend.plist"
    log_info ""
    log_info "日志位置: /var/log/dbmaster/"
}

# =============================================================================
# 执行部署
# =============================================================================

case $DEPLOY_MODE in
    docker)
        deploy_docker
        ;;
    systemd)
        deploy_systemd
        ;;
    launchd)
        deploy_launchd
        ;;
esac

log_success "============================================"
log_success "DBMaster 部署完成!"
log_success "============================================"