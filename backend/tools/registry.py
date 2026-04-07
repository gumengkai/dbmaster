"""ToolRegistry — 单例 + 自动发现注册"""
from __future__ import annotations
import importlib
import logging
import pkgutil
from pathlib import Path
from datetime import datetime

from tools.base_tool import BaseTool, ToolMetadata
from models import db as db_mod

logger = logging.getLogger(__name__)

_registry: ToolRegistry | None = None


class ToolRegistry:
    """Tool 注册表，支持版本 pinning 和按 category 查询"""

    def __init__(self):
        # name -> {version -> BaseTool 实例}
        self._tools: dict[str, dict[str, BaseTool]] = {}

    def register(self, tool: BaseTool) -> None:
        name = tool.meta.name
        version = tool.meta.version
        self._tools.setdefault(name, {})[version] = tool
        self._tools[name]["latest"] = tool
        self._sync_db(tool.meta)
        logger.debug("已注册 Tool: %s@%s", name, version)

    def get(self, name: str, version: str = "latest") -> BaseTool:
        versions = self._tools.get(name)
        if not versions:
            raise KeyError(f"Tool '{name}' 未注册")
        tool = versions.get(version)
        if tool is None:
            raise KeyError(f"Tool '{name}' 版本 '{version}' 不存在")
        return tool

    def list_all(self) -> list[ToolMetadata]:
        return [vs["latest"].meta for vs in self._tools.values()]

    def list_by_category(self, category: str) -> list[ToolMetadata]:
        return [
            vs["latest"].meta
            for vs in self._tools.values()
            if vs["latest"].meta.category == category
        ]

    def has(self, name: str) -> bool:
        return name in self._tools

    def discover_and_load(self) -> int:
        """自动扫描 tools/ 子包，实例化并注册所有 BaseTool 子类"""
        import tools
        tools_pkg_path = str(Path(__file__).parent)
        count = 0

        for finder, pkg_name, is_pkg in pkgutil.walk_packages(
            path=[tools_pkg_path], prefix="tools.", onerror=lambda x: None
        ):
            if pkg_name.endswith(("__init__", "base_tool", "registry",
                                   "_crypto", "_agent_client")):
                continue
            try:
                mod = importlib.import_module(pkg_name)
                for attr_name in dir(mod):
                    attr = getattr(mod, attr_name)
                    if (
                        isinstance(attr, type)
                        and issubclass(attr, BaseTool)
                        and attr is not BaseTool
                        and not getattr(attr, "__abstract__", False)
                    ):
                        try:
                            instance = attr()
                            self.register(instance)
                            count += 1
                        except Exception as e:
                            logger.warning("实例化 Tool %s 失败: %s", attr_name, e)
            except Exception as e:
                logger.warning("导入模块 %s 失败: %s", pkg_name, e)

        logger.info("Tool 自动发现完成，共注册 %d 个", count)
        return count

    @staticmethod
    def _sync_db(meta: ToolMetadata) -> None:
        """将 Tool 元数据同步到 MySQL tools 表"""
        now = datetime.now().isoformat()
        try:
            existing = db_mod.fetchone("SELECT name FROM tools WHERE name=?", (meta.name,))
            if existing:
                db_mod.execute(
                    "UPDATE tools SET version=?,category=?,description=?,risk_level=?,"
                    "requires_approval=?,supports_rollback=?,updated_at=? WHERE name=?",
                    (meta.version, meta.category, meta.description,
                     meta.risk_level, int(meta.requires_approval), int(meta.supports_rollback),
                     now, meta.name),
                )
            else:
                db_mod.execute(
                    "INSERT INTO tools(name,version,category,description,risk_level,"
                    "requires_approval,supports_rollback,registered_at,updated_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?)",
                    (meta.name, meta.version, meta.category, meta.description,
                     meta.risk_level, int(meta.requires_approval), int(meta.supports_rollback),
                     now, now),
                )
        except Exception as e:
            logger.debug("Tool DB 同步失败（可能 DB 未初始化）: %s", e)


def get_registry() -> ToolRegistry:
    global _registry
    if _registry is None:
        _registry = ToolRegistry()
    return _registry


def reset_registry() -> None:
    global _registry
    _registry = None

