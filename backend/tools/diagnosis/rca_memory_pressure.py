"""rca_memory_pressure — 诊断内存压力：优先读 DBMaster 采集的 mem_pct 指标"""
from datetime import datetime, timedelta

from models import db as db_mod
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult


class RcaMemoryPressure(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="rca_memory_pressure",
            category="diagnosis",
            description="诊断内存压力根因：读取已采集的 mem_pct 趋势，并尝试获取 InnoDB 缓冲池命中率",
            risk_level="low",
            tags=["memory", "buffer_pool", "innodb", "rca"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        minutes = int(params.get("minutes", 30))
        since = (datetime.utcnow() - timedelta(minutes=minutes)).isoformat()

        if not instance_id:
            return ToolExecutionResult(status="failure", error="缺少 instance_id")

        findings = []

        # ── 1. 内存使用率趋势（DBMaster 已采集）────────────────────────────
        mem_rows = db_mod.fetchall(
            """
            SELECT collected_at, metric_value AS mem_pct
            FROM metrics
            WHERE instance_id = %s AND metric_type = 'mem_pct'
              AND collected_at >= %s
            ORDER BY collected_at DESC
            LIMIT 20
            """,
            (instance_id, since),
        )

        latest_mem = mem_rows[0]["mem_pct"] if mem_rows else None
        max_mem = max((r["mem_pct"] for r in mem_rows), default=None)

        if latest_mem is not None:
            findings.append(f"当前内存使用率 {latest_mem}%，近 {minutes}min 峰值 {max_mem}%")
            if latest_mem > 85:
                findings.append(f"内存使用率 {latest_mem}% 超过告警阈值 85%，存在 OOM 风险")
        else:
            findings.append(f"近 {minutes}min 内无 mem_pct 指标数据")

        # ── 2. 尝试 Go Agent 获取缓冲池命中率 ────────────────────────────
        hit_rate = None
        bp_size_mb = None
        try:
            from tools._agent_client import agent_query
            bp_rows = agent_query(
                instance_id, "SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_read%'"
            )
            bp_status = {row["Variable_name"]: int(row["Value"]) for row in bp_rows}
            read_requests = bp_status.get("Innodb_buffer_pool_read_requests", 0)
            reads = bp_status.get("Innodb_buffer_pool_reads", 0)
            if read_requests > 0:
                hit_rate = round((1 - reads / read_requests) * 100, 4)
                if hit_rate < 99.0:
                    findings.append(f"InnoDB 缓冲池命中率 {hit_rate}%（建议 > 99%）")
                if hit_rate < 95.0:
                    findings.append("缓冲池命中率严重不足，建议增大 innodb_buffer_pool_size")

            bp_var_rows = agent_query(
                instance_id, "SHOW GLOBAL VARIABLES LIKE 'innodb_buffer_pool_size'"
            )
            if bp_var_rows:
                bp_size_mb = round(int(bp_var_rows[0]["Value"]) / 1024 / 1024, 2)
                if bp_size_mb < 1024:
                    findings.append(f"innodb_buffer_pool_size 仅 {bp_size_mb} MB，可能过小")
        except Exception:
            findings.append(
                "补充计划：将 InnoDB 缓冲池命中率（Innodb_buffer_pool_read_requests/reads）"
                "纳入 DBMaster 定期采集，以便在无 Go Agent 时也能评估内存配置合理性"
            )

        if not findings:
            findings.append("内存使用率正常，未发现明显内存压力")

        return ToolExecutionResult(
            status="success",
            data={
                "mem_trend": mem_rows,
                "latest_mem_pct": latest_mem,
                "max_mem_pct": max_mem,
                "buffer_pool_hit_rate_pct": hit_rate,
                "innodb_buffer_pool_size_mb": bp_size_mb,
                "findings": findings,
            },
        )
