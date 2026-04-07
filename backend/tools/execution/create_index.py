"""create_index — 在线创建索引（支持回滚）"""
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult
from tools._agent_client import agent_exec, agent_query


class CreateIndex(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="create_index",
            category="execution",
            description="在指定表上在线创建索引（ALGORITHM=INPLACE），支持回滚删除",
            risk_level="high",
            requires_approval=True,
            supports_rollback=True,
            tags=["index", "ddl", "optimization"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        table = params.get("table")
        columns = params.get("columns")
        index_name = params.get("index_name")
        database = params.get("database")

        if not all([table, columns, index_name]):
            return ToolExecutionResult(
                status="failure",
                error="缺少必要参数: table, columns, index_name",
            )

        if isinstance(columns, list):
            columns_str = ", ".join(columns)
        else:
            columns_str = str(columns)

        full_table = f"`{database}`.`{table}`" if database else f"`{table}`"
        ddl = f"CREATE INDEX `{index_name}` ON {full_table}({columns_str}) ALGORITHM=INPLACE"

        try:
            # 先检查索引是否已存在，避免重复创建报错
            check_sql = (
                "SELECT COUNT(*) AS cnt FROM information_schema.statistics "
                "WHERE table_schema=? AND table_name=? AND index_name=?"
            )
            check_rows = agent_query(
                instance_id, check_sql,
                [database or "", table, index_name],
            )
            if check_rows and int(check_rows[0].get("cnt", 0)) > 0:
                return ToolExecutionResult(
                    status="success",
                    data={
                        "ddl_executed": "(skipped, index already exists)",
                        "table": table,
                        "index_name": index_name,
                        "columns": columns_str,
                        "message": f"索引 {index_name} 已存在，跳过创建",
                    },
                )

            agent_exec(instance_id, ddl)

            return ToolExecutionResult(
                status="success",
                data={
                    "ddl_executed": ddl,
                    "table": table,
                    "index_name": index_name,
                    "columns": columns_str,
                    "message": f"索引 {index_name} 已在表 {table} 上创建成功",
                },
                rollback_payload={
                    "instance_id": instance_id,
                    "table": table,
                    "database": database,
                    "index_name": index_name,
                },
            )
        except Exception as e:
            return ToolExecutionResult(status="failure", error=str(e))

    def rollback(self, rollback_payload: dict, context: dict) -> bool:
        """回滚操作：删除已创建的索引"""
        instance_id = rollback_payload.get("instance_id")
        table = rollback_payload.get("table")
        database = rollback_payload.get("database")
        index_name = rollback_payload.get("index_name")

        if not all([table, index_name]):
            return False

        full_table = f"`{database}`.`{table}`" if database else f"`{table}`"
        try:
            agent_exec(instance_id, f"DROP INDEX `{index_name}` ON {full_table}")
            return True
        except Exception:
            return False
