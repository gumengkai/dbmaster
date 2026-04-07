"""已迁移到 tools/registry.py — 此文件仅保留向后兼容导入"""
from tools.registry import ToolRegistry, get_registry, reset_registry

# 兼容旧名称
SkillRegistry = ToolRegistry
get_skill_registry = get_registry

__all__ = ["SkillRegistry", "get_skill_registry", "reset_registry"]
