"""Blueprint: /api/reports — 健康报告管理"""
from datetime import datetime
from flask import Blueprint, request, jsonify
from models import db as db_mod
from reports.health_report import get_generator

bp = Blueprint("reports", __name__, url_prefix="/api/reports")


def _now():
    return datetime.utcnow().isoformat()


@bp.route("/health", methods=["POST"])
def generate_health_report():
    """手动触发健康报告生成"""
    data = request.get_json(silent=True) or {}
    instance_id = data.get("instance_id")
    days = data.get("days", 7)
    
    try:
        generator = get_generator()
        
        if instance_id:
            # 生成单个实例报告
            report = generator.generate_report(instance_id, days)
            return jsonify({"message": "健康报告已生成", "report": report}), 201
        else:
            # 生成所有实例报告
            reports = generator.generate_all_reports(days)
            return jsonify({
                "message": f"已生成 {len(reports)} 份健康报告",
                "reports": reports,
            }), 201
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": f"生成报告失败：{str(e)}"}), 500


@bp.route("/health", methods=["GET"])
def list_health_reports():
    """查询健康报告列表"""
    instance_id = request.args.get("instance_id")
    limit = request.args.get("limit", 20, type=int)
    
    if instance_id:
        reports = db_mod.fetchall(
            "SELECT id, instance_id, report_path, start_date, end_date, health_score, generated_at "
            "FROM health_reports WHERE instance_id=? ORDER BY generated_at DESC LIMIT ?",
            (instance_id, limit),
        )
    else:
        reports = db_mod.fetchall(
            "SELECT id, instance_id, report_path, start_date, end_date, health_score, generated_at "
            "FROM health_reports ORDER BY generated_at DESC LIMIT ?",
            (limit,),
        )
    
    return jsonify(reports)


@bp.route("/health/<int:report_id>", methods=["GET"])
def get_health_report(report_id):
    """获取单个健康报告详情"""
    report = db_mod.fetchone(
        "SELECT * FROM health_reports WHERE id=?",
        (report_id,),
    )
    if not report:
        return jsonify({"error": "报告不存在"}), 404
    
    # 读取报告内容
    try:
        from pathlib import Path
        content = Path(report["report_path"]).read_text(encoding="utf-8")
        return jsonify({**report, "content": content})
    except Exception as e:
        return jsonify({**report, "content": None, "error": f"读取报告失败：{str(e)}"})


@bp.route("/health/instance/<instance_id>/latest", methods=["GET"])
def get_latest_health_report(instance_id):
    """获取实例最新健康报告"""
    report = db_mod.fetchone(
        "SELECT id, instance_id, report_path, start_date, end_date, health_score, generated_at "
        "FROM health_reports WHERE instance_id=? ORDER BY generated_at DESC LIMIT 1",
        (instance_id,),
    )
    if not report:
        return jsonify({"error": "暂无健康报告"}), 404
    
    return jsonify(report)