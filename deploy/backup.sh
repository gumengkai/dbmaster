#!/bin/bash
set -e

# =============================================================================
# DBMaster 数据备份脚本
# 支持：数据库备份、文件备份、自动清理旧备份
# =============================================================================

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

# 配置
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
BACKUP_DIR="${BACKUP_DIR:-/opt/dbmaster/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)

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
DBMaster 数据备份脚本

使用方法:
    $0 [选项]

选项:
    -d, --dir <dir>        备份目录 (默认：/opt/dbmaster/backups)
    -t, --type <type>      备份类型：all(默认) | database | files | logs
    -c, --cleanup          清理旧备份 (保留最近 $RETENTION_DAYS 天)
    -v, --verbose          详细输出
    -h, --help             显示帮助信息

示例:
    # 完整备份
    $0

    # 仅备份数据库
    $0 -t database

    # 仅备份文件
    $0 -t files

    # 备份并清理旧数据
    $0 -c

    # 自定义备份目录
    $0 -d /path/to/backups

EOF
    exit 0
}

# 解析参数
BACKUP_TYPE="all"
DO_CLEANUP=false
VERBOSE=false

while [[ $# -gt 0 ]]; do
    case $1 in
        -d|--dir)
            BACKUP_DIR="$2"
            shift 2
            ;;
        -t|--type)
            BACKUP_TYPE="$2"
            shift 2
            ;;
        -c|--cleanup)
            DO_CLEANUP=true
            shift
            ;;
        -v|--verbose)
            VERBOSE=true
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

# 创建备份目录
log_info "创建备份目录：$BACKUP_DIR"
mkdir -p "$BACKUP_DIR"/{database,files,logs}

# =============================================================================
# 数据库备份
# =============================================================================

backup_database() {
    log_info "开始备份数据库..."

    local DB_BACKUP_DIR="$BACKUP_DIR/database/$TIMESTAMP"
    mkdir -p "$DB_BACKUP_DIR"

    # ChromaDB 备份
    if [[ -d "$PROJECT_DIR/data/chroma" ]]; then
        log_info "备份 ChromaDB..."
        tar -czf "$BACKUP_DIR/database/$TIMESTAMP/chroma.tar.gz" \
            -C "$PROJECT_DIR/data" chroma
        log_success "ChromaDB 备份完成：$BACKUP_DIR/database/$TIMESTAMP/chroma.tar.gz"
    fi

    # MySQL 数据库备份 (如果使用 Docker)
    if command -v docker &> /dev/null && docker ps | grep -q dbmaster-mysql; then
        log_info "备份 MySQL 数据库..."
        
        # 从环境变量读取 MySQL 配置
        local MYSQL_ROOT_PASSWORD="${MYSQL_ROOT_PASSWORD:-dbmaster-root-123}"
        local MYSQL_CONTAINER=$(docker ps --filter "name=dbmaster-mysql" --format "{{.ID}}")
        
        if [[ -n "$MYSQL_CONTAINER" ]]; then
            docker exec "$MYSQL_CONTAINER" mysqldump \
                -u root -p"$MYSQL_ROOT_PASSWORD" \
                --all-databases \
                --single-transaction \
                --quick \
                --lock-tables=false \
                > "$DB_BACKUP_DIR/mysql-all.sql"
            
            # 压缩备份
            gzip "$DB_BACKUP_DIR/mysql-all.sql"
            log_success "MySQL 数据库备份完成：$DB_BACKUP_DIR/mysql-all.sql.gz"
        fi
    fi
    
    log_success "数据库备份完成"
}

# =============================================================================
# 文件备份
# =============================================================================

backup_files() {
    log_info "开始备份重要文件..."
    
    local FILES_BACKUP_DIR="$BACKUP_DIR/files/$TIMESTAMP"
    mkdir -p "$FILES_BACKUP_DIR"
    
    # 备份配置文件
    if [[ -d "$PROJECT_DIR/deploy" ]]; then
        log_info "备份部署配置..."
        tar -czf "$FILES_BACKUP_DIR/deploy-config.tar.gz" \
            -C "$PROJECT_DIR" deploy
        log_success "部署配置备份完成"
    fi
    
    # 备份代码 (可选，如果启用版本控制可以跳过)
    if [[ "$VERBOSE" == true ]]; then
        log_info "备份源代码..."
        tar -czf "$FILES_BACKUP_DIR/source-code.tar.gz" \
            --exclude='*.pyc' \
            --exclude='__pycache__' \
            --exclude='node_modules' \
            --exclude='.git' \
            --exclude='dist' \
            --exclude='venv' \
            --exclude='.venv' \
            -C "$PROJECT_DIR" backend frontend
        log_success "源代码备份完成"
    fi
    
    log_success "文件备份完成"
}

# =============================================================================
# 日志备份
# =============================================================================

backup_logs() {
    log_info "开始备份日志..."
    
    local LOGS_BACKUP_DIR="$BACKUP_DIR/logs/$TIMESTAMP"
    mkdir -p "$LOGS_BACKUP_DIR"
    
    # Docker 日志
    if command -v docker &> /dev/null; then
        log_info "导出 Docker 容器日志..."
        
        for container in dbmaster-backend dbmaster-frontend dbmaster-mysql; do
            if docker ps -a --format '{{.Names}}' | grep -q "^${container}$"; then
                docker logs "$container" > "$LOGS_BACKUP_DIR/${container}.log" 2>&1
                log_info "导出 $container 日志完成"
            fi
        done
        
        # 压缩日志
        tar -czf "$LOGS_BACKUP_DIR/docker-logs.tar.gz" -C "$LOGS_BACKUP_DIR" *.log
        rm "$LOGS_BACKUP_DIR"/*.log 2>/dev/null || true
    fi
    
    # 系统日志 (systemd)
    if command -v journalctl &> /dev/null; then
        log_info "导出系统服务日志..."
        journalctl -u dbmaster-backend --since "7 days ago" > "$LOGS_BACKUP_DIR/systemd-backend.log" 2>&1 || true
        journalctl -u dbmaster-frontend --since "7 days ago" > "$LOGS_BACKUP_DIR/systemd-frontend.log" 2>&1 || true
    fi
    
    log_success "日志备份完成：$LOGS_BACKUP_DIR"
}

# =============================================================================
# 清理旧备份
# =============================================================================

cleanup_old_backups() {
    log_info "清理 $RETENTION_DAYS 天前的旧备份..."
    
    local BACKUP_SUBDIRS=("database" "files" "logs")
    
    for subdir in "${BACKUP_SUBDIRS[@]}"; do
        if [[ -d "$BACKUP_DIR/$subdir" ]]; then
            log_info "清理 $subdir 目录..."
            find "$BACKUP_DIR/$subdir" -type d -mtime +"$RETENTION_DAYS" -exec rm -rf {} \; 2>/dev/null || true
            find "$BACKUP_DIR/$subdir" -type f -mtime +"$RETENTION_DAYS" -exec rm -f {} \; 2>/dev/null || true
        fi
    done
    
    log_success "旧备份清理完成"
}

# =============================================================================
# 生成备份报告
# =============================================================================

generate_report() {
    local REPORT_FILE="$BACKUP_DIR/backup_report_$TIMESTAMP.txt"
    
    {
        echo "=============================================="
        echo "DBMaster 备份报告"
        echo "=============================================="
        echo "备份时间：$(date)"
        echo "备份类型：$BACKUP_TYPE"
        echo "备份目录：$BACKUP_DIR"
        echo "----------------------------------------------"
        echo "备份文件列表:"
        find "$BACKUP_DIR" -name "*$TIMESTAMP*" -type f | sort
        echo "----------------------------------------------"
        echo "备份大小统计:"
        du -sh "$BACKUP_DIR"/* 2>/dev/null || true
        echo "=============================================="
    } > "$REPORT_FILE"
    
    log_info "备份报告：$REPORT_FILE"
}

# =============================================================================
# 主流程
# =============================================================================

log_info "=============================================="
log_info "DBMaster 备份开始"
log_info "备份类型：$BACKUP_TYPE"
log_info "备份目录：$BACKUP_DIR"
log_info "=============================================="

case $BACKUP_TYPE in
    all)
        backup_database
        backup_files
        backup_logs
        ;;
    database)
        backup_database
        ;;
    files)
        backup_files
        ;;
    logs)
        backup_logs
        ;;
    *)
        log_error "不支持的备份类型：$BACKUP_TYPE"
        exit 1
        ;;
esac

# 清理旧备份
if [[ "$DO_CLEANUP" == true ]]; then
    cleanup_old_backups
fi

# 生成报告
generate_report

log_success "=============================================="
log_success "DBMaster 备份完成!"
log_success "=============================================="

# 显示备份大小
log_info "备份总大小:"
du -sh "$BACKUP_DIR"

exit 0