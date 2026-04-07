"""LLMClient ABC + OpenAI/Ollama 实现"""
import re
from abc import ABC, abstractmethod


def _extract_json(text: str) -> str:
    """从可能包含 Markdown 代码块的文本中提取 JSON 字符串。
    处理 qwq 等模型返回 ```json ... ``` 包裹的情况。
    """
    if not text:
        return text
    # 匹配 ```json ... ``` 或 ``` ... ```
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.DOTALL)
    if m:
        return m.group(1).strip()
    # 尝试提取第一个 { ... } 块
    m2 = re.search(r"(\{[\s\S]*\})", text, re.DOTALL)
    if m2:
        return m2.group(1).strip()
    return text


class LLMClient(ABC):
    """LLM 客户端抽象接口"""

    @abstractmethod
    def complete(self, messages: list[dict], temperature: float = 0.3,
                 max_tokens: int = 4096, response_format: dict | None = None) -> str:
        """发送消息并返回 LLM 文本响应"""

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """文本嵌入"""


_STREAM_ONLY_HINTS = (
    "only support stream",
    "stream mode",
    "enable the stream",
    "stream parameter",
)


def _is_stream_only_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(hint in msg for hint in _STREAM_ONLY_HINTS)


class OpenAIClient(LLMClient):
    """OpenAI 兼容接口客户端（支持 OpenAI / Qwen DashScope / Poixe / Zhipu 等）

    force_stream=True  → 始终使用流式
    force_stream=False → 先尝试非流式；若模型返回"only support stream"错误则自动切换为流式并记住
    """

    def __init__(self, api_key: str, base_url: str, model: str = "gpt-3.5-turbo",
                 embedding_model: str = "text-embedding-3-small",
                 force_stream: bool = False):
        from openai import OpenAI
        self._client = OpenAI(api_key=api_key, base_url=base_url)
        self._model = model
        self._embedding_model = embedding_model
        self._force_stream = force_stream  # 可被运行时自动升级为 True

    def _complete_stream(self, kwargs: dict) -> str:
        """流式调用，拼接所有 delta.content chunk"""
        kwargs = {**kwargs, "stream": True}
        # 流式模式下 response_format 可能不被支持，移除
        kwargs.pop("response_format", None)
        chunks = []
        for chunk in self._client.chat.completions.create(**kwargs):
            delta = chunk.choices[0].delta if chunk.choices else None
            if delta and delta.content:
                chunks.append(delta.content)
        return "".join(chunks)

    def _complete_non_stream(self, kwargs: dict) -> str:
        resp = self._client.chat.completions.create(**kwargs)
        return resp.choices[0].message.content or ""

    def complete(self, messages: list[dict], temperature: float = 0.3,
                 max_tokens: int = 4096, response_format: dict | None = None) -> str:
        kwargs: dict = {
            "model": self._model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format and not self._force_stream:
            kwargs["response_format"] = response_format

        if self._force_stream:
            text = self._complete_stream(kwargs)
        else:
            try:
                text = self._complete_non_stream(kwargs)
            except Exception as e:
                if _is_stream_only_error(e):
                    # 模型要求流式，自动升级并记住，避免下次再次报错
                    self._force_stream = True
                    text = self._complete_stream(kwargs)
                else:
                    raise

        # 若调用方期望 JSON 输出，尝试从 Markdown 代码块中提取（qwq 等模型会包裹 ```json```）
        if response_format and response_format.get("type") == "json_object":
            text = _extract_json(text)
        return text

    def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            resp = self._client.embeddings.create(model=self._embedding_model, input=texts)
            return [item.embedding for item in resp.data]
        except Exception:
            # 当前模型不支持 embedding（如 qwq 系列），返回空向量
            return [[] for _ in texts]


class OllamaClient(LLMClient):
    """Ollama 本地 LLM 客户端"""

    def __init__(self, base_url: str = "http://localhost:11434", model: str = "qwen2.5-coder"):
        import requests
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._session = requests.Session()

    def complete(self, messages: list[dict], temperature: float = 0.3,
                 max_tokens: int = 4096, response_format: dict | None = None) -> str:
        resp = self._session.post(
            f"{self._base_url}/api/chat",
            json={
                "model": self._model,
                "messages": messages,
                "stream": False,
                "options": {"temperature": temperature, "num_predict": max_tokens},
            },
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json().get("message", {}).get("content", "")

    def embed(self, texts: list[str]) -> list[list[float]]:
        results = []
        for text in texts:
            resp = self._session.post(
                f"{self._base_url}/api/embeddings",
                json={"model": self._model, "prompt": text},
                timeout=60,
            )
            resp.raise_for_status()
            results.append(resp.json().get("embedding", []))
        return results


class MockLLMClient(LLMClient):
    """测试用 Mock 客户端"""

    def __init__(self, response: str = '{"root_cause":"测试根因","suggestions":[],"confidence":0.8}'):
        self._response = response

    def complete(self, messages: list[dict], **kwargs) -> str:
        return self._response

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.1] * 10 for _ in texts]
