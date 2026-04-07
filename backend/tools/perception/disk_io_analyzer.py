"""disk_io_analyzer — 优先读 DBMaster metrics 表的 IO 指标，降级到 performance_schema"""
from datetime import datetime, timedelta

from models import db as db_mod
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult


class DiskIoAnalyzer(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="disk_io_analyzer",
            category="perception",
            description="分析磁盘 IO 使用情况：读取已采集的 disk_read/write_bytes 指标趋势",
            risk_level="low",
            tags=["disk", "io", "performance_schema"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        minutes = int(params.get("minutes", 30))
        since = (datetime.utcnow() - timedelta(minutes=minutes)).isoformat()

        if not instance_id:
            return ToolExecutionResult(status="failure", error="缺少 instance_id")

        # ── 优先：查 DBMaster 已采集的 IO 相关指标 ──────────────────────────
        # 尝试多种 metric_type（不同 Agent 版本命名可能不同）
        io_metric_types = [
            "disk_read_bytes", "disk_write_bytes",
            "innodb_data_reads", "innodb_data_writes",
        ]
        collected = {}
        for mt in io_metric_types:
            row = db_mod.fetchone(
                """
                SELECT metric_value, collected_at
                FROM metrics
                WHERE instance_id = %s AND metric_type = %s
                  AND collected_at >= %s
                ORDER BY collected_at DESC LIMIT 1
                """,
                (instance_id, mt, since),
            )
            if row:
                collected[mt] = row

        if collected:
            findings = []
            for mt, row in collected.items():
                findings.append(f"{mt} = {row['metric_value']} （采集于 {row['collected_at']}）")

            return ToolExecutionResult(
                status="success",
                data={
                    "source": "dbmaster_collected",
                    "io_metrics": {mt: r["metric_value"] for mt, r in collected.items()},
                    "findings": findings,
                    "note": "如需文件级 IO 明细，请在 DBMaster 功能路线图中补充 performance_schema.file_summary 采集",
                },
            )

        # ── 降级：通过 Go Agent 查 performance_schema ────────────────────────
        try:
            from tools._agent_client import agent_query
            rows = agent_query(instance_id, """
                SELECT
                    EVENT_NAME,
                    COUNT_READ, COUNT_WRITE,
                    SUM_NUMBER_OF_BYTES_READ, SUM_NUMBER_OF_BYTES_WRITE,
                    ROUND(SUM_TIMER_READ  / 1e12, 4) AS total_read_latency_sec,
                    ROUND(SUM_TIMER_WRITE / 1e12, 4) AS total_write_latency_sec
                FROM performance_schema.file_summary_by_event_name
                WHERE COUNT_READ + COUNT_WRITE > 0
                ORDER BY (SUM_TIMER_READ + SUM_TIMER_WRITE) DESC
                LIMIT ?
            """, [int(params.get("top_n", 10))])
            return ToolExecutionResult(
                status="success",
                data={
                    "source": "performance_schema",
                    "io_stats": rows,
                    "count": len(rows),
                    "total_read_bytes": sum(r.get("SUM_NUMBER_OF_BYTES_READ", 0) or 0 for r in rows),
                    "total_write_bytes": sum(r.get("SUM_NUMBER_OF_BYTES_WRITE", 0) or 0 for r in rows),
                },
            )
        except Exception as e:
            return ToolExecutionResult(
                status="success",
                data={
                    "source": "none",
                    "note": (
                        f"DBMaster 暂无 IO 指标记录，performance_schema 也无法访问: {e}。"
                        "建议：在 DBMaster 功能路线图中补充主机 IO 指标（read_bytes/write_bytes）采集。"
                    ),
                },
            )
