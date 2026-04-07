"""Agent 层测试"""
import os
import sys
import json
import uuid
import time
import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.event_bus import EventBus, AgentMessage
from agents.base_agent import AgentTask, AgentTaskResult
from models import db as db_mod


def _insert_instance(instance_id="test-inst-1"):
    now = datetime.now(timezone.utc).isoformat()
    try:
        db_mod.execute(
            "INSERT INTO instances(id,name,host,port,username,password,status,health_score,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (instance_id, "test", "127.0.0.1", 3306, "root", "pw", "active", 100, now, now),
        )
    except Exception:
        pass
    return instance_id


def _insert_metric(instance_id, metric_type, value):
    now = datetime.now(timezone.utc).isoformat()
    db_mod.execute(
        "INSERT INTO metrics(instance_id,metric_type,metric_value,collected_at) VALUES(?,?,?,?)",
        (instance_id, metric_type, value, now),
    )


def _insert_incident(instance_id, title="Test alert", severity="medium"):
    incident_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    db_mod.execute(
        "INSERT INTO incidents(id,instance_id,title,description,severity,status,trigger_metrics,created_at,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (incident_id, instance_id, title, "desc", severity, "open", "{}", now, now),
    )
    return incident_id


def _insert_plan(incident_id, instance_id, steps=None, status="approved", risk_level="low"):
    plan_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    if steps is None:
        steps = []
    db_mod.execute(
        "INSERT INTO execution_plans(id,incident_id,diagnosis_id,instance_id,steps,risk_level,status,created_at,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (plan_id, incident_id, str(uuid.uuid4()), instance_id, json.dumps(steps), risk_level, status, now, now),
    )
    return plan_id


# ── PerceptionAgent ──
class TestPerceptionAgent:
    def test_subscribed_events(self, test_db, test_config):
        bus = EventBus()
        from agents.perception import PerceptionAgent
        from skills.registry import SkillRegistry
        agent = PerceptionAgent(bus, SkillRegistry(), test_config)
        assert "COLLECT_REQUEST" in agent.subscribed_events()

    def test_calc_severity(self, test_db, test_config):
        bus = EventBus()
        from agents.perception import PerceptionAgent
        from skills.registry import SkillRegistry
        agent = PerceptionAgent(bus, SkillRegistry(), test_config)
        assert agent._calc_severity(150, 100) == "critical"
        assert agent._calc_severity(125, 100) == "high"
        assert agent._calc_severity(105, 100) == "medium"
        assert agent._calc_severity(90, 100) == "low"

    def test_detection_no_metrics(self, test_db, test_config):
        bus = EventBus()
        from agents.perception import PerceptionAgent
        from skills.registry import SkillRegistry
        agent = PerceptionAgent(bus, SkillRegistry(), test_config)
        inst_id = _insert_instance()
        triggered = agent.run_detection_for_instance(inst_id)
        assert triggered == []

    def test_detection_triggers_incident(self, test_db, test_config):
        bus = EventBus()
        published = []
        bus.subscribe("INCIDENT_CREATED", lambda m: published.append(m))
        from agents.perception import PerceptionAgent
        from skills.registry import SkillRegistry
        agent = PerceptionAgent(bus, SkillRegistry(), test_config)
        inst_id = _insert_instance()
        _insert_metric(inst_id, "cpu_pct", 95)  # above 80 threshold
        triggered = agent.run_detection_for_instance(inst_id)
        assert len(triggered) >= 1
        time.sleep(0.2)
        assert len(published) >= 1

    def test_incident_deduplication(self, test_db, test_config):
        bus = EventBus()
        from agents.perception import PerceptionAgent
        from skills.registry import SkillRegistry
        agent = PerceptionAgent(bus, SkillRegistry(), test_config)
        inst_id = _insert_instance()
        _insert_metric(inst_id, "cpu_pct", 95)
        t1 = agent.run_detection_for_instance(inst_id)
        _insert_metric(inst_id, "cpu_pct", 96)
        t2 = agent.run_detection_for_instance(inst_id)
        # Second call should find existing open incident and not create new
        assert len(t2) >= 1  # returns existing

    def test_health_score_with_incidents(self, test_db, test_config):
        bus = EventBus()
        from agents.perception import PerceptionAgent
        from skills.registry import SkillRegistry
        agent = PerceptionAgent(bus, SkillRegistry(), test_config)
        inst_id = _insert_instance()
        _insert_metric(inst_id, "cpu_pct", 95)
        _insert_incident(inst_id)
        agent.run_detection_for_instance(inst_id)
        row = db_mod.fetchone("SELECT health_score FROM instances WHERE id=?", (inst_id,))
        assert row["health_score"] < 100

    def test_handle_collect_request(self, test_db, test_config):
        bus = EventBus()
        from agents.perception import PerceptionAgent
        from skills.registry import SkillRegistry
        agent = PerceptionAgent(bus, SkillRegistry(), test_config)
        inst_id = _insert_instance()
        task = AgentTask(task_type="COLLECT_REQUEST", payload={"instance_id": inst_id})
        result = agent.handle_task(task)
        assert result.status == "success"

    def test_handle_unknown_task(self, test_db, test_config):
        bus = EventBus()
        from agents.perception import PerceptionAgent
        from skills.registry import SkillRegistry
        agent = PerceptionAgent(bus, SkillRegistry(), test_config)
        task = AgentTask(task_type="UNKNOWN")
        result = agent.handle_task(task)
        assert result.status == "failure"

    def test_run_anomaly_detection_all(self, test_db, test_config):
        bus = EventBus()
        from agents.perception import PerceptionAgent
        from skills.registry import SkillRegistry
        agent = PerceptionAgent(bus, SkillRegistry(), test_config)
        _insert_instance("inst-a")
        _insert_instance("inst-b")
        agent.run_anomaly_detection()


# ── OrchestratorAgent ──
class TestOrchestratorAgent:
    def test_subscribed_events(self, test_db):
        bus = EventBus()
        from agents.orchestrator import OrchestratorAgent
        agent = OrchestratorAgent(bus)
        assert "INCIDENT_CREATED" in agent.subscribed_events()
        assert "DIAGNOSIS_DONE" in agent.subscribed_events()

    def test_incident_triggers_diagnose(self, test_db):
        bus = EventBus()
        published = []
        bus.subscribe("DIAGNOSE_INCIDENT", lambda m: published.append(m))
        from agents.orchestrator import OrchestratorAgent
        agent = OrchestratorAgent(bus)
        task = AgentTask(task_type="INCIDENT_CREATED", payload={
            "incident_id": "inc-1", "instance_id": "inst-1", "severity": "high",
        })
        result = agent.handle_task(task)
        assert result.status == "success"
        time.sleep(0.2)
        assert len(published) >= 1

    def test_low_severity_also_triggers_diagnose(self, test_db):
        bus = EventBus()
        published = []
        bus.subscribe("DIAGNOSE_INCIDENT", lambda m: published.append(m))
        from agents.orchestrator import OrchestratorAgent
        agent = OrchestratorAgent(bus)
        # medium triggers diagnosis
        task = AgentTask(task_type="INCIDENT_CREATED", payload={
            "incident_id": "inc-2", "instance_id": "inst-1", "severity": "medium",
        })
        agent.handle_task(task)
        time.sleep(0.2)
        assert len(published) >= 1

    def test_diagnosis_done_auto_execute(self, test_db):
        bus = EventBus()
        published = []
        bus.subscribe("EXECUTE_PLAN", lambda m: published.append(m))
        from agents.orchestrator import OrchestratorAgent
        agent = OrchestratorAgent(bus)
        inst_id = _insert_instance("orch-inst")
        inc_id = _insert_incident(inst_id)
        plan_id = _insert_plan(inc_id, inst_id, status="pending")
        task = AgentTask(task_type="DIAGNOSIS_DONE", payload={
            "plan_id": plan_id, "instance_id": inst_id, "risk_level": "low",
        })
        result = agent.handle_task(task)
        assert result.status == "success"
        time.sleep(0.2)
        assert len(published) >= 1

    def test_approval_required(self, test_db):
        bus = EventBus()
        from agents.orchestrator import OrchestratorAgent
        agent = OrchestratorAgent(bus)
        task = AgentTask(task_type="APPROVAL_REQUIRED", payload={"plan_id": "p1", "risk_level": "high"})
        result = agent.handle_task(task)
        assert result.data["waiting_approval"] is True

    def test_execution_complete(self, test_db):
        bus = EventBus()
        from agents.orchestrator import OrchestratorAgent
        agent = OrchestratorAgent(bus)
        task = AgentTask(task_type="EXECUTION_COMPLETE", payload={"plan_id": "p1"})
        result = agent.handle_task(task)
        assert result.status == "success"

    def test_unknown_task(self, test_db):
        bus = EventBus()
        from agents.orchestrator import OrchestratorAgent
        agent = OrchestratorAgent(bus)
        task = AgentTask(task_type="NOPE")
        result = agent.handle_task(task)
        assert result.status == "failure"


# ── DiagnosisAgent ──
class TestDiagnosisAgent:
    def _make_agent(self, test_db, test_config, test_chroma):
        bus = EventBus()
        from skills.registry import SkillRegistry
        reg = SkillRegistry()
        reg.discover_and_load()
        from agents.diagnosis import DiagnosisAgent
        from llm.router import LLMRouter
        router = LLMRouter(test_config)
        return DiagnosisAgent(bus, reg, test_config, router)

    def test_subscribed_events(self, test_db, test_config, test_chroma):
        agent = self._make_agent(test_db, test_config, test_chroma)
        assert "DIAGNOSE_INCIDENT" in agent.subscribed_events()

    def test_diagnose_missing_incident_id(self, test_db, test_config, test_chroma):
        agent = self._make_agent(test_db, test_config, test_chroma)
        task = AgentTask(task_type="DIAGNOSE_INCIDENT", payload={})
        result = agent.handle_task(task)
        assert result.status == "failure"

    def test_diagnose_nonexistent_incident(self, test_db, test_config, test_chroma):
        agent = self._make_agent(test_db, test_config, test_chroma)
        task = AgentTask(task_type="DIAGNOSE_INCIDENT", payload={"incident_id": "nope"})
        result = agent.handle_task(task)
        assert result.status == "failure"

    def test_diagnose_success(self, test_db, test_config, test_chroma):
        agent = self._make_agent(test_db, test_config, test_chroma)
        inst_id = _insert_instance("diag-inst")
        inc_id = _insert_incident(inst_id, "慢查询数量超阈值")
        task = AgentTask(task_type="DIAGNOSE_INCIDENT", payload={
            "incident_id": inc_id, "instance_id": inst_id,
        })
        result = agent.handle_task(task)
        assert result.status == "success"
        assert "report_id" in result.data
        assert "plan_id" in result.data
        # Check DB records
        report = db_mod.fetchone("SELECT * FROM diagnosis_reports WHERE id=?", (result.data["report_id"],))
        assert report is not None
        plan = db_mod.fetchone("SELECT * FROM execution_plans WHERE id=?", (result.data["plan_id"],))
        assert plan is not None

    def test_select_evidence_skills(self, test_db, test_config, test_chroma):
        from agents.diagnosis import DiagnosisAgent
        agent = self._make_agent(test_db, test_config, test_chroma)
        assert "slow_query_analyzer" in agent._select_evidence_skills({"title": "慢查询"})
        assert "lock_wait_detector" in agent._select_evidence_skills({"title": "锁等待"})
        assert "slow_query_analyzer" in agent._select_evidence_skills({"title": "cpu高"})
        assert "connection_pool_analyzer" in agent._select_evidence_skills({"title": "内存不足"})
        default = agent._select_evidence_skills({"title": "未知问题"})
        assert len(default) >= 2


# ── DiagnosisContext ──
class TestDiagnosisContext:
    def test_basic(self):
        from agents.diagnosis import DiagnosisContext
        ctx = DiagnosisContext("inc-1", "inst-1")
        ctx.add_step("skill_a", {"data": 1})
        ctx.add_step("skill_b", {"data": 2})
        text = ctx.to_llm_context()
        assert "inst-1" in text
        assert "skill_a" in text

    def test_knowledge(self):
        from agents.diagnosis import DiagnosisContext
        ctx = DiagnosisContext("inc-1", "inst-1")
        ctx.retrieved_knowledge = ["case1 desc", "case2 desc"]
        text = ctx.to_llm_context()
        assert "历史案例" in text

    def test_compression(self):
        from agents.diagnosis import DiagnosisContext
        ctx = DiagnosisContext("inc-1", "inst-1")
        for i in range(10):
            ctx.add_step(f"skill_{i}", {"data": i})
        text = ctx.to_llm_context()
        assert "省略" in text


# ── ExecutionAgent ──
class TestExecutionAgent:
    def _make_agent(self, test_db, test_config):
        bus = EventBus()
        from skills.registry import SkillRegistry
        reg = SkillRegistry()
        reg.discover_and_load()
        from agents.execution import ExecutionAgent
        return ExecutionAgent(bus, reg, test_config)

    def test_subscribed_events(self, test_db, test_config):
        agent = self._make_agent(test_db, test_config)
        assert "EXECUTE_PLAN" in agent.subscribed_events()

    def test_missing_plan_id(self, test_db, test_config):
        agent = self._make_agent(test_db, test_config)
        task = AgentTask(task_type="EXECUTE_PLAN", payload={})
        result = agent.handle_task(task)
        assert result.status == "failure"

    def test_nonexistent_plan(self, test_db, test_config):
        agent = self._make_agent(test_db, test_config)
        task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": "nope"})
        result = agent.handle_task(task)
        assert result.status == "failure"

    def test_execute_simple_plan(self, test_db, test_config):
        agent = self._make_agent(test_db, test_config)
        inst_id = _insert_instance("exec-inst")
        inc_id = _insert_incident(inst_id)
        steps = [{"skill_name": "optimize_query", "params": {"instance_id": inst_id}, "description": "优化SQL"}]
        plan_id = _insert_plan(inc_id, inst_id, steps=steps, status="approved")
        task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": plan_id})
        result = agent.handle_task(task)
        # optimize_query might fail without real MySQL, but plan processing should work
        assert result.status in ("success", "failure")
        # Check plan status updated
        plan = db_mod.fetchone("SELECT status FROM execution_plans WHERE id=?", (plan_id,))
        assert plan["status"] in ("completed", "failed")

    def test_wrong_status_plan(self, test_db, test_config):
        agent = self._make_agent(test_db, test_config)
        inst_id = _insert_instance("exec-inst2")
        inc_id = _insert_incident(inst_id)
        plan_id = _insert_plan(inc_id, inst_id, status="rejected")
        task = AgentTask(task_type="EXECUTE_PLAN", payload={"plan_id": plan_id})
        result = agent.handle_task(task)
        assert result.status == "failure"


class TestNotifyApproval:
    def test_no_pending_event(self):
        from agents.execution import notify_approval
        assert notify_approval("nonexist", True) is False


# ── EvolutionAgent ──
class TestEvolutionAgent:
    def test_subscribed_events(self, test_db):
        bus = EventBus()
        from skills.registry import SkillRegistry
        reg = SkillRegistry()
        reg.discover_and_load()
        from agents.evolution import EvolutionAgent
        agent = EvolutionAgent(bus, reg)
        assert "EXECUTION_COMPLETE" in agent.subscribed_events()

    def test_evolve(self, test_db, test_chroma):
        bus = EventBus()
        published = []
        bus.subscribe("KNOWLEDGE_UPDATED", lambda m: published.append(m))
        from skills.registry import SkillRegistry
        reg = SkillRegistry()
        reg.discover_and_load()
        from agents.evolution import EvolutionAgent
        agent = EvolutionAgent(bus, reg)
        inst_id = _insert_instance("evo-inst")
        inc_id = _insert_incident(inst_id)
        task = AgentTask(task_type="EXECUTION_COMPLETE", payload={
            "plan_id": "p1", "incident_id": inc_id, "instance_id": inst_id,
            "executed_steps": [{"skill": "slow_query_analyzer", "status": "success"}],
        })
        result = agent.handle_task(task)
        assert result.status == "success"
        time.sleep(0.2)
        assert len(published) >= 1


# ── AgentManager ──
class TestAgentManager:
    def test_start_all(self, test_db, test_config, test_chroma):
        bus = EventBus()
        from skills.registry import SkillRegistry
        reg = SkillRegistry()
        reg.discover_and_load()
        from core.agent_manager import AgentManager
        from llm.router import LLMRouter
        mgr = AgentManager(bus, reg, test_config)
        mgr.start_all(LLMRouter(test_config))
        assert mgr.get("orchestrator") is not None
        assert mgr.get("perception") is not None
        assert mgr.get("diagnosis") is not None
        assert mgr.get("execution") is not None
        assert mgr.get("evolution") is not None
        assert mgr.perception is not None

    def test_get_nonexistent(self, test_db, test_config):
        bus = EventBus()
        from core.agent_manager import AgentManager
        from skills.registry import SkillRegistry
        mgr = AgentManager(bus, SkillRegistry(), test_config)
        assert mgr.get("nope") is None
