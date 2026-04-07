"""LLM 模块测试"""
import os
import sys
import pytest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from llm.client import MockLLMClient, LLMClient
from llm.router import LLMRouter


class TestMockLLMClient:
    def test_complete(self):
        client = MockLLMClient()
        resp = client.complete([{"role": "user", "content": "hello"}])
        assert "root_cause" in resp

    def test_custom_response(self):
        client = MockLLMClient(response="custom reply")
        assert client.complete([]) == "custom reply"

    def test_embed(self):
        client = MockLLMClient()
        embeddings = client.embed(["text1", "text2"])
        assert len(embeddings) == 2
        assert len(embeddings[0]) == 10


class TestLLMRouter:
    def test_get_client_returns_mock_when_no_api_key(self, test_config):
        router = LLMRouter(test_config)
        client = router.get_client("rca_reasoning")
        assert isinstance(client, MockLLMClient)

    def test_get_client_caches(self, test_config):
        router = LLMRouter(test_config)
        c1 = router.get_client("rca_reasoning")
        c2 = router.get_client("rca_reasoning")
        assert c1 is c2

    def test_complete(self, test_config):
        router = LLMRouter(test_config)
        resp = router.complete([{"role": "user", "content": "test"}])
        assert isinstance(resp, str)

    def test_embed(self, test_config):
        router = LLMRouter(test_config)
        result = router.embed(["hello"])
        assert len(result) == 1

    def test_unknown_task_falls_back(self, test_config):
        router = LLMRouter(test_config)
        client = router.get_client("unknown_task")
        assert isinstance(client, MockLLMClient)

    def test_ollama_provider(self, test_config):
        router = LLMRouter(test_config)
        client = router.get_client("offline_sensitive")
        # Will be OllamaClient (but won't connect)
        assert client is not None


class TestPrompts:
    def test_render_rca_analysis(self):
        from llm.prompts import render_template
        result = render_template("rca_analysis.j2", {
            "incident_title": "CPU过高",
            "incident_description": "CPU 95%",
            "context": "test context",
        })
        assert "CPU过高" in result

    def test_render_execution_plan(self):
        from llm.prompts import render_template
        result = render_template("execution_plan.j2", {
            "incident_title": "慢查询",
            "root_cause": "缺失索引",
            "suggestions": [{"action": "创建索引"}],
        })
        assert "慢查询" in result

    def test_render_health_report(self):
        from llm.prompts import render_template
        result = render_template("health_report.j2", {
            "instance_name": "prod-db",
            "health_score": 85,
            "metrics_summary": "CPU 50%, MEM 60%",
            "incidents_summary": "无异常",
        })
        assert "prod-db" in result

    def test_render_query_optimizer(self):
        from llm.prompts import render_template
        result = render_template("query_optimizer.j2", {
            "sql": "SELECT * FROM users",
            "explain_result": "full table scan",
            "table_info": "users: id, name",
        })
        assert "SELECT" in result
