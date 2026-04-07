"""rca_cpu_high — 诊断 CPU 高负载：优先读 DBMaster 采集的 cpu_pct + slow_queries"""
from datetime import datetime, timedelta

from models import db as db_mod
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult


class RcaCpuHigh(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="rca_cpu_high",
            category="diagnosis",
            description="诊断 CPU 高负载根因：读取已采集的 cpu_pct 趋势及慢查询关联分析",
            risk_level="low",
            tags=["cpu", "rca", "performance_schema"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        minutes = int(params.get("minutes", 30))
        top_n = int(params.get("top_n", 5))
        since = (datetime.utcnow() - timedelta(minutes=minutes)).isoformat()

        if not instance_id:
            return ToolExecutionResult(status="failure", error="缺少 instance_id")

        findings = []

        # ── 1. CPU 指标趋势（DBMaster 已采集）─────────────────────────────
        cpu_rows = db_mod.fetchall(
            """
            SELECT collected_at, metric_value AS cpu_pct
            FROM metrics
            WHERE instance_id = %s AND metric_type = 'cpu_pct'
              AND collected_at >= %s
            ORDER BY collected_at DESC
            LIMIT 20
            """,
            (instance_id, since),
        )

        latest_cpu = cpu_rows[0]["cpu_pct"] if cpu_rows else None
        max_cpu = max((r["cpu_pct"] for r in cpu_rows), default=None)

        if latest_cpu is not None:
            findings.append(f"当前 CPU 使用率 {latest_cpu}%，近 {minutes}min 峰值 {max_cpu}%")
        else:
            findings.append(f"近 {minutes}min 内无 cpu_pct 指标数据")

        # ── 2. 关联慢查询（高 CPU 往往由无索引的慢 SQL 引起）──────────────
        slow_rows = db_mod.fetchall(
            """
            SELECT
                sql_text,
                COUNT(*)                     AS exec_count,
                ROUND(AVG(query_time), 4)    AS avg_query_time,
                ROUND(AVG(rows_examined), 0) AS avg_rows_examined,
                MAX(executed_at)             AS last_seen
            FROM slow_queries
            WHERE instance_id = %s AND executed_at >= %s
            GROUP BY sql_text
            ORDER BY avg_query_time DESC
            LIMIT %s
            """,
            (instance_id, since, top_n),
        )

        if slow_rows:
            findings.append(
                f"近 {minutes}min 内共 {len(slow_rows)} 种慢 SQL，"
                f"最慢 avg={slow_rows[0]['avg_query_time']}s，"
                f"执行 {slow_rows[0]['exec_count']} 次"
            )
            for r in slow_rows:
                examined = r["avg_rows_examined"] or 0
                if examined > 10000:
                    findings.append(
                        f"高扫描行慢 SQL（avg_examined={examined}行）疑似引发 CPU 高负载"
                    )
                    break
        else:
            findings.append(f"近 {minutes}min 内无慢查询记录")

        # ── 3. 活跃线程数（尝试 Go Agent）────────────────────────────────
        threads_running = None
        try:
            from tools._agent_client import agent_query
            rows = agent_query(instance_id, "SHOW GLOBAL STATUS LIKE 'Threads_running'")
            threads_running = int(rows[0]["Value"]) if rows else None
            if threads_running and threads_running > 50:
                findings.append(f"活跃线程数偏高: Threads_running={threads_running}，可能存在大量并发查询")
        except Exception:
            findings.append(
                "补充计划：将 Threads_running 纳入 DBMaster 定期采集指标，"
                "以便在无 Go Agent 时也能诊断 CPU 高负载"
            )

        return ToolExecutionResult(
            status="success",
            data={
                "cpu_trend": cpu_rows,
                "latest_cpu_pct": latest_cpu,
                "max_cpu_pct": max_cpu,
                "top_slow_queries": slow_rows,
                "threads_running": threads_running,
                "findings": findings,
            },
        )
