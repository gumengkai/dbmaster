"""DBMaster 主动拉取 agent 指标的核心逻辑（Exporter 拉取模式）"""
from __future__ import annotations

import json
import logging
from datetime import datetime

import requests

from models import db as db_mod

logger = logging.getLogger(__name__)

# ─── 公共工具 ──────────────────────────────────────────────────────────────


def _to_local_isoformat(t: str) -> str:
    """将任意 ISO-8601 时间字符串统一转为 UTC isoformat（无时区后缀），用于数据库存储。
    全链路统一 UTC 存储，避免时区转换导致的查询错位。
    """
    from datetime import timezone
    t = t.strip()
    # 带 Z 后缀：已是 UTC
    if t.endswith("Z"):
        for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
            try:
                dt = datetime.strptime(t, fmt).replace(tzinfo=timezone.utc)
                return dt.replace(tzinfo=None).isoformat()
            except ValueError:
                continue
    # 带时区偏移（+08:00 等）→ 转 UTC
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            dt = datetime.strptime(t, fmt)
            return dt.astimezone(timezone.utc).replace(tzinfo=None).isoformat()
        except ValueError:
            continue
    # 无时区：假定已是 UTC，原样返回
    return t


def _ts_from_query(q: dict, fallback: str) -> str:
    """从慢查询字典中解析 executed_at，统一转为本地时间 isoformat：
    - Python agent: q["timestamp"] = unix int（来自 SET timestamp=）
    - Go agent:     q["time"]      = ISO-8601 UTC string（来自 # Time:）
    """
    # Go agent 格式：ISO 字符串（可能含 Z 后缀，需转本地时间）
    if q.get("time"):
        t = q["time"]
        if isinstance(t, str) and t and not t.startswith("0001"):
            return _to_local_isoformat(t)
    # Python agent 格式：unix 整数
    if q.get("timestamp"):
        try:
            return datetime.fromtimestamp(int(q["timestamp"])).isoformat()
        except Exception:
            pass
    return fallback


def _slow_query_rows(instance_id: str, queries: list[dict], collected_at: str) -> list[tuple]:
    """将 agent 返回的慢查询列表转为 slow_queries 表的插入元组列表（含 PS 新字段）"""
    rows = []
    for q in queries:
        executed_at = _ts_from_query(q, collected_at)
        rows.append((
            instance_id,
            q.get("sql", ""),
            float(q.get("query_time", 0) or 0),
            float(q.get("lock_time", 0) or 0),
            int(q.get("rows_sent", 0) or 0),
            int(q.get("rows_examined", 0) or 0),
            int(q.get("rows_affected", 0) or 0),
            q.get("thread_id") or None,
            q.get("db") or q.get("db_name") or None,
            q.get("user", "") or q.get("user_host", ""),
            executed_at,
            collected_at,
            # performance_schema 新增聚合字段（旧 Go Agent 缺失时用默认值）
            q.get("digest") or None,
            q.get("digest_text") or None,
            int(q.get("count_star", 1) or 1),
            float(q.get("query_time_total", 0) or 0),
            float(q.get("query_time_max", 0) or 0),
            int(q.get("no_index_used", 0) or 0),
            int(q.get("tmp_disk_tables", 0) or 0),
            int(q.get("tmp_tables", 0) or 0),
            q.get("first_seen") or None,
            q.get("last_seen") or None,
        ))
    return rows


def _insert_slow_queries(rows: list[tuple]) -> None:
    """批量插入慢查询记录。增量偏移机制保证不重复，直接 executemany 提升性能。"""
    if not rows:
        return
    with db_mod.get_conn() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO slow_queries"
                "(instance_id, sql_text, query_time, lock_time, rows_sent, rows_examined,"
                " rows_affected, thread_id, db_name, user_host, executed_at, collected_at,"
                " digest, digest_text, count_star, query_time_total, query_time_max,"
                " no_index_used, tmp_disk_tables, tmp_tables, first_seen, last_seen)"
                " VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                rows,
            )


# ─── 定时拉取 metrics ──────────────────────────────────────────────────────


def pull_instance_metrics(instance_id: str) -> int:
    """DBMaster 主动拉取指定实例的 agent 指标，写入 metrics / slow_queries 表，返回增量慢查询条数"""
    row = db_mod.fetchone(
        "SELECT id, host, agent_port, status FROM instances WHERE id=?",
        (instance_id,),
    )
    if not row:
        logger.warning("实例 %s 不存在，跳过拉取", instance_id)
        return 0

    host = row["host"]
    agent_port = row.get("agent_port") or 9877
    url = f"http://{host}:{agent_port}/metrics"

    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        payload = resp.json()
    except Exception as e:
        logger.warning("拉取实例 %s 指标失败 (%s): %s", instance_id, url, e)
        _update_instance_status(instance_id, "error")
        return 0

    metrics = payload.get("metrics", [])
    if not metrics:
        logger.info("实例 %s 返回空指标列表", instance_id)
        return 0

    collected_at = _to_local_isoformat(payload["collected_at"]) if payload.get("collected_at") else datetime.utcnow().isoformat()

    metric_rows: list[tuple] = []
    slow_rows: list[tuple] = []

    for m in metrics:
        metric_type = m["metric_type"]
        raw_value = m.get("value", 0)
        extra = m.get("extra") or {}

        # slow_log_entries（Python agent 批量格式）→ slow_queries 表
        if metric_type == "slow_log_entries" and isinstance(extra, dict):
            slow_rows.extend(_slow_query_rows(instance_id, extra.get("queries", []), collected_at))
            continue

        # slow_query（单条格式，Go agent 增量推送）→ slow_queries 表
        if metric_type == "slow_query" and isinstance(extra, dict):
            slow_rows.extend(_slow_query_rows(instance_id, [extra], collected_at))
            continue

        # 普通数值指标 → metrics 表
        try:
            numeric_value = float(raw_value)
        except (TypeError, ValueError):
            numeric_value = 0.0
            if isinstance(raw_value, str):
                extra = dict(extra) if extra else {}
                extra["string_value"] = raw_value

        metric_rows.append((
            instance_id,
            metric_type,
            numeric_value,
            json.dumps(extra) if extra else None,
            collected_at,
        ))

    # 批量写入
    if metric_rows:
        with db_mod.get_conn() as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO metrics(instance_id, metric_type, metric_value, extra_data, collected_at)"
                    " VALUES(%s, %s, %s, %s, %s)",
                    metric_rows,
                )

    _insert_slow_queries(slow_rows)

    # 增量拉取慢查询日志（调用 /slow_queries/since 接口，只拉新增部分）
    # 注意：/metrics 接口也会返回 slow_query 类型条目（增量），但数量受采集间隔限制；
    # 单独调增量接口可确保不丢失。
    incremental_count = pull_slow_queries_incremental(instance_id)

    logger.info(
        "实例 %s 拉取完成：指标 %d 条，/metrics慢查询 %d 条，增量慢查询 %d 条",
        instance_id, len(metric_rows), len(slow_rows), incremental_count,
    )

    if row["status"] != "active":
        _update_instance_status(instance_id, "active")

    return incremental_count


# ─── 慢日志增量拉取 ────────────────────────────────────────────────────────


def pull_slow_queries_incremental(instance_id: str) -> int:
    """增量拉取慢查询（performance_schema ESSD 模式），返回写入条数。

    调用 agent 的 /slow_queries/since?last_seen=<timestamp> 接口，
    只拉取 LAST_SEEN > ps_last_seen 的行，并将本次最大 LAST_SEEN 写回 instances.ps_last_seen。

    兼容旧版 Go Agent（返回整数 new_offset）：若 new_offset 为整数则降级更新 slow_log_offset。
    """
    row = db_mod.fetchone(
        "SELECT id, host, agent_port, slow_log_offset, ps_last_seen FROM instances WHERE id=?",
        (instance_id,),
    )
    if not row:
        logger.warning("实例 %s 不存在，跳过慢日志增量拉取", instance_id)
        return 0

    host = row["host"]
    agent_port = row.get("agent_port") or 9877
    ps_last_seen = row.get("ps_last_seen") or ""

    # 将游标转为 UTC 无时区格式（修复旧代码写入本地时间的兼容问题）
    ps_last_seen = _to_local_isoformat(ps_last_seen) if ps_last_seen else ""

    # 构造 URL：使用 ps_last_seen 时间戳游标
    url = f"http://{host}:{agent_port}/slow_queries/since?last_seen={ps_last_seen}"

    try:
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        payload = resp.json()
    except Exception as e:
        logger.warning("实例 %s 慢日志增量拉取失败 (%s): %s", instance_id, url, e)
        # 降级：尝试 /slow_queries/full（兼容旧版 Go Agent 无 /since 接口）
        return import_slow_queries_full(instance_id)

    queries = payload.get("queries", [])
    new_offset = payload.get("new_offset")

    # 自动修复游标：若游标非空但无数据返回，且 Agent 全量有数据，说明游标可能超前（时区错误），重置
    if not queries and ps_last_seen and new_offset == ps_last_seen:
        try:
            full_resp = requests.get(f"http://{host}:{agent_port}/slow_queries/since?last_seen=", timeout=10)
            full_payload = full_resp.json()
            if full_payload.get("total", 0) > 0:
                logger.warning("实例 %s ps_last_seen 游标可能超前，自动重置为空串", instance_id)
                ps_last_seen = ""
                db_mod.execute(
                    "UPDATE instances SET ps_last_seen='', updated_at=? WHERE id=?",
                    (datetime.utcnow().isoformat(), instance_id),
                )
                queries = full_payload.get("queries", [])
                new_offset = full_payload.get("new_offset")
        except Exception:
            pass

    if queries:
        collected_at = datetime.utcnow().isoformat()
        rows = _slow_query_rows(instance_id, queries, collected_at)
        _insert_slow_queries(rows)
        logger.info(
            "实例 %s PS慢查询增量拉取：last_seen=%s→%s，新增 %d 条",
            instance_id, ps_last_seen or "(全量)", new_offset, len(rows),
        )
    else:
        logger.info("实例 %s PS慢查询增量拉取：无新数据（last_seen=%s）", instance_id, ps_last_seen)

    # 更新游标
    if new_offset is not None and new_offset != ps_last_seen:
        if isinstance(new_offset, str) and new_offset:
            # 新版 Go Agent：字符串时间戳，更新 ps_last_seen
            db_mod.execute(
                "UPDATE instances SET ps_last_seen=?, updated_at=? WHERE id=?",
                (new_offset, datetime.utcnow().isoformat(), instance_id),
            )
        elif isinstance(new_offset, (int, float)) and int(new_offset) > 0:
            # 旧版 Go Agent 兼容：整数字节偏移，更新 slow_log_offset
            db_mod.execute(
                "UPDATE instances SET slow_log_offset=?, updated_at=? WHERE id=?",
                (int(new_offset), datetime.utcnow().isoformat(), instance_id),
            )

    return len(queries)


def import_slow_queries_full(instance_id: str) -> int:
    """全量解析实例的慢日志并写入 slow_queries 表，返回写入条数

    调用 agent 的 /slow_queries/full 接口（position=0），将历史慢查询批量导入。
    仅在实例首次注册（offset=0）或 agent 不支持增量接口时使用。
    """
    row = db_mod.fetchone(
        "SELECT id, host, agent_port FROM instances WHERE id=?",
        (instance_id,),
    )
    if not row:
        logger.warning("实例 %s 不存在，跳过慢日志全量导入", instance_id)
        return 0

    host = row["host"]
    agent_port = row.get("agent_port") or 9877
    url = f"http://{host}:{agent_port}/slow_queries/full"

    try:
        resp = requests.get(url, timeout=60)
        resp.raise_for_status()
        payload = resp.json()
    except Exception as e:
        logger.warning("实例 %s 慢日志全量拉取失败 (%s): %s", instance_id, url, e)
        return 0

    queries = payload.get("queries", [])
    new_offset = payload.get("new_offset")

    if not queries:
        logger.info(
            "实例 %s 慢日志全量导入：无数据（%s）",
            instance_id, payload.get("error", "无数据或 performance_schema 未开启"),
        )
        # 即使没有数据也保存游标，避免重复全量解析
        if new_offset:
            _save_offset(instance_id, new_offset)
        return 0

    collected_at = datetime.utcnow().isoformat()
    rows = _slow_query_rows(instance_id, queries, collected_at)
    _insert_slow_queries(rows)

    # 保存游标，后续改走增量接口
    if new_offset:
        _save_offset(instance_id, new_offset)

    logger.info("实例 %s 慢查询全量导入完成，共 %d 条，新游标 %s", instance_id, len(rows), new_offset)
    return len(rows)


def _save_offset(instance_id: str, new_offset) -> None:
    """将 new_offset 写回 instances 表（字符串→ps_last_seen，整数→slow_log_offset）"""
    now = datetime.utcnow().isoformat()
    if isinstance(new_offset, str) and new_offset:
        db_mod.execute(
            "UPDATE instances SET ps_last_seen=?, updated_at=? WHERE id=?",
            (new_offset, now, instance_id),
        )
    elif isinstance(new_offset, (int, float)) and int(new_offset) > 0:
        db_mod.execute(
            "UPDATE instances SET slow_log_offset=?, updated_at=? WHERE id=?",
            (int(new_offset), now, instance_id),
        )


# ─── 工具函数 ──────────────────────────────────────────────────────────────


def _update_instance_status(instance_id: str, status: str) -> None:
    now = datetime.utcnow().isoformat()
    db_mod.execute(
        "UPDATE instances SET status=?, updated_at=? WHERE id=?",
        (status, now, instance_id),
    )
