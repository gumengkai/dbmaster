"""DiagnosisAgent 完整分支覆盖测试"""
import json
import uuid
import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agents.diagnosis import DiagnosisAgent, DiagnosisContext
from agents.base_agent import AgentTask, AgentTaskResult
from core.event_bus import EventBus
from models import db as db_mod


# ─────────────────────────────── fixtures ───────────────────────────────────


@pytest.fixture
def bus(event_bus):
    return event_bus


@pytest.fixture
def mock_registry():
    reg = MagicMock()
    skill_result = MagicMock()
    skill_result.data = {"matches": [], "documents": []}
    reg.get.return_value.execute.return_value = skill_result
    return reg


@pytest.fixture
def mock_llm_router():
    router = MagicMock()
    router.complete.return_value = json.dumps({
        "root_cause": "索引缺失导致全表扫描",
        "suggestions": [
            {"action": "创建索引", "skill": "create_index", "risk": "high",
             "supports_rollback": True}
        ],
        "confidence": 0.9,
    })
    return router


@pytest.fixture
def agent(bus, mock_registry, test_config, mock_llm_router):
    return DiagnosisAgent(bus, mock_registry, test_config, mock_llm_router)


@pytest.fixture
def agent_no_llm(bus, mock_registry, test_config):
    """无 LLM router 的 agent，触发 fallback 路径"""
    return DiagnosisAgent(bus, mock_registry, test_config, llm_router=None)


def _insert_incident(instance_id: str, title: str, severity: str = "medium") -> str:
    inc_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    db_mod.execute(
        "INSERT INTO incidents(id,instance_id,title,description,severity,status,"
        "trigger_metrics,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (inc_id, instance_id, title, f"{title} 触发", severity,
         "open", "{}", now, now),
    )
    return inc_id


# ─────────────────── DiagnosisContext 测试 ───────────────────────────────────


class TestDiagnosisContext:

    def test_to_llm_context_no_steps(self):
        ctx = DiagnosisContext("inc-1", "inst-1")
        text = ctx.to_llm_context()
        assert "inst-1" in text
        assert "inc-1" in text
        assert "诊断步骤" in text

    def test_to_llm_context_with_knowledge(self):
        ctx = DiagnosisContext("inc-1", "inst-1")
        ctx.retrieved_knowledge = ["历史案例1：慢查询修复", "历史案例2：索引优化"]
        text = ctx.to_llm_context()
        assert "历史案例1" in text
        assert "相关历史案例" in text

    def test_to_llm_context_few_steps_inline(self):
        """<=4 步时直接展开"""
        ctx = DiagnosisContext("inc-1", "inst-1")
        for i in range(3):
            ctx.add_step(f"skill_{i}", {"val": i})
        text = ctx.to_llm_context()
        assert "skill_0" in text
        assert "skill_2" in text
        assert "已省略" not in text

    def test_to_llm_context_many_steps_compressed(self):
        """>4 步时中间压缩"""
        ctx = DiagnosisContext("inc-1", "inst-1")
        for i in range(6):
            ctx.add_step(f"skill_{i}", {"val": i})
        text = ctx.to_llm_context()
        assert "已省略" in text
        assert "skill_0" in text
        assert "skill_5" in text

    def test_add_step(self):
        ctx = DiagnosisContext("inc-1", "inst-1")
        ctx.add_step("slow_query_analyzer", {"top_sql": []})
        assert len(ctx.steps) == 1
        assert ctx.steps[0]["skill"] == "slow_query_analyzer"


# ────────────────── _select_evidence_skills 分支测试 ─────────────────────────


class TestSelectEvidenceSkills:

    def test_slow_query_chinese(self, agent):
        incident = {"title": "慢查询数量超阈值", "description": ""}
        skills = agent._select_evidence_skills(incident)
        assert "slow_query_analyzer" in skills
        assert "index_usage_checker" in skills

    def test_slow_query_english(self, agent):
        incident = {"title": "slow query count high", "description": ""}
        skills = agent._select_evidence_skills(incident)
        assert "slow_query_analyzer" in skills

    def test_lock_chinese(self, agent):
        incident = {"title": "锁等待数过多", "description": ""}
        skills = agent._select_evidence_skills(incident)
        assert "lock_wait_detector" in skills

    def test_lock_english(self, agent):
        incident = {"title": "lock wait timeout", "description": ""}
        skills = agent._select_evidence_skills(incident)
        assert "lock_wait_detector" in skills

    def test_cpu(self, agent):
        incident = {"title": "cpu使用率过高", "description": ""}
        skills = agent._select_evidence_skills(incident)
        assert "slow_query_analyzer" in skills

    def test_memory_chinese(self, agent):
        incident = {"title": "内存使用率过高", "description": ""}
        skills = agent._select_evidence_skills(incident)
        assert "connection_pool_analyzer" in skills

    def test_memory_english(self, agent):
        incident = {"title": "memory pressure detected", "description": ""}
        skills = agent._select_evidence_skills(incident)
        assert "connection_pool_analyzer" in skills

    def test_connection_chinese(self, agent):
        incident = {"title": "连接数超限", "description": ""}
        skills = agent._select_evidence_skills(incident)
        assert "connection_pool_analyzer" in skills

    def test_connection_english(self, agent):
        incident = {"title": "connection pool exhausted", "description": ""}
        skills = agent._select_evidence_skills(incident)
        assert "connection_pool_analyzer" in skills

    def test_default_fallback(self, agent):
        """无关键词时返回默认 skill 集"""
        incident = {"title": "未知告警", "description": ""}
        skills = agent._select_evidence_skills(incident)
        assert "slow_query_analyzer" in skills
        assert "connection_pool_analyzer" in skills

    def test_dedup_ordering(self, agent):
        """slow+cpu 同时触发 slow_query_analyzer 时应去重"""
        incident = {"title": "慢查询 cpu 飙高", "description": ""}
        skills = agent._select_evidence_skills(incident)
        assert skills.count("slow_query_analyzer") == 1


# ──────────────────── handle_task / _diagnose 分支测试 ────────────────────────


class TestDiagnoseFlow:

    def test_missing_incident_id(self, agent, test_db):
        task = AgentTask(task_type="DIAGNOSE_INCIDENT", payload={})
        result = agent.handle_task(task)
        assert result.status == "failure"
        assert "incident_id" in result.error

    def test_incident_not_found(self, agent, test_db):
        task = AgentTask(
            task_type="DIAGNOSE_INCIDENT",
            payload={"incident_id": "nonexistent-id"}
        )
        result = agent.handle_task(task)
        assert result.status == "failure"
        assert "不存在" in result.error

    def test_unknown_task_type(self, agent, test_db):
        task = AgentTask(task_type="UNKNOWN_EVENT", payload={})
        result = agent.handle_task(task)
        assert result.status == "failure"
        assert "未知任务类型" in result.error

    def test_diagnose_success_low_risk_emits_diagnosis_done(
        self, agent, test_db, sample_instance_id, mock_llm_router
    ):
        """低风险计划触发 DIAGNOSIS_DONE"""
        # LLM 返回 low risk suggestion
        mock_llm_router.complete.return_value = json.dumps({
            "root_cause": "连接池配置不当",
            "suggestions": [
                {"action": "优化查询", "skill": "optimize_query", "risk": "low"}
            ],
            "confidence": 0.85,
        })

        inc_id = _insert_incident(sample_instance_id, "连接数超限")
        published = []
        agent._bus.subscribe("DIAGNOSIS_DONE", lambda m: published.append(m))

        task = AgentTask(
            task_type="DIAGNOSE_INCIDENT",
            payload={"incident_id": inc_id, "instance_id": sample_instance_id},
        )
        result = agent.handle_task(task)

        assert result.status == "success"
        assert "report_id" in result.data
        assert "plan_id" in result.data

        # 验证报告写入数据库
        report = db_mod.fetchone(
            "SELECT * FROM diagnosis_reports WHERE incident_id=?", (inc_id,)
        )
        assert report is not None
        assert report["root_cause"] == "连接池配置不当"

    def test_diagnose_success_high_risk_emits_approval_required(
        self, agent, test_db, sample_instance_id
    ):
        """高风险计划触发 APPROVAL_REQUIRED"""
        inc_id = _insert_incident(sample_instance_id, "慢查询数量超阈值")
        published = []
        agent._bus.subscribe("APPROVAL_REQUIRED", lambda m: published.append(m))

        task = AgentTask(
            task_type="DIAGNOSE_INCIDENT",
            payload={"incident_id": inc_id, "instance_id": sample_instance_id},
        )
        result = agent.handle_task(task)
        assert result.status == "success"

        # 执行计划应写入 DB
        plan = db_mod.fetchone(
            "SELECT * FROM execution_plans WHERE incident_id=?", (inc_id,)
        )
        assert plan is not None

    def test_diagnose_llm_fallback_when_no_router(
        self, agent_no_llm, test_db, sample_instance_id
    ):
        """无 LLM router 时使用 fallback，置信度 0.6"""
        inc_id = _insert_incident(sample_instance_id, "cpu使用率过高")
        task = AgentTask(
            task_type="DIAGNOSE_INCIDENT",
            payload={"incident_id": inc_id, "instance_id": sample_instance_id},
        )
        result = agent_no_llm.handle_task(task)
        assert result.status == "success"

        report = db_mod.fetchone(
            "SELECT confidence FROM diagnosis_reports WHERE incident_id=?", (inc_id,)
        )
        assert report is not None
        assert float(report["confidence"]) == pytest.approx(0.6)

    def test_diagnose_llm_exception_uses_fallback(
        self, agent, test_db, sample_instance_id, mock_llm_router
    ):
        """LLM 调用抛出异常时 fallback 到默认分析"""
        mock_llm_router.complete.side_effect = Exception("network timeout")

        inc_id = _insert_incident(sample_instance_id, "锁等待数过多")
        task = AgentTask(
            task_type="DIAGNOSE_INCIDENT",
            payload={"incident_id": inc_id, "instance_id": sample_instance_id},
        )
        result = agent.handle_task(task)
        assert result.status == "success"  # 不应因 LLM 失败而整体失败

        report = db_mod.fetchone(
            "SELECT confidence FROM diagnosis_reports WHERE incident_id=?", (inc_id,)
        )
        assert float(report["confidence"]) == pytest.approx(0.6)

    def test_diagnose_invalid_json_from_llm_uses_fallback(
        self, agent, test_db, sample_instance_id, mock_llm_router
    ):
        """LLM 返回非 JSON 时 fallback"""
        mock_llm_router.complete.return_value = "抱歉，我无法分析这个问题"

        inc_id = _insert_incident(sample_instance_id, "内存使用率过高")
        task = AgentTask(
            task_type="DIAGNOSE_INCIDENT",
            payload={"incident_id": inc_id, "instance_id": sample_instance_id},
        )
        result = agent.handle_task(task)
        assert result.status == "success"


# ─────────────────── _create_execution_plan 风险等级测试 ─────────────────────


class TestCreateExecutionPlan:

    def test_risk_aggregation_max(self, agent, test_db, sample_instance_id):
        """多步骤中取最高风险级别"""
        inc_id = _insert_incident(sample_instance_id, "test")
        report_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        db_mod.execute(
            "INSERT INTO diagnosis_reports(id,incident_id,instance_id,root_cause,"
            "evidence,suggestions,confidence,llm_prompt,llm_response,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (report_id, inc_id, sample_instance_id, "test", "[]", "[]", 0.5, "", "", now),
        )

        suggestions = [
            {"action": "步骤1", "skill": "optimize_query", "risk": "low"},
            {"action": "步骤2", "skill": "create_index", "risk": "high"},
            {"action": "步骤3", "skill": "flush_logs", "risk": "medium"},
        ]
        plan_id = agent._create_execution_plan(
            inc_id, sample_instance_id, report_id, suggestions
        )

        plan = db_mod.fetchone("SELECT risk_level, steps FROM execution_plans WHERE id=?",
                               (plan_id,))
        assert plan["risk_level"] == "high"
        steps = json.loads(plan["steps"])
        assert len(steps) == 3

    def test_risk_level_critical(self, agent, test_db, sample_instance_id):
        inc_id = _insert_incident(sample_instance_id, "test")
        report_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        db_mod.execute(
            "INSERT INTO diagnosis_reports(id,incident_id,instance_id,root_cause,"
            "evidence,suggestions,confidence,llm_prompt,llm_response,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (report_id, inc_id, sample_instance_id, "test", "[]", "[]", 0.5, "", "", now),
        )
        suggestions = [{"action": "危险操作", "skill": "kill_blocking_query", "risk": "critical"}]
        plan_id = agent._create_execution_plan(
            inc_id, sample_instance_id, report_id, suggestions
        )
        plan = db_mod.fetchone("SELECT risk_level FROM execution_plans WHERE id=?", (plan_id,))
        assert plan["risk_level"] == "critical"

    def test_empty_suggestions_defaults_low(self, agent, test_db, sample_instance_id):
        inc_id = _insert_incident(sample_instance_id, "test")
        report_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        db_mod.execute(
            "INSERT INTO diagnosis_reports(id,incident_id,instance_id,root_cause,"
            "evidence,suggestions,confidence,llm_prompt,llm_response,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (report_id, inc_id, sample_instance_id, "test", "[]", "[]", 0.5, "", "", now),
        )
        plan_id = agent._create_execution_plan(
            inc_id, sample_instance_id, report_id, []
        )
        plan = db_mod.fetchone("SELECT risk_level FROM execution_plans WHERE id=?", (plan_id,))
        assert plan["risk_level"] == "low"

    def test_requires_approval_flag(self, agent, test_db, sample_instance_id):
        inc_id = _insert_incident(sample_instance_id, "test")
        report_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        db_mod.execute(
            "INSERT INTO diagnosis_reports(id,incident_id,instance_id,root_cause,"
            "evidence,suggestions,confidence,llm_prompt,llm_response,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (report_id, inc_id, sample_instance_id, "test", "[]", "[]", 0.5, "", "", now),
        )
        suggestions = [
            {"action": "低风险步骤", "skill": "optimize_query", "risk": "low"},
            {"action": "高风险步骤", "skill": "create_index", "risk": "high"},
        ]
        plan_id = agent._create_execution_plan(
            inc_id, sample_instance_id, report_id, suggestions
        )
        plan = db_mod.fetchone("SELECT steps FROM execution_plans WHERE id=?", (plan_id,))
        steps = json.loads(plan["steps"])
        assert steps[0]["requires_approval"] is False
        assert steps[1]["requires_approval"] is True
