"""共享应用上下文：db、chroma、llm、config、event_bus"""
from __future__ import annotations
from config import get_config, Config
from models.db import init_db
from models.chroma import init_chroma
from core.event_bus import get_event_bus, EventBus


class AppContext:
    """单例应用上下文，持有所有共享资源"""

    def __init__(self, config: Config | None = None):
        self.config = config or get_config()
        init_db(self.config.mysql_config)
        self.chroma = init_chroma(self.config.chroma_path)
        self.event_bus: EventBus = get_event_bus()

    def get_llm_client(self, task_type: str = "report_generation"):
        """延迟创建 LLM 客户端（避免启动时强制要求 API Key）"""
        from llm.router import LLMRouter
        return LLMRouter(self.config).get_client(task_type)


_app_ctx: AppContext | None = None


def init_app_context(config: Config | None = None) -> AppContext:
    global _app_ctx
    _app_ctx = AppContext(config)
    return _app_ctx


def get_app_context() -> AppContext:
    if _app_ctx is None:
        raise RuntimeError("AppContext 未初始化，请先调用 init_app_context()")
    return _app_ctx


def reset_app_context() -> None:
    """测试时重置"""
    global _app_ctx
    _app_ctx = None
