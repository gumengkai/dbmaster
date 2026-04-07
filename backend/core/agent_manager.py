"""AgentManager — 统一管理所有 Agent 的生命周期"""
import logging
from core.event_bus import EventBus
from tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class AgentManager:
    """启动时初始化并注册所有 Agent"""

    def __init__(self, event_bus: EventBus, tool_registry: ToolRegistry, config):
        self._bus = event_bus
        self._registry = tool_registry
        self._config = config
        self._agents = {}

    def start_all(self, llm_router=None) -> None:
        """初始化并启动所有 Agent"""
        from agents.orchestrator import OrchestratorAgent
        from agents.perception import PerceptionAgent
        from agents.diagnosis import DiagnosisAgent
        from agents.execution import ExecutionAgent
        from agents.evolution import EvolutionAgent

        self._agents["orchestrator"] = OrchestratorAgent(self._bus, self._registry)
        self._agents["perception"] = PerceptionAgent(self._bus, self._registry, self._config)
        self._agents["diagnosis"] = DiagnosisAgent(
            self._bus, self._registry, self._config, llm_router
        )
        self._agents["execution"] = ExecutionAgent(
            self._bus, self._registry, self._config, llm_router
        )
        self._agents["evolution"] = EvolutionAgent(self._bus, self._registry, llm_router)

        logger.info("所有 Agent 已启动: %s", list(self._agents.keys()))

    def get(self, name: str):
        return self._agents.get(name)

    @property
    def perception(self):
        return self._agents.get("perception")

    @property
    def agents(self):
        return self._agents
