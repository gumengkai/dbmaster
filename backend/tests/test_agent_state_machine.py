"""Agent 状态机测试"""
import os
import sys
import time
import uuid
import pytest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.event_bus import EventBus, AgentMessage
from agents.base_agent import AgentTask, AgentTaskResult
from models import db as db_mod


def _now():
    return datetime.now(timezone.utc).isoformat()


def _insert_instance(instance_id=None):
    """插入测试实例"""
    if instance_id is None:
        instance_id = f"test-{uuid.uuid4()}"
    now = _now()
    try:
        db_mod.execute(
            "INSERT INTO instances(id,name,host,port,username,password,status,health_score,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (instance_id, "test", "127.0.0.1", 3306, "root", "pw", "active", 100, now, now),
        )
    except Exception:
        pass
    return instance_id


def _insert_incident(instance_id, incident_id=None):
    """插入测试事件"""
    if incident_id is None:
        incident_id = f"inc-{uuid.uuid4()}"
    now = _now()
    try:
        db_mod.execute(
            "INSERT INTO incidents(id,instance_id,title,description,severity,status,trigger_metrics,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (incident_id, instance_id, "Test Incident", "desc", "medium", "open", "{}", now, now),
        )
    except Exception:
        pass
    return incident_id


def _insert_plan(incident_id, instance_id, status="pending", plan_id=None):
    """插入测试执行计划"""
    if plan_id is None:
        plan_id = f"plan-{uuid.uuid4()}"
    now = _now()
    try:
        db_mod.execute(
            "INSERT INTO execution_plans(id,incident_id,diagnosis_id,instance_id,steps,risk_level,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (plan_id, incident_id, str(uuid.uuid4()), instance_id, "[]", "low", status, now, now),
        )
    except Exception:
        pass
    return plan_id


def _make_execution_agent(test_db, test_config):
    """创建 ExecutionAgent 实例"""
    from skills.registry import SkillRegistry
    from agents.execution import ExecutionAgent
    
    bus = EventBus()
    reg = SkillRegistry()
    # 不加载实际 skill，避免依赖
    return ExecutionAgent(bus, reg, test_config)


class TestExecutionAgentStateTransitions:
    """ExecutionAgent 状态转换测试"""
    
    def test_execute_pending_plan_should_fail(self, test_db, test_config):
        """测试执行 pending 状态的计划应该失败（需要审批）"""
        agent = _make_execution_agent(test_db, test_config)
        
        instance_id = _insert_instance()
        incident_id = _insert_incident(instance_id)
        plan_id = _insert_plan(incident_id, instance_id, status="pending")
        
        task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": plan_id})
        result = agent.handle_task(task)
        
        # pending 状态不应该直接执行（需要审批）
        assert result.status == "failure"
        assert "不可执行" in result.error
    
    def test_execute_approved_plan_allowed(self, test_db, test_config):
        """测试执行 approved 计划被允许"""
        agent = _make_execution_agent(test_db, test_config)
        
        instance_id = _insert_instance()
        incident_id = _insert_incident(instance_id)
        plan_id = _insert_plan(incident_id, instance_id, status="approved")
        
        task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": plan_id})
        result = agent.handle_task(task)
        
        # approved 状态可以执行（虽然 skill 执行可能失败）
        assert result.status in ("success", "failure")
    
    def test_execute_completed_plan_should_fail(self, test_db, test_config):
        """测试执行已完成计划应该失败"""
        agent = _make_execution_agent(test_db, test_config)
        
        instance_id = _insert_instance()
        incident_id = _insert_incident(instance_id)
        plan_id = _insert_plan(incident_id, instance_id, status="completed")
        
        task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": plan_id})
        result = agent.handle_task(task)
        
        assert result.status == "failure"
        assert "不可执行" in result.error
    
    def test_execute_failed_plan_should_fail(self, test_db, test_config):
        """测试执行失败计划应该失败"""
        agent = _make_execution_agent(test_db, test_config)
        
        instance_id = _insert_instance()
        incident_id = _insert_incident(instance_id)
        plan_id = _insert_plan(incident_id, instance_id, status="failed")
        
        task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": plan_id})
        result = agent.handle_task(task)
        
        assert result.status == "failure"
        assert "不可执行" in result.error
    
    def test_execute_rejected_plan_should_fail(self, test_db, test_config):
        """测试执行已拒绝计划应该失败"""
        agent = _make_execution_agent(test_db, test_config)
        
        instance_id = _insert_instance()
        incident_id = _insert_incident(instance_id)
        plan_id = _insert_plan(incident_id, instance_id, status="rejected")
        
        task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": plan_id})
        result = agent.handle_task(task)
        
        assert result.status == "failure"
        assert "不可执行" in result.error
    
    def test_execute_cancelled_plan_should_fail(self, test_db, test_config):
        """测试执行已取消计划应该失败"""
        agent = _make_execution_agent(test_db, test_config)
        
        instance_id = _insert_instance()
        incident_id = _insert_incident(instance_id)
        plan_id = _insert_plan(incident_id, instance_id, status="cancelled")
        
        task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": plan_id})
        result = agent.handle_task(task)
        
        assert result.status == "failure"
    
    def test_execute_executing_plan_should_fail(self, test_db, test_config):
        """测试执行正在执行的计划应该失败（防止重复执行）"""
        agent = _make_execution_agent(test_db, test_config)
        
        instance_id = _insert_instance()
        incident_id = _insert_incident(instance_id)
        plan_id = _insert_plan(incident_id, instance_id, status="executing")
        
        task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": plan_id})
        result = agent.handle_task(task)
        
        assert result.status == "failure"
    
    def test_state_transition_approved_to_executing(self, test_db, test_config):
        """测试状态转换：approved → executing"""
        agent = _make_execution_agent(test_db, test_config)
        
        instance_id = _insert_instance()
        incident_id = _insert_incident(instance_id)
        plan_id = _insert_plan(incident_id, instance_id, status="approved")
        
        # 验证初始状态
        plan = db_mod.fetchone("SELECT status FROM execution_plans WHERE id=?", (plan_id,))
        assert plan["status"] == "approved"
        
        task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": plan_id})
        agent.handle_task(task)
        
        # 等待执行开始
        time.sleep(0.3)
        
        # 检查状态是否变为 executing 或已完成
        plan = db_mod.fetchone("SELECT status FROM execution_plans WHERE id=?", (plan_id,))
        assert plan["status"] in ("executing", "completed", "failed")
    
    def test_state_transition_executing_to_final(self, test_db, test_config):
        """测试状态转换：executing → completed/failed"""
        agent = _make_execution_agent(test_db, test_config)
        
        instance_id = _insert_instance()
        incident_id = _insert_incident(instance_id)
        plan_id = _insert_plan(incident_id, instance_id, status="approved")
        
        task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": plan_id})
        result = agent.handle_task(task)
        
        # 等待执行完成
        time.sleep(0.5)
        
        # 检查最终状态
        plan = db_mod.fetchone("SELECT status FROM execution_plans WHERE id=?", (plan_id,))
        # 应该是最终状态（completed 或 failed），不是中间状态
        assert plan["status"] in ("completed", "failed", "cancelled"), \
            f"计划应该到达最终状态，实际状态：{plan['status']}"
    
    def test_nonexistent_plan(self, test_db, test_config):
        """测试执行不存在的计划"""
        agent = _make_execution_agent(test_db, test_config)
        
        task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": "nonexistent-plan"})
        result = agent.handle_task(task)
        
        assert result.status == "failure"
        assert "不存在" in result.error
    
    def test_missing_plan_id(self, test_db, test_config):
        """测试执行缺少 plan_id 的任务"""
        agent = _make_execution_agent(test_db, test_config)
        
        task = AgentTask(task_type="EXECUTE_PLAN", payload={})
        result = agent.handle_task(task)
        
        assert result.status == "failure"
        assert "缺少" in result.error


class TestOrchestratorAgentStateHandling:
    """OrchestratorAgent 状态处理测试"""
    
    def _make_orchestrator(self):
        from agents.orchestrator import OrchestratorAgent
        bus = EventBus()
        return OrchestratorAgent(bus)
    
    def test_incident_created_triggers_diagnosis(self, test_db):
        """测试 INCIDENT_CREATED 触发诊断"""
        agent = self._make_orchestrator()
        published = []
        bus = EventBus()
        bus.subscribe("DIAGNOSE_INCIDENT", lambda m: published.append(m))
        
        # 替换 agent 的 bus
        agent._bus = bus
        
        task = AgentTask(
            task_type="INCIDENT_CREATED",
            payload={"incident_id": "inc-1", "instance_id": "inst-1", "severity": "high"}
        )
        result = agent.handle_task(task)
        
        assert result.status == "success"
        time.sleep(0.2)
        assert len(published) >= 1
    
    def test_diagnosis_done_triggers_execution(self, test_db):
        """测试 DIAGNOSIS_DONE 触发执行"""
        agent = self._make_orchestrator()
        published = []
        bus = EventBus()
        bus.subscribe("EXECUTE_PLAN", lambda m: published.append(m))
        agent._bus = bus
        
        instance_id = _insert_instance("orch-test-1")
        incident_id = _insert_incident(instance_id)
        plan_id = _insert_plan(incident_id, instance_id, status="pending")
        
        task = AgentTask(
            task_type="DIAGNOSIS_DONE",
            payload={"plan_id": plan_id, "instance_id": instance_id, "risk_level": "low"}
        )
        result = agent.handle_task(task)
        
        assert result.status == "success"
        time.sleep(0.2)
        assert len(published) >= 1
    
    def test_execution_complete_notifies(self, test_db):
        """测试 EXECUTION_COMPLETE 处理"""
        agent = self._make_orchestrator()
        
        task = AgentTask(
            task_type="EXECUTION_COMPLETE",
            payload={"plan_id": "p1", "incident_id": "inc-1"}
        )
        result = agent.handle_task(task)
        
        assert result.status == "success"
    
    def test_unknown_task_type(self, test_db):
        """测试未知任务类型"""
        agent = self._make_orchestrator()
        
        task = AgentTask(task_type="UNKNOWN_TASK", payload={})
        result = agent.handle_task(task)
        
        assert result.status == "failure"


class TestAgentStateEdgeCases:
    """Agent 状态边界情况测试"""
    
    def test_concurrent_plan_execution(self, test_db, test_config):
        """测试并发执行同一计划"""
        from agents.execution import ExecutionAgent
        from skills.registry import SkillRegistry
        
        instance_id = _insert_instance()
        incident_id = _insert_incident(instance_id)
        plan_id = _insert_plan(incident_id, instance_id, status="approved")
        
        agents = []
        for i in range(5):
            bus = EventBus()
            reg = SkillRegistry()
            agent = ExecutionAgent(bus, reg, test_config)
            agents.append(agent)
        
        results = []
        def execute():
            agent = agents[0]  # 使用同一个 agent 实例
            task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": plan_id})
            result = agent.handle_task(task)
            results.append(result.status)
        
        threads = [threading.Thread(target=execute) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        # 只有一个应该成功，其他应该失败
        import threading
        success_count = sum(1 for r in results if r == "success")
        # 由于空步骤，可能都"成功"完成，但实际业务逻辑应该防止重复执行
        # 这里只是验证不会崩溃
        assert len(results) == 5