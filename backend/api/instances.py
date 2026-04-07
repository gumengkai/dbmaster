"""Blueprint: /api/instances — 实例管理"""
import uuid
import logging
from datetime import datetime
from flask import Blueprint, request, jsonify
import requests as _requests
from models import db as db_mod
from tools._crypto import encrypt

logger = logging.getLogger(__name__)

bp = Blueprint("instances", __name__, url_prefix="/api/instances")


def _now():
    return datetime.utcnow().isoformat()


def _fmt(row: dict) -> dict:
    """将数据库字段映射为前端期望的驼峰格式"""
    if not row:
        return row
    return {
        "id": row.get("id"),
        "name": row.get("name"),
        "type": row.get("db_type") or "MySQL",
        "host": row.get("host"),
        "port": row.get("port"),
        "agentPort": row.get("agent_port", 9877),
        "status": row.get("status") or "unknown",
        "healthScore": row.get("health_score", 100),
        "version": row.get("db_version") or "",
        "createdAt": row.get("created_at") or "",
        "updatedAt": row.get("updated_at") or "",
    }


def _start_pull_job(app, inst_id: str) -> None:
    """为实例注册定时拉取任务"""
    try:
        from core.scheduler import add_job
        from core.collector import pull_instance_metrics

        def _pull():
            with app.app_context():
                pull_instance_metrics(inst_id)

        add_job(_pull, 30, f"collect_{inst_id}")
    except Exception as e:
        logger.warning("注册拉取任务失败 inst=%s: %s", inst_id, e)


def _stop_pull_job(inst_id: str) -> None:
    """移除实例的定时拉取任务"""
    try:
        from core.scheduler import get_scheduler
        s = get_scheduler()
        job_id = f"collect_{inst_id}"
        if s.get_job(job_id):
            s.remove_job(job_id)
            logger.info("已移除拉取任务 %s", job_id)
    except Exception as e:
        logger.warning("移除拉取任务失败 inst=%s: %s", inst_id, e)


@bp.route("", methods=["GET"])
def list_instances():
    page = int(request.args.get("page", 1))
    page_size = int(request.args.get("pageSize", 100))
    offset = (page - 1) * page_size
    rows = db_mod.fetchall(
        "SELECT id,name,host,port,agent_port,username,status,health_score,db_version,created_at,updated_at "
        "FROM instances ORDER BY created_at DESC LIMIT ? OFFSET ?",
        (page_size, offset),
    )
    total = (db_mod.fetchone("SELECT COUNT(*) as cnt FROM instances") or {}).get("cnt", 0)
    return jsonify({"items": [_fmt(r) for r in rows], "total": total, "page": page, "pageSize": page_size})


@bp.route("", methods=["POST"])
def create_instance():
    data = request.get_json(force=True)
    required = ("name", "host", "username", "password")
    for field in required:
        if not data.get(field):
            return jsonify({"error": f"缺少必填字段: {field}"}), 400

    inst_id = str(uuid.uuid4())
    now = _now()
    agent_port = int(data.get("agent_port", 9877))
    db_mod.execute(
        "INSERT INTO instances(id,name,host,port,agent_port,username,password,db_version,status,health_score,created_at,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (inst_id, data["name"], data["host"], int(data.get("port", 3306)),
         agent_port, data["username"], encrypt(data["password"]),
         data.get("db_version", ""), "active", 100, now, now),
    )

    # 注册定时拉取任务
    from flask import current_app
    app = current_app._get_current_object()
    _start_pull_job(app, inst_id)

    # 异步全量导入慢日志（不阻塞 HTTP 响应）
    import threading
    from core.collector import import_slow_queries_full

    def _do_import():
        with app.app_context():
            try:
                import_slow_queries_full(inst_id)
            except Exception as e:
                logger.warning("慢日志全量导入异常 inst=%s: %s", inst_id, e)

    threading.Thread(target=_do_import, daemon=True).start()

    return jsonify({"id": inst_id}), 201


@bp.route("/<inst_id>", methods=["GET"])
def get_instance(inst_id):
    row = db_mod.fetchone(
        "SELECT id,name,host,port,agent_port,username,status,health_score,db_version,created_at,updated_at FROM instances WHERE id=?",
        (inst_id,),
    )
    if not row:
        return jsonify({"error": "实例不存在"}), 404
    return jsonify(_fmt(row))


@bp.route("/<inst_id>", methods=["DELETE"])
def delete_instance(inst_id):
    row = db_mod.fetchone("SELECT id FROM instances WHERE id=?", (inst_id,))
    if not row:
        return jsonify({"error": "实例不存在"}), 404
    # 移除拉取任务
    _stop_pull_job(inst_id)
    # 按依赖顺序删除关联数据
    db_mod.execute("DELETE FROM slow_queries WHERE instance_id=?", (inst_id,))
    db_mod.execute("DELETE FROM health_reports WHERE instance_id=?", (inst_id,))
    db_mod.execute("DELETE FROM audit_logs WHERE instance_id=?", (inst_id,))
    db_mod.execute("DELETE FROM execution_plans WHERE instance_id=?", (inst_id,))
    db_mod.execute("DELETE FROM diagnosis_reports WHERE instance_id=?", (inst_id,))
    db_mod.execute("DELETE FROM incidents WHERE instance_id=?", (inst_id,))
    db_mod.execute("DELETE FROM metrics WHERE instance_id=?", (inst_id,))
    db_mod.execute("DELETE FROM instances WHERE id=?", (inst_id,))
    return jsonify({"message": "已删除"})


def _agent_url(inst_id: str, path: str) -> str:
    """根据实例 ID 构造 Agent HTTP URL"""
    row = db_mod.fetchone(
        "SELECT host, agent_port FROM instances WHERE id=?", (inst_id,)
    )
    if not row:
        return None
    port = row.get("agent_port") or 9877
    return f"http://{row['host']}:{port}{path}"


_SYSTEM_USERS = frozenset({
    "event_scheduler", "system user", "rdsadmin",
    "mysql.sys", "mysql.session", "mysql.infoschema",
})

def _is_system_user(user: str) -> bool:
    return user in _SYSTEM_USERS or user.startswith("mysql.")


@bp.route("/<inst_id>/sessions", methods=["GET"])
def proxy_sessions(inst_id):
    """代理转发 Agent /sessions 接口，并过滤系统内置账号"""
    url = _agent_url(inst_id, "/sessions")
    if not url:
        return jsonify({"error": "实例不存在"}), 404
    try:
        resp = _requests.get(url, timeout=10)
        data = resp.json()
        # 过滤非真实用户会话
        raw_sessions = data.get("sessions") or []
        sessions = [s for s in raw_sessions if not _is_system_user(s.get("user", ""))]
        # 重新计算 summary
        total = len(sessions)
        sleep = sum(1 for s in sessions if s.get("command") == "Sleep")
        active = total - sleep
        max_time = max((s.get("time", 0) for s in sessions), default=0)
        data["sessions"] = sessions
        data["summary"] = {"total": total, "sleep": sleep, "active": active, "max_time": max_time}
        return jsonify(data), resp.status_code
    except Exception as e:
        logger.warning("sessions 代理失败 inst=%s: %s", inst_id, e)
        return jsonify({"error": str(e)}), 502


@bp.route("/<inst_id>/kill", methods=["POST"])
def proxy_kill(inst_id):
    """代理转发 Agent /kill 接口"""
    url = _agent_url(inst_id, "/kill")
    if not url:
        return jsonify({"error": "实例不存在"}), 404
    try:
        resp = _requests.post(url, json=request.get_json(force=True), timeout=5)
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        logger.warning("kill 代理失败 inst=%s: %s", inst_id, e)
        return jsonify({"ok": False, "error": str(e)}), 502


@bp.route("/<inst_id>/space", methods=["GET"])
def proxy_space(inst_id):
    """代理转发 Agent /space 接口"""
    url = _agent_url(inst_id, "/space")
    if not url:
        return jsonify({"error": "实例不存在"}), 404
    try:
        resp = _requests.get(url, timeout=30)
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        logger.warning("space 代理失败 inst=%s: %s", inst_id, e)
        return jsonify({"error": str(e)}), 502


@bp.route("/<inst_id>/collect", methods=["POST"])
def trigger_collect(inst_id):
    """立即触发一次指标拉取 + 慢日志增量导入 + 异常检测

    参数:
        reset_cursor=1  重置 ps_last_seen 游标（用于修复时区错误或强制全量重采集）
    """
    row = db_mod.fetchone("SELECT id, host, agent_port FROM instances WHERE id=?", (inst_id,))
    if not row:
        return jsonify({"error": "实例不存在"}), 404

    # 支持重置游标（修复时区错误后的全量重采集）
    if request.args.get("reset_cursor") == "1" or (request.json or {}).get("reset_cursor"):
        db_mod.execute(
            "UPDATE instances SET ps_last_seen='', slow_log_offset=0, updated_at=? WHERE id=?",
            (datetime.utcnow().isoformat(), inst_id),
        )
        db_mod.execute("DELETE FROM slow_queries WHERE instance_id=?", (inst_id,))
        logger.info("实例 %s 慢查询游标已重置，历史数据已清空", inst_id)

    from core.collector import pull_instance_metrics
    from flask import current_app

    app = current_app._get_current_object()

    result = {"pull_metrics": False, "pull_slow_queries": False, "detection_triggered": False}

    # 1. 拉取常规指标（内部已包含增量慢查询拉取）
    try:
        slow_count = pull_instance_metrics(inst_id)
        result["pull_metrics"] = True
        result["pull_slow_queries"] = True
        result["slow_query_count"] = slow_count or 0
    except Exception as e:
        logger.warning("指标拉取失败 inst=%s: %s", inst_id, e)

    # 2. 立即触发 PerceptionAgent 异常检测（同步执行，保证锁等待等瞬时状态能被捕获）
    try:
        mgr = app.extensions.get("agent_manager")
        perception = mgr.get("perception") if mgr else None
        if perception and hasattr(perception, "run_detection_for_instance"):
            incidents = perception.run_detection_for_instance(inst_id)
            result["detection_triggered"] = True
            result["incidents_fired"] = len(incidents) if incidents else 0
        else:
            # 降级：异步事件方式
            from core.event_bus import get_event_bus, AgentMessage
            bus = get_event_bus()
            bus.publish(AgentMessage(
                message_type="COLLECT_REQUEST",
                payload={"instance_id": inst_id},
                sender_id="api",
            ))
            result["detection_triggered"] = True
    except Exception as e:
        logger.warning("触发检测失败 inst=%s: %s", inst_id, e)

    return jsonify(result)


@bp.route("/<inst_id>/locks", methods=["GET"])
def get_locks(inst_id):
    """代理转发 Agent /locks 接口 — 锁等待链"""
    url = _agent_url(inst_id, "/locks")
    if not url:
        return jsonify({"error": "实例不存在"}), 404
    try:
        resp = _requests.get(url, timeout=10)
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        logger.warning("locks 代理失败 inst=%s: %s", inst_id, e)
        return jsonify({"error": str(e)}), 502


@bp.route("/<inst_id>/long_trx", methods=["GET"])
def get_long_trx(inst_id):
    """代理转发 Agent /long_trx 接口 — 长事务"""
    url = _agent_url(inst_id, "/long_trx")
    if not url:
        return jsonify({"error": "实例不存在"}), 404
    min_seconds = request.args.get("min_seconds", "10")
    try:
        resp = _requests.get(url, params={"min_seconds": min_seconds}, timeout=10)
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        logger.warning("long_trx 代理失败 inst=%s: %s", inst_id, e)
        return jsonify({"error": str(e)}), 502


@bp.route("/<inst_id>/health", methods=["GET"])
def get_health(inst_id):
    """获取实例详细健康状态"""
    row = db_mod.fetchone(
        "SELECT id,name,host,port,agent_port,health_score,status,db_version,created_at,updated_at FROM instances WHERE id=?",
        (inst_id,),
    )
    if not row:
        return jsonify({"error": "实例不存在"}), 404

    # 最近告警
    open_incidents = db_mod.fetchall(
        "SELECT id,title,severity,created_at FROM incidents WHERE instance_id=? AND status='open' ORDER BY created_at DESC LIMIT 5",
        (inst_id,),
    )

    # 最近执行的计划
    recent_plans = db_mod.fetchall(
        "SELECT id,status,risk_level,created_at,updated_at FROM execution_plans WHERE instance_id=? ORDER BY created_at DESC LIMIT 5",
        (inst_id,),
    )

    # 最新健康报告
    latest_report = db_mod.fetchone(
        "SELECT id,report_path,start_date,end_date,generated_at FROM health_reports WHERE instance_id=? ORDER BY generated_at DESC LIMIT 1",
        (inst_id,),
    )

    # 关键指标趋势（最近 1 小时）
    from datetime import timedelta
    hour_ago = (datetime.now() - timedelta(hours=1)).isoformat()
    metrics_trend = db_mod.fetchall(
        "SELECT metric_type, AVG(metric_value) as avg_value, MAX(metric_value) as max_value "
        "FROM metrics WHERE instance_id=? AND collected_at >= ? GROUP BY metric_type",
        (inst_id, hour_ago),
    )

    return jsonify({
        **_fmt(row),
        "open_incidents": open_incidents,
        "recent_plans": recent_plans,
        "latest_health_report": latest_report,
        "metrics_trend": metrics_trend,
    })
