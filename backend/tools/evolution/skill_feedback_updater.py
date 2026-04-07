"""skill_feedback_updater — 根据执行反馈更新 tool 成功率并标记待审查"""
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult
from models import db as db_mod


class SkillFeedbackUpdater(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="skill_feedback_updater",
            category="evolution",
            description="根据执行反馈更新 tool 的成功率，低于阈值时标记为需要审查",
            risk_level="low",
            tags=["evolution", "feedback", "tool"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        skill_name = params.get("skill_name")
        success = params.get("success")

        if not skill_name:
            return ToolExecutionResult(status="failure", error="缺少 skill_name 参数")
        if success is None:
            return ToolExecutionResult(status="failure", error="缺少 success 参数")

        success = bool(success)

        # ---------- 1. 读取当前 tool 记录 ----------
        row = db_mod.fetchone(
            "SELECT * FROM tools WHERE name=?", (skill_name,)
        )
        if not row:
            return ToolExecutionResult(
                status="failure", error=f"tool '{skill_name}' 不存在"
            )

        total_executions = int(row.get("total_executions", 0)) + 1
        successful_executions = int(row.get("successful_executions", 0)) + (1 if success else 0)
        success_rate = successful_executions / total_executions
        review_needed = 1 if success_rate < 0.6 else 0

        # ---------- 2. 更新 tools 表 ----------
        try:
            db_mod.execute(
                """UPDATE tools
                   SET total_executions = ?,
                       successful_executions = ?,
                       success_rate = ?,
                       review_needed = ?
                   WHERE name = ?""",
                (
                    total_executions,
                    successful_executions,
                    round(success_rate, 4),
                    review_needed,
                    skill_name,
                ),
            )
        except Exception as e:
            return ToolExecutionResult(
                status="failure", error=f"更新 tools 表失败: {e}"
            )

        return ToolExecutionResult(
            status="success",
            data={
                "skill_name": skill_name,
                "total_executions": total_executions,
                "successful_executions": successful_executions,
                "success_rate": round(success_rate, 4),
                "review_needed": bool(review_needed),
            },
        )
