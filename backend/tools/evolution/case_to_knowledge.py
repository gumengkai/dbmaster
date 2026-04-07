"""case_to_knowledge — 将已关闭的故障 case 转化为结构化知识存入向量库"""
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult
from models import db as db_mod
from models.chroma import get_collection
import uuid
from datetime import datetime


class CaseToKnowledge(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="case_to_knowledge",
            category="evolution",
            description="将故障 case（事件 + 诊断报告 + 执行结果）转化为知识文档存入向量库",
            risk_level="low",
            tags=["evolution", "knowledge", "case"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        incident_id = params.get("incident_id")
        instance_id = params.get("instance_id")
        plan_id = params.get("plan_id")

        if not incident_id:
            return ToolExecutionResult(status="failure", error="缺少 incident_id 参数")

        # ---------- 1. 读取故障事件 ----------
        incident = db_mod.fetchone(
            "SELECT * FROM incidents WHERE id=?", (incident_id,)
        )
        if not incident:
            return ToolExecutionResult(
                status="failure", error=f"事件 {incident_id} 不存在"
            )

        # ---------- 2. 读取诊断报告 ----------
        report = db_mod.fetchone(
            "SELECT * FROM diagnosis_reports WHERE incident_id=?", (incident_id,)
        )
        root_cause = report.get("root_cause", "未知") if report else "未知"

        # ---------- 3. 读取执行结果 ----------
        suggestions = ""
        if plan_id:
            plan = db_mod.fetchone(
                "SELECT * FROM execution_plans WHERE id=?", (plan_id,)
            )
            if plan:
                suggestions = plan.get("suggestions", "") or plan.get("result", "")
        if not suggestions and report:
            suggestions = report.get("suggestions", "无")

        # ---------- 4. 构建知识文档 ----------
        doc_text = (
            f"症状: {incident.get('title', '')}\n"
            f"根因: {root_cause}\n"
            f"修复: {suggestions}"
        )
        doc_id = f"case_{incident_id}_{uuid.uuid4().hex[:8]}"
        metadata = {
            "incident_id": str(incident_id),
            "instance_id": str(instance_id) if instance_id else "",
            "source": "case_to_knowledge",
            "created_at": datetime.utcnow().isoformat(),
        }

        # ---------- 5. 写入 ChromaDB ----------
        try:
            col = get_collection("knowledge_base")
            col.add(ids=[doc_id], documents=[doc_text], metadatas=[metadata])
        except Exception as e:
            return ToolExecutionResult(
                status="failure", error=f"写入向量库失败: {e}"
            )

        # ---------- 6. 写入 MySQL knowledge_cases 表 ----------
        try:
            db_mod.execute(
                """INSERT INTO knowledge_cases
                   (id, incident_id, instance_id, doc_id, doc_text, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    str(uuid.uuid4()),
                    str(incident_id),
                    str(instance_id) if instance_id else None,
                    doc_id,
                    doc_text,
                    datetime.utcnow().isoformat(),
                ),
            )
        except Exception as e:
            return ToolExecutionResult(
                status="failure",
                error=f"写入 knowledge_cases 表失败: {e}",
            )

        return ToolExecutionResult(
            status="success",
            data={"doc_id": doc_id, "doc_text": doc_text, "metadata": metadata},
        )
