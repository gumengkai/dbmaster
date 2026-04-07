"""connection_pool_analyzer — 优先读 DBMaster metrics 表的连接数指标，降级到 Go Agent"""
from datetime import datetime, timedelta

from models import db as db_mod
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult


class ConnectionPoolAnalyzer(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="connection_pool_analyzer",
            category="perception",
            description="分析 MySQL 连接池使用情况：读取已采集的连接数指标趋势，计算连接使用率",
            risk_level="low",
            tags=["connection", "pool", "threads"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        warn_threshold = float(params.get("warn_threshold", 80))
        critical_threshold = float(params.get("critical_threshold", 90))
        minutes = int(params.get("minutes", 30))
        since = (datetime.utcnow() - timedelta(minutes=minutes)).isoformat()

        if not instance_id:
            return ToolExecutionResult(status="failure", error="缺少 instance_id")

        # ── 优先：查 DBMaster 已采集的指标 ──────────────────────────────────
        conn_rows = db_mod.fetchall(
            """
            SELECT collected_at, metric_value AS threads_connected
            FROM metrics
            WHERE instance_id = %s AND metric_type = 'threads_connected'
              AND collected_at >= %s
            ORDER BY collected_at DESC
            LIMIT 20
            """,
            (instance_id, since),
        )

        max_conn_row = db_mod.fetchone(
            """
            SELECT metric_value AS max_connections
            FROM metrics
            WHERE instance_id = %s AND metric_type = 'max_connections'
            ORDER BY collected_at DESC
            LIMIT 1
            """,
            (instance_id,),
        )

        if conn_rows:
            latest = conn_rows[0]["threads_connected"]
            max_connections = int(max_conn_row["max_connections"]) if max_conn_row else 151
            usage_pct = round(latest / max_connections * 100, 2) if max_connections else 0

            risk_level = "normal"
            if usage_pct >= critical_threshold:
                risk_level = "critical"
            elif usage_pct >= warn_threshold:
                risk_level = "warning"

            peak = max(r["threads_connected"] for r in conn_rows)
            findings = [
                f"当前连接数 {latest}/{max_connections}（使用率 {usage_pct}%，风险: {risk_level}）",
                f"近 {minutes}min 峰值连接数: {peak}",
            ]

            return ToolExecutionResult(
                status="success",
                data={
                    "source": "dbmaster_collected",
                    "threads_connected": latest,
                    "max_connections": max_connections,
                    "usage_pct": usage_pct,
                    "peak_connected": peak,
                    "risk_level": risk_level,
                    "trend": conn_rows,
                    "findings": findings,
                },
            )

        # ── 降级：通过 Go Agent 实时查询 ────────────────────────────────────
        try:
            from tools._agent_client import agent_query
            threads_rows = agent_query(instance_id, "SHOW STATUS LIKE 'Threads_connected'")
            max_conn_rows = agent_query(instance_id, "SHOW VARIABLES LIKE 'max_connections'")
            threads_connected = int(threads_rows[0]["Value"]) if threads_rows else 0
            max_connections = int(max_conn_rows[0]["Value"]) if max_conn_rows else 1
            usage_pct = round(threads_connected / max_connections * 100, 2)
            risk_level = (
                "critical" if usage_pct >= critical_threshold
                else "warning" if usage_pct >= warn_threshold
                else "normal"
            )
            return ToolExecutionResult(
                status="success",
                data={
                    "source": "go_agent_realtime",
                    "threads_connected": threads_connected,
                    "max_connections": max_connections,
                    "usage_pct": usage_pct,
                    "risk_level": risk_level,
                    "findings": [f"当前连接数 {threads_connected}/{max_connections}（{usage_pct}%，{risk_level}）"],
                },
            )
        except Exception as e:
            return ToolExecutionResult(
                status="success",
                data={
                    "source": "none",
                    "note": f"DBMaster 暂无连接数指标记录，Go Agent 也无法访问: {e}",
                },
            )
