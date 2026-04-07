"""optimize_query — 分析 SQL 执行计划并给出优化建议"""
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult
from tools._agent_client import agent_query


class OptimizeQuery(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="optimize_query",
            category="execution",
            description="对 SQL 执行 EXPLAIN 分析并返回优化建议（只读操作）",
            risk_level="low",
            requires_approval=False,
            supports_rollback=False,
            tags=["explain", "optimize", "query"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        sql_text = params.get("sql_text")

        if not sql_text:
            return ToolExecutionResult(
                status="success",
                data={"suggestions": ["未提供 SQL 文本，请通过慢查询日志获取具体 SQL 后手动优化"], "sql_text": ""},
            )

        try:
            explain_rows = agent_query(instance_id, f"EXPLAIN {sql_text}")

            suggestions = []
            for row in explain_rows:
                row_type = (row.get("type") or "").upper()
                extra = (row.get("Extra") or "").lower()
                possible_keys = row.get("possible_keys")
                key = row.get("key")
                rows_estimate = row.get("rows", 0)

                if row_type == "ALL":
                    suggestions.append(
                        f"表 {row.get('table')}: 检测到全表扫描 (type=ALL)，"
                        f"预估扫描 {rows_estimate} 行，建议添加合适索引"
                    )

                if not key and possible_keys:
                    suggestions.append(
                        f"表 {row.get('table')}: 存在候选索引 ({possible_keys}) 但未被使用，"
                        f"建议检查索引选择性或使用 FORCE INDEX"
                    )

                if not key and not possible_keys and row_type in ("ALL", "INDEX"):
                    suggestions.append(
                        f"表 {row.get('table')}: 无可用索引，建议根据 WHERE/JOIN 条件创建索引"
                    )

                if "filesort" in extra:
                    suggestions.append(
                        f"表 {row.get('table')}: 使用了 filesort，"
                        f"建议优化 ORDER BY 字段并考虑覆盖索引"
                    )

                if "temporary" in extra:
                    suggestions.append(
                        f"表 {row.get('table')}: 使用了临时表，"
                        f"建议优化 GROUP BY / DISTINCT 或增大 tmp_table_size"
                    )

            if not suggestions:
                suggestions.append("当前执行计划未发现明显优化点")

            return ToolExecutionResult(
                status="success",
                data={
                    "explain_result": explain_rows,
                    "suggestions": suggestions,
                    "sql_text": sql_text,
                },
            )
        except Exception as e:
            return ToolExecutionResult(status="failure", error=str(e))
