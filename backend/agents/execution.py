"""ExecutionAgent — 执行修复计划 + 审计 + 回滚 + 灰度执行"""
import json
import logging
import threading
import time
from datetime import datetime
from typing import Any

from agents.base_agent import BaseAgent, AgentTask, AgentTaskResult
from core.event_bus import EventBus
from models import db as db_mod

logger = logging.getLogger(__name__)

# 审批等待锁：plan_id:step_idx -> threading.Event
_approval_events: dict[str, threading.Event] = {}
_approval_lock = threading.Lock()
# 灰度执行监控：plan_id -> 执行统计
_canary_stats: dict[str, dict] = {}
_canary_lock = threading.Lock()


def notify_approval(key: str, approved: bool) -> bool:
    """由 API 层调用，通知 ExecutionAgent 审批结果"""
    with _approval_lock:
        ev = _approval_events.get(key)
    if ev:
        ev.approved = approved  # type: ignore[attr-defined]
        ev.set()
        return True
    return False


class ExecutionAgent(BaseAgent):
    agent_id = "execution_agent"

    def __init__(self, event_bus: EventBus, tool_registry, config, llm_router=None):
        self._config = config
        super().__init__(event_bus, tool_registry, llm_router)

    def subscribed_events(self) -> list[str]:
        return ["EXECUTE_PLAN"]

    def handle_task(self, task: AgentTask) -> AgentTaskResult:
        if task.task_type == "EXECUTE_PLAN":
            return self._execute(task)
        return AgentTaskResult(status="failure", error=f"未知任务类型 {task.task_type}")

    def _execute(self, task: AgentTask) -> AgentTaskResult:
        plan_id = task.payload.get("plan_id")
        if not plan_id:
            return AgentTaskResult(status="failure", error="缺少 plan_id")

        plan = db_mod.fetchone("SELECT * FROM execution_plans WHERE id=?", (plan_id,))
        if not plan:
            return AgentTaskResult(status="failure", error=f"执行计划 {plan_id} 不存在")

        if plan["status"] not in ("approved", "pending", "executing"):
            return AgentTaskResult(status="failure", error=f"计划状态 {plan['status']} 不可执行")

        steps = json.loads(plan["steps"] or "[]")
        instance_id = plan["instance_id"]
        canary_config = plan.get("canary_config")  # JSON: {"enabled": true, "batch_size": 10, "metrics_threshold": {...}}

        # 更新状态为 executing
        db_mod.execute(
            "UPDATE execution_plans SET status='executing', updated_at=? WHERE id=?",
            (self._now(), plan_id),
        )

        # 初始化灰度统计
        if canary_config and canary_config.get("enabled"):
            with _canary_lock:
                _canary_stats[plan_id] = {
                    "batch_start": time.time(),
                    "batches_completed": 0,
                    "errors": 0,
                    "metrics": [],
                }

        executed_steps = []
        for i, step in enumerate(steps):
            skill_name = step["skill_name"]
            requires_approval = step.get("requires_approval", False)
            pre_approved = plan["status"] == "approved"

            # 高风险步骤需要审批（未预先批准时）
            if requires_approval and not pre_approved:
                key = f"{plan_id}:{i}"
                approved = self._wait_for_step_approval(key, step)
                if not approved:
                    self._finalize(plan_id, "cancelled", executed_steps)
                    self._cleanup_canary_stats(plan_id)
                    self.publish_event("EXECUTION_FAILED", {
                        "plan_id": plan_id,
                        "instance_id": instance_id,
                        "reason": f"步骤 {i} 审批超时或被拒绝",
                    }, correlation_id=task.correlation_id)
                    return AgentTaskResult(status="failure", error="审批超时或被拒绝")

            # 执行步骤
            try:
                step_params = self._sanitize_params(step.get("params", {}), instance_id)
                result = self.call_tool(skill_name, {
                    **step_params,
                    "instance_id": instance_id,
                })
                status = "success" if (not hasattr(result, "status") or result.status == "success") else "failure"
                result_data = result.data if hasattr(result, "data") else {}
                # 把 error 字段合并进 result_data，方便审计日志排查
                if status == "failure" and hasattr(result, "error") and result.error:
                    result_data = {**result_data, "error": result.error}
            except Exception as e:
                result_data = {"error": str(e)}
                status = "failure"

            # 灰度监控：检查指标
            if canary_config and canary_config.get("enabled"):
                metrics_ok = self._check_canary_metrics(plan_id, instance_id, canary_config)
                if not metrics_ok:
                    logger.warning("灰度检查失败，暂停执行 plan_id=%s", plan_id)
                    self._finalize(plan_id, "paused", executed_steps)
                    self.publish_event("EXECUTION_PAUSED", {
                        "plan_id": plan_id,
                        "instance_id": instance_id,
                        "reason": "灰度指标异常",
                        "step": i,
                    }, correlation_id=task.correlation_id)
                    return AgentTaskResult(status="failure", error="灰度指标异常，执行已暂停")

            # 写审计日志
            rollback_payload = result_data.get("rollback_payload")
            db_mod.execute(
                "INSERT INTO audit_logs(plan_id,instance_id,tool_name,action,params,result,status,"
                "rollback_payload,executed_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (plan_id, instance_id, skill_name,
                 step.get("description", skill_name),
                 json.dumps(step.get("params", {})),
                 json.dumps(result_data), status,
                 json.dumps(rollback_payload) if rollback_payload else None,
                 self._now()),
            )
            executed_steps.append({"step": i, "skill": skill_name, "status": status})

            if status == "failure":
                # 尝试回滚
                if step.get("supports_rollback") and rollback_payload:
                    self._try_rollback(plan_id, instance_id, skill_name, rollback_payload)

                self._finalize(plan_id, "failed", executed_steps)
                self._cleanup_canary_stats(plan_id)
                self.publish_event("EXECUTION_FAILED", {
                    "plan_id": plan_id,
                    "instance_id": instance_id,
                    "step": i,
                    "skill": skill_name,
                }, correlation_id=task.correlation_id)
                return AgentTaskResult(status="failure", error=f"步骤 {i} ({skill_name}) 执行失败")

        self._finalize(plan_id, "completed", executed_steps)
        self._cleanup_canary_stats(plan_id)
        # 关闭关联 incident
        if plan["incident_id"]:
            db_mod.execute(
                "UPDATE incidents SET status='resolved', resolved_at=?, updated_at=? WHERE id=?",
                (self._now(), self._now(), plan["incident_id"]),
            )

        self.publish_event("EXECUTION_COMPLETE", {
            "plan_id": plan_id,
            "incident_id": plan["incident_id"],
            "instance_id": instance_id,
            "executed_steps": executed_steps,
        }, correlation_id=task.correlation_id)

        return AgentTaskResult(
            status="success",
            data={"plan_id": plan_id, "executed_steps": executed_steps},
            task_type="EXECUTE_PLAN",
        )

    # 检测 LLM 生成的无效 database 占位符（正向检测：含中文/尖括号/纯占位词）
    import re as _re
    _INVALID_DB_RE = _re.compile(
        r'[\u4e00-\u9fff]'           # 含中文字符
        r'|[<>{}]'                   # 含括号占位符
        r'|^(your_database|database_name|db_name|database|schema_name)$',  # 纯占位词
        _re.IGNORECASE,
    )

    def _is_invalid_db(self, val: str) -> bool:
        return not val.strip() or bool(self._INVALID_DB_RE.search(val.strip()))

    def _sanitize_params(self, params: dict, instance_id: str) -> dict:
        """清理 LLM 生成的无效 database 占位符，优先从慢查询记录推断真实库名"""
        cleaned = dict(params)
        db_val = str(cleaned.get("database", ""))
        if self._is_invalid_db(db_val):
            cleaned.pop("database", None)
            # 优先：从该实例最近的慢查询记录中取 db_name（log_slow_extra=ON 时有值）
            row = db_mod.fetchone(
                "SELECT db_name FROM slow_queries "
                "WHERE instance_id=? AND db_name IS NOT NULL AND db_name != '' "
                "ORDER BY collected_at DESC LIMIT 1",
                (instance_id,),
            )
            if row and row.get("db_name"):
                cleaned["database"] = row["db_name"]
                logger.info("_sanitize_params: 从慢查询记录推断 database=%s", row["db_name"])
            else:
                # 兜底：通过 Go Agent 查包含目标表的数据库
                table = cleaned.get("table", "")
                if table:
                    db_name = self._infer_db_from_agent(instance_id, table)
                    if db_name:
                        cleaned["database"] = db_name
                        logger.info("_sanitize_params: 从 Agent 推断 database=%s (table=%s)", db_name, table)
                        return cleaned
                logger.warning("_sanitize_params: 无法推断 database，instance_id=%s db_val=%r", instance_id, db_val)
        return cleaned

    def _infer_db_from_agent(self, instance_id: str, table: str) -> str | None:
        """通过 Go Agent 查询哪个非系统库含有目标表，返回库名"""
        try:
            from tools._agent_client import agent_query
            # 排除 MySQL 系统库
            _SYS_DBS = {"information_schema", "mysql", "performance_schema", "sys"}
            rows = agent_query(instance_id,
                "SELECT TABLE_SCHEMA FROM information_schema.TABLES "
                "WHERE TABLE_NAME=%s AND TABLE_SCHEMA NOT IN "
                "('information_schema','mysql','performance_schema','sys') LIMIT 5",
                [table])
            schemas = [r.get("TABLE_SCHEMA") or r.get("table_schema") for r in rows if r]
            schemas = [s for s in schemas if s and s not in _SYS_DBS]
            if len(schemas) == 1:
                return schemas[0]
            if len(schemas) > 1:
                # 多个库都有同名表，取行数最多的那个
                logger.info("_infer_db_from_agent: 多个库含表 %s: %s，取第一个", table, schemas)
                return schemas[0]
        except Exception as e:
            logger.warning("_infer_db_from_agent 失败: %s", e)
        return None

    def _wait_for_step_approval(self, plan_id: str, step_idx: int, step: dict,
                                 timeout_seconds: int | None = None) -> bool:
        """等待步骤审批，超时返回 False"""
        if timeout_seconds is None:
            timeout_seconds = self._config.approval_timeout_minutes * 60

        ev = threading.Event()
        ev.approved = False  # type: ignore[attr-defined]
        key = f"{plan_id}:{step_idx}"
        with _approval_lock:
            _approval_events[key] = ev

        self.publish_event("STEP_APPROVAL_REQUIRED", {
            "plan_id": plan_id,
            "step_index": step_idx,
            "step": step,
        })

        got_signal = ev.wait(timeout=timeout_seconds)
        with _approval_lock:
            _approval_events.pop(key, None)

        return got_signal and bool(ev.approved)  # type: ignore[attr-defined]

    def _try_rollback(self, plan_id: str, instance_id: str,
                      skill_name: str, rollback_payload: dict) -> None:
        try:
            self.call_tool(skill_name, {
                "_rollback": True,
                "rollback_payload": rollback_payload,
                "instance_id": instance_id,
            })
            db_mod.execute(
                "INSERT INTO audit_logs(plan_id,instance_id,tool_name,action,params,result,status,executed_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (plan_id, instance_id, skill_name, "ROLLBACK",
                 json.dumps(rollback_payload), "{}", "rollback", self._now()),
            )
        except Exception as e:
            logger.exception("回滚失败 skill=%s: %s", skill_name, e)

    def _finalize(self, plan_id: str, status: str, executed_steps: list) -> None:
        db_mod.execute(
            "UPDATE execution_plans SET status=?, updated_at=? WHERE id=?",
            (status, self._now(), plan_id),
        )

    def _check_canary_metrics(self, plan_id: str, instance_id: str, canary_config: dict) -> bool:
        """检查灰度执行指标，返回 True 表示指标正常可继续"""
        thresholds = canary_config.get("metrics_threshold", {})
        
        # 获取实例当前健康状态
        inst = db_mod.fetchone("SELECT health_score FROM instances WHERE id=?", (instance_id,))
        if not inst:
            return False
        
        # 检查健康分数
        if "health_score_min" in thresholds:
            if inst["health_score"] < thresholds["health_score_min"]:
                logger.warning("实例健康分数低于阈值 health_score=%d, threshold=%d",
                              inst["health_score"], thresholds["health_score_min"])
                return False
        
        # 检查未解决告警数
        open_incidents = db_mod.fetchall(
            "SELECT id FROM incidents WHERE instance_id=? AND status='open'",
            (instance_id,),
        )
        if "max_open_incidents" in thresholds:
            if len(open_incidents) > thresholds["max_open_incidents"]:
                logger.warning("未解决告警数超过阈值 count=%d, threshold=%d",
                              len(open_incidents), thresholds["max_open_incidents"])
                return False
        
        # 更新灰度统计
        with _canary_lock:
            if plan_id in _canary_stats:
                _canary_stats[plan_id]["batches_completed"] += 1
                _canary_stats[plan_id]["metrics"].append({
                    "health_score": inst["health_score"],
                    "open_incidents": len(open_incidents),
                    "checked_at": self._now(),
                })
        
        return True

    def _cleanup_canary_stats(self, plan_id: str) -> None:
        """清理灰度执行统计"""
        with _canary_lock:
            _canary_stats.pop(plan_id, None)

    def _now(self) -> str:
        return datetime.utcnow().isoformat()
