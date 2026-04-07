"""Blueprint: /api/incidents — 告警事件管理"""
from datetime import datetime, timedelta
from flask import Blueprint, request, jsonify
from models import db as db_mod

bp = Blueprint("incidents", __name__, url_prefix="/api/incidents")

# 同类告警两次触发之间的最大间隔（超过此值视为新的告警事件）
_EPISODE_GAP_MINUTES = 15

_ACTIVE_STATUSES = {"open", "diagnosing", "acknowledged"}


def _now():
    return datetime.utcnow().isoformat()


def _fmt(row: dict) -> dict:
    """将数据库字段映射为前端期望的驼峰格式"""
    if not row:
        return row
    return {
        "id": row.get("id"),
        "instanceId": row.get("instance_id") or "",
        "instanceName": row.get("instance_name") or row.get("instance_id") or "",
        "level": row.get("level") or row.get("severity") or "info",
        "title": row.get("title") or "",
        "description": row.get("description") or row.get("message") or "",
        "status": row.get("status") or "active",
        "createdAt": row.get("created_at") or "",
        "resolvedAt": row.get("resolved_at"),
        "metrics": row.get("metrics"),
    }


def _parse_dt(s: str | None) -> datetime | None:
    """宽松解析 ISO 时间字符串，忽略微秒截断问题"""
    if not s:
        return None
    try:
        return datetime.fromisoformat(s[:26])   # 最多保留微秒
    except ValueError:
        return None


def _compute_episodes(rows: list[dict], instance_name: str) -> list[dict]:
    """
    将同一 (instance_id, title) 下的 incident 列表，按时间间隔拆分为连续告警事件。
    规则：相邻两条 incident 的 created_at 间隔 > EPISODE_GAP_MINUTES → 开启新事件。
    rows 必须已按 created_at ASC 排序。
    """
    if not rows:
        return []

    gap = timedelta(minutes=_EPISODE_GAP_MINUTES)
    episodes: list[list[dict]] = []
    current: list[dict] = [rows[0]]

    for inc in rows[1:]:
        prev_dt = _parse_dt(current[-1]["created_at"])
        curr_dt = _parse_dt(inc["created_at"])
        if prev_dt and curr_dt and (curr_dt - prev_dt) > gap:
            episodes.append(current)
            current = [inc]
        else:
            current.append(inc)
    episodes.append(current)

    result = []
    for ep in episodes:
        statuses = {r["status"] for r in ep}
        is_active = bool(statuses & _ACTIVE_STATUSES)
        # 代表性 incident：优先取活跃中最新的，否则取最新的
        if is_active:
            rep = next(
                (r for r in reversed(ep) if r["status"] in _ACTIVE_STATUSES),
                ep[-1],
            )
        else:
            rep = ep[-1]

        # episode 结束时间：取所有 resolved_at 最大值；活跃时为 None；
        # 若历史数据无 resolved_at 则兜底用最后一条 incident 的 created_at
        resolved_times = [_parse_dt(r.get("resolved_at")) for r in ep if r.get("resolved_at")]
        if not is_active:
            end_at = max(resolved_times).isoformat() if resolved_times else ep[-1]["created_at"]
        else:
            end_at = None

        result.append({
            "latestId":             rep["id"],
            "latestIncidentStatus": rep.get("status") or "open",   # 最新 incident 真实状态
            "instanceId":           rep["instance_id"],
            "instanceName":         instance_name or rep["instance_id"],
            "title":                rep["title"],
            "level":                rep.get("severity") or rep.get("level") or "info",
            "status":               "active" if is_active else "resolved",
            "count":                len(ep),
            "firstAt":              ep[0]["created_at"],
            "lastAt":               ep[-1]["created_at"],
            "resolvedAt":           end_at,
            "description":          rep.get("description") or "",
        })

    # 活跃事件排前，同状态内按最近触发时间倒序
    result.sort(key=lambda e: (0 if e["status"] == "active" else 1, e["lastAt"]), reverse=False)
    result.sort(key=lambda e: e["status"] == "resolved")   # active first
    return result


@bp.route("/groups", methods=["GET"])
def list_incident_groups():
    """
    按 (instance_id, title) + 时间连续性 拆分为告警事件（episode）。
    两次同类告警间隔超过 EPISODE_GAP_MINUTES 分钟视为独立事件。
    """
    # 修复历史脏数据：resolved 状态但缺少 resolved_at 的记录，用 updated_at 或 created_at 补全
    db_mod.execute(
        "UPDATE incidents SET resolved_at=COALESCE(updated_at,created_at) "
        "WHERE status='resolved' AND resolved_at IS NULL"
    )

    instance_id = request.args.get("instanceId") or request.args.get("instance_id")

    # 拉取所有符合条件的 incident，在 Python 层做 episode 计算
    conditions, params = ["1=1"], []
    if instance_id:
        conditions.append("i.instance_id=?")
        params.append(instance_id)

    where = " AND ".join(conditions)
    rows = db_mod.fetchall(
        f"""SELECT i.*, COALESCE(inst.name, i.instance_id) AS instance_name
            FROM incidents i
            LEFT JOIN instances inst ON inst.id = i.instance_id
            WHERE {where}
            ORDER BY i.instance_id, i.title, i.created_at ASC""",
        tuple(params),
    )

    # 按 (instance_id, title) 分组后各自拆 episode
    from itertools import groupby
    all_episodes: list[dict] = []
    keyfn = lambda r: (r["instance_id"], r["title"])
    for (inst_id, title), grp in groupby(rows, key=keyfn):
        grp_rows = list(grp)
        inst_name = grp_rows[0].get("instance_name") or inst_id
        all_episodes.extend(_compute_episodes(grp_rows, inst_name))

    # 全局排序：活跃优先，然后按最近触发时间倒序
    all_episodes.sort(
        key=lambda e: (0 if e["status"] == "active" else 1, e["lastAt"]),
        reverse=False,
    )
    all_episodes.sort(key=lambda e: e["lastAt"], reverse=True)
    all_episodes.sort(key=lambda e: e["status"] == "resolved")

    return jsonify({"groups": all_episodes, "total": len(all_episodes)})


@bp.route("/history", methods=["GET"])
def list_incident_history():
    """列出某个 episode 内的所有 incident（按 instanceId + title + 时间窗口过滤）"""
    instance_id = request.args.get("instanceId") or request.args.get("instance_id")
    title = request.args.get("title")
    first_at = request.args.get("firstAt")   # episode 开始时间（用于精确定位）
    last_at  = request.args.get("lastAt")    # episode 结束时间

    if not instance_id or not title:
        return jsonify({"error": "需要提供 instanceId 和 title"}), 400

    # 如果提供了时间范围，扩展 EPISODE_GAP_MINUTES 的边界以确保全覆盖
    sql = "SELECT * FROM incidents WHERE instance_id=? AND title=?"
    qparams: list = [instance_id, title]

    if first_at:
        # 向前多取半个 gap，避免边界误差
        margin = timedelta(minutes=_EPISODE_GAP_MINUTES / 2)
        lower = _parse_dt(first_at)
        if lower:
            qparams.append((lower - margin).isoformat())
            sql += " AND created_at >= ?"
    if last_at:
        upper = _parse_dt(last_at)
        if upper:
            qparams.append((upper + timedelta(minutes=_EPISODE_GAP_MINUTES)).isoformat())
            sql += " AND created_at <= ?"

    sql += " ORDER BY created_at DESC LIMIT 200"
    rows = db_mod.fetchall(sql, tuple(qparams))
    return jsonify({"items": [_fmt(r) for r in rows], "total": len(rows)})


@bp.route("", methods=["POST"])
def create_incident():
    """手动创建告警事件（用于测试/故障注入）"""
    data = request.get_json(force=True) or {}
    instance_id = data.get("instanceId") or data.get("instance_id")
    if not instance_id:
        return jsonify({"error": "需要提供 instanceId"}), 400

    import uuid
    from core.event_bus import get_event_bus, AgentMessage

    incident_id = str(uuid.uuid4())
    level = data.get("level", "warning")
    title = data.get("title", "手动创建告警")
    description = data.get("description", "")
    now = _now()

    db_mod.execute(
        """INSERT INTO incidents (id, instance_id, level, title, description, status, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, 'open', ?, ?)""",
        (incident_id, instance_id, level, title, description, now, now),
    )

    # 发布事件触发自动诊断
    bus = get_event_bus()
    bus.publish(AgentMessage(
        message_type="INCIDENT_CREATED",
        payload={"incident_id": incident_id, "instance_id": instance_id,
                 "level": level, "title": title},
        sender_id="api",
    ))

    return jsonify({"id": incident_id, "message": "告警已创建", "status": "open"}), 201


@bp.route("", methods=["GET"])
def list_incidents():
    status = request.args.get("status")
    level = request.args.get("level") or request.args.get("severity")
    instance_id = request.args.get("instanceId") or request.args.get("instance_id")
    page = int(request.args.get("page", 1))
    page_size = int(request.args.get("pageSize", 50))
    offset = (page - 1) * page_size

    conditions, params = ["1=1"], []
    if status:
        conditions.append("status=?")
        params.append(status)
    if level:
        conditions.append("(level=? OR severity=?)")
        params += [level, level]
    if instance_id:
        conditions.append("instance_id=?")
        params.append(instance_id)

    where = " WHERE " + " AND ".join(conditions)
    rows = db_mod.fetchall(
        f"SELECT * FROM incidents{where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
        tuple(params + [page_size, offset]),
    )
    total = (db_mod.fetchone(f"SELECT COUNT(*) as cnt FROM incidents{where}", tuple(params)) or {}).get("cnt", 0)
    return jsonify({"items": [_fmt(r) for r in rows], "total": total, "page": page, "pageSize": page_size})


@bp.route("/<incident_id>", methods=["GET"])
def get_incident(incident_id):
    row = db_mod.fetchone("SELECT * FROM incidents WHERE id=?", (incident_id,))
    if not row:
        return jsonify({"error": "告警不存在"}), 404
    return jsonify(_fmt(row))


@bp.route("/<incident_id>/acknowledge", methods=["POST"])
def acknowledge_incident(incident_id):
    row = db_mod.fetchone("SELECT id FROM incidents WHERE id=?", (incident_id,))
    if not row:
        return jsonify({"error": "告警不存在"}), 404
    db_mod.execute(
        "UPDATE incidents SET status='acknowledged',updated_at=? WHERE id=?",
        (_now(), incident_id),
    )
    return jsonify({"message": "已确认", "id": incident_id})


@bp.route("/<incident_id>/resolve", methods=["POST"])
def resolve_incident(incident_id):
    row = db_mod.fetchone("SELECT id FROM incidents WHERE id=?", (incident_id,))
    if not row:
        return jsonify({"error": "告警不存在"}), 404
    data = request.get_json(silent=True) or {}
    db_mod.execute(
        "UPDATE incidents SET status='resolved',resolved_at=?,updated_at=? WHERE id=?",
        (_now(), _now(), incident_id),
    )
    return jsonify({"message": "已解决", "id": incident_id, "resolution": data.get("resolution", "")})


@bp.route("/<incident_id>/ignore", methods=["POST"])
def ignore_incident(incident_id):
    row = db_mod.fetchone("SELECT id FROM incidents WHERE id=?", (incident_id,))
    if not row:
        return jsonify({"error": "告警不存在"}), 404
    db_mod.execute(
        "UPDATE incidents SET status='ignored',updated_at=? WHERE id=?",
        (_now(), incident_id),
    )
    return jsonify({"message": "已忽略"})


@bp.route("/clear_all", methods=["DELETE", "POST"])
def clear_all():
    """清空所有历史数据（仅用于测试）"""
    db_mod.execute("DELETE FROM audit_logs", ())
    db_mod.execute("DELETE FROM execution_plans", ())
    db_mod.execute("DELETE FROM diagnosis_reports", ())
    db_mod.execute("DELETE FROM incidents", ())
    return jsonify({"message": "已清空所有告警、诊断报告、执行计划、审计日志"})
