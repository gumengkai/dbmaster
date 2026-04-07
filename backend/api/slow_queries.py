"""Blueprint: /api/slow_queries — 慢查询专用接口"""
from datetime import datetime, timezone
from flask import Blueprint, request, jsonify
from models import db as db_mod

bp = Blueprint("slow_queries", __name__, url_prefix="/api/slow_queries")


def _to_utc_naive(ts: str | None) -> str | None:
    """将前端传来的 ISO-8601 时间字符串统一转为 UTC 无时区字符串，
    与 slow_queries.executed_at 列存储格式（UTC）保持一致。
    若解析失败则原样返回，保证不崩溃。
    """
    if not ts:
        return None
    ts = ts.strip()
    # Z 后缀：已是 UTC
    if ts.endswith("Z"):
        for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
            try:
                dt = datetime.strptime(ts, fmt).replace(tzinfo=timezone.utc)
                return dt.replace(tzinfo=None).isoformat()
            except ValueError:
                continue
    # 带时区偏移（+08:00 等）→ 转 UTC
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            dt = datetime.strptime(ts, fmt)
            return dt.astimezone(timezone.utc).replace(tzinfo=None).isoformat()
        except ValueError:
            continue
    return ts  # 已是无时区字符串，原样返回（假定 UTC）


def _build_time_clause(sql: str, params: list, from_time: str | None, to_time: str | None) -> str:
    from_local = _to_utc_naive(from_time)
    to_local   = _to_utc_naive(to_time)
    if from_local:
        sql += " AND executed_at >= %s"
        params.append(from_local)
    if to_local:
        sql += " AND executed_at <= %s"
        params.append(to_local)
    return sql


@bp.route("", methods=["GET"])
def list_slow_queries():
    """查询慢查询列表，支持按实例、执行时间范围、耗时下限、数据库名过滤"""
    instance_id = request.args.get("instance_id")
    from_time   = request.args.get("from")
    to_time     = request.args.get("to")
    min_time    = request.args.get("min_query_time", type=float)
    db_name     = request.args.get("db_name")
    limit       = min(int(request.args.get("limit", 500)), 2000)

    sql = (
        "SELECT id, instance_id, sql_text, query_time, lock_time,"
        " rows_sent, rows_examined, rows_affected, thread_id, db_name,"
        " user_host, executed_at, collected_at,"
        " digest, digest_text, count_star, query_time_total, query_time_max,"
        " no_index_used, tmp_disk_tables, tmp_tables, first_seen, last_seen"
        " FROM slow_queries WHERE 1=1"
    )
    params: list = []

    if instance_id:
        sql += " AND instance_id=%s"
        params.append(instance_id)
    sql = _build_time_clause(sql, params, from_time, to_time)
    if min_time is not None:
        sql += " AND query_time >= %s"
        params.append(min_time)
    if db_name:
        sql += " AND db_name=%s"
        params.append(db_name)

    sql += " ORDER BY executed_at DESC LIMIT %s"
    params.append(limit)

    rows = db_mod.fetchall(sql, tuple(params))
    return jsonify(rows)


@bp.route("/stats", methods=["GET"])
def slow_query_stats():
    """慢查询统计摘要：总数 / 平均耗时 / 最大耗时，按实例过滤"""
    instance_id = request.args.get("instance_id")
    from_time   = request.args.get("from")
    to_time     = request.args.get("to")

    sql = (
        "SELECT COUNT(*) as total,"
        " AVG(query_time) as avg_query_time,"
        " MAX(query_time) as max_query_time"
        " FROM slow_queries WHERE 1=1"
    )
    params: list = []

    if instance_id:
        sql += " AND instance_id=%s"
        params.append(instance_id)
    sql = _build_time_clause(sql, params, from_time, to_time)

    row = db_mod.fetchone(sql, tuple(params)) or {}
    return jsonify({
        "total":          row.get("total", 0),
        "avg_query_time": round(row.get("avg_query_time") or 0, 3),
        "max_query_time": round(row.get("max_query_time") or 0, 3),
    })
