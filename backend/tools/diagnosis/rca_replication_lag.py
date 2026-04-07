"""rca_replication_lag — 诊断复制延迟：优先读 DBMaster 采集的 replication_lag 指标"""
from datetime import datetime, timedelta

from models import db as db_mod
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult


class RcaReplicationLag(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="rca_replication_lag",
            category="diagnosis",
            description="诊断主从复制延迟：读取已采集的 replication_lag 趋势，并尝试获取实时 REPLICA STATUS",
            risk_level="low",
            tags=["replication", "lag", "replica", "rca"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        lag_threshold = int(params.get("lag_threshold", 30))
        minutes = int(params.get("minutes", 30))
        since = (datetime.utcnow() - timedelta(minutes=minutes)).isoformat()

        if not instance_id:
            return ToolExecutionResult(status="failure", error="缺少 instance_id")

        findings = []

        # ── 1. 复制延迟趋势（DBMaster 已采集）──────────────────────────────
        lag_rows = db_mod.fetchall(
            """
            SELECT collected_at, metric_value AS lag_seconds
            FROM metrics
            WHERE instance_id = %s AND metric_type = 'replication_lag'
              AND collected_at >= %s
            ORDER BY collected_at DESC
            LIMIT 20
            """,
            (instance_id, since),
        )

        latest_lag = lag_rows[0]["lag_seconds"] if lag_rows else None
        max_lag = max((r["lag_seconds"] for r in lag_rows), default=None)

        if latest_lag is not None:
            if latest_lag > lag_threshold:
                findings.append(
                    f"当前复制延迟 {latest_lag}s，超过阈值 {lag_threshold}s，"
                    f"近 {minutes}min 峰值 {max_lag}s"
                )
            elif latest_lag > 0:
                findings.append(f"当前复制存在轻微延迟: {latest_lag}s")
            else:
                findings.append("复制延迟正常: 0s")
        else:
            findings.append(
                f"近 {minutes}min 内无 replication_lag 指标，该实例可能不是从库或未配置采集"
            )

        # ── 2. 尝试 Go Agent 获取实时 REPLICA STATUS ──────────────────────
        replica_detail = None
        try:
            from tools._agent_client import agent_replica_status
            result = agent_replica_status(instance_id)
            if result.get("is_replica") and result.get("rows"):
                status = result["rows"][0]
                io_running = status.get("Replica_IO_Running", "Unknown")
                sql_running = status.get("Replica_SQL_Running", "Unknown")
                seconds_behind = status.get("Seconds_Behind_Source")
                if io_running != "Yes":
                    findings.append(f"Replica IO 线程未运行: {io_running}")
                if sql_running != "Yes":
                    findings.append(f"Replica SQL 线程未运行: {sql_running}")
                replica_detail = {
                    "io_running": io_running,
                    "sql_running": sql_running,
                    "seconds_behind": seconds_behind,
                    "last_io_error": status.get("Last_IO_Error"),
                    "last_sql_error": status.get("Last_SQL_Error"),
                }
            else:
                findings.append("该实例未配置为从库（Replica）或无复制状态信息")
        except Exception:
            findings.append(
                "补充计划：将 REPLICA STATUS 关键字段"
                "（IO_Running/SQL_Running/Seconds_Behind_Source）"
                "纳入 DBMaster 定期采集，以便离线分析复制健康状态"
            )

        return ToolExecutionResult(
            status="success",
            data={
                "replication_lag_trend": lag_rows,
                "latest_lag_seconds": latest_lag,
                "max_lag_seconds": max_lag,
                "replica_detail": replica_detail,
                "findings": findings,
            },
        )
