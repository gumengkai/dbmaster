"""adjust_buffer_pool — 动态调整 InnoDB Buffer Pool 大小（支持回滚）"""
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult
from tools._agent_client import agent_query, agent_exec


class AdjustBufferPool(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="adjust_buffer_pool",
            category="execution",
            description="动态调整 InnoDB Buffer Pool 大小，支持回滚到原始值",
            risk_level="medium",
            requires_approval=True,
            supports_rollback=True,
            tags=["buffer_pool", "innodb", "memory", "tuning"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        new_size = params.get("new_size")

        if not new_size:
            return ToolExecutionResult(status="failure", error="缺少必要参数: new_size")

        try:
            new_size = int(new_size)
        except (ValueError, TypeError):
            return ToolExecutionResult(status="failure", error="new_size 必须为整数（字节）")

        try:
            rows = agent_query(
                instance_id,
                "SELECT @@GLOBAL.innodb_buffer_pool_size AS current_size",
            )
            old_size = rows[0]["current_size"] if rows else None

            agent_exec(instance_id, f"SET GLOBAL innodb_buffer_pool_size = {new_size}")

            return ToolExecutionResult(
                status="success",
                data={
                    "old_size": old_size,
                    "new_size": new_size,
                    "message": f"Buffer Pool 大小已从 {old_size} 调整为 {new_size} 字节",
                },
                rollback_payload={
                    "instance_id": instance_id,
                    "old_size": old_size,
                },
            )
        except Exception as e:
            return ToolExecutionResult(status="failure", error=str(e))

    def rollback(self, rollback_payload: dict, context: dict) -> bool:
        """回滚操作：将 buffer pool 恢复到原始大小"""
        instance_id = rollback_payload.get("instance_id")
        old_size = rollback_payload.get("old_size")

        if old_size is None:
            return False

        try:
            agent_exec(instance_id, f"SET GLOBAL innodb_buffer_pool_size = {int(old_size)}")
            return True
        except Exception:
            return False
