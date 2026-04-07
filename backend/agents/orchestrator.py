"""OrchestratorAgent — 全局状态机，调度任务"""
import logging

from agents.base_agent import BaseAgent, AgentTask, AgentTaskResult
from core.event_bus import EventBus
from models import db as db_mod

logger = logging.getLogger(__name__)


class OrchestratorAgent(BaseAgent):
    agent_id = "orchestrator_agent"

    def __init__(self, event_bus: EventBus, tool_registry=None):
        super().__init__(event_bus, tool_registry)

    def subscribed_events(self) -> list[str]:
        return ["INCIDENT_CREATED", "DIAGNOSIS_DONE", "EXECUTION_COMPLETE", "APPROVAL_REQUIRED"]

    def handle_task(self, task: AgentTask) -> AgentTaskResult:
        handlers = {
            "INCIDENT_CREATED": self._on_incident_created,
            "DIAGNOSIS_DONE": self._on_diagnosis_done,
            "EXECUTION_COMPLETE": self._on_execution_complete,
            "APPROVAL_REQUIRED": self._on_approval_required,
        }
        handler = handlers.get(task.task_type)
        if handler:
            return handler(task)
        return AgentTaskResult(status="failure", error=f"未知任务类型 {task.task_type}")

    # 同类告警诊断抑制窗口（秒）：窗口内已有诊断则不重复触发
    _DIAGNOSE_DEDUP_SECONDS = 300  # 5 分钟

    def _on_incident_created(self, task: AgentTask) -> AgentTaskResult:
        incident_id = task.payload.get("incident_id")
        instance_id = task.payload.get("instance_id")
        severity = task.payload.get("severity", "medium")

        logger.info("告警已创建: %s (severity=%s)", incident_id, severity)

        if severity not in ("high", "critical", "medium"):
            return AgentTaskResult(status="success", data={"incident_id": incident_id}, task_type="INCIDENT_CREATED")

        # ── 诊断聚合：同一 episode 内只触发一次诊断 ──────────────────────
        # 条件1：该 incident 已处于 diagnosing 状态
        inc = db_mod.fetchone(
            "SELECT title FROM incidents WHERE id=?", (incident_id,)
        )
        if not inc:
            return AgentTaskResult(status="success", data={"incident_id": incident_id}, task_type="INCIDENT_CREATED")

        title = inc["title"]

        # 条件2：同 instance+title 已有 diagnosing 中的告警
        already_diagnosing = db_mod.fetchone(
            "SELECT id FROM incidents "
            "WHERE instance_id=? AND title=? AND status='diagnosing' AND id!=?",
            (instance_id, title, incident_id),
        )
        if already_diagnosing:
            logger.info("诊断抑制（已有进行中诊断）: instance=%s title=%s", instance_id, title)
            return AgentTaskResult(status="success", data={"incident_id": incident_id}, task_type="INCIDENT_CREATED")

        # 条件3：5 分钟内已有该 instance+title 的诊断报告
        from datetime import datetime, timedelta
        dedup_cutoff = (datetime.now() - timedelta(seconds=self._DIAGNOSE_DEDUP_SECONDS)).isoformat()
        recent_report = db_mod.fetchone(
            "SELECT id FROM diagnosis_reports "
            "WHERE instance_id=? AND created_at>=? "
            "AND incident_id IN (SELECT id FROM incidents WHERE instance_id=? AND title=?)",
            (instance_id, dedup_cutoff, instance_id, title),
        )
        if recent_report:
            logger.info("诊断抑制（5min内已诊断）: instance=%s title=%s", instance_id, title)
            return AgentTaskResult(status="success", data={"incident_id": incident_id}, task_type="INCIDENT_CREATED")

        logger.info("触发诊断: incident=%s title=%s", incident_id, title)
        self.publish_event("DIAGNOSE_INCIDENT", {
            "incident_id": incident_id,
            "instance_id": instance_id,
        }, correlation_id=task.correlation_id)

        return AgentTaskResult(status="success", data={"incident_id": incident_id}, task_type="INCIDENT_CREATED")

    def _on_diagnosis_done(self, task: AgentTask) -> AgentTaskResult:
        plan_id = task.payload.get("plan_id")
        risk_level = task.payload.get("risk_level", "low")

        logger.info("诊断完成: plan=%s risk=%s，自动触发执行", plan_id, risk_level)

        # 低/中风险直接自动执行
        if risk_level in ("low", "medium"):
            # 先标记为 approved
            db_mod.execute(
                "UPDATE execution_plans SET status='approved', approved_by='auto', updated_at=? WHERE id=?",
                (self._now(), plan_id),
            )
            self.publish_event("EXECUTE_PLAN", {
                "plan_id": plan_id,
                "instance_id": task.payload.get("instance_id"),
            }, correlation_id=task.correlation_id)

        return AgentTaskResult(status="success", data={"plan_id": plan_id}, task_type="DIAGNOSIS_DONE")

    def _on_execution_complete(self, task: AgentTask) -> AgentTaskResult:
        logger.info("执行完成: plan=%s", task.payload.get("plan_id"))
        return AgentTaskResult(status="success", data=task.payload, task_type="EXECUTION_COMPLETE")

    def _on_approval_required(self, task: AgentTask) -> AgentTaskResult:
        plan_id = task.payload.get("plan_id")
        logger.info("执行计划 %s 需要人工审批 (risk=%s)", plan_id, task.payload.get("risk_level"))
        # 通知前端（通过 WebSocket），等待人工操作
        return AgentTaskResult(status="success", data={"plan_id": plan_id, "waiting_approval": True})

    def _now(self) -> str:
        from datetime import datetime
        return datetime.utcnow().isoformat()
