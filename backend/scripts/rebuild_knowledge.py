"""
知识库重建脚本（离线模式）
从现有 ChromaDB 碎片中，按页面 URL 合并为大块文章，重写 ChromaDB + MySQL

用法：
    cd backend
    python scripts/rebuild_knowledge.py [--dry-run]
"""
from __future__ import annotations
import sys, os, argparse, uuid, logging
from collections import defaultdict
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import get_config
from models.chroma import init_chroma, get_collection
from models import db as db_mod

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger("rebuild_knowledge")

# 噪音页面关键字，合并后仍丢弃
SKIP_URL_KEYWORDS = ["dynindex", "ndb-", "ndbcluster", "mysql-cluster", "faqs-"]

# 每篇文章最大字符
ARTICLE_MAX_CHARS = 5000
MIN_ARTICLE_CHARS = 150

# URL → (分类, 中文主题)
URL_CATEGORY_MAP = {
    "optimization":            ("性能优化", "MySQL 优化"),
    "innodb-buffer-pool":      ("性能优化", "InnoDB Buffer Pool"),
    "explain":                 ("性能优化", "EXPLAIN 执行计划"),
    "slow-query-log":          ("慢查询",   "慢查询日志"),
    "innodb-locking":          ("InnoDB",   "InnoDB 锁机制"),
    "innodb-deadlock":         ("InnoDB",   "InnoDB 死锁"),
    "innodb-transaction":      ("InnoDB",   "InnoDB 事务"),
    "innodb-redo-log":         ("InnoDB",   "InnoDB Redo Log"),
    "innodb-undo":             ("InnoDB",   "InnoDB Undo Log"),
    "innodb-architecture":     ("InnoDB",   "InnoDB 架构"),
    "innodb-online-ddl":       ("InnoDB",   "InnoDB Online DDL"),
    "innodb-row-format":       ("InnoDB",   "InnoDB 行格式"),
    "innodb-compression":      ("InnoDB",   "InnoDB 压缩"),
    "innodb-recovery":         ("InnoDB",   "InnoDB 恢复"),
    "innodb-backup":           ("备份恢复", "InnoDB 备份"),
    "innodb-":                 ("InnoDB",   "InnoDB"),
    "replication":             ("复制",     "复制"),
    "group-replication":       ("复制",     "组复制"),
    "backup":                  ("备份恢复", "备份恢复"),
    "binary-log":              ("备份恢复", "二进制日志"),
    "mysqldump":               ("备份恢复", "mysqldump"),
    "mysqlbinlog":             ("备份恢复", "mysqlbinlog"),
    "point-in-time":           ("备份恢复", "时间点恢复"),
    "performance-schema":      ("监控",     "Performance Schema"),
    "sys-schema":              ("监控",     "sys schema"),
    "security":                ("安全",     "安全"),
    "access-control":          ("安全",     "访问控制"),
    "account-management":      ("安全",     "账号管理"),
    "encrypted-connections":   ("安全",     "加密连接"),
    "audit-log":               ("安全",     "审计日志"),
    "select":                  ("SQL语句",  "SELECT"),
    "insert":                  ("SQL语句",  "INSERT"),
    "update":                  ("SQL语句",  "UPDATE"),
    "delete":                  ("SQL语句",  "DELETE"),
    "create-table":            ("SQL语句",  "CREATE TABLE"),
    "alter-table":             ("SQL语句",  "ALTER TABLE"),
    "create-index":            ("SQL语句",  "CREATE INDEX"),
    "show-":                   ("SQL语句",  "SHOW 语句"),
    "kill":                    ("SQL语句",  "KILL"),
    "flush":                   ("SQL语句",  "FLUSH"),
    "analyze-table":           ("SQL语句",  "ANALYZE TABLE"),
    "optimize-table":          ("SQL语句",  "OPTIMIZE TABLE"),
    "data-types":              ("数据类型", "数据类型"),
    "numeric-types":           ("数据类型", "数值类型"),
    "date-and-time-types":     ("数据类型", "日期时间类型"),
    "string-types":            ("数据类型", "字符串类型"),
    "json":                    ("数据类型", "JSON"),
    "aggregate-functions":     ("函数",     "聚合函数"),
    "window-functions":        ("函数",     "窗口函数"),
    "string-functions":        ("函数",     "字符串函数"),
    "date-and-time-functions": ("函数",     "日期时间函数"),
    "json-functions":          ("函数",     "JSON 函数"),
    "partitioning":            ("分区",     "分区"),
    "charset":                 ("字符集",   "字符集"),
    "stored-":                 ("存储程序", "存储程序"),
    "trigger":                 ("存储程序", "触发器"),
    "event-scheduler":         ("存储程序", "事件调度器"),
    "views":                   ("存储程序", "视图"),
    "error-":                  ("错误处理", "错误处理"),
    "server-system-variables": ("运维管理", "服务器系统变量"),
    "server-status-variables": ("运维管理", "服务器状态变量"),
    "server-":                 ("运维管理", "服务器管理"),
    "connection-management":   ("运维管理", "连接管理"),
    "thread-pool":             ("运维管理", "线程池"),
    "general-query-log":       ("运维管理", "通用查询日志"),
    "error-log":               ("运维管理", "错误日志"),
    "internal-locking":        ("锁与事务", "内部锁机制"),
    "metadata-locking":        ("锁与事务", "元数据锁 MDL"),
    "locking-reads":           ("锁与事务", "锁定读"),
    "innodb-locks-set":        ("锁与事务", "InnoDB 锁集合"),
}

def guess_category(url: str) -> tuple[str, str]:
    filename = url.rstrip("/").rsplit("/", 1)[-1].replace(".html", "")
    for key, (cat, topic) in URL_CATEGORY_MAP.items():
        if key in filename:
            return cat, topic
    # fallback：用文件名生成
    topic = filename.replace("-", " ").title()
    return "MySQL参考", topic


def should_skip(url: str) -> bool:
    for kw in SKIP_URL_KEYWORDS:
        if kw in url:
            return True
    return False


def run(dry_run: bool) -> None:
    cfg = get_config()
    init_chroma(cfg.chroma_path)
    col = get_collection("knowledge_base")

    if not dry_run:
        db_mod.init_db(cfg.mysql_config)

    # ── 1. 读取所有 mysql8 碎片 ──────────────────────────────────────────────
    logger.info("读取 ChromaDB 中 mysql8_official_doc 数据...")
    result = col.get(
        where={"source": "mysql8_official_doc"},
        include=["documents", "metadatas"],
    )
    all_ids   = result.get("ids", [])
    all_docs  = result.get("documents", [])
    all_metas = result.get("metadatas", [])
    logger.info("读取到 %d 条碎片", len(all_ids))

    # ── 2. 按页面 URL（去掉 anchor）分组 ────────────────────────────────────
    groups: dict[str, list[str]] = defaultdict(list)   # base_url → [fragment_text]
    group_meta: dict[str, dict] = {}                    # base_url → first_meta

    for doc, meta in zip(all_docs, all_metas):
        raw_url = meta.get("url", "")
        base_url = raw_url.split("#")[0]
        if not base_url or should_skip(base_url):
            continue
        groups[base_url].append(doc.strip())
        if base_url not in group_meta:
            group_meta[base_url] = meta

    logger.info("去重后 %d 个页面", len(groups))

    # ── 3. 删除旧数据 ────────────────────────────────────────────────────────
    if not dry_run:
        logger.info("删除旧碎片数据（%d 条）...", len(all_ids))
        batch = 500
        for i in range(0, len(all_ids), batch):
            col.delete(ids=all_ids[i:i+batch])
        db_mod.execute("DELETE FROM knowledge_cases WHERE category='mysql8_reference' OR tags LIKE '%mysql8%'")
        logger.info("旧数据已清除")

    # ── 4. 合并并写入 ────────────────────────────────────────────────────────
    now = datetime.now(timezone.utc).isoformat()
    written = skipped = 0

    new_ids, new_docs, new_metas = [], [], []
    mysql_rows = []

    for base_url, fragments in groups.items():
        # 去重碎片（相同内容去重）
        seen_texts: set[str] = set()
        unique_parts: list[str] = []
        for f in fragments:
            key = f[:80]  # 前80字做去重key
            if key not in seen_texts:
                seen_texts.add(key)
                unique_parts.append(f)

        # 合并内容
        content = "\n\n".join(unique_parts)
        if len(content) > ARTICLE_MAX_CHARS:
            content = content[:ARTICLE_MAX_CHARS] + "…"
        if len(content) < MIN_ARTICLE_CHARS:
            skipped += 1
            continue

        # 提取标题：优先用第一个碎片的首行
        first_fragment = unique_parts[0] if unique_parts else ""
        title_candidate = first_fragment.split("\n")[0][:200].strip()
        # 若首行太短或是纯系统文字，用 URL 推断
        if len(title_candidate) < 5 or title_candidate.lower().startswith("chapter"):
            _, title_candidate = guess_category(base_url)

        category, _ = guess_category(base_url)
        summary = content[:250].replace("\n", " ")

        import hashlib
        url_h = hashlib.md5(base_url.encode()).hexdigest()[:16]
        doc_id = f"mysql8doc_{url_h}"

        new_ids.append(doc_id)
        new_docs.append(f"{title_candidate}\n\n{content}")
        new_metas.append({
            "title": title_candidate,
            "url": base_url[:500],
            "url_hash": url_h,
            "source": "mysql8_official_doc",
            "category": category,
            "summary": summary[:300],
            "created_at": now,
        })
        mysql_rows.append((
            str(uuid.uuid4()), doc_id, "knowledge_base",
            title_candidate[:500], category,
            f"mysql,mysql8,{category}", now,
        ))
        written += 1

    logger.info("合并完成：%d 篇文章，%d 篇内容不足跳过", written, skipped)

    if dry_run:
        # 打印样本
        for i in range(min(5, len(new_ids))):
            m = new_metas[i]
            print(f"\n[{i+1}] title={m['title']}")
            print(f"  category={m['category']}")
            print(f"  url={m['url'][-60:]}")
            print(f"  content前200: {new_docs[i][len(m['title'])+2:][:200]}")
        logger.info("[dry-run] 未写入")
        return

    # 批量写入 ChromaDB
    logger.info("写入 ChromaDB...")
    batch = 200
    for i in range(0, len(new_ids), batch):
        col.add(
            ids=new_ids[i:i+batch],
            documents=new_docs[i:i+batch],
            metadatas=new_metas[i:i+batch],
        )
    logger.info("ChromaDB 写入完成，总量: %d", col.count())

    # 批量写入 MySQL
    logger.info("写入 MySQL knowledge_cases...")
    for row in mysql_rows:
        try:
            db_mod.execute(
                "INSERT IGNORE INTO knowledge_cases"
                "(id,chroma_doc_id,collection,title,category,tags,created_at)"
                " VALUES (%s,%s,%s,%s,%s,%s,%s)",
                row,
            )
        except Exception as e:
            logger.warning("MySQL 写入失败: %s", e)

    mysql_cnt = (db_mod.fetchone(
        "SELECT COUNT(*) as c FROM knowledge_cases WHERE tags LIKE '%mysql8%'"
    ) or {}).get("c", 0)
    logger.info("MySQL knowledge_cases mysql8 条数: %d", mysql_cnt)
    logger.info("重建完成！ChromaDB=%d，MySQL=%d", col.count(), mysql_cnt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="从现有碎片重建 mysql8 知识库")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    run(dry_run=args.dry_run)
