"""EvolutionAgent — 案例提炼 + 知识入库 + Tool 成功率更新"""
import logging

from agents.base_agent import BaseAgent, AgentTask, AgentTaskResult
from core.event_bus import EventBus

logger = logging.getLogger(__name__)


class EvolutionAgent(BaseAgent):
    agent_id = "evolution_agent"

    def __init__(self, event_bus: EventBus, tool_registry, llm_router=None):
        super().__init__(event_bus, tool_registry, llm_router)

    def subscribed_events(self) -> list[str]:
        return ["EXECUTION_COMPLETE"]

    def handle_task(self, task: AgentTask) -> AgentTaskResult:
        if task.task_type == "EXECUTION_COMPLETE":
            return self._evolve(task)
        return AgentTaskResult(status="failure", error=f"未知任务类型 {task.task_type}")

    def _evolve(self, task: AgentTask) -> AgentTaskResult:
        plan_id = task.payload.get("plan_id")
        incident_id = task.payload.get("incident_id")
        instance_id = task.payload.get("instance_id")
        executed_steps = task.payload.get("executed_steps", [])

        # 1. 将故障案例存入知识库
        try:
            if incident_id:
                result = self.call_tool("case_to_knowledge", {
                    "incident_id": incident_id,
                    "instance_id": instance_id,
                    "plan_id": plan_id,
                })
                logger.info("案例 %s 已入库知识库", incident_id)
        except Exception as e:
            logger.warning("案例入库失败: %s", e)

        # 2. 更新各 Tool 的成功率统计
        for step in executed_steps:
            tool_name = step.get("skill")
            success = step.get("status") == "success"
            if tool_name:
                try:
                    self.call_tool("skill_feedback_updater", {
                        "skill_name": tool_name,
                        "success": success,
                    })
                except Exception as e:
                    logger.warning("Tool 反馈更新失败 %s: %s", tool_name, e)

        self.publish_event("KNOWLEDGE_UPDATED", {
            "incident_id": incident_id,
            "plan_id": plan_id,
            "instance_id": instance_id,
        }, correlation_id=task.correlation_id)

        return AgentTaskResult(
            status="success",
            data={"incident_id": incident_id, "skills_updated": len(executed_steps)},
            task_type="EXECUTION_COMPLETE",
        )
