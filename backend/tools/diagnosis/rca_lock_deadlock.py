"""rca_lock_deadlock — 诊断锁/死锁：优先读 DBMaster 采集的 lock_waits 指标 + incidents 历史"""
import re
from datetime import datetime, timedelta

from models import db as db_mod
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult


class RcaLockDeadlock(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="rca_lock_deadlock",
            category="diagnosis",
            description="诊断 InnoDB 锁等待与死锁：读取已采集的 lock_waits 趋势及历史告警，并尝试获取实时锁信息",
            risk_level="low",
            tags=["deadlock", "lock", "innodb", "rca"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        minutes = int(params.get("minutes", 30))
        since = (datetime.utcnow() - timedelta(minutes=minutes)).isoformat()

        if not instance_id:
            return ToolExecutionResult(status="failure", error="缺少 instance_id")

        findings = []

        # ── 1. lock_waits 指标趋势（DBMaster 已采集）──────────────────────
        lock_trend = db_mod.fetchall(
            """
            SELECT collected_at, metric_value AS lock_waits
            FROM metrics
            WHERE instance_id = %s AND metric_type = 'lock_waits'
              AND collected_at >= %s
            ORDER BY collected_at DESC
            LIMIT 20
            """,
            (instance_id, since),
        )

        latest_lock = lock_trend[0]["lock_waits"] if lock_trend else None
        max_lock = max((r["lock_waits"] for r in lock_trend), default=0)

        if latest_lock is not None:
            findings.append(
                f"当前 lock_waits={latest_lock}，近 {minutes}min 峰值={max_lock}"
            )
        else:
            findings.append(f"近 {minutes}min 内无 lock_waits 指标数据")

        # ── 2. 历史锁相关 Incident（DBMaster incidents 表）──────────────────
        lock_incidents = db_mod.fetchall(
            """
            SELECT title, description, severity, created_at
            FROM incidents
            WHERE instance_id = %s
              AND (title LIKE '%锁%' OR title LIKE '%lock%' OR title LIKE '%deadlock%')
            ORDER BY created_at DESC
            LIMIT 5
            """,
            (instance_id,),
        )

        if lock_incidents:
            findings.append(
                f"历史上发生过 {len(lock_incidents)} 次锁相关告警，"
                f"最近一次: {lock_incidents[0]['title']} （{lock_incidents[0]['created_at']}）"
            )

        # ── 3. 尝试 Go Agent 实时获取死锁信息 ────────────────────────────
        live_lock_waits = []
        deadlock_section = None
        try:
            from tools._agent_client import agent_innodb_status, agent_locks
            innodb_status = agent_innodb_status(instance_id)
            deadlock_section = self._parse_deadlock_section(innodb_status)
            if deadlock_section:
                findings.append("检测到最近的死锁记录（来自 INNODB STATUS）")
            live_lock_waits = agent_locks(instance_id)
            if live_lock_waits:
                findings.append(f"实时检测到 {len(live_lock_waits)} 个活跃锁等待")
        except Exception:
            findings.append(
                "补充计划：将 InnoDB 死锁日志解析结果纳入 DBMaster 采集，"
                "以便在无 Go Agent 时也能查看历史死锁详情"
            )

        if not findings:
            findings.append("未检测到锁等待或死锁问题")

        return ToolExecutionResult(
            status="success",
            data={
                "lock_waits_trend": lock_trend,
                "latest_lock_waits": latest_lock,
                "max_lock_waits": max_lock,
                "lock_incidents_history": lock_incidents,
                "latest_deadlock": deadlock_section,
                "live_lock_waits": live_lock_waits,
                "findings": findings,
            },
        )

    @staticmethod
    def _parse_deadlock_section(innodb_status: str) -> str | None:
        pattern = (
            r"[-]+\nLATEST DETECTED DEADLOCK\n[-]+\n"
            r"(.*?)"
            r"(?=\n[-]+\n[A-Z]|\Z)"
        )
        match = re.search(pattern, innodb_status, re.DOTALL)
        if match:
            return match.group(1).strip()
        return None
