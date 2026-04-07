"""Blueprint: /api/plans — 执行计划管理（含步骤审批、灰度执行）"""
import json
from datetime import datetime
from flask import Blueprint, request, jsonify
from models import db as db_mod
from core.event_bus import AgentMessage, get_event_bus

bp = Blueprint("execute", __name__, url_prefix="/api/plans")

# 前端使用 /api/execution_plans 前缀的别名蓝图
bp_plans = Blueprint("execution_plans", __name__, url_prefix="/api/execution_plans")


def _now():
    return datetime.utcnow().isoformat()


def _format_plan(row: dict, instance_name_cache: dict) -> dict:
    """将 DB 行转换为前端 ExecutionPlan 格式"""
    if not row:
        return row
    instance_id = row.get("instance_id", "")
    if instance_id not in instance_name_cache:
        inst = db_mod.fetchone("SELECT name FROM instances WHERE id=?", (instance_id,))
        instance_name_cache[instance_id] = inst["name"] if inst else instance_id
    instance_name = instance_name_cache[instance_id]

    steps_raw = row.get("steps", "[]")
    try:
        steps_list = json.loads(steps_raw) if isinstance(steps_raw, str) else (steps_raw or [])
    except Exception:
        steps_list = []

    steps = [
        {
            "id": str(i),
            "order": i,
            "name": s.get("skill_name", s.get("name", f"步骤 {i+1}")),
            "description": s.get("description", ""),
            "command": s.get("command", ""),
            "rollback": s.get("rollback", ""),
            "riskLevel": s.get("risk_level", "low"),
            "requiresApproval": s.get("requires_approval", False),
            "supportsRollback": s.get("supports_rollback", False),
        }
        for i, s in enumerate(steps_list)
    ]

    return {
        "id": row.get("id", ""),
        "instanceId": instance_id,
        "instanceName": instance_name,
        "type": row.get("risk_level", "low"),
        "description": f"修复计划（风险等级: {row.get('risk_level', 'low')}）",
        "steps": steps,
        "status": row.get("status", "pending"),
        "createdBy": row.get("approved_by") or "system",
        "createdAt": row.get("created_at", ""),
        "approvedBy": row.get("approved_by"),
        "approvedAt": row.get("approved_at"),
    }


@bp_plans.route("", methods=["GET"])
def list_plans():
    """列出执行计划"""
    status = request.args.get("status")
    instance_id = request.args.get("instanceId") or request.args.get("instance_id")
    page = int(request.args.get("page", 1))
    page_size = int(request.args.get("pageSize", 20))
    offset = (page - 1) * page_size

    conditions, params = [], []
    if status:
        conditions.append("status=?")
        params.append(status)
    if instance_id:
        conditions.append("instance_id=?")
        params.append(instance_id)

    where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    rows = db_mod.fetchall(
        f"SELECT * FROM execution_plans{where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
        tuple(params + [page_size, offset]),
    )
    total = (db_mod.fetchone(f"SELECT COUNT(*) as cnt FROM execution_plans{where}", tuple(params)) or {}).get("cnt", 0)
    cache: dict = {}
    formatted = [_format_plan(r, cache) for r in rows]
    return jsonify({"items": formatted, "total": total, "page": page, "pageSize": page_size})


@bp_plans.route("/<plan_id>", methods=["GET"])
def get_plan_by_prefix(plan_id):
    row = db_mod.fetchone("SELECT * FROM execution_plans WHERE id=?", (plan_id,))
    if not row:
        return jsonify({"error": "执行计划不存在"}), 404
    return jsonify(_format_plan(row, {}))


@bp_plans.route("/<plan_id>/approve", methods=["POST"])
def approve_plan_by_prefix(plan_id):
    row = db_mod.fetchone("SELECT * FROM execution_plans WHERE id=?", (plan_id,))
    if not row:
        return jsonify({"error": "执行计划不存在"}), 404
    if row["status"] != "pending":
        return jsonify({"error": f"当前状态 {row['status']} 不可审批"}), 400

    data = request.get_json(silent=True) or {}
    db_mod.execute(
        "UPDATE execution_plans SET status='approved',approved_by=?,approved_at=?,updated_at=? WHERE id=?",
        (data.get("approved_by", "admin"), _now(), _now(), plan_id),
    )
    bus = get_event_bus()
    bus.publish(AgentMessage(
        message_type="EXECUTE_PLAN",
        payload={"plan_id": plan_id, "instance_id": row["instance_id"], "approved": True, "comment": data.get("comment", "")},
        sender_id="api",
    ))
    return jsonify({"message": "已批准并开始执行", "plan_id": plan_id})


@bp_plans.route("/<plan_id>/approve", methods=["DELETE"])
@bp_plans.route("/<plan_id>/reject", methods=["POST"])
def reject_plan_by_prefix(plan_id):
    row = db_mod.fetchone("SELECT * FROM execution_plans WHERE id=?", (plan_id,))
    if not row:
        return jsonify({"error": "执行计划不存在"}), 404

    data = request.get_json(silent=True) or {}
    db_mod.execute(
        "UPDATE execution_plans SET status='rejected',updated_at=? WHERE id=?",
        (_now(), plan_id),
    )
    return jsonify({"message": "已拒绝", "plan_id": plan_id})


@bp_plans.route("/<plan_id>/execute", methods=["POST"])
def execute_plan_by_prefix(plan_id):
    """直接触发执行（plan 已审批状态）"""
    row = db_mod.fetchone("SELECT * FROM execution_plans WHERE id=?", (plan_id,))
    if not row:
        return jsonify({"error": "执行计划不存在"}), 404
    if row["status"] not in ("approved", "pending"):
        return jsonify({"error": f"当前状态 {row['status']} 不可执行"}), 400

    db_mod.execute(
        "UPDATE execution_plans SET status='approved',updated_at=? WHERE id=?",
        (_now(), plan_id),
    )
    bus = get_event_bus()
    bus.publish(AgentMessage(
        message_type="EXECUTE_PLAN",
        payload={"plan_id": plan_id, "instance_id": row["instance_id"]},
        sender_id="api",
    ))
    return jsonify({"message": "执行已触发", "plan_id": plan_id})


@bp.route("/<plan_id>", methods=["GET"])
def get_plan(plan_id):
    row = db_mod.fetchone("SELECT * FROM execution_plans WHERE id=?", (plan_id,))
    if not row:
        return jsonify({"error": "执行计划不存在"}), 404
    return jsonify(row)


@bp.route("/<plan_id>/approve", methods=["POST"])
def approve_plan(plan_id):
    row = db_mod.fetchone("SELECT * FROM execution_plans WHERE id=?", (plan_id,))
    if not row:
        return jsonify({"error": "执行计划不存在"}), 404
    if row["status"] != "pending":
        return jsonify({"error": f"当前状态 {row['status']} 不可审批"}), 400

    data = request.get_json(silent=True) or {}
    db_mod.execute(
        "UPDATE execution_plans SET status='approved',approved_by=?,approved_at=?,updated_at=? WHERE id=?",
        (data.get("approved_by", "admin"), _now(), _now(), plan_id),
    )

    bus = get_event_bus()
    bus.publish(AgentMessage(
        message_type="EXECUTE_PLAN",
        payload={"plan_id": plan_id, "instance_id": row["instance_id"]},
        sender_id="api",
    ))
    return jsonify({"message": "已批准并开始执行", "plan_id": plan_id})


@bp.route("/<plan_id>/reject", methods=["POST"])
def reject_plan(plan_id):
    row = db_mod.fetchone("SELECT * FROM execution_plans WHERE id=?", (plan_id,))
    if not row:
        return jsonify({"error": "执行计划不存在"}), 404

    data = request.get_json(silent=True) or {}
    db_mod.execute(
        "UPDATE execution_plans SET status='rejected',updated_at=? WHERE id=?",
        (_now(), plan_id),
    )
    return jsonify({"message": "已拒绝", "plan_id": plan_id})


@bp.route("/<plan_id>/status", methods=["GET"])
def plan_status(plan_id):
    row = db_mod.fetchone(
        "SELECT id,status,risk_level,approved_by,approved_at,created_at,updated_at,steps FROM execution_plans WHERE id=?",
        (plan_id,),
    )
    if not row:
        return jsonify({"error": "执行计划不存在"}), 404
    # 解析 steps JSON
    try:
        steps_parsed = json.loads(row.get("steps") or "[]")
    except Exception:
        steps_parsed = []
    # 附加审计日志
    logs = db_mod.fetchall(
        "SELECT tool_name,action,status,executed_at FROM audit_logs WHERE plan_id=? ORDER BY executed_at",
        (plan_id,),
    )
    result = {k: v for k, v in row.items() if k != "steps"}
    result["steps"] = steps_parsed
    result["audit_logs"] = logs
    return jsonify(result)


@bp.route("/<plan_id>/steps/<int:step_idx>/approve", methods=["POST"])
def approve_step(plan_id, step_idx):
    """审批单个执行步骤（高风险操作）"""
    row = db_mod.fetchone("SELECT * FROM execution_plans WHERE id=?", (plan_id,))
    if not row:
        return jsonify({"error": "执行计划不存在"}), 404
    if row["status"] not in ("pending", "executing"):
        return jsonify({"error": f"当前状态 {row['status']} 不可审批步骤"}), 400

    steps = json.loads(row["steps"] or "[]")
    if step_idx < 0 or step_idx >= len(steps):
        return jsonify({"error": f"步骤索引 {step_idx} 越界"}), 404

    data = request.get_json(silent=True) or {}
    # 记录审批审计日志
    db_mod.execute(
        "INSERT INTO audit_logs(plan_id,instance_id,skill_name,action,params,status,executed_at,executed_by) VALUES(?,?,?,?,?,?,?,?)",
        (plan_id, row["instance_id"], steps[step_idx]["skill_name"],
         f"STEP_{step_idx}_APPROVED", json.dumps({"approved_by": data.get("approved_by", "admin")}),
         "success", _now(), data.get("approved_by", "admin")),
    )

    # 通知 ExecutionAgent 审批通过
    from agents.execution import notify_approval
    key = f"{plan_id}:{step_idx}"
    notified = notify_approval(key, True)

    return jsonify({
        "message": "步骤已批准",
        "plan_id": plan_id,
        "step_index": step_idx,
        "notified": notified,
    })


@bp.route("/<plan_id>/steps/<int:step_idx>/reject", methods=["POST"])
def reject_step(plan_id, step_idx):
    """拒绝单个执行步骤"""
    row = db_mod.fetchone("SELECT * FROM execution_plans WHERE id=?", (plan_id,))
    if not row:
        return jsonify({"error": "执行计划不存在"}), 404

    steps = json.loads(row["steps"] or "[]")
    if step_idx < 0 or step_idx >= len(steps):
        return jsonify({"error": f"步骤索引 {step_idx} 越界"}), 404

    data = request.get_json(silent=True) or {}
    db_mod.execute(
        "INSERT INTO audit_logs(plan_id,instance_id,skill_name,action,params,status,executed_at,executed_by) VALUES(?,?,?,?,?,?,?,?)",
        (plan_id, row["instance_id"], steps[step_idx]["skill_name"],
         f"STEP_{step_idx}_REJECTED", json.dumps({
             "rejected_by": data.get("rejected_by", "admin"),
             "reason": data.get("reason", ""),
         }),
         "rejected", _now(), data.get("rejected_by", "admin")),
    )

    # 通知 ExecutionAgent 审批拒绝
    from agents.execution import notify_approval
    key = f"{plan_id}:{step_idx}"
    notified = notify_approval(key, False)

    # 更新计划状态为 cancelled
    db_mod.execute(
        "UPDATE execution_plans SET status='cancelled',updated_at=? WHERE id=?",
        (_now(), plan_id),
    )

    return jsonify({
        "message": "步骤已拒绝",
        "plan_id": plan_id,
        "step_index": step_idx,
        "notified": notified,
    })
