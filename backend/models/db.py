"""MySQL 数据库初始化与连接管理"""
from __future__ import annotations
import re
import logging
from contextlib import contextmanager
from datetime import datetime
from typing import Optional, List, Dict

import pymysql
import pymysql.cursors


logger = logging.getLogger(__name__)

_db_config: dict = {}


def _to_mysql_sql(sql: str) -> str:
    """将 ? 占位符替换为 MySQL 的 %s"""
    sql = sql.replace("?", "%s")
    return sql


def init_db(db_config: dict) -> None:
    """初始化数据库连接配置并执行建表 DDL"""
    global _db_config
    _db_config = db_config

    schema_path = __import__("pathlib").Path(__file__).parent / "schema.sql"
    schema_sql = schema_path.read_text(encoding="utf-8")

    with get_conn() as conn:
        cursor = conn.cursor()
        for statement in schema_sql.split(";"):
            # 去掉注释行，保留实际 SQL
            lines = [l for l in statement.splitlines() if not l.strip().startswith("--")]
            stmt = "\n".join(lines).strip()
            if not stmt:
                continue
            try:
                cursor.execute(stmt)
            except pymysql.err.OperationalError as e:
                if e.args[0] in (1060, 1061, 1050):  # Duplicate column/key/table already exists
                    pass
                else:
                    logger.warning("DDL warning: %s | SQL: %s", e, stmt[:120])
            except Exception as e:
                logger.warning("DDL skip: %s | SQL: %s", e, stmt[:120])
        conn.commit()

    # 幂等列迁移：为已存在的表补充新列（CREATE TABLE 不会 ALTER 已有表）
    _migrate_columns()

    logger.info("MySQL 数据库初始化完成，host=%s db=%s", db_config.get("host"), db_config.get("db"))


def _migrate_columns() -> None:
    """为已存在的表补充缺失列，保证向前兼容"""
    migrations = [
        ("slow_queries", "rows_affected",   "INT NOT NULL DEFAULT 0 COMMENT 'log_slow_extra=ON'"),
        ("slow_queries", "thread_id",       "INT DEFAULT NULL COMMENT 'log_slow_extra=ON'"),
        ("slow_queries", "db_name",         "VARCHAR(255) DEFAULT NULL COMMENT 'log_slow_extra=ON'"),
        # performance_schema 新增聚合字段
        ("instances",    "ps_last_seen",    "VARCHAR(50) DEFAULT ''"),
        ("slow_queries", "digest",          "VARCHAR(64) NULL"),
        ("slow_queries", "digest_text",     "TEXT NULL"),
        ("slow_queries", "count_star",      "INT DEFAULT 1"),
        ("slow_queries", "query_time_total","DOUBLE DEFAULT 0"),
        ("slow_queries", "query_time_max",  "DOUBLE DEFAULT 0"),
        ("slow_queries", "no_index_used",   "INT DEFAULT 0"),
        ("slow_queries", "tmp_disk_tables", "INT DEFAULT 0"),
        ("slow_queries", "tmp_tables",      "INT DEFAULT 0"),
        ("slow_queries", "first_seen",      "VARCHAR(50) NULL"),
        ("slow_queries", "last_seen",       "VARCHAR(50) NULL"),
    ]
    with get_conn() as conn:
        with conn.cursor() as cur:
            for table, col, col_def in migrations:
                cur.execute(
                    "SELECT COUNT(*) AS cnt FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s AND COLUMN_NAME=%s",
                    (table, col),
                )
                row = cur.fetchone()
                if not row or row.get("cnt", 0) == 0:
                    try:
                        cur.execute(f"ALTER TABLE `{table}` ADD COLUMN `{col}` {col_def}")
                        logger.info("迁移：ALTER TABLE %s ADD COLUMN %s", table, col)
                    except Exception as e:
                        logger.warning("迁移失败 %s.%s: %s", table, col, e)

            # 幂等创建 digest 索引
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM information_schema.STATISTICS "
                "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='slow_queries' "
                "AND INDEX_NAME='idx_slow_queries_digest'",
            )
            row = cur.fetchone()
            if not row or row.get("cnt", 0) == 0:
                try:
                    cur.execute(
                        "ALTER TABLE `slow_queries` ADD INDEX `idx_slow_queries_digest` (instance_id, digest)"
                    )
                    logger.info("迁移：创建索引 idx_slow_queries_digest")
                except Exception as e:
                    logger.warning("迁移索引失败 idx_slow_queries_digest: %s", e)

        conn.commit()


def get_db_config() -> dict:
    return _db_config


@contextmanager
def get_conn():
    """获取 MySQL 连接上下文（自动 commit/rollback/close）"""
    conn = pymysql.connect(
        host=_db_config.get("host", "127.0.0.1"),
        port=int(_db_config.get("port", 3306)),
        user=_db_config.get("user", "root"),
        password=_db_config.get("password", ""),
        database=_db_config.get("db", "dbmaster"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
        connect_timeout=10,
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def fetchall(sql: str, params: tuple = ()) -> List[Dict]:
    """执行查询，返回字典列表"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(_to_mysql_sql(sql), params or None)
            return cur.fetchall()


def fetchone(sql: str, params: tuple = ()) -> Optional[dict]:
    """执行查询，返回单行字典"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(_to_mysql_sql(sql), params or None)
            return cur.fetchone()


def execute(sql: str, params: tuple = ()) -> int:
    """执行 INSERT/UPDATE/DELETE，返回 lastrowid 或 rowcount"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(_to_mysql_sql(sql), params or None)
            return cur.lastrowid or cur.rowcount
