#!/bin/bash
set -e

# =============================================================================
# DBMaster 数据库迁移脚本（MySQL）
# =============================================================================

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
MIGRATIONS_DIR="$SCRIPT_DIR/migrations"
BACKUP_BEFORE_MIGRATE="${BACKUP_BEFORE_MIGRATE:-true}"

log_info()    { echo -e "${BLUE}[INFO]${NC} $1"; }
log_success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
log_warning() { echo -e "${YELLOW}[WARNING]${NC} $1"; }
log_error()   { echo -e "${RED}[ERROR]${NC} $1"; }

usage() {
    cat << EOF
DBMaster 数据库迁移脚本

使用方法:
    $0 [选项] <command>

命令:
    status                 查看迁移状态
    migrate                执行所有待处理迁移
    rollback [version]     回滚到指定版本 (默认：上一个版本)
    create <name>          创建新迁移文件
    seed                   执行数据填充

选项:
    -f, --force            强制迁移 (跳过备份)
    -v, --verbose          详细输出
    -h, --help             显示帮助信息

示例:
    $0 status
    $0 migrate
    $0 rollback 003
    $0 create add_user_table
    $0 seed
EOF
    exit 0
}

FORCE=false
VERBOSE=false

while [[ $# -gt 0 ]]; do
    case $1 in
        -f|--force)  FORCE=true;   shift ;;
        -v|--verbose) VERBOSE=true; shift ;;
        -h|--help)   usage ;;
        -*) log_error "未知参数：$1"; usage ;;
        *) COMMAND="$1"; shift; break ;;
    esac
done

if [[ -z "$COMMAND" ]]; then
    log_error "请指定命令 (status | migrate | rollback | create | seed)"
    usage
fi

# MySQL 连接参数
MYSQL_HOST="${MYSQL_HOST:-localhost}"
MYSQL_PORT="${MYSQL_PORT:-3306}"
MYSQL_USER="${MYSQL_USER:-dbmaster}"
MYSQL_PASSWORD="${MYSQL_PASSWORD:-dbmaster-123}"
MYSQL_DATABASE="${MYSQL_DATABASE:-dbmaster}"

mysql_cmd() {
    mysql -h"$MYSQL_HOST" -P"$MYSQL_PORT" -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DATABASE" "$@"
}

get_executed_migrations() {
    mysql_cmd -N -e "SELECT version FROM schema_migrations ORDER BY version;" 2>/dev/null || echo ""
}

check_migrations_table() {
    mysql_cmd -N -e \
        "SELECT count(*) FROM information_schema.tables WHERE table_schema='$MYSQL_DATABASE' AND table_name='schema_migrations';" \
        2>/dev/null | grep -q 1
}

create_migrations_table() {
    log_info "创建迁移表..."
    mysql_cmd <<'EOF'
CREATE TABLE IF NOT EXISTS schema_migrations (
    version VARCHAR(255) PRIMARY KEY,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
EOF
    log_success "迁移表创建完成"
}

record_migration()  { mysql_cmd -e "INSERT INTO schema_migrations (version) VALUES ('$1');"; }
remove_migration()  { mysql_cmd -e "DELETE FROM schema_migrations WHERE version='$1';"; }

execute_sql() {
    local sql_file="$1"
    if [[ ! -f "$sql_file" ]]; then
        log_error "SQL 文件不存在：$sql_file"
        return 1
    fi
    [[ "$VERBOSE" == true ]] && log_info "执行 SQL：$sql_file"
    mysql_cmd < "$sql_file"
}

cmd_status() {
    log_info "数据库：$MYSQL_HOST:$MYSQL_PORT/$MYSQL_DATABASE"
    check_migrations_table || create_migrations_table
    local EXECUTED=$(get_executed_migrations)
    log_info "已执行的迁移:"
    if [[ -z "$EXECUTED" ]]; then echo "  (无)"; else
        echo "$EXECUTED" | while read v; do echo "  ✓ $v"; done
    fi
    log_info "待执行的迁移:"
    local PENDING=0
    if [[ -d "$MIGRATIONS_DIR" ]]; then
        for f in "$MIGRATIONS_DIR"/[0-9]*.sql; do
            [[ -f "$f" ]] || continue
            local fn=$(basename "$f"); local v="${fn%%.*}"
            echo "$EXECUTED" | grep -q "^${v}$" && continue
            echo "  ○ $fn"; PENDING=$((PENDING + 1))
        done
    fi
    [[ $PENDING -eq 0 ]] && echo "  (无)"
    log_info "待执行迁移数：$PENDING"
}

cmd_migrate() {
    log_info "开始执行迁移..."
    if [[ "$BACKUP_BEFORE_MIGRATE" == true && "$FORCE" != true ]]; then
        log_info "备份数据库..."
        "$SCRIPT_DIR/backup.sh" -t database -v
    fi
    check_migrations_table || create_migrations_table
    local EXECUTED=$(get_executed_migrations)
    local MIGRATED=0 FAILED=0
    if [[ -d "$MIGRATIONS_DIR" ]]; then
        for f in "$MIGRATIONS_DIR"/[0-9]*.sql; do
            [[ -f "$f" ]] || continue
            local fn=$(basename "$f"); local v="${fn%%.*}"
            echo "$EXECUTED" | grep -q "^${v}$" && continue
            log_info "执行迁移：$fn"
            if execute_sql "$f"; then
                record_migration "$v"
                log_success "迁移成功：$v"
                MIGRATED=$((MIGRATED + 1))
            else
                log_error "迁移失败：$fn"; FAILED=$((FAILED + 1)); break
            fi
        done
    fi
    [[ $FAILED -gt 0 ]] && { log_error "有 $FAILED 个迁移失败"; exit 1; }
    [[ $MIGRATED -eq 0 ]] && log_info "没有待执行的迁移" || log_success "成功执行 $MIGRATED 个迁移"
}

cmd_rollback() {
    local TARGET_VERSION="$1"
    log_info "开始回滚迁移..."
    check_migrations_table || { log_error "迁移表不存在，无法回滚"; exit 1; }
    local EXECUTED=$(get_executed_migrations | sort -r)
    [[ -z "$EXECUTED" ]] && { log_warning "没有已执行的迁移"; exit 0; }
    local ROLLED_BACK=0
    for v in $EXECUTED; do
        [[ -n "$TARGET_VERSION" && "$v" == "$TARGET_VERSION" ]] && break
        log_info "回滚迁移：$v"
        local rf="$MIGRATIONS_DIR/${v}.rollback.sql"
        if [[ -f "$rf" ]]; then
            if execute_sql "$rf"; then
                remove_migration "$v"
                log_success "回滚成功：$v"
                ROLLED_BACK=$((ROLLED_BACK + 1))
            else
                log_error "回滚失败：$v"; exit 1
            fi
        else
            log_warning "回滚文件不存在：$rf，跳过"
            remove_migration "$v"; ROLLED_BACK=$((ROLLED_BACK + 1))
        fi
    done
    log_success "成功回滚 $ROLLED_BACK 个迁移"
}

cmd_create() {
    local NAME="$1"
    [[ -z "$NAME" ]] && { log_error "请指定迁移名称"; exit 1; }
    mkdir -p "$MIGRATIONS_DIR"
    local VERSION=$(date +%Y%m%d%H%M%S)
    local FILE_PATH="$MIGRATIONS_DIR/${VERSION}_${NAME}.sql"
    local ROLLBACK_FILE_PATH="$MIGRATIONS_DIR/${VERSION}_${NAME}.rollback.sql"
    cat > "$FILE_PATH" <<EOF
-- Migration: $NAME
-- Version: $VERSION
-- TODO: 添加向上迁移 SQL
EOF
    cat > "$ROLLBACK_FILE_PATH" <<EOF
-- Rollback: $NAME
-- Version: $VERSION
-- TODO: 添加回滚 SQL
EOF
    log_success "创建迁移文件:"
    log_info "  $FILE_PATH"
    log_info "  $ROLLBACK_FILE_PATH"
}

cmd_seed() {
    log_info "执行数据填充..."
    local SEEDS_DIR="$SCRIPT_DIR/seeds"
    [[ ! -d "$SEEDS_DIR" ]] && { log_warning "种子目录不存在：$SEEDS_DIR"; exit 0; }
    local SEEDED=0
    for f in "$SEEDS_DIR"/*.sql; do
        [[ -f "$f" ]] || continue
        log_info "执行种子数据：$(basename "$f")"
        if execute_sql "$f"; then
            SEEDED=$((SEEDED + 1))
            log_success "种子数据加载成功：$(basename "$f")"
        else
            log_error "种子数据加载失败：$(basename "$f")"
        fi
    done
    log_success "完成 $SEEDED 个种子数据加载"
}

case $COMMAND in
    status)   cmd_status ;;
    migrate)  cmd_migrate ;;
    rollback) cmd_rollback "$1" ;;
    create)   cmd_create "$1" ;;
    seed)     cmd_seed ;;
    *)        log_error "未知命令：$COMMAND"; usage ;;
esac

exit 0
