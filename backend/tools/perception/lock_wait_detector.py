"""lock_wait_detector — 优先读 DBMaster metrics 表的 lock_waits 指标，降级到 Go Agent 实时查询"""
from datetime import datetime, timedelta

from models import db as db_mod
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult


class LockWaitDetector(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="lock_wait_detector",
            category="perception",
            description="检测 InnoDB 锁等待：读取已采集的 lock_waits 指标趋势，并尝试获取实时阻塞链",
            risk_level="low",
            tags=["lock", "innodb", "blocking"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        instance_id = params.get("instance_id")
        minutes = int(params.get("minutes", 30))  # 指标趋势窗口，默认 30 分钟
        since = (datetime.utcnow() - timedelta(minutes=minutes)).isoformat()

        if not instance_id:
            return ToolExecutionResult(status="failure", error="缺少 instance_id")

        # ── 1. 查 DBMaster 已采集的 lock_waits 指标趋势 ─────────────────────
        trend_rows = db_mod.fetchall(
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

        max_lock_waits = max((r["lock_waits"] for r in trend_rows), default=0)
        latest_lock_waits = trend_rows[0]["lock_waits"] if trend_rows else None

        findings = []
        if latest_lock_waits is not None:
            if latest_lock_waits > 0:
                findings.append(f"当前 lock_waits={latest_lock_waits}，近 {minutes}min 峰值={max_lock_waits}")
            else:
                findings.append(f"近 {minutes}min 内 lock_waits 均为 0，无明显锁等待")

        # ── 2. 尝试 Go Agent 获取实时阻塞链（可选增强） ────────────────────
        live_lock_waits = []
        try:
            from tools._agent_client import agent_locks
            live_lock_waits = agent_locks(instance_id)
            if live_lock_waits:
                findings.append(f"实时检测到 {len(live_lock_waits)} 个活跃锁等待阻塞链")
        except Exception:
            pass  # Go Agent 不可达时静默降级，不影响指标数据

        return ToolExecutionResult(
            status="success",
            data={
                "lock_waits_trend": trend_rows,
                "latest_lock_waits": latest_lock_waits,
                "max_lock_waits_in_window": max_lock_waits,
                "live_lock_waits": live_lock_waits,
                "live_count": len(live_lock_waits),
                "findings": findings,
            },
        )
