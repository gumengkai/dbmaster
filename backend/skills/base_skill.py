"""已迁移到 tools/base_tool.py — 此文件仅保留向后兼容导入"""
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult

# 兼容旧名称
BaseSkill = BaseTool
SkillMetadata = ToolMetadata
SkillExecutionResult = ToolExecutionResult

__all__ = ["BaseSkill", "SkillMetadata", "SkillExecutionResult"]
