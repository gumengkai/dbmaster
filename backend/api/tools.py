"""Blueprint: /api/tools — Tool 查询（原 /api/skills）"""
from flask import Blueprint, jsonify
from models import db as db_mod
from tools.registry import get_registry

bp = Blueprint("tools_api", __name__, url_prefix="/api/tools")


@bp.route("", methods=["GET"])
def list_tools():
    registry = get_registry()
    tools = []
    for meta in registry.list_all():
        tools.append({
            "name": meta.name,
            "version": meta.version,
            "category": meta.category,
            "description": meta.description,
            "risk_level": meta.risk_level,
            "requires_approval": meta.requires_approval,
            "supports_rollback": meta.supports_rollback,
            "tags": meta.tags,
        })
    # 附加 DB 统计
    for t in tools:
        row = db_mod.fetchone(
            "SELECT total_executions,successful_executions,success_rate,review_needed FROM tools WHERE name=?",
            (t["name"],),
        )
        if row:
            t.update(dict(row))
    return jsonify(tools)


@bp.route("/<name>", methods=["GET"])
def get_tool(name):
    registry = get_registry()
    if not registry.has(name):
        return jsonify({"error": f"Tool '{name}' 不存在"}), 404
    meta = registry.get(name).meta
    result = {
        "name": meta.name,
        "version": meta.version,
        "category": meta.category,
        "description": meta.description,
        "risk_level": meta.risk_level,
        "requires_approval": meta.requires_approval,
        "supports_rollback": meta.supports_rollback,
        "tags": meta.tags,
    }
    row = db_mod.fetchone(
        "SELECT total_executions,successful_executions,success_rate,review_needed FROM tools WHERE name=?",
        (name,),
    )
    if row:
        result.update(dict(row))
    return jsonify(result)
