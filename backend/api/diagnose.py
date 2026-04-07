"""Blueprint: /api/diagnose — 诊断触发与报告"""
import json
from flask import Blueprint, request, jsonify
from models import db as db_mod
from core.event_bus import AgentMessage, get_event_bus


def _format_report(row: dict, instance_name_cache: dict) -> dict:
    """将 DB 行转换为前端 DiagnosisReport 格式"""
    if not row:
        return row
    instance_id = row.get("instance_id", "")
    # 尝试获取实例名称
    if instance_id not in instance_name_cache:
        inst = db_mod.fetchone("SELECT name FROM instances WHERE id=?", (instance_id,))
        instance_name_cache[instance_id] = inst["name"] if inst else instance_id
    instance_name = instance_name_cache[instance_id]

    # 将 suggestions 解析为 recommendations 格式
    suggestions_raw = row.get("suggestions", "[]")
    try:
        suggestions = json.loads(suggestions_raw) if isinstance(suggestions_raw, str) else (suggestions_raw or [])
    except Exception:
        suggestions = []

    recommendations = [
        {
            "id": str(i),
            "priority": s.get("risk", "medium"),
            "title": s.get("action", ""),
            "description": s.get("action", ""),
            "estimatedImpact": s.get("skill", ""),
        }
        for i, s in enumerate(suggestions)
    ]

    # 将 evidence 解析为 findings 格式
    evidence_raw = row.get("evidence", "[]")
    try:
        evidence = json.loads(evidence_raw) if isinstance(evidence_raw, str) else (evidence_raw or [])
    except Exception:
        evidence = []

    findings = [
        {
            "id": str(i),
            "severity": "medium",
            "title": f"{e.get('skill', '')} 分析结果",
            "description": json.dumps(e.get("result", {}), ensure_ascii=False)[:200],
            "evidence": json.dumps(e.get("result", {}), ensure_ascii=False)[:200],
        }
        for i, e in enumerate(evidence) if isinstance(e, dict)
    ]

    # 关联执行计划
    report_id = row.get("id", "")
    plan_row = db_mod.fetchone(
        "SELECT * FROM execution_plans WHERE diagnosis_id=? ORDER BY created_at DESC LIMIT 1",
        (report_id,),
    )
    execution_plan = None
    if plan_row:
        steps_raw = plan_row.get("steps", "[]")
        try:
            steps_list = json.loads(steps_raw) if isinstance(steps_raw, str) else (steps_raw or [])
        except Exception:
            steps_list = []
        execution_plan = {
            "id": plan_row.get("id", ""),
            "riskLevel": plan_row.get("risk_level", "low"),
            "status": plan_row.get("status", "pending"),
            "steps": [
                {
                    "id": str(i),
                    "order": i,
                    "name": s.get("skill_name", s.get("name", f"步骤 {i+1}")),
                    "description": s.get("description", ""),
                    "riskLevel": s.get("risk_level", "low"),
                    "requiresApproval": s.get("requires_approval", False),
                    "supportsRollback": s.get("supports_rollback", False),
                }
                for i, s in enumerate(steps_list)
            ],
        }

    return {
        "id": report_id,
        "instanceId": instance_id,
        "instanceName": instance_name,
        "type": "performance",
        "summary": row.get("root_cause", "诊断报告"),
        "score": int((row.get("confidence", 0.6) or 0.6) * 100),
        "findings": findings,
        "recommendations": recommendations,
        "createdAt": row.get("created_at", ""),
        # 保留原始字段供详情页使用
        "rootCause": row.get("root_cause", ""),
        "llmResponse": row.get("llm_response", ""),
        "incidentId": row.get("incident_id", ""),
        "executionPlan": execution_plan,
    }

bp = Blueprint("diagnose", __name__, url_prefix="/api/diagnose")

# 前端使用 /api/diagnosis_reports 前缀的别名蓝图
bp_reports = Blueprint("diagnosis_reports", __name__, url_prefix="/api/diagnosis_reports")


@bp_reports.route("", methods=["GET"])
def list_reports():
    """列出诊断报告"""
    instance_id = request.args.get("instance_id")
    page = int(request.args.get("page", 1))
    page_size = int(request.args.get("pageSize", 20))
    offset = (page - 1) * page_size

    sql = "SELECT * FROM diagnosis_reports"
    params: list = []
    if instance_id:
        sql += " WHERE instance_id=?"
        params.append(instance_id)
    sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
    params += [page_size, offset]

    rows = db_mod.fetchall(sql, tuple(params))

    count_sql = "SELECT COUNT(*) as cnt FROM diagnosis_reports"
    count_params: list = []
    if instance_id:
        count_sql += " WHERE instance_id=?"
        count_params.append(instance_id)
    total = (db_mod.fetchone(count_sql, tuple(count_params)) or {}).get("cnt", 0)

    cache: dict = {}
    formatted = [_format_report(r, cache) for r in rows]
    return jsonify({"items": formatted, "total": total, "page": page, "pageSize": page_size})


@bp_reports.route("/by_incident/<incident_id>", methods=["GET"])
def get_report_by_incident(incident_id):
    """按 incident_id 查询最新诊断报告（供告警时间线内嵌使用）
    查找顺序：
    1. 精确匹配 incident_id
    2. 同 instance + title 的最新诊断报告（兜底，覆盖聚合告警场景）
    """
    row = db_mod.fetchone(
        "SELECT * FROM diagnosis_reports WHERE incident_id=? ORDER BY created_at DESC LIMIT 1",
        (incident_id,),
    )
    if not row:
        # 兜底：通过 incident_id 找到 instance_id + title，再查最近诊断
        inc = db_mod.fetchone(
            "SELECT instance_id, title FROM incidents WHERE id=?", (incident_id,)
        )
        if inc:
            row = db_mod.fetchone(
                """SELECT dr.* FROM diagnosis_reports dr
                   JOIN incidents i ON i.id = dr.incident_id
                   WHERE dr.instance_id=? AND i.title=?
                   ORDER BY dr.created_at DESC LIMIT 1""",
                (inc["instance_id"], inc["title"]),
            )
    if not row:
        return jsonify(None), 204
    return jsonify(_format_report(row, {}))


@bp_reports.route("/<report_id>", methods=["GET"])
def get_report_by_prefix(report_id):
    """获取单条诊断报告"""
    row = db_mod.fetchone("SELECT * FROM diagnosis_reports WHERE id=?", (report_id,))
    if not row:
        return jsonify({"error": "诊断报告不存在"}), 404
    return jsonify(_format_report(row, {}))


@bp_reports.route("", methods=["POST"])
def create_report():
    """手动触发诊断（alias）"""
    data = request.get_json(force=True)
    instance_id = data.get("instanceId") or data.get("instance_id")
    incident_id = data.get("incident_id")

    if not instance_id and not incident_id:
        return jsonify({"error": "需要提供 instanceId 或 incident_id"}), 400

    bus = get_event_bus()
    bus.publish(AgentMessage(
        message_type="DIAGNOSE_INCIDENT",
        payload={"incident_id": incident_id, "instance_id": instance_id},
        sender_id="api",
    ))
    return jsonify({"message": "诊断已触发", "instance_id": instance_id}), 202


@bp.route("", methods=["POST"])
def trigger_diagnose():
    """手动触发诊断"""
    data = request.get_json(force=True)
    incident_id = data.get("incident_id")
    instance_id = data.get("instance_id")

    if not incident_id and not instance_id:
        return jsonify({"error": "需要提供 incident_id 或 instance_id"}), 400

    if incident_id:
        incident = db_mod.fetchone("SELECT * FROM incidents WHERE id=?", (incident_id,))
        if not incident:
            return jsonify({"error": "告警不存在"}), 404
        instance_id = incident["instance_id"]

    bus = get_event_bus()
    bus.publish(AgentMessage(
        message_type="DIAGNOSE_INCIDENT",
        payload={"incident_id": incident_id, "instance_id": instance_id},
        sender_id="api",
    ))
    return jsonify({"message": "诊断已触发", "incident_id": incident_id}), 202


@bp.route("/<report_id>", methods=["GET"])
def get_report(report_id):
    """获取诊断报告"""
    row = db_mod.fetchone("SELECT * FROM diagnosis_reports WHERE id=?", (report_id,))
    if not row:
        return jsonify({"error": "诊断报告不存在"}), 404
    return jsonify(row)


@bp.route("/<report_id>/detail", methods=["GET"])
@bp_reports.route("/<report_id>/detail", methods=["GET"])
def get_report_detail(report_id):
    """获取诊断报告完整链路详情（Skill 匹配 / RAG / ReAct / LLM 原文）"""
    row = db_mod.fetchone("SELECT * FROM diagnosis_reports WHERE id=?", (report_id,))
    if not row:
        return jsonify({"error": "诊断报告不存在"}), 404

    # ── 解析 evidence ──
    evidence_raw = row.get("evidence", "[]")
    try:
        evidence = json.loads(evidence_raw) if isinstance(evidence_raw, str) else (evidence_raw or [])
    except Exception:
        evidence = []

    # ── Skill 匹配 ──
    skill_matched = None
    for ev in evidence:
        if isinstance(ev, dict) and ev.get("skill") == "__skill_doc__":
            doc = ev.get("result", {})
            skill_matched = {
                "name": doc.get("name", ""),
                "displayName": doc.get("display_name") or doc.get("name", ""),
                "applicableConditions": doc.get("applicable_conditions", []),
                "relatedTools": doc.get("related_tools", []),
                "version": doc.get("version", "1.0"),
            }
            break
    # fallback: 用 match_by_incident 关键词匹配最佳 Skill 文档
    if not skill_matched:
        incident_id = row.get("incident_id")
        if incident_id:
            incident = db_mod.fetchone("SELECT title, description FROM incidents WHERE id=?", (incident_id,))
            if incident:
                from skills.doc_manager import get_skill_doc_manager
                matched_docs = get_skill_doc_manager().match_by_incident(
                    incident.get("title", ""), incident.get("description", "")
                )
                if matched_docs:
                    doc = matched_docs[0]
                    skill_matched = {
                        "name": doc.name,
                        "displayName": doc.name,
                        "applicableConditions": doc.applicable_conditions,
                        "relatedTools": doc.related_tools,
                        "version": doc.version,
                    }

    # ── RAG 检索凭据 ──
    rag_documents = []
    for ev in evidence:
        if isinstance(ev, dict) and ev.get("skill") == "knowledge_retrieval":
            result = ev.get("result", {})
            docs = result.get("documents", result.get("results", []))
            if isinstance(docs, list):
                for d in docs:
                    rag_documents.append({
                        "title": d.get("title", d.get("id", "")),
                        "category": d.get("category", d.get("metadata", {}).get("category", "")),
                        "content": d.get("content", d.get("document", ""))[:500],
                    })

    # ── ReAct 调用链 ──
    react_chain = []
    llm_response_raw = row.get("llm_response", "") or ""
    try:
        llm_response_obj = json.loads(llm_response_raw) if llm_response_raw else {}
    except Exception:
        llm_response_obj = {}

    if isinstance(llm_response_obj, dict):
        react_rounds = llm_response_obj.get("react_rounds", [])
        tool_calls = llm_response_obj.get("tool_calls", [])

        # react_rounds 可能是整数（round 计数）而非列表，此时跳过
        if isinstance(react_rounds, int):
            react_rounds = []

        # 优先使用 react_rounds（ReAct 模式完整记录）
        if react_rounds:
            for i, rnd in enumerate(react_rounds):
                entry: dict = {"round": i + 1}
                entry["thought"] = rnd.get("thought", "")
                action = rnd.get("action", "")
                entry["action"] = action
                if action == "final_answer":
                    entry["answer"] = rnd.get("answer", rnd.get("output", {}))
                else:
                    entry["tool"] = rnd.get("tool", action)
                    entry["params"] = rnd.get("params", rnd.get("input", {}))
                    entry["observation"] = rnd.get("observation", rnd.get("result", ""))
                    entry["status"] = rnd.get("status", "success")
                react_chain.append(entry)
        elif tool_calls:
            # 旧格式兼容：tool_calls 列表（仅有 tool+status，无 params/result）
            # 用 evidence 按工具名顺序补全 params 和 result
            evidence_by_tool: dict = {}
            for ev in evidence:
                if isinstance(ev, dict) and ev.get("skill") not in ("__skill_doc__", "knowledge_retrieval"):
                    tool_key = ev.get("skill", "")
                    if tool_key not in evidence_by_tool:
                        evidence_by_tool[tool_key] = ev
            for i, tc in enumerate(tool_calls):
                tool_name = tc.get("tool", tc.get("skill", ""))
                ev_data = evidence_by_tool.get(tool_name, {})
                result_data = tc.get("result") or ev_data.get("result", {})
                params_data = tc.get("params") or ev_data.get("params", {})
                react_chain.append({
                    "round": i + 1,
                    "thought": "",
                    "action": "call_tool",
                    "tool": tool_name,
                    "params": params_data,
                    "observation": result_data,
                    "status": tc.get("status", "success"),
                })
            # 追加最终答案
            final = llm_response_obj.get("final_answer")
            if final:
                react_chain.append({
                    "round": len(react_chain) + 1,
                    "action": "final_answer",
                    "answer": final,
                })
    else:
        # llm_response 是纯文本，没有结构化 ReAct
        # 从 evidence 中补充工具调用记录
        for i, ev in enumerate(evidence):
            if isinstance(ev, dict) and ev.get("skill") not in ("__skill_doc__", "knowledge_retrieval"):
                react_chain.append({
                    "round": i + 1,
                    "thought": "",
                    "action": "call_tool",
                    "tool": ev.get("skill", ""),
                    "params": ev.get("params", {}),
                    "observation": ev.get("result", {}),
                    "status": "success",
                })

    return jsonify({
        "id": report_id,
        "incidentId": row.get("incident_id", ""),
        "skillMatched": skill_matched,
        "ragDocuments": rag_documents,
        "reactChain": react_chain,
        "llmPrompt": row.get("llm_prompt", ""),
        "llmResponse": llm_response_raw,
    })
