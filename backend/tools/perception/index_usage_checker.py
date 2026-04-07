"""index_usage_checker — 检查未使用索引和冗余索引（经 Go Agent）"""
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult
from tools._agent_client import agent_query


class IndexUsageChecker(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="index_usage_checker",
            category="perception",
            description="通过 sys 库检查未使用索引和冗余索引，辅助索引优化",
            risk_level="low",
            tags=["index", "unused_index", "redundant_index"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        schema_filter = params.get("schema")

        try:
            if schema_filter:
                unused_indexes = agent_query(
                    instance_id,
                    "SELECT * FROM sys.schema_unused_indexes WHERE object_schema = ?",
                    [schema_filter],
                )
                redundant_indexes = agent_query(
                    instance_id,
                    "SELECT * FROM sys.schema_redundant_indexes WHERE table_schema = ?",
                    [schema_filter],
                )
            else:
                unused_indexes = agent_query(
                    instance_id, "SELECT * FROM sys.schema_unused_indexes"
                )
                redundant_indexes = agent_query(
                    instance_id, "SELECT * FROM sys.schema_redundant_indexes"
                )

            return ToolExecutionResult(
                status="success",
                data={
                    "unused_indexes": unused_indexes,
                    "unused_count": len(unused_indexes),
                    "redundant_indexes": redundant_indexes,
                    "redundant_count": len(redundant_indexes),
                },
            )
        except Exception as e:
            return ToolExecutionResult(status="failure", error=str(e))
