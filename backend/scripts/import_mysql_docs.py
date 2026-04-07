"""
MySQL 8.0 官方文档导入脚本 v2
策略：每个页面 = 一篇知识文章（整合模式），过滤噪音页，内容存入 MySQL + ChromaDB

用法：
    cd backend
    python scripts/import_mysql_docs.py [--limit N] [--dry-run] [--clean]

选项：
    --limit N    只导入前 N 篇（测试用）
    --dry-run    只解析不写入
    --clean      导入前清除旧的 mysql8_official_doc 数据
    --concurrency 并发线程数，默认 4
"""
from __future__ import annotations
import sys, os, argparse, hashlib, logging, time, uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import get_config
from models.chroma import init_chroma, get_collection
from models import db as db_mod

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger("import_mysql_docs")

# ─────────────────────────────────────────────────────────────────────────────
# 重点章节：DBA 高频使用，每页一篇文章
# 格式：(url路径, 分类标签, 中文主题)
# ─────────────────────────────────────────────────────────────────────────────
CURATED_PAGES = [
    # 优化专题
    ("optimization.html",                       "性能优化",   "MySQL 优化概览"),
    ("optimization-indexes.html",               "性能优化",   "索引优化"),
    ("optimization-benchmarking.html",          "性能优化",   "性能基准测试"),
    ("query-optimization.html",                 "性能优化",   "查询优化"),
    ("select-optimization.html",                "性能优化",   "SELECT 优化"),
    ("where-optimization.html",                 "性能优化",   "WHERE 子句优化"),
    ("order-by-optimization.html",              "性能优化",   "ORDER BY 优化"),
    ("group-by-optimization.html",              "性能优化",   "GROUP BY 优化"),
    ("limit-optimization.html",                 "性能优化",   "LIMIT 优化"),
    ("index-merge-optimization.html",           "性能优化",   "索引合并优化"),
    ("join-optimization.html",                  "性能优化",   "JOIN 优化"),
    ("subquery-optimization.html",              "性能优化",   "子查询优化"),
    ("explain-output.html",                     "性能优化",   "EXPLAIN 输出详解"),
    ("execution-plan-information.html",         "性能优化",   "执行计划信息"),
    ("controlling-query-plan-evaluation.html",  "性能优化",   "查询计划控制"),
    ("optimizer-hints.html",                    "性能优化",   "优化器提示"),
    ("buffering-caching.html",                  "性能优化",   "缓冲与缓存"),
    ("innodb-buffer-pool.html",                 "性能优化",   "InnoDB Buffer Pool"),
    ("optimizing-innodb.html",                  "性能优化",   "InnoDB 优化"),
    ("optimizing-innodb-bulk-data-loading.html","性能优化",   "InnoDB 批量数据加载优化"),
    ("optimizing-innodb-queries.html",          "性能优化",   "InnoDB 查询优化"),
    ("optimizing-innodb-ddl-operations.html",   "性能优化",   "InnoDB DDL 优化"),
    ("optimizing-innodb-diskio.html",           "性能优化",   "InnoDB 磁盘 IO 优化"),
    ("optimizing-innodb-logging.html",          "性能优化",   "InnoDB 日志优化"),
    ("optimizing-memory-tables.html",           "性能优化",   "内存表优化"),
    ("optimizing-myisam.html",                  "性能优化",   "MyISAM 优化"),
    ("lock-tables-and-triggers.html",           "性能优化",   "LOCK TABLES 与触发器"),
    ("optimize-multitable.html",                "性能优化",   "多表优化"),

    # InnoDB 存储引擎
    ("innodb-introduction.html",                "InnoDB",    "InnoDB 简介"),
    ("innodb-architecture.html",                "InnoDB",    "InnoDB 架构"),
    ("innodb-in-memory-structures.html",        "InnoDB",    "InnoDB 内存结构"),
    ("innodb-on-disk-structures.html",          "InnoDB",    "InnoDB 磁盘结构"),
    ("innodb-locking.html",                     "InnoDB",    "InnoDB 锁机制"),
    ("innodb-transaction-isolation-levels.html","InnoDB",    "InnoDB 事务隔离级别"),
    ("innodb-deadlocks.html",                   "InnoDB",    "InnoDB 死锁"),
    ("innodb-deadlock-detection.html",          "InnoDB",    "InnoDB 死锁检测"),
    ("innodb-redo-log.html",                    "InnoDB",    "InnoDB Redo Log"),
    ("innodb-undo-logs.html",                   "InnoDB",    "InnoDB Undo Log"),
    ("innodb-checkpoints.html",                 "InnoDB",    "InnoDB Checkpoint"),
    ("innodb-change-buffer.html",               "InnoDB",    "InnoDB Change Buffer"),
    ("innodb-adaptive-hash.html",               "InnoDB",    "InnoDB 自适应哈希索引"),
    ("innodb-doublewrite-buffer.html",          "InnoDB",    "InnoDB Doublewrite Buffer"),
    ("innodb-row-format.html",                  "InnoDB",    "InnoDB 行格式"),
    ("innodb-file-per-table-tablespaces.html",  "InnoDB",    "InnoDB 独立表空间"),
    ("innodb-general-tablespaces.html",         "InnoDB",    "InnoDB 通用表空间"),
    ("innodb-compression.html",                 "InnoDB",    "InnoDB 压缩"),
    ("innodb-online-ddl.html",                  "InnoDB",    "InnoDB Online DDL"),
    ("innodb-online-ddl-operations.html",       "InnoDB",    "InnoDB Online DDL 操作"),
    ("innodb-performance-schema.html",          "InnoDB",    "InnoDB Performance Schema"),
    ("innodb-monitors.html",                    "InnoDB",    "InnoDB 监控"),
    ("innodb-backup.html",                      "InnoDB",    "InnoDB 备份"),
    ("innodb-recovery.html",                    "InnoDB",    "InnoDB 恢复"),

    # 锁与事务
    ("internal-locking.html",                   "锁与事务",  "MySQL 内部锁机制"),
    ("metadata-locking.html",                   "锁与事务",  "元数据锁 MDL"),
    ("innodb-locking-reads.html",               "锁与事务",  "InnoDB 锁定读"),
    ("innodb-locks-set.html",                   "锁与事务",  "InnoDB 各语句设置的锁"),
    ("commit.html",                             "锁与事务",  "COMMIT"),
    ("rollback.html",                           "锁与事务",  "ROLLBACK"),
    ("savepoints.html",                         "锁与事务",  "SAVEPOINT"),

    # 慢查询 & 执行计划
    ("slow-query-log.html",                     "慢查询",    "慢查询日志"),
    ("execution-plan-information.html",         "慢查询",    "执行计划信息"),
    ("performance-schema-query-profiling.html", "慢查询",    "Performance Schema 查询分析"),

    # 复制
    ("replication.html",                        "复制",      "复制概述"),
    ("replication-configuration.html",          "复制",      "复制配置"),
    ("replication-howto.html",                  "复制",      "复制操作指南"),
    ("replication-gtids.html",                  "复制",      "GTID 复制"),
    ("replication-solutions.html",              "复制",      "复制解决方案"),
    ("replication-notes.html",                  "复制",      "复制注意事项"),
    ("replica-logs.html",                       "复制",      "副本日志"),
    ("replication-threads.html",                "复制",      "复制线程"),
    ("replication-delayed.html",                "复制",      "延迟复制"),
    ("replication-privilege-checks.html",       "复制",      "复制权限检查"),
    ("group-replication.html",                  "复制",      "组复制概述"),
    ("group-replication-getting-started.html",  "复制",      "组复制入门"),
    ("group-replication-monitoring.html",       "复制",      "组复制监控"),
    ("group-replication-limitations.html",      "复制",      "组复制限制"),

    # 备份与恢复
    ("backup-and-recovery.html",                "备份恢复",  "备份与恢复概述"),
    ("backup-types.html",                       "备份恢复",  "备份类型"),
    ("backup-policy.html",                      "备份恢复",  "备份策略"),
    ("mysqldump.html",                          "备份恢复",  "mysqldump 使用指南"),
    ("mysqlbinlog.html",                        "备份恢复",  "mysqlbinlog 使用指南"),
    ("point-in-time-recovery.html",             "备份恢复",  "基于时间点的恢复"),
    ("recovery-from-backup.html",               "备份恢复",  "从备份恢复"),
    ("innodb-backup.html",                      "备份恢复",  "InnoDB 备份"),
    ("innodb-recovery.html",                    "备份恢复",  "InnoDB 恢复"),
    ("binary-log.html",                         "备份恢复",  "二进制日志"),

    # Performance Schema
    ("performance-schema.html",                 "监控",      "Performance Schema 概述"),
    ("performance-schema-quick-start.html",     "监控",      "Performance Schema 快速入门"),
    ("performance-schema-setup-tables.html",    "监控",      "Performance Schema 配置表"),
    ("performance-schema-event-tables.html",    "监控",      "Performance Schema 事件表"),
    ("performance-schema-summary-tables.html",  "监控",      "Performance Schema 汇总表"),
    ("performance-schema-lock-tables.html",     "监控",      "Performance Schema 锁表"),
    ("performance-schema-statement-tables.html","监控",      "Performance Schema 语句表"),
    ("performance-schema-transaction-tables.html","监控",    "Performance Schema 事务表"),
    ("performance-schema-instance-tables.html", "监控",      "Performance Schema 实例表"),
    ("performance-schema-error-tables.html",    "监控",      "Performance Schema 错误表"),
    ("performance-schema-examples.html",        "监控",      "Performance Schema 示例"),

    # sys schema
    ("sys-schema.html",                         "监控",      "sys schema 概述"),
    ("sys-schema-usage.html",                   "监控",      "sys schema 使用方式"),
    ("sys-schema-views.html",                   "监控",      "sys schema 视图"),
    ("sys-schema-procedures.html",              "监控",      "sys schema 存储过程"),
    ("sys-schema-functions.html",               "监控",      "sys schema 函数"),

    # 安全
    ("security.html",                           "安全",      "安全概述"),
    ("general-security-issues.html",            "安全",      "通用安全问题"),
    ("access-control.html",                     "安全",      "访问控制"),
    ("privilege-system.html",                   "安全",      "权限系统"),
    ("account-management.html",                 "安全",      "账号管理"),
    ("connection-access-control.html",          "安全",      "连接访问控制"),
    ("request-access-control.html",             "安全",      "请求访问控制"),
    ("audit-log.html",                          "安全",      "审计日志"),
    ("encrypted-connections.html",              "安全",      "加密连接"),
    ("firewall.html",                           "安全",      "防火墙插件"),
    ("roles.html",                              "安全",      "角色管理"),

    # 服务器管理
    ("server-administration.html",              "运维管理",  "服务器管理概述"),
    ("server-configuration.html",               "运维管理",  "服务器配置"),
    ("server-system-variable-reference.html",   "运维管理",  "系统变量参考"),
    ("server-status-variable-reference.html",   "运维管理",  "状态变量参考"),
    ("server-logs.html",                        "运维管理",  "服务器日志"),
    ("error-log.html",                          "运维管理",  "错误日志"),
    ("general-query-log.html",                  "运维管理",  "通用查询日志"),
    ("server-configuration-defaults.html",      "运维管理",  "服务器配置默认值"),
    ("connection-management.html",              "运维管理",  "连接管理"),
    ("thread-pool-plugin.html",                 "运维管理",  "线程池插件"),
    ("host-cache.html",                         "运维管理",  "主机缓存"),
    ("server-shutdown.html",                    "运维管理",  "服务器关闭"),

    # SQL 语句
    ("sql-statements.html",                     "SQL语句",   "SQL 语句概览"),
    ("sql-data-manipulation-statements.html",   "SQL语句",   "DML 语句"),
    ("select.html",                             "SQL语句",   "SELECT 语句"),
    ("insert.html",                             "SQL语句",   "INSERT 语句"),
    ("update.html",                             "SQL语句",   "UPDATE 语句"),
    ("delete.html",                             "SQL语句",   "DELETE 语句"),
    ("join.html",                               "SQL语句",   "JOIN 语法"),
    ("sql-data-definition-statements.html",     "SQL语句",   "DDL 语句"),
    ("create-table.html",                       "SQL语句",   "CREATE TABLE"),
    ("alter-table.html",                        "SQL语句",   "ALTER TABLE"),
    ("create-index.html",                       "SQL语句",   "CREATE INDEX"),
    ("drop-table.html",                         "SQL语句",   "DROP TABLE"),
    ("show.html",                               "SQL语句",   "SHOW 语句"),
    ("show-processlist.html",                   "SQL语句",   "SHOW PROCESSLIST"),
    ("show-status.html",                        "SQL语句",   "SHOW STATUS"),
    ("show-variables.html",                     "SQL语句",   "SHOW VARIABLES"),
    ("show-engine.html",                        "SQL语句",   "SHOW ENGINE"),
    ("explain.html",                            "SQL语句",   "EXPLAIN"),
    ("kill.html",                               "SQL语句",   "KILL"),
    ("set-variable.html",                       "SQL语句",   "SET 变量"),
    ("analyze-table.html",                      "SQL语句",   "ANALYZE TABLE"),
    ("optimize-table.html",                     "SQL语句",   "OPTIMIZE TABLE"),
    ("repair-table.html",                       "SQL语句",   "REPAIR TABLE"),
    ("check-table.html",                        "SQL语句",   "CHECK TABLE"),
    ("flush.html",                              "SQL语句",   "FLUSH"),
    ("reset.html",                              "SQL语句",   "RESET"),

    # 数据类型
    ("data-types.html",                         "数据类型",  "数据类型概览"),
    ("numeric-types.html",                      "数据类型",  "数值类型"),
    ("date-and-time-types.html",                "数据类型",  "日期时间类型"),
    ("string-types.html",                       "数据类型",  "字符串类型"),
    ("json.html",                               "数据类型",  "JSON 数据类型"),
    ("blob.html",                               "数据类型",  "BLOB/TEXT 类型"),
    ("column-count-limit.html",                 "数据类型",  "列数量限制"),

    # 函数与运算符
    ("functions.html",                          "函数",      "函数概览"),
    ("aggregate-functions.html",                "函数",      "聚合函数"),
    ("window-functions.html",                   "函数",      "窗口函数"),
    ("string-functions.html",                   "函数",      "字符串函数"),
    ("date-and-time-functions.html",            "函数",      "日期时间函数"),
    ("numeric-functions.html",                  "函数",      "数值函数"),
    ("json-functions.html",                     "函数",      "JSON 函数"),
    ("information-functions.html",              "函数",      "信息函数"),
    ("flow-control-functions.html",             "函数",      "流程控制函数"),
    ("miscellaneous-functions.html",            "函数",      "其他函数"),

    # 分区
    ("partitioning.html",                       "分区",      "分区概述"),
    ("partitioning-types.html",                 "分区",      "分区类型"),
    ("partitioning-management.html",            "分区",      "分区管理"),
    ("partitioning-pruning.html",               "分区",      "分区裁剪"),
    ("partitioning-limitations.html",           "分区",      "分区限制"),

    # 字符集
    ("charset.html",                            "字符集",    "字符集概述"),
    ("charset-mysql.html",                      "字符集",    "MySQL 字符集支持"),
    ("charset-general.html",                    "字符集",    "字符集通用说明"),
    ("charset-unicode.html",                    "字符集",    "Unicode 字符集"),
    ("charset-binary-set.html",                 "字符集",    "Binary 字符集"),
    ("charset-collation-coercibility.html",     "字符集",    "排序规则强制性"),

    # 存储过程与触发器
    ("stored-programs.html",                    "存储程序",  "存储程序概述"),
    ("stored-routines.html",                    "存储程序",  "存储例程"),
    ("stored-procedures.html",                  "存储程序",  "存储过程"),
    ("trigger-syntax.html",                     "存储程序",  "触发器语法"),
    ("event-scheduler.html",                    "存储程序",  "事件调度器"),
    ("views.html",                              "存储程序",  "视图"),

    # 错误处理
    ("error-handling.html",                     "错误处理",  "错误处理"),
    ("error-messages.html",                     "错误处理",  "错误消息"),
    ("signal.html",                             "错误处理",  "SIGNAL/RESIGNAL"),
    ("declare-handler.html",                    "错误处理",  "DECLARE HANDLER"),
]

# 需要跳过的噪音页面关键字（URL 包含这些词的页面不导入）
SKIP_URL_KEYWORDS = [
    "dynindex", "glossary", "added-deprecated-removed",
    "mysql-cluster", "ndb-", "ndbcluster",   # NDB Cluster 篇幅巨大且不常用
    "faqs-",                                   # FAQ 索引页
]

PAGE_MAX_CHARS = 6000    # 单篇文章最大保留字符（超过截断，不再细分）
MIN_CONTENT_CHARS = 100  # 低于此长度的页面丢弃
REQUEST_TIMEOUT = 20
REQUEST_DELAY = 0.2
MAX_RETRIES = 3
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; DBMaster-DocImporter/2.0)"}
BASE_URL = "https://dev.mysql.com/doc/refman/8.0/en/"


# ─────────────────── 网络 ────────────────────────────────────────────────────

def fetch_html(url: str, session: requests.Session) -> str | None:
    for attempt in range(MAX_RETRIES):
        try:
            resp = session.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            return resp.text
        except requests.RequestException as e:
            if attempt < MAX_RETRIES - 1:
                time.sleep(2 ** attempt)
            else:
                logger.warning("请求失败: %s — %s", url, e)
                return None


# ─────────────────── 解析 ────────────────────────────────────────────────────

def extract_article(html: str, page_url: str, title_hint: str) -> dict | None:
    """
    将整个页面提取为一篇文章。
    返回 {"title", "content", "url", "summary"}
    """
    soup = BeautifulSoup(html, "html.parser")

    # 去噪
    for tag in soup.select("nav, header, footer, .toc, .navigation, script, style, "
                           ".prev-next, #footer, .copyright, .breadcrumb, "
                           ".docnav, .legalnotice, table.nav"):
        tag.decompose()

    # 找正文
    body = (
        soup.select_one("div.section")
        or soup.select_one("div#docs-body")
        or soup.select_one("main")
        or soup.select_one("article")
        or soup.body
    )
    if not body:
        return None

    # 提取 h1/h2 作为标题
    h1 = body.find(["h1", "h2"])
    title = h1.get_text(" ", strip=True) if h1 else title_hint

    # 提取所有文本段落
    parts = []
    for elem in body.find_all(["h1", "h2", "h3", "h4", "p", "li", "pre", "dt", "dd", "blockquote"]):
        text = elem.get_text(" ", strip=True)
        if text and len(text) > 10:
            parts.append(text)

    content = "\n\n".join(parts)

    # 截断超长内容
    if len(content) > PAGE_MAX_CHARS:
        content = content[:PAGE_MAX_CHARS] + "…（内容已截断）"

    if len(content) < MIN_CONTENT_CHARS:
        return None

    # 摘要取前 200 字
    summary = content[:200].replace("\n", " ")

    return {
        "title": title[:300],
        "content": content,
        "summary": summary,
        "url": page_url,
    }


# ─────────────────── 清理旧数据 ──────────────────────────────────────────────

def clean_old_data(col, dry_run: bool) -> None:
    logger.info("清除旧 mysql8_official_doc 数据...")
    if dry_run:
        logger.info("[dry-run] 跳过清除")
        return
    try:
        # ChromaDB：按 source 批量删除
        result = col.get(where={"source": "mysql8_official_doc"}, include=[])
        old_ids = result.get("ids", [])
        if old_ids:
            batch = 500
            for i in range(0, len(old_ids), batch):
                col.delete(ids=old_ids[i:i+batch])
            logger.info("ChromaDB 删除 %d 条旧记录", len(old_ids))
    except Exception as e:
        logger.warning("ChromaDB 清除失败: %s", e)

    try:
        db_mod.execute("DELETE FROM knowledge_cases WHERE category='mysql8_reference'")
        logger.info("MySQL knowledge_cases 旧记录已清除")
    except Exception as e:
        logger.warning("MySQL 清除失败: %s", e)


# ─────────────────── 去重 ────────────────────────────────────────────────────

def url_hash(url: str) -> str:
    return hashlib.md5(url.encode()).hexdigest()[:16]

def load_imported_urls(col) -> set[str]:
    try:
        r = col.get(where={"source": "mysql8_official_doc"}, include=["metadatas"])
        return {m.get("url", "") for m in r.get("metadatas", [])}
    except Exception:
        return set()


# ─────────────────── 写入 ────────────────────────────────────────────────────

def write_article(col, article: dict, category: str, dry_run: bool) -> str:
    """写入单篇文章，返回 doc_id"""
    doc_id = f"mysql8doc_{url_hash(article['url'])}"
    now = datetime.now(timezone.utc).isoformat()

    if not dry_run:
        # ChromaDB：以 url_hash 为唯一 ID，upsert 防重
        col.upsert(
            ids=[doc_id],
            documents=[f"{article['title']}\n\n{article['content']}"],
            metadatas=[{
                "title": article["title"],
                "url": article["url"][:500],
                "url_hash": url_hash(article["url"]),
                "source": "mysql8_official_doc",
                "category": category,
                "summary": article["summary"][:300],
                "created_at": now,
            }],
        )

        # MySQL：upsert（chroma_doc_id 唯一）
        existing = db_mod.fetchone(
            "SELECT id FROM knowledge_cases WHERE chroma_doc_id=%s", (doc_id,)
        )
        if existing:
            db_mod.execute(
                "UPDATE knowledge_cases SET title=%s, category=%s, tags=%s WHERE chroma_doc_id=%s",
                (article["title"][:500], category, f"mysql,mysql8,{category}", doc_id),
            )
        else:
            db_mod.execute(
                "INSERT INTO knowledge_cases"
                "(id, chroma_doc_id, collection, title, category, tags, created_at)"
                " VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (str(uuid.uuid4()), doc_id, "knowledge_base",
                 article["title"][:500], category,
                 f"mysql,mysql8,{category}", now),
            )
    return doc_id


# ─────────────────── 主流程 ──────────────────────────────────────────────────

def should_skip(url: str) -> bool:
    for kw in SKIP_URL_KEYWORDS:
        if kw in url:
            return True
    return False


def run(limit: int | None, dry_run: bool, clean: bool, concurrency: int) -> None:
    cfg = get_config()
    init_chroma(cfg.chroma_path)
    col = get_collection("knowledge_base")

    if not dry_run:
        try:
            db_mod.init_db(cfg.mysql_config)
            logger.info("MySQL 连接成功")
        except Exception as e:
            logger.warning("MySQL 连接失败，索引将跳过: %s", e)

    if clean:
        clean_old_data(col, dry_run)
        imported_urls: set[str] = set()
    else:
        imported_urls = load_imported_urls(col)
        logger.info("已导入 %d 篇（断点续传）", len(imported_urls))

    # 构建任务列表（去重 + 过滤）
    seen_urls: set[str] = set()
    tasks: list[tuple[str, str, str]] = []  # (url, category, title_hint)
    for path, category, title_hint in CURATED_PAGES:
        url = BASE_URL + path
        if url in seen_urls or url in imported_urls or should_skip(url):
            continue
        seen_urls.add(url)
        tasks.append((url, category, title_hint))

    if limit:
        tasks = tasks[:limit]

    logger.info("准备导入 %d 篇文章 (dry_run=%s, concurrency=%d)", len(tasks), dry_run, concurrency)

    session = requests.Session()
    session.headers.update(HEADERS)

    ok = skipped = failed = 0

    def process(task: tuple[str, str, str]) -> tuple[str, bool, str]:
        url, category, title_hint = task
        time.sleep(REQUEST_DELAY)
        html = fetch_html(url, session)
        if not html:
            return url, False, "fetch_failed"
        article = extract_article(html, url, title_hint)
        if not article:
            return url, False, "empty_content"
        write_article(col, article, category, dry_run)
        return url, True, article["title"]

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = {executor.submit(process, t): t for t in tasks}
        done = 0
        for future in as_completed(futures):
            done += 1
            url, success, info = future.result()
            if success:
                ok += 1
                logger.info("[%d/%d] ✓ %s | %s", done, len(tasks), info, url.split("/")[-1])
            else:
                if info == "fetch_failed":
                    failed += 1
                else:
                    skipped += 1
                logger.debug("[%d/%d] skip(%s): %s", done, len(tasks), info, url.split("/")[-1])

    logger.info("完成：%d 篇写入，%d 篇内容为空跳过，%d 篇抓取失败", ok, skipped, failed)

    # 验证
    if not dry_run:
        total = col.count()
        mysql_cnt = (db_mod.fetchone(
            "SELECT COUNT(*) as c FROM knowledge_cases WHERE category LIKE 'mysql%' OR tags LIKE '%mysql8%'"
        ) or {}).get("c", 0)
        logger.info("知识库总量: ChromaDB=%d, MySQL=%d", total, mysql_cnt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="导入 MySQL 8.0 官方文档（整合模式）")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--clean", action="store_true", help="先清除旧数据再导入")
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()

    try:
        import bs4  # noqa
    except ImportError:
        print("pip install beautifulsoup4")
        sys.exit(1)

    run(limit=args.limit, dry_run=args.dry_run, clean=args.clean, concurrency=args.concurrency)
