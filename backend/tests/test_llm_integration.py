"""LLM 集成场景测试：超时/回退/上下文压缩/格式验证"""
import json
import pytest
from unittest.mock import MagicMock, patch

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from llm.client import MockLLMClient, OpenAIClient, OllamaClient
from llm.router import LLMRouter
from agents.diagnosis import DiagnosisContext


# ─────────────────────────────── MockLLMClient ───────────────────────────────


class TestMockLLMClient:

    def test_complete_returns_default_json(self):
        client = MockLLMClient()
        resp = client.complete([{"role": "user", "content": "test"}])
        parsed = json.loads(resp)
        assert "root_cause" in parsed
        assert "suggestions" in parsed
        assert "confidence" in parsed

    def test_complete_custom_response(self):
        custom = '{"root_cause":"自定义根因","suggestions":[],"confidence":0.95}'
        client = MockLLMClient(response=custom)
        resp = client.complete([])
        assert resp == custom

    def test_embed_returns_float_vectors(self):
        client = MockLLMClient()
        result = client.embed(["text1", "text2"])
        assert len(result) == 2
        assert all(isinstance(v, list) for v in result)
        assert all(isinstance(f, float) for f in result[0])

    def test_complete_ignores_kwargs(self):
        client = MockLLMClient()
        # 额外参数不应报错
        resp = client.complete(
            [{"role": "user", "content": "test"}],
            temperature=0.7,
            max_tokens=2048,
            response_format={"type": "json_object"},
        )
        assert resp is not None

    def test_embed_fixed_dimension(self):
        client = MockLLMClient()
        vectors = client.embed(["hello", "world", "test"])
        assert all(len(v) == 10 for v in vectors)


# ─────────────────────────────── LLMRouter ───────────────────────────────────


class TestLLMRouter:

    def test_router_fallback_to_mock_when_no_api_key(self, test_config):
        """无 API key 时 router 应返回 MockLLMClient"""
        router = LLMRouter(test_config)
        client = router.get_client("rca_reasoning")
        assert isinstance(client, MockLLMClient)

    def test_router_caches_client(self, test_config):
        """相同任务类型的客户端应被缓存"""
        router = LLMRouter(test_config)
        c1 = router.get_client("rca_reasoning")
        c2 = router.get_client("rca_reasoning")
        assert c1 is c2

    def test_router_complete_delegates_to_client(self, test_config):
        """LLMRouter.complete() 应正确代理给底层 client"""
        router = LLMRouter(test_config)
        messages = [{"role": "user", "content": "分析慢查询"}]
        resp = router.complete(messages, task_type="rca_reasoning")
        parsed = json.loads(resp)
        assert "root_cause" in parsed

    def test_router_unknown_task_type_uses_default(self, test_config):
        """未知任务类型时 router 应 fallback 到 report_generation 路由"""
        router = LLMRouter(test_config)
        client = router.get_client("nonexistent_task")
        assert client is not None  # 不应抛出异常

    def test_router_embed_delegates(self, test_config):
        router = LLMRouter(test_config)
        result = router.embed(["慢查询问题"], task_type="embedding")
        assert len(result) == 1
        assert isinstance(result[0], list)

    def test_router_ollama_provider(self, test_config):
        """offline_sensitive 任务路由到 Ollama provider"""
        test_config._data["llm"]["providers"]["ollama"] = {
            "base_url": "http://localhost:11434",
            "model": "qwen2.5-coder",
        }
        router = LLMRouter(test_config)
        client = router.get_client("offline_sensitive")
        assert isinstance(client, OllamaClient)


# ─────────────────────────────── OllamaClient ────────────────────────────────


class TestOllamaClient:

    def test_complete_calls_correct_endpoint(self):
        client = OllamaClient(base_url="http://localhost:11434", model="qwen2.5-coder")
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"message": {"content": "ollama 响应"}}
        mock_resp.raise_for_status = MagicMock()

        with patch.object(client._session, "post", return_value=mock_resp) as mock_post:
            result = client.complete([{"role": "user", "content": "test"}])
            mock_post.assert_called_once()
            call_kwargs = mock_post.call_args
            assert "/api/chat" in call_kwargs[0][0]
            assert result == "ollama 响应"

    def test_embed_calls_correct_endpoint(self):
        client = OllamaClient()
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"embedding": [0.1, 0.2, 0.3]}
        mock_resp.raise_for_status = MagicMock()

        with patch.object(client._session, "post", return_value=mock_resp):
            result = client.embed(["test text"])
            assert result == [[0.1, 0.2, 0.3]]

    def test_complete_timeout_raises(self):
        import requests
        client = OllamaClient()
        with patch.object(client._session, "post",
                          side_effect=requests.exceptions.Timeout("timeout")):
            with pytest.raises(requests.exceptions.Timeout):
                client.complete([{"role": "user", "content": "test"}])


# ─────────────────────────────── DiagnosisContext token budget ───────────────


class TestDiagnosisContextTokenBudget:

    def test_context_with_exactly_4_steps_no_compression(self):
        """4 步时不压缩"""
        ctx = DiagnosisContext("inc-1", "inst-1")
        for i in range(4):
            ctx.add_step(f"skill_{i}", {"result": f"data_{i}"})
        text = ctx.to_llm_context()
        assert "已省略" not in text
        for i in range(4):
            assert f"skill_{i}" in text

    def test_context_with_5_steps_compresses(self):
        """5 步时应压缩中间步骤"""
        ctx = DiagnosisContext("inc-1", "inst-1")
        for i in range(5):
            ctx.add_step(f"skill_{i}", {"result": f"data_{i}"})
        text = ctx.to_llm_context()
        assert "已省略" in text
        # 首尾各 2 步保留
        assert "skill_0" in text
        assert "skill_1" in text
        assert "skill_3" in text
        assert "skill_4" in text

    def test_knowledge_limited_to_3_items(self):
        """retrieved_knowledge 超过 3 条时只展示前 3 条"""
        ctx = DiagnosisContext("inc-1", "inst-1")
        ctx.retrieved_knowledge = [f"案例{i}" for i in range(6)]
        text = ctx.to_llm_context()
        assert "案例0" in text
        assert "案例2" in text
        assert "案例3" not in text

    def test_step_result_truncated_at_500_chars(self):
        """单步 result 超过 500 字符时应被截断"""
        ctx = DiagnosisContext("inc-1", "inst-1")
        long_data = {"key": "x" * 1000}
        ctx.add_step("slow_query_analyzer", long_data)
        text = ctx.to_llm_context()
        # 500 字符限制来自 json.dumps 后 [:500]
        line = [l for l in text.split("\n") if "slow_query_analyzer" in l][0]
        # 应不包含完整的 1000 个 x
        assert "x" * 600 not in line

    def test_context_structure(self):
        """context 格式包含必要头部"""
        ctx = DiagnosisContext("inc-test", "inst-test")
        text = ctx.to_llm_context()
        assert "实例ID: inst-test" in text
        assert "告警ID: inc-test" in text
        assert "诊断步骤" in text
