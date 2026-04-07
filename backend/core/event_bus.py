"""EventBus — 线程安全的进程内 pub/sub 消息总线"""
import uuid
import threading
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

logger = logging.getLogger(__name__)


@dataclass
class AgentMessage:
    message_type: str
    payload: dict = field(default_factory=dict)
    sender_id: str = "system"
    recipient_id: str | None = None
    correlation_id: str | None = None
    priority: int = 0
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


HandlerFn = Callable[[AgentMessage], None]


class EventBus:
    """线程安全的发布/订阅消息总线。每个 handler 在独立 daemon 线程中异步执行。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._subscribers: dict[str, list[HandlerFn]] = {}

    def subscribe(self, message_type: str, handler: HandlerFn) -> None:
        with self._lock:
            self._subscribers.setdefault(message_type, [])
            if handler not in self._subscribers[message_type]:
                self._subscribers[message_type].append(handler)

    def unsubscribe(self, message_type: str, handler: HandlerFn) -> None:
        with self._lock:
            handlers = self._subscribers.get(message_type, [])
            if handler in handlers:
                handlers.remove(handler)

    def publish(self, message: AgentMessage) -> None:
        """发布消息；每个已注册 handler 在独立 daemon 线程中异步调用"""
        with self._lock:
            handlers = list(self._subscribers.get(message.message_type, []))

        logger.debug("EventBus publish %s from %s, %d handlers", message.message_type, message.sender_id, len(handlers))

        for handler in handlers:
            t = threading.Thread(
                target=self._safe_call,
                args=(handler, message),
                daemon=True,
                name=f"eb-{message.message_type}-{message.id[:8]}",
            )
            t.start()

    @staticmethod
    def _safe_call(handler: HandlerFn, message: AgentMessage) -> None:
        try:
            handler(message)
        except Exception:
            logger.exception("EventBus handler %s raised exception for %s", handler, message.message_type)

    def clear(self) -> None:
        """清空所有订阅（测试用）"""
        with self._lock:
            self._subscribers.clear()


# 全局单例
_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    global _bus
    if _bus is None:
        _bus = EventBus()
    return _bus


def reset_event_bus() -> None:
    """测试时重置"""
    global _bus
    _bus = None
