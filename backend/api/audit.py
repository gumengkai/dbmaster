"""Blueprint: /api/audit — 审计日志查询"""
from flask import Blueprint, request, jsonify
from models import db as db_mod

bp = Blueprint("audit", __name__, url_prefix="/api/audit")


@bp.route("", methods=["GET"])
def list_audit():
    instance_id = request.args.get("instance_id")
    plan_id = request.args.get("plan_id")
    from_time = request.args.get("from")
    to_time = request.args.get("to")
    limit = int(request.args.get("limit", request.args.get("pageSize", 100)))

    sql = "SELECT * FROM audit_logs WHERE 1=1"
    params = []
    if instance_id:
        sql += " AND instance_id=?"
        params.append(instance_id)
    if plan_id:
        sql += " AND plan_id=?"
        params.append(plan_id)
    if from_time:
        sql += " AND executed_at >= ?"
        params.append(from_time)
    if to_time:
        sql += " AND executed_at <= ?"
        params.append(to_time)
    sql += " ORDER BY executed_at DESC LIMIT ?"
    params.append(limit)

    rows = db_mod.fetchall(sql, tuple(params))
    return jsonify({"items": rows, "total": len(rows)})
