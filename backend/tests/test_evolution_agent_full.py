"""EvolutionAgent 完整流程测试"""
import json
import uuid
import pytest
from unittest.mock import MagicMock, call
from datetime import datetime, timezone

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agents.evolution import EvolutionAgent
from agents.base_agent import AgentTask, AgentTaskResult
from core.event_bus import EventBus, AgentMessage
from models import db as db_mod


# ─────────────────────────────── fixtures ───────────────────────────────────


@pytest.fixture
def mock_registry():
    reg = MagicMock()
    success_result = MagicMock()
    success_result.status = "success"
    success_result.data = {"doc_id": "case_abc123", "skill_name": "test_skill"}
    reg.get.return_value.execute.return_value = success_result
    return reg


@pytest.fixture
def agent(event_bus, mock_registry):
    return EvolutionAgent(event_bus, mock_registry)


def _build_task(incident_id, instance_id, plan_id, executed_steps=None):
    return AgentTask(
        task_type="EXECUTION_COMPLETE",
        payload={
            "incident_id": incident_id,
            "instance_id": instance_id,
            "plan_id": plan_id,
            "executed_steps": executed_steps or [],
        },
    )


# ──────────────────────── subscribed_events ──────────────────────────────────


def test_subscribed_events(agent):
    assert "EXECUTION_COMPLETE" in agent.subscribed_events()


def test_unknown_task_returns_failure(agent):
    task = AgentTask(task_type="UNKNOWN_EVENT", payload={})
    result = agent.handle_task(task)
    assert result.status == "failure"
    assert "未知任务类型" in result.error


# ──────────────────────── 正常完整流程 ───────────────────────────────────────


def test_evolve_calls_case_to_knowledge(agent, mock_registry):
    inc_id = str(uuid.uuid4())
    inst_id = str(uuid.uuid4())
    plan_id = str(uuid.uuid4())

    task = _build_task(inc_id, inst_id, plan_id)
    result = agent.handle_task(task)

    assert result.status == "success"

    # case_to_knowledge 应被调用一次
    calls = [c for c in mock_registry.get.call_args_list
             if c[0][0] == "case_to_knowledge"]
    assert len(calls) == 1


def test_evolve_calls_skill_feedback_updater_for_each_step(agent, mock_registry):
    inc_id = str(uuid.uuid4())
    executed_steps = [
        {"skill": "slow_query_analyzer", "status": "success"},
        {"skill": "create_index", "status": "success"},
        {"skill": "optimize_query", "status": "failure"},
    ]

    task = _build_task(inc_id, str(uuid.uuid4()), str(uuid.uuid4()), executed_steps)
    result = agent.handle_task(task)

    assert result.status == "success"
    assert result.data["skills_updated"] == 3

    # skill_feedback_updater 应被调用 3 次
    updater_calls = [c for c in mock_registry.get.call_args_list
                     if c[0][0] == "skill_feedback_updater"]
    assert len(updater_calls) == 3


def test_evolve_publishes_knowledge_updated(agent, event_bus):
    inc_id = str(uuid.uuid4())
    inst_id = str(uuid.uuid4())
    plan_id = str(uuid.uuid4())

    received = []
    event_bus.subscribe("KNOWLEDGE_UPDATED", lambda m: received.append(m))

    task = _build_task(inc_id, inst_id, plan_id)
    agent.handle_task(task)

    import time
    time.sleep(0.05)  # wait for async handler

    assert len(received) == 1
    assert received[0].payload["incident_id"] == inc_id
    assert received[0].payload["plan_id"] == plan_id


def test_evolve_no_executed_steps(agent, mock_registry):
    """executed_steps 为空时，不调用 skill_feedback_updater"""
    inc_id = str(uuid.uuid4())
    task = _build_task(inc_id, str(uuid.uuid4()), str(uuid.uuid4()), [])
    result = agent.handle_task(task)

    assert result.status == "success"
    assert result.data["skills_updated"] == 0

    updater_calls = [c for c in mock_registry.get.call_args_list
                     if c[0][0] == "skill_feedback_updater"]
    assert len(updater_calls) == 0


def test_evolve_no_incident_id_skips_case_to_knowledge(agent, mock_registry):
    """无 incident_id 时跳过 case_to_knowledge 但不报错"""
    task = AgentTask(
        task_type="EXECUTION_COMPLETE",
        payload={
            "incident_id": None,
            "instance_id": str(uuid.uuid4()),
            "plan_id": str(uuid.uuid4()),
            "executed_steps": [],
        },
    )
    result = agent.handle_task(task)
    assert result.status == "success"

    case_calls = [c for c in mock_registry.get.call_args_list
                  if c[0][0] == "case_to_knowledge"]
    assert len(case_calls) == 0


# ──────────────────────── 异常容错测试 ───────────────────────────────────────


def test_evolve_continues_when_case_to_knowledge_fails(agent, mock_registry):
    """case_to_knowledge 失败时，仍继续处理 skill feedback"""
    mock_registry.get.side_effect = lambda name: (
        _raise_skill() if name == "case_to_knowledge" else _ok_skill()
    )

    executed_steps = [{"skill": "slow_query_analyzer", "status": "success"}]
    task = _build_task(str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4()),
                       executed_steps)
    result = agent.handle_task(task)
    assert result.status == "success"


def test_evolve_continues_when_feedback_updater_fails(agent, mock_registry):
    """skill_feedback_updater 失败时不中断整体流程"""
    call_count = {"n": 0}

    def smart_get(name):
        if name == "skill_feedback_updater":
            call_count["n"] += 1
            return _raise_skill()
        return _ok_skill()

    mock_registry.get.side_effect = smart_get

    executed_steps = [
        {"skill": "slow_query_analyzer", "status": "success"},
        {"skill": "create_index", "status": "failure"},
    ]
    task = _build_task(str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4()),
                       executed_steps)
    result = agent.handle_task(task)
    assert result.status == "success"


def test_evolve_step_without_skill_key_ignored(agent, mock_registry):
    """executed_steps 中缺少 skill 键时不调用 skill_feedback_updater"""
    executed_steps = [
        {"status": "success"},  # 没有 skill 字段
        {"skill": "", "status": "success"},  # 空 skill 名
    ]
    task = _build_task(str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4()),
                       executed_steps)
    result = agent.handle_task(task)
    assert result.status == "success"

    updater_calls = [c for c in mock_registry.get.call_args_list
                     if c[0][0] == "skill_feedback_updater"]
    assert len(updater_calls) == 0


# ──────────────────────── 辅助函数 ───────────────────────────────────────────


def _raise_skill():
    m = MagicMock()
    m.execute.side_effect = Exception("skill error")
    return m


def _ok_skill():
    m = MagicMock()
    result = MagicMock()
    result.status = "success"
    result.data = {}
    m.execute.return_value = result
    return m
