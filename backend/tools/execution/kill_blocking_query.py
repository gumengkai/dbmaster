"""kill_blocking_query — 终止阻塞查询"""
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult
from tools._agent_client import agent_query, agent_exec


class KillBlockingQuery(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="kill_blocking_query",
            category="execution",
            description="终止指定 thread_id 的阻塞查询",
            risk_level="medium",
            requires_approval=False,
            supports_rollback=False,
            tags=["kill", "blocking", "lock"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        thread_id = params.get("thread_id")

        if not thread_id:
            return ToolExecutionResult(status="failure", error="缺少必要参数: thread_id")

        try:
            thread_info = agent_query(
                instance_id,
                "SELECT ID, USER, HOST, DB, COMMAND, TIME, STATE, INFO "
                "FROM information_schema.PROCESSLIST WHERE ID = ?",
                [int(thread_id)],
            )
            if not thread_info:
                return ToolExecutionResult(
                    status="failure",
                    error=f"线程 {thread_id} 不存在或已结束",
                )

            agent_exec(instance_id, f"KILL QUERY {int(thread_id)}")

            return ToolExecutionResult(
                status="success",
                data={
                    "killed_thread_id": int(thread_id),
                    "thread_info": thread_info[0],
                    "message": f"已成功终止线程 {thread_id} 的查询",
                },
            )
        except Exception as e:
            return ToolExecutionResult(status="failure", error=str(e))
