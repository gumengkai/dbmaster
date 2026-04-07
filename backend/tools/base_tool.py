"""BaseTool、ToolMetadata、ToolExecutionResult 基础数据结构"""
from __future__ import annotations
import decimal
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import jsonschema

logger = logging.getLogger(__name__)


def _sanitize(obj):
    """递归将 Decimal 转为 float，确保 Tool 结果可 JSON 序列化"""
    if isinstance(obj, decimal.Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize(v) for v in obj]
    return obj


@dataclass
class ToolMetadata:
    name: str
    version: str = "1.0.0"
    category: str = "perception"          # perception/diagnosis/execution/evolution
    description: str = ""
    risk_level: str = "low"               # low/medium/high/critical
    requires_approval: bool = False
    supports_rollback: bool = False
    tags: list[str] = field(default_factory=list)


@dataclass
class ToolExecutionResult:
    status: str                            # "success" | "failure"
    data: dict = field(default_factory=dict)
    error: str | None = None
    rollback_payload: dict | None = None
    executed_at: str = field(default_factory=lambda: datetime.now().isoformat())


class BaseTool(ABC):
    """所有 Tool 的基类"""

    @property
    @abstractmethod
    def meta(self) -> "ToolMetadata":
        """Tool 元数据"""

    @property
    def input_schema(self) -> dict:
        """JSON Schema for input validation（子类可覆盖）"""
        return {}

    @property
    def output_schema(self) -> dict:
        """JSON Schema for output validation（子类可覆盖）"""
        return {}

    def execute(self, params: dict, context: dict | None = None) -> ToolExecutionResult:
        """执行入口：校验输入 → 执行 → 校验输出"""
        if self.input_schema:
            try:
                jsonschema.validate(params, self.input_schema)
            except jsonschema.ValidationError as e:
                return ToolExecutionResult(status="failure", error=f"输入校验失败: {e.message}")

        # 处理回滚请求
        if params.get("_rollback"):
            rollback_payload = params.get("rollback_payload", {})
            success = self.rollback(rollback_payload, context or {})
            return ToolExecutionResult(
                status="success" if success else "failure",
                data={"rolled_back": success},
            )

        try:
            result = self._execute(params, context or {})
        except Exception as e:
            logger.exception("Tool %s 执行异常", self.meta.name)
            return ToolExecutionResult(status="failure", error=str(e))

        # 将 data 中的 Decimal 转为 float，确保 JSON 序列化不报错
        result.data = _sanitize(result.data)
        return result

    @abstractmethod
    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        """具体执行逻辑，子类必须实现"""

    def rollback(self, rollback_payload: dict, context: dict) -> bool:
        """回滚操作（子类可覆盖）"""
        return False

    @staticmethod
    def _now() -> str:
        return datetime.now().isoformat()

