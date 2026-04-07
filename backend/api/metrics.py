"""Blueprint: /api/metrics — 指标查询（Go Agent Exporter 拉取模式，不再接受主动上报）"""
from flask import Blueprint, request, jsonify
from models import db as db_mod
from datetime import datetime

bp = Blueprint("metrics", __name__)


def _norm_ts(ts: str) -> str:
    """将各种 ISO 8601 格式（含 Z、+00:00、含微秒等）统一转为 UTC 的 'YYYY-MM-DDTHH:MM:SS' 可比较字符串。
    DB 中 collected_at 存储的是 UTC 时间（无时区后缀），因此带时区的入参必须先转为 UTC 再截断。
    支持: 2026-03-27T10:00:00Z / 2026-03-27T10:00:00.000Z / 2026-03-27T10:00:00+00:00 / 2026-03-27T10:00:00.123456+00:00
    """
    try:
        from datetime import timezone
        # Python 3.11+ fromisoformat 支持 Z，低版本需替换
        s = ts.replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is not None:
            # 有时区信息：转为 UTC（naive），与 DB 存储格式对齐
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt.strftime("%Y-%m-%dT%H:%M:%S")
    except Exception:
        return ts  # 解析失败时原样返回，避免破坏查询


@bp.route("/api/metrics", methods=["GET"])
def query_metrics():
    """查询监控指标。
    - 传入 from + to 时按时间范围返回全量数据，不做行数截断。
    - 未传时间范围时使用 limit（默认 200）防止全表扫描。
    """
    instance_id = request.args.get("instance_id")
    metric_type = request.args.get("metric_type")
    from_time = request.args.get("from")
    to_time = request.args.get("to")
    limit = request.args.get("limit")

    # 统一时间格式，避免 Z / +00:00 / 微秒 导致 VARCHAR 字典序比较错误
    from_norm = _norm_ts(from_time) if from_time else None
    to_norm = _norm_ts(to_time) if to_time else None

    sql = "SELECT * FROM metrics WHERE 1=1"
    params = []

    if instance_id:
        sql += " AND instance_id=?"
        params.append(instance_id)
    if metric_type:
        sql += " AND metric_type=?"
        params.append(metric_type)
    if from_norm:
        # collected_at 存储格式含微秒和时区后缀，用 LEFT(collected_at,19) 截取到秒级后比较
        sql += " AND LEFT(collected_at, 19) >= ?"
        params.append(from_norm)
    if to_norm:
        sql += " AND LEFT(collected_at, 19) <= ?"
        params.append(to_norm)

    sql += " ORDER BY collected_at DESC"

    # 有时间范围时返回全量；无时间范围时必须限制行数
    if from_norm and to_norm:
        if limit:
            sql += " LIMIT ?"
            params.append(int(limit))
        # 否则不加 LIMIT，返回该时间段内的所有数据
    else:
        sql += " LIMIT ?"
        params.append(int(limit) if limit else 200)

    rows = db_mod.fetchall(sql, tuple(params))
    return jsonify(rows)


@bp.route("/api/metrics/latest", methods=["GET"])
def query_metrics_latest():
    """查询每个实例每种指标的最新一条数据，用于 Dashboard 快速展示"""
    instance_id = request.args.get("instance_id")

    # 用 GROUP BY 取每个 (instance_id, metric_type) 的最新行
    if instance_id:
        sql = """
            SELECT m.*
            FROM metrics m
            INNER JOIN (
                SELECT instance_id, metric_type, MAX(collected_at) AS max_ts
                FROM metrics
                WHERE instance_id=?
                GROUP BY instance_id, metric_type
            ) latest ON m.instance_id=latest.instance_id
                AND m.metric_type=latest.metric_type
                AND m.collected_at=latest.max_ts
        """
        rows = db_mod.fetchall(sql, (instance_id,))
    else:
        sql = """
            SELECT m.*
            FROM metrics m
            INNER JOIN (
                SELECT instance_id, metric_type, MAX(collected_at) AS max_ts
                FROM metrics
                GROUP BY instance_id, metric_type
            ) latest ON m.instance_id=latest.instance_id
                AND m.metric_type=latest.metric_type
                AND m.collected_at=latest.max_ts
        """
        rows = db_mod.fetchall(sql)

    return jsonify(rows)
