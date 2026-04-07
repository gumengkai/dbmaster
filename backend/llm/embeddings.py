"""嵌入接口：统一调用 LLMRouter 进行文本嵌入"""
from __future__ import annotations


def embed_texts(texts: list[str], config=None) -> list[list[float]]:
    """文本嵌入快捷接口"""
    from config import get_config
    from llm.router import LLMRouter
    cfg = config or get_config()
    router = LLMRouter(cfg)
    return router.embed(texts)
