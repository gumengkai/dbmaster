"""Blueprint: /api/skills — Skill MD 文档 CRUD（诊断技能库）"""
from flask import Blueprint, jsonify, request
from skills.doc_manager import get_skill_doc_manager

bp = Blueprint("skills_api", __name__, url_prefix="/api/skills")


@bp.route("", methods=["GET"])
def list_skills():
    """列出所有 Skill 文档元数据"""
    manager = get_skill_doc_manager()
    docs = manager.load_all()
    return jsonify([
        {
            "name": d.name,
            "version": d.version,
            "category": d.category,
            "tags": d.tags,
            "applicable_conditions": d.applicable_conditions,
            "related_tools": d.related_tools,
            "body": d.body,
            "raw_content": d.raw_content,
            "updated_at": d.updated_at,
        }
        for d in docs
    ])


@bp.route("/<name>", methods=["GET"])
def get_skill(name):
    """返回 Skill 详情（含 raw_content MD 原文）"""
    manager = get_skill_doc_manager()
    doc = manager.get(name)
    if not doc:
        return jsonify({"error": f"Skill '{name}' 不存在"}), 404
    return jsonify({
        "name": doc.name,
        "version": doc.version,
        "category": doc.category,
        "tags": doc.tags,
        "applicable_conditions": doc.applicable_conditions,
        "related_tools": doc.related_tools,
        "body": doc.body,
        "raw_content": doc.raw_content,
        "updated_at": doc.updated_at,
    })


@bp.route("", methods=["POST"])
def create_skill():
    """创建新 Skill 文档"""
    data = request.get_json(force=True) or {}
    name = data.get("name")
    content = data.get("content", "")
    if not name:
        return jsonify({"error": "缺少 name 字段"}), 400
    manager = get_skill_doc_manager()
    if manager.get(name):
        return jsonify({"error": f"Skill '{name}' 已存在"}), 409
    try:
        manager.create(name, content)
        return jsonify({"ok": True, "name": name}), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp.route("/<name>", methods=["PUT"])
def update_skill(name):
    """更新 Skill MD 内容"""
    data = request.get_json(force=True) or {}
    content = data.get("content")
    if content is None:
        return jsonify({"error": "缺少 content 字段"}), 400
    manager = get_skill_doc_manager()
    try:
        manager.save(name, content)
        return jsonify({"ok": True, "name": name})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp.route("/<name>", methods=["DELETE"])
def delete_skill(name):
    """删除 Skill"""
    manager = get_skill_doc_manager()
    if not manager.get(name):
        return jsonify({"error": f"Skill '{name}' 不存在"}), 404
    try:
        manager.delete(name)
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500
