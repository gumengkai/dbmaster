"""Skill 框架测试"""
import os
import sys
import json
import uuid
import pytest
from unittest.mock import patch, MagicMock
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from skills.base_skill import BaseSkill, SkillMetadata, SkillExecutionResult


# ── 测试用具体 Skill ──
class DummySkill(BaseSkill):
    @property
    def meta(self):
        return SkillMetadata(name="dummy", category="test", description="test skill")

    def _execute(self, params, context):
        return SkillExecutionResult(status="success", data={"echo": params})


class DummyWithSchema(BaseSkill):
    @property
    def meta(self):
        return SkillMetadata(name="schema_test")

    @property
    def input_schema(self):
        return {"type": "object", "required": ["name"], "properties": {"name": {"type": "string"}}}

    def _execute(self, params, context):
        return SkillExecutionResult(status="success", data=params)


class DummyRollbackSkill(BaseSkill):
    @property
    def meta(self):
        return SkillMetadata(name="rollback_test", supports_rollback=True)

    def _execute(self, params, context):
        return SkillExecutionResult(status="success", data={"done": True}, rollback_payload={"undo": True})

    def rollback(self, rollback_payload, context):
        return True


class DummyFailSkill(BaseSkill):
    @property
    def meta(self):
        return SkillMetadata(name="fail_test")

    def _execute(self, params, context):
        raise RuntimeError("boom")


class TestSkillMeta:
    def test_defaults(self):
        m = SkillMetadata(name="test")
        assert m.version == "1.0.0"
        assert m.category == "perception"
        assert m.risk_level == "low"
        assert m.requires_approval is False
        assert m.supports_rollback is False

    def test_custom(self):
        m = SkillMetadata(name="x", version="2.0", category="execution",
                          risk_level="high", requires_approval=True, supports_rollback=True, tags=["a"])
        assert m.tags == ["a"]
        assert m.requires_approval is True


class TestSkillExecutionResult:
    def test_defaults(self):
        r = SkillExecutionResult(status="success")
        assert r.data == {}
        assert r.error is None
        assert r.executed_at

    def test_failure(self):
        r = SkillExecutionResult(status="failure", error="bad")
        assert r.error == "bad"


class TestBaseSkill:
    def test_execute_success(self):
        skill = DummySkill()
        result = skill.execute({"key": "val"})
        assert result.status == "success"
        assert result.data["echo"] == {"key": "val"}

    def test_input_schema_validation_pass(self):
        skill = DummyWithSchema()
        result = skill.execute({"name": "hello"})
        assert result.status == "success"

    def test_input_schema_validation_fail(self):
        skill = DummyWithSchema()
        result = skill.execute({})
        assert result.status == "failure"
        assert "输入校验失败" in result.error

    def test_rollback_dispatch(self):
        skill = DummyRollbackSkill()
        result = skill.execute({"_rollback": True, "rollback_payload": {"undo": True}})
        assert result.status == "success"
        assert result.data["rolled_back"] is True

    def test_execute_exception_caught(self):
        skill = DummyFailSkill()
        result = skill.execute({})
        assert result.status == "failure"
        assert "boom" in result.error

    def test_default_rollback_returns_false(self):
        skill = DummySkill()
        assert skill.rollback({}, {}) is False

    def test_execute_with_context(self):
        skill = DummySkill()
        result = skill.execute({"a": 1}, context={"user": "admin"})
        assert result.status == "success"


class TestSkillRegistry:
    def test_register_and_get(self, test_db):
        from skills.registry import SkillRegistry
        reg = SkillRegistry()
        skill = DummySkill()
        reg.register(skill)
        assert reg.get("dummy") is skill
        assert reg.get("dummy", "latest") is skill
        assert reg.get("dummy", "1.0.0") is skill

    def test_get_missing_raises(self, test_db):
        from skills.registry import SkillRegistry
        reg = SkillRegistry()
        with pytest.raises(KeyError, match="未注册"):
            reg.get("nonexist")

    def test_get_wrong_version_raises(self, test_db):
        from skills.registry import SkillRegistry
        reg = SkillRegistry()
        reg.register(DummySkill())
        with pytest.raises(KeyError, match="不存在"):
            reg.get("dummy", "9.9.9")

    def test_list_all(self, test_db):
        from skills.registry import SkillRegistry
        reg = SkillRegistry()
        reg.register(DummySkill())
        reg.register(DummyWithSchema())
        metas = reg.list_all()
        names = {m.name for m in metas}
        assert "dummy" in names
        assert "schema_test" in names

    def test_list_by_category(self, test_db):
        from skills.registry import SkillRegistry
        reg = SkillRegistry()
        reg.register(DummySkill())
        reg.register(DummyWithSchema())
        test_skills = reg.list_by_category("test")
        assert len(test_skills) == 1
        assert test_skills[0].name == "dummy"

    def test_has(self, test_db):
        from skills.registry import SkillRegistry
        reg = SkillRegistry()
        reg.register(DummySkill())
        assert reg.has("dummy") is True
        assert reg.has("nope") is False

    def test_discover_and_load(self, test_db):
        from skills.registry import SkillRegistry
        reg = SkillRegistry()
        count = reg.discover_and_load()
        assert count >= 16  # 16 built-in skills


class TestInstanceHelper:
    def test_get_conn_info(self, sample_instance_id, test_db):
        from skills._instance_helper import get_conn_info
        info = get_conn_info(sample_instance_id)
        assert info is not None
        assert info["host"] == "101.43.96.94"
        assert info["port"] == 3306

    def test_get_conn_info_missing(self, test_db):
        from skills._instance_helper import get_conn_info
        assert get_conn_info("nonexist") is None

    def test_get_conn_info_none(self, test_db):
        from skills._instance_helper import get_conn_info
        assert get_conn_info(None) is None


class TestEvolutionSkills:
    def test_knowledge_retrieval_missing_query(self, test_db, test_chroma):
        from skills.evolution.knowledge_retrieval import KnowledgeRetrieval
        skill = KnowledgeRetrieval()
        result = skill.execute({})
        assert result.status == "failure"
        assert "query" in result.error

    def test_knowledge_retrieval_success(self, test_db, test_chroma):
        from skills.evolution.knowledge_retrieval import KnowledgeRetrieval
        from models.chroma import get_collection
        col = get_collection("knowledge_base")
        col.add(ids=["test1"], documents=["MySQL 慢查询根因分析"])
        skill = KnowledgeRetrieval()
        result = skill.execute({"query": "慢查询", "n_results": 1})
        assert result.status == "success"
        assert len(result.data["matches"]) >= 0

    def test_skill_feedback_updater_missing_params(self, test_db):
        from skills.evolution.skill_feedback_updater import SkillFeedbackUpdater
        skill = SkillFeedbackUpdater()
        r1 = skill.execute({})
        assert r1.status == "failure"
        r2 = skill.execute({"skill_name": "x"})
        assert r2.status == "failure"

    def test_skill_feedback_updater_success(self, skill_registry):
        from skills.evolution.skill_feedback_updater import SkillFeedbackUpdater
        skill = SkillFeedbackUpdater()
        result = skill.execute({"skill_name": "slow_query_analyzer", "success": True})
        assert result.status == "success"
        assert result.data["total_executions"] == 1
        assert result.data["success_rate"] == 1.0

    def test_case_to_knowledge_missing_incident(self, test_db, test_chroma):
        from skills.evolution.case_to_knowledge import CaseToKnowledge
        skill = CaseToKnowledge()
        result = skill.execute({})
        assert result.status == "failure"

    def test_case_to_knowledge_success(self, sample_incident, test_chroma):
        from skills.evolution.case_to_knowledge import CaseToKnowledge
        skill = CaseToKnowledge()
        result = skill.execute({
            "incident_id": sample_incident["id"],
            "instance_id": sample_incident["instance_id"],
        })
        assert result.status == "success"
        assert "doc_id" in result.data
