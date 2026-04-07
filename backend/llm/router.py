"""LLMRouter — 根据任务类型路由到不同 LLM 提供方，支持 fallback 容错"""
from __future__ import annotations
import logging
from config import Config
from llm.client import LLMClient, OpenAIClient, OllamaClient, MockLLMClient

logger = logging.getLogger(__name__)

# 任务类型到 model_key 的映射（provider 在运行时从 default_provider 获取）
_TASK_MODEL_KEY = {
    "rca_reasoning": "rca_model",
    "report_generation": "report_model",
    "embedding": "embedding_model",
    "offline_sensitive": "model",
}

# 触发 fallback 的异常关键词（限流、配额耗尽、服务不可用、模型配置不兼容等）
_FALLBACK_ERRORS = (
    "429",
    "rate_limit",
    "rate limit",
    "rpd_limit",
    "quota",
    "insufficient_quota",
    "overloaded",
    "service unavailable",
    "503",
    "502",
    "timeout",
    "connection error",
    "only support stream",    # 模型要求 stream 模式但未启用（如 glm-4.5）
    "stream mode",            # 同上，不同错误文案
)


def _is_fallback_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(kw in msg for kw in _FALLBACK_ERRORS)


def _is_empty_response(text: str) -> bool:
    return not text or not text.strip()


class LLMRouter:
    """根据任务类型选择合适的 LLM 客户端，失败时自动 fallback 到其他 provider"""

    def __init__(self, config: Config):
        self._config = config
        self._clients: dict[str, LLMClient] = {}

    def _fallback_providers(self, primary: str) -> list[str]:
        """返回除 primary 之外、已配置了 api_key 的 provider 列表"""
        all_providers = ["openai", "qwen", "poixe", "zhipu", "ollama"]
        result = []
        for p in all_providers:
            if p == primary:
                continue
            cfg = self._config.llm_provider_config(p)
            if not cfg:
                continue
            # openai 特殊：api_key 可能在全局配置
            if p == "openai":
                has_key = bool(self._config.openai_api_key or cfg.get("api_key"))
            elif p == "ollama":
                has_key = True  # 本地服务无需 api_key
            else:
                has_key = bool(cfg.get("api_key"))
            if has_key:
                result.append(p)
        return result

    def get_client(self, task_type: str = "report_generation", provider: str | None = None) -> LLMClient:
        model_key = _TASK_MODEL_KEY.get(task_type, _TASK_MODEL_KEY["report_generation"])
        # offline_sensitive 始终用 ollama，其余用指定 provider 或 default_provider
        if task_type == "offline_sensitive":
            resolved_provider = "ollama"
        else:
            resolved_provider = provider or self._config.llm_default_provider

        cache_key = f"{resolved_provider}:{model_key}"
        if cache_key in self._clients:
            return self._clients[cache_key]

        client = self._create_client(resolved_provider, model_key)
        self._clients[cache_key] = client
        return client

    def _create_client(self, provider: str, model_key: str) -> LLMClient:
        prov_config = self._config.llm_provider_config(provider)

        if provider in ("openai", "qwen", "poixe", "zhipu"):
            if provider == "openai":
                api_key = self._config.openai_api_key or prov_config.get("api_key", "")
                base_url = self._config.openai_base_url or prov_config.get("base_url", "")
            else:
                api_key = prov_config.get("api_key", "")
                base_url = prov_config.get("base_url", "")
            # 优先取 rca_model/report_model 等具名 key，没有则降级用通用 model 字段
            model = prov_config.get(model_key) or prov_config.get("model", "gpt-3.5-turbo")
            embedding_model = prov_config.get("embedding_model") or prov_config.get("model", "text-embedding-3-small")
            if not api_key:
                return MockLLMClient()
            # poixe / 配置了 force_stream: true 的 provider（如 glm-4.5）只支持 stream 模式
            force_stream = provider == "poixe" or bool(prov_config.get("force_stream", False))
            return OpenAIClient(api_key, base_url, model, embedding_model, force_stream)

        if provider == "ollama":
            base_url = prov_config.get("base_url", "http://localhost:11434")
            model = prov_config.get(model_key) or prov_config.get("model", "qwen2.5-coder")
            return OllamaClient(base_url, model)

        return MockLLMClient()

    def complete(self, messages: list[dict], task_type: str = "rca_reasoning",
                 temperature: float = 0.3, max_tokens: int = 4096,
                 response_format: dict | None = None) -> str:
        """统一入口：根据任务类型选择客户端并调用，失败时自动 fallback"""
        primary = "ollama" if task_type == "offline_sensitive" else self._config.llm_default_provider
        providers_to_try = [primary] + self._fallback_providers(primary)

        last_exc: Exception | None = None
        for provider in providers_to_try:
            try:
                client = self.get_client(task_type, provider=provider)
                result = client.complete(messages, temperature, max_tokens, response_format)
                if _is_empty_response(result):
                    logger.warning("[LLMRouter] provider=%s 返回空响应，尝试下一个", provider)
                    last_exc = ValueError("empty response")
                    continue
                if provider != primary:
                    logger.info("[LLMRouter] fallback 成功: %s → %s (task=%s)", primary, provider, task_type)
                return result
            except Exception as exc:
                if _is_fallback_error(exc):
                    logger.warning("[LLMRouter] provider=%s 触发 fallback: %s", provider, exc)
                    last_exc = exc
                    continue
                # 非限流类异常直接抛出，不做 fallback
                raise

        # 所有 provider 均失败
        logger.error("[LLMRouter] 所有 provider 均失败 (task=%s), providers=%s", task_type, providers_to_try)
        raise RuntimeError(
            f"所有 LLM provider 均不可用 (task={task_type}): {last_exc}"
        )

    def embed(self, texts: list[str], task_type: str = "embedding") -> list[list[float]]:
        client = self.get_client(task_type)
        return client.embed(texts)
