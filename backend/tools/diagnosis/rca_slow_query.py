"""rca_slow_query — 从 DBMaster 已采集慢查询中提取 top SQL 并诊断根因"""
from datetime import datetime, timedelta

from models import db as db_mod
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult


class RcaSlowQuery(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="rca_slow_query",
            category="diagnosis",
            description="从已采集的慢查询记录中提取 top SQL，分析全表扫描/无索引等特征，输出诊断结论",
            risk_level="low",
            tags=["slow_query", "explain", "index", "rca"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        top_n = int(params.get("top_n", 5))
        hours = int(params.get("hours", 1))
        since = (datetime.utcnow() - timedelta(hours=hours)).isoformat()

        if not instance_id:
            return ToolExecutionResult(status="failure", error="缺少 instance_id")

        # ── 从 DBMaster slow_queries 表聚合 top SQL ──────────────────────────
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
                MAX(executed_at)             AS last_seen
            FROM slow_queries
            WHERE instance_id = %s AND executed_at >= %s
            GROUP BY db_name, sql_text
            ORDER BY avg_query_time DESC
            LIMIT %s
            """,
            (instance_id, since, top_n),
        )

        if not rows:
            return ToolExecutionResult(
                status="success",
                data={
                    "top_slow_queries": [],
                    "findings": [f"近 {hours}h 内无慢查询记录"],
                    "note": "如需 EXPLAIN 分析，请在 DBMaster 功能路线图中补充：慢 SQL 自动 EXPLAIN 采集并存储结果",
                },
            )

        findings = []
        analyzed = []
        for r in rows:
            sql_text = r["sql_text"] or ""
            avg_qt = r["avg_query_time"]
            avg_examined = r["avg_rows_examined"] or 0
            avg_sent = r["avg_rows_sent"] or 0

            item = dict(r)
            item_findings = []

            # 通过特征推断（无需 EXPLAIN）
            if avg_examined > 0 and avg_sent > 0:
                examine_ratio = avg_examined / max(avg_sent, 1)
                if examine_ratio > 1000:
                    item_findings.append(
                        f"扫描/返回行比 {examine_ratio:.0f}:1，严重全表扫描或无索引"
                    )
                elif examine_ratio > 100:
                    item_findings.append(
                        f"扫描/返回行比 {examine_ratio:.0f}:1，疑似缺少合适索引"
                    )

            sql_upper = sql_text.upper()
            if "ORDER BY" in sql_upper and "LIMIT" not in sql_upper:
                item_findings.append("含 ORDER BY 但无 LIMIT，可能产生大量排序")
            if sql_upper.startswith("SELECT *"):
                item_findings.append("SELECT * 查询，建议只查所需列")
            if "WHERE" not in sql_upper and any(kw in sql_upper for kw in ["FROM", "JOIN"]):
                item_findings.append("无 WHERE 条件，可能全表扫描")

            if not item_findings:
                item_findings.append(f"avg_query_time={avg_qt}s，待进一步 EXPLAIN 分析")

            item["findings"] = item_findings
            findings.extend(item_findings)
            analyzed.append(item)

        # ── 尝试对 top 1 SQL 执行 EXPLAIN（可选增强） ──────────────────────
        explain_result = None
        try:
            top_sql = rows[0]["sql_text"].strip()
            if top_sql and top_sql.upper().startswith("SELECT"):
                from tools._agent_client import agent_query
                explain_rows = agent_query(instance_id, f"EXPLAIN {top_sql}")
                for row in explain_rows:
                    if (row.get("type") or "").upper() == "ALL":
                        findings.append(
                            f"EXPLAIN 确认全表扫描（type=ALL），表: {row.get('table')}"
                        )
                    if "Using filesort" in (row.get("Extra") or ""):
                        findings.append(f"EXPLAIN 发现 Using filesort，表: {row.get('table')}")
                explain_result = explain_rows
        except Exception:
            findings.append(
                "补充计划：为慢查询自动执行 EXPLAIN 并存储结果，"
                "以便在无 Go Agent 时也能分析执行计划"
            )

        return ToolExecutionResult(
            status="success",
            data={
                "source": "dbmaster_collected",
                "since": since,
                "top_slow_queries": analyzed,
                "explain_top1": explain_result,
                "findings": findings,
            },
        )
