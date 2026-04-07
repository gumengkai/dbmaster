"""flush_logs — 刷新 MySQL 日志文件"""
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult
from tools._agent_client import agent_exec


class FlushLogs(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="flush_logs",
            category="execution",
            description="刷新 MySQL 日志文件（支持 BINARY / GENERAL / SLOW 等类型）",
            risk_level="low",
            requires_approval=False,
            supports_rollback=False,
            tags=["flush", "logs", "binlog", "maintenance"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        log_type = params.get("log_type", "BINARY").upper()

        allowed_types = {"BINARY", "ENGINE", "ERROR", "GENERAL", "RELAY", "SLOW"}
        if log_type not in allowed_types:
            return ToolExecutionResult(
                status="failure",
                error=f"不支持的日志类型: {log_type}，允许值: {', '.join(sorted(allowed_types))}",
            )

        try:
            sql = f"FLUSH {log_type} LOGS"
            agent_exec(instance_id, sql)

            return ToolExecutionResult(
                status="success",
                data={
                    "sql_executed": sql,
                    "log_type": log_type,
                    "message": f"已成功刷新 {log_type} 日志",
                },
            )
        except Exception as e:
            return ToolExecutionResult(status="failure", error=str(e))
