"""slow_query_analyzer — 优先读 DBMaster 已采集的 slow_queries 表，降级到 performance_schema"""
from datetime import datetime, timedelta

from models import db as db_mod
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult


class SlowQueryAnalyzer(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="slow_query_analyzer",
            category="perception",
            description="查询已采集的慢 SQL 记录，按耗时汇总 top 慢 SQL（含执行次数、平均/最大耗时、扫描行数）",
            risk_level="low",
            tags=["slow_query", "performance_schema"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        top_n = int(params.get("top_n", 10))
        hours = int(params.get("hours", 1))  # 默认取最近 1 小时
        since = (datetime.utcnow() - timedelta(hours=hours)).isoformat()

        if not instance_id:
            return ToolExecutionResult(status="failure", error="缺少 instance_id")

        # ── 优先：查 DBMaster 已采集的 slow_queries 表 ─────────────────────
        rows = db_mod.fetchall(
            """
            SELECT
                db_name,
                LEFT(sql_text, 300) AS sql_text,
                COUNT(*)                     AS exec_count,
                ROUND(AVG(query_time), 4)    AS avg_query_time,
                ROUND(MAX(query_time), 4)    AS max_query_time,
                ROUND(AVG(rows_examined), 0) AS avg_rows_examined,
                ROUND(AVG(rows_sent), 0)     AS avg_rows_sent,
                MIN(executed_at)             AS first_seen,
                MAX(executed_at)             AS last_seen
            FROM slow_queries
            WHERE instance_id = %s AND executed_at >= %s
            GROUP BY db_name, sql_text
            ORDER BY avg_query_time DESC
            LIMIT %s
            """,
            (instance_id, since, top_n),
        )

        if rows:
            return ToolExecutionResult(
                status="success",
                data={
                    "source": "dbmaster_collected",
                    "since": since,
                    "slow_queries": rows,
                    "count": len(rows),
                },
            )

        # ── 降级：尝试通过 Go Agent 查 performance_schema ──────────────────
        try:
            from tools._agent_client import agent_query
            ps_rows = agent_query(instance_id, """
                SELECT
                    DIGEST_TEXT                              AS sql_digest,
                    COUNT_STAR                               AS exec_count,
                    ROUND(AVG_TIMER_WAIT / 1e12, 4)         AS avg_latency_sec,
                    ROUND(MAX_TIMER_WAIT / 1e12, 4)         AS max_latency_sec,
                    SUM_ROWS_EXAMINED                        AS total_rows_examined,
                    SUM_ROWS_SENT                            AS total_rows_sent,
                    SCHEMA_NAME                              AS db_name
                FROM performance_schema.events_statements_summary_by_digest
                WHERE DIGEST_TEXT IS NOT NULL AND AVG_TIMER_WAIT > 1e10
                ORDER BY AVG_TIMER_WAIT DESC
                LIMIT ?
            """, [top_n])
            return ToolExecutionResult(
                status="success",
                data={
                    "source": "performance_schema",
                    "slow_queries": ps_rows,
                    "count": len(ps_rows),
                },
            )
        except Exception as e:
            return ToolExecutionResult(
                status="success",
                data={
                    "source": "none",
                    "slow_queries": [],
                    "count": 0,
                    "note": (
                        f"DBMaster 暂无近 {hours}h 慢查询记录，"
                        f"performance_schema 也无法访问: {e}"
                    ),
                },
            )
