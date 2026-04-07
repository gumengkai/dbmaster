"""端到端集成测试：慢 SQL 完整流程（CLAUDE.md 描述的 13 步链路）

流程：
  metrics POST → PerceptionAgent 异常检测 → INCIDENT_CREATED
  → OrchestratorAgent 路由 → DIAGNOSE_INCIDENT
  → DiagnosisAgent RCA → APPROVAL_REQUIRED / DIAGNOSIS_DONE
  → ExecutionAgent 执行 → EXECUTION_COMPLETE
  → EvolutionAgent 知识入库 → KNOWLEDGE_UPDATED
"""
import json
import time
import uuid
import threading
import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.event_bus import EventBus, AgentMessage
from agents.perception import PerceptionAgent
from agents.diagnosis import DiagnosisAgent
from agents.evolution import EvolutionAgent
from agents.base_agent import AgentTask
from models import db as db_mod


# ─────────────────────────────── fixtures ───────────────────────────────────


@pytest.fixture
def mock_skill_registry():
    """返回一个能模拟所有 skill 调用的注册表"""
    reg = MagicMock()

    def get_skill(name):
        skill = MagicMock()
        result = MagicMock()
        result.status = "success"

        if name == "slow_query_analyzer":
            result.data = {
                "top_queries": [{"sql": "SELECT * FROM orders", "avg_time": 3.5}]
            }
        elif name == "knowledge_retrieval":
            result.data = {"matches": [], "documents": []}
        elif name == "case_to_knowledge":
            result.data = {"doc_id": f"case_{uuid.uuid4().hex[:8]}"}
        elif name == "skill_feedback_updater":
            result.data = {"skill_name": name, "success_rate": 0.8}
        else:
            result.data = {}

        skill.execute.return_value = result
        return skill

    reg.get.side_effect = get_skill
    return reg


@pytest.fixture
def mock_llm_router():
    router = MagicMock()
    router.complete.return_value = json.dumps({
        "root_cause": "缺少适当索引，导致全表扫描",
        "suggestions": [
            {"action": "优化查询", "skill": "optimize_query", "risk": "low"},
        ],
        "confidence": 0.88,
    })
    return router


@pytest.fixture
def bus():
    return EventBus()


@pytest.fixture
def perception_agent(bus, mock_skill_registry, test_config):
    return PerceptionAgent(bus, mock_skill_registry, test_config)


@pytest.fixture
def diagnosis_agent(bus, mock_skill_registry, test_config, mock_llm_router):
    return DiagnosisAgent(bus, mock_skill_registry, test_config, mock_llm_router)


@pytest.fixture
def evolution_agent(bus, mock_skill_registry):
    return EvolutionAgent(bus, mock_skill_registry)


# ─────────────────────────────── 工具函数 ───────────────────────────────────


def _insert_metric(instance_id: str, metric_type: str, value: float):
    now = datetime.now(timezone.utc).isoformat()
    db_mod.execute(
        "INSERT INTO metrics(id,instance_id,metric_type,metric_value,extra_data,collected_at) "
        "VALUES(?,?,?,?,?,?)",
        (str(uuid.uuid4()), instance_id, metric_type, value, "{}", now),
    )


def _wait_for(condition_fn, timeout=2.0, interval=0.05) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if condition_fn():
            return True
        time.sleep(interval)
    return False


# ─────────────────────────────── E2E 测试 ───────────────────────────────────


class TestPerceptionToIncident:
    """Step 1-4: 指标上报 → 异常检测 → INCIDENT_CREATED"""

    def test_slow_query_threshold_triggers_incident(
        self, test_db, test_chroma, bus, perception_agent, sample_instance_id
    ):
        # 写入超阈值的慢查询指标
        _insert_metric(sample_instance_id, "slow_queries", 25)  # threshold = 10

        received = []
        bus.subscribe("INCIDENT_CREATED", lambda m: received.append(m))

        perception_agent.run_detection_for_instance(sample_instance_id)

        assert _wait_for(lambda: len(received) > 0)
        msg = received[0]
        assert msg.payload["instance_id"] == sample_instance_id
        assert "severity" in msg.payload

    def test_cpu_threshold_triggers_incident(
        self, test_db, test_chroma, bus, perception_agent, sample_instance_id
    ):
        _insert_metric(sample_instance_id, "cpu_pct", 95)  # threshold = 80

        received = []
        bus.subscribe("INCIDENT_CREATED", lambda m: received.append(m))

        perception_agent.run_detection_for_instance(sample_instance_id)
        assert _wait_for(lambda: len(received) > 0)

    def test_below_threshold_no_incident(
        self, test_db, test_chroma, bus, perception_agent, sample_instance_id
    ):
        _insert_metric(sample_instance_id, "slow_queries", 5)  # below threshold 10

        received = []
        bus.subscribe("INCIDENT_CREATED", lambda m: received.append(m))

        perception_agent.run_detection_for_instance(sample_instance_id)
        time.sleep(0.1)
        assert len(received) == 0

    def test_health_updated_event_published(
        self, test_db, test_chroma, bus, perception_agent, sample_instance_id
    ):
        health_events = []
        bus.subscribe("HEALTH_UPDATED", lambda m: health_events.append(m))

        perception_agent.run_detection_for_instance(sample_instance_id)
        assert _wait_for(lambda: len(health_events) > 0)
        assert health_events[0].payload["instance_id"] == sample_instance_id

    def test_duplicate_incident_not_created(
        self, test_db, test_chroma, bus, perception_agent, sample_instance_id
    ):
        """同一告警不重复创建"""
        _insert_metric(sample_instance_id, "slow_queries", 30)

        received = []
        bus.subscribe("INCIDENT_CREATED", lambda m: received.append(m))

        # 两次检测
        perception_agent.run_detection_for_instance(sample_instance_id)
        perception_agent.run_detection_for_instance(sample_instance_id)

        time.sleep(0.2)
        # 应只有 1 个告警（重复检测去重）
        slow_incidents = db_mod.fetchall(
            "SELECT id FROM incidents WHERE instance_id=? AND title=?",
            (sample_instance_id, "慢查询数量超阈值"),
        )
        assert len(slow_incidents) == 1


class TestDiagnosisFlow:
    """Step 5-8: OrchestratorAgent → DiagnosisAgent RCA"""

    def test_diagnosis_triggered_by_incident(
        self, test_db, test_chroma, bus, diagnosis_agent, sample_incident
    ):
        """收到 DIAGNOSE_INCIDENT 事件后生成诊断报告"""
        inc_id = sample_incident["id"]

        result = diagnosis_agent.handle_task(AgentTask(
            task_type="DIAGNOSE_INCIDENT",
            payload={"incident_id": inc_id, "instance_id": sample_incident["instance_id"]},
        ))

        assert result.status == "success"
        report = db_mod.fetchone(
            "SELECT * FROM diagnosis_reports WHERE incident_id=?", (inc_id,)
        )
        assert report is not None
        assert report["confidence"] > 0

    def test_low_risk_plan_emits_diagnosis_done(
        self, test_db, test_chroma, bus, diagnosis_agent, sample_instance_id, mock_llm_router
    ):
        mock_llm_router.complete.return_value = json.dumps({
            "root_cause": "连接池配置不足",
            "suggestions": [{"action": "查询优化", "skill": "optimize_query", "risk": "low"}],
            "confidence": 0.9,
        })

        now = datetime.now(timezone.utc).isoformat()
        inc_id = str(uuid.uuid4())
        db_mod.execute(
            "INSERT INTO incidents(id,instance_id,title,description,severity,status,"
            "trigger_metrics,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (inc_id, sample_instance_id, "连接数超限", "desc", "medium",
             "open", "{}", now, now),
        )

        done_events = []
        bus.subscribe("DIAGNOSIS_DONE", lambda m: done_events.append(m))

        diagnosis_agent.handle_task(AgentTask(
            task_type="DIAGNOSE_INCIDENT",
            payload={"incident_id": inc_id},
        ))

        assert _wait_for(lambda: len(done_events) > 0)
        assert done_events[0].payload["incident_id"] == inc_id


class TestEvolutionFlow:
    """Step 11-13: EXECUTION_COMPLETE → 知识入库 → KNOWLEDGE_UPDATED"""

    def test_evolution_stores_knowledge_and_publishes_event(
        self, test_db, test_chroma, bus, evolution_agent, sample_incident, mock_skill_registry
    ):
        inc_id = sample_incident["id"]
        inst_id = sample_incident["instance_id"]
        plan_id = str(uuid.uuid4())

        updated = []
        bus.subscribe("KNOWLEDGE_UPDATED", lambda m: updated.append(m))

        task = AgentTask(
            task_type="EXECUTION_COMPLETE",
            payload={
                "incident_id": inc_id,
                "instance_id": inst_id,
                "plan_id": plan_id,
                "executed_steps": [
                    {"skill": "slow_query_analyzer", "status": "success"},
                    {"skill": "create_index", "status": "success"},
                ],
            },
        )
        result = evolution_agent.handle_task(task)
        assert result.status == "success"

        assert _wait_for(lambda: len(updated) > 0)
        assert updated[0].payload["incident_id"] == inc_id

    def test_evolution_result_contains_skills_updated_count(
        self, test_db, test_chroma, bus, evolution_agent, sample_incident
    ):
        task = AgentTask(
            task_type="EXECUTION_COMPLETE",
            payload={
                "incident_id": sample_incident["id"],
                "instance_id": sample_incident["instance_id"],
                "plan_id": str(uuid.uuid4()),
                "executed_steps": [
                    {"skill": "skill_a", "status": "success"},
                    {"skill": "skill_b", "status": "failure"},
                    {"skill": "skill_c", "status": "success"},
                ],
            },
        )
        result = evolution_agent.handle_task(task)
        assert result.data["skills_updated"] == 3


class TestFullSlowQueryChain:
    """完整慢 SQL 链路：感知 → 诊断 → 进化"""

    def test_perception_to_evolution_chain(
        self, test_db, test_chroma, bus,
        perception_agent, diagnosis_agent, evolution_agent,
        sample_instance_id
    ):
        """验证三段 agent 能通过 EventBus 串联工作"""
        _insert_metric(sample_instance_id, "slow_queries", 50)

        knowledge_updated = threading.Event()
        bus.subscribe("KNOWLEDGE_UPDATED",
                      lambda m: knowledge_updated.set())

        # Step 1: PerceptionAgent 检测 → 创建 incident
        triggered = perception_agent.run_detection_for_instance(sample_instance_id)
        assert len(triggered) > 0
        inc = triggered[0]

        # Step 2: DiagnosisAgent 诊断
        diagnosis_result = diagnosis_agent.handle_task(AgentTask(
            task_type="DIAGNOSE_INCIDENT",
            payload={"incident_id": inc["id"], "instance_id": sample_instance_id},
        ))
        assert diagnosis_result.status == "success"

        # Step 3: EvolutionAgent 进化
        plan = db_mod.fetchone(
            "SELECT id FROM execution_plans WHERE incident_id=?", (inc["id"],)
        )
        assert plan is not None

        evolution_result = evolution_agent.handle_task(AgentTask(
            task_type="EXECUTION_COMPLETE",
            payload={
                "incident_id": inc["id"],
                "instance_id": sample_instance_id,
                "plan_id": plan["id"],
                "executed_steps": [{"skill": "optimize_query", "status": "success"}],
            },
        ))
        assert evolution_result.status == "success"

        # 验证 KNOWLEDGE_UPDATED 事件发出
        assert knowledge_updated.wait(timeout=2.0)
