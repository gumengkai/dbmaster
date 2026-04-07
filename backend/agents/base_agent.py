"""BaseAgent、AgentTask、AgentTaskResult 基础数据结构与接口"""
import uuid
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from core.event_bus import AgentMessage, EventBus

logger = logging.getLogger(__name__)


@dataclass
class AgentTask:
    task_type: str
    payload: dict = field(default_factory=dict)
    correlation_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    instance_id: str | None = None


@dataclass
class AgentTaskResult:
    status: str          # "success" | "failure" | "pending"
    data: dict = field(default_factory=dict)
    error: str | None = None
    task_type: str = ""


class BaseAgent(ABC):
    """所有 Agent 的基类，提供 Tool 调用、ReAct 循环和 EventBus 发布能力"""

    agent_id: str = "base_agent"

    def __init__(self, event_bus: EventBus, tool_registry=None, llm_router=None):
        self._bus = event_bus
        self._registry = tool_registry
        self._llm_router = llm_router
        self._executor = None
        if tool_registry and llm_router:
            from core.agent_executor import AgentExecutor
            self._executor = AgentExecutor(tool_registry, llm_router)
        self._register_subscriptions()

    def _register_subscriptions(self) -> None:
        for event_type in self.subscribed_events():
            self._bus.subscribe(event_type, self._on_message)

    def _on_message(self, msg: AgentMessage) -> None:
        task = AgentTask(
            task_type=msg.message_type,
            payload=msg.payload,
            correlation_id=msg.correlation_id or msg.id,
            instance_id=msg.payload.get("instance_id"),
        )
        try:
            result = self.handle_task(task)
            logger.debug("%s handled %s → %s", self.agent_id, task.task_type, result.status)
        except Exception:
            logger.exception("%s failed to handle %s", self.agent_id, task.task_type)

    @abstractmethod
    def handle_task(self, task: AgentTask) -> AgentTaskResult:
        """核心处理逻辑，子类必须实现"""

    @abstractmethod
    def subscribed_events(self) -> list[str]:
        """返回此 Agent 监听的事件类型列表"""

    def call_tool(self, tool_name: str, params: dict, context: dict | None = None) -> Any:
        """通过 ToolRegistry 调用 Tool"""
        if self._registry is None:
            raise RuntimeError("ToolRegistry 未注入")
        tool = self._registry.get(tool_name)
        return tool.execute(params, context or {})

    def run_react(
        self,
        system_prompt: str,
        user_message: str,
        allowed_tools: list[str],
        context: dict | None = None,
        task_type: str = "rca_reasoning",
    ):
        """通过 AgentExecutor 执行完整 ReAct 循环"""
        if self._executor is None:
            raise RuntimeError("AgentExecutor 未初始化（需同时注入 tool_registry 和 llm_router）")
        return self._executor.run(system_prompt, user_message, allowed_tools, context, task_type)

    def publish_event(self, message_type: str, payload: dict, correlation_id: str | None = None) -> None:
        """通过 EventBus 广播事件"""
        msg = AgentMessage(
            message_type=message_type,
            payload=payload,
            sender_id=self.agent_id,
            correlation_id=correlation_id,
        )
        self._bus.publish(msg)

    def _now(self) -> str:
        return datetime.utcnow().isoformat()
