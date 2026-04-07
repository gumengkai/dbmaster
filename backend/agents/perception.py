"""PerceptionAgent — 定时采集 + 异常检测 + 健康评分"""
import uuid
import json
import logging
from datetime import datetime, timedelta

from agents.base_agent import BaseAgent, AgentTask, AgentTaskResult
from core.event_bus import EventBus
from models import db as db_mod

logger = logging.getLogger(__name__)

# 指标数据超过此时间（秒）视为过期，不触发告警
_STALE_SECONDS = 300


class PerceptionAgent(BaseAgent):
    agent_id = "perception_agent"

    def __init__(self, event_bus: EventBus, tool_registry, config):
        self._config = config
        super().__init__(event_bus, tool_registry)

    def subscribed_events(self) -> list[str]:
        return ["COLLECT_REQUEST"]

    def handle_task(self, task: AgentTask) -> AgentTaskResult:
        if task.task_type == "COLLECT_REQUEST":
            return self._handle_collect_request(task)
        return AgentTaskResult(status="failure", error=f"未知任务类型 {task.task_type}")

    def _handle_collect_request(self, task: AgentTask) -> AgentTaskResult:
        """处理手动采集请求"""
        instance_id = task.instance_id or task.payload.get("instance_id")
        if not instance_id:
            return AgentTaskResult(status="failure", error="缺少 instance_id")
        self.run_detection_for_instance(instance_id)
        return AgentTaskResult(status="success", data={"instance_id": instance_id})

    def run_anomaly_detection(self) -> None:
        """定时任务：对所有 active 实例执行异常检测"""
        instances = db_mod.fetchall(
            "SELECT id FROM instances WHERE status='active'"
        )
        for inst in instances:
            try:
                self.run_detection_for_instance(inst["id"])
            except Exception:
                logger.exception("异常检测失败: instance=%s", inst["id"])

    def run_detection_for_instance(self, instance_id: str) -> list[dict]:
        """对单个实例执行所有阈值检测，返回触发的告警列表"""
        thresholds = self._config.thresholds
        triggered = []
        now = datetime.now()
        stale_cutoff = (now - timedelta(seconds=_STALE_SECONDS)).isoformat()

        # ── 1. 瞬时指标检测（cpu/mem/lock/replication）────────────────
        # 只使用 _STALE_SECONDS 内的新鲜数据；超时则跳过，不误报
        instant_checks = [
            ("cpu_pct", thresholds.get("cpu_usage_pct", 80), "CPU使用率过高"),
            ("mem_pct", thresholds.get("memory_usage_pct", 85), "内存使用率过高"),
            ("lock_waits", thresholds.get("lock_wait_count", 5), "锁等待数过多"),
            ("replication_lag", thresholds.get("replication_lag_seconds", 30), "复制延迟过高"),
        ]

        firing_titles: set[str] = set()  # 本轮仍在触发的告警标题

        for metric_type, threshold, title in instant_checks:
            row = db_mod.fetchone(
                "SELECT metric_value, collected_at FROM metrics "
                "WHERE instance_id=? AND metric_type=? AND collected_at >= ? "
                "ORDER BY collected_at DESC LIMIT 1",
                (instance_id, metric_type, stale_cutoff),
            )
            if row and row["metric_value"] > threshold:
                firing_titles.add(title)
                incident = self._create_incident(
                    instance_id=instance_id,
                    title=title,
                    description=f"{metric_type} = {row['metric_value']:.2f} 超过阈值 {threshold}",
                    severity=self._calc_severity(row["metric_value"], threshold),
                    trigger_metrics={metric_type: row["metric_value"]},
                )
                triggered.append(incident)
                self.publish_event("INCIDENT_CREATED", {
                    "incident_id": incident["id"],
                    "instance_id": instance_id,
                    "severity": incident["severity"],
                })

        # ── 2. 慢查询检测（时间窗口计数，而非累计计数器）─────────────
        # 使用最近 check_interval 时间窗口内实际发生的慢查询记录数
        # 注意：executed_at 统一存 UTC，window_start 也必须用 UTC
        slow_threshold = thresholds.get("slow_query_count", 10)
        window_seconds = getattr(self._config, "check_interval_seconds", 60) * 5  # 5个检测周期
        window_start = (datetime.utcnow() - timedelta(seconds=window_seconds)).isoformat()
        slow_title = "慢查询数量过多"

        recent_slow = db_mod.fetchone(
            "SELECT COUNT(*) as cnt FROM slow_queries "
            "WHERE instance_id=? AND executed_at >= ?",
            (instance_id, window_start),
        )
        recent_slow_count = (recent_slow or {}).get("cnt", 0)

        if recent_slow_count > slow_threshold:
            firing_titles.add(slow_title)
            incident = self._create_incident(
                instance_id=instance_id,
                title=slow_title,
                description=(
                    f"最近 {window_seconds // 60} 分钟内发生 {recent_slow_count} 条慢查询，"
                    f"超过阈值 {slow_threshold}"
                ),
                severity=self._calc_severity(recent_slow_count, slow_threshold),
                trigger_metrics={"recent_slow_query_count": recent_slow_count},
            )
            triggered.append(incident)
            self.publish_event("INCIDENT_CREATED", {
                "incident_id": incident["id"],
                "instance_id": instance_id,
                "severity": incident["severity"],
            })

        # ── 3. 锁等待检测：优先 Go Agent 实时检测，兜底用累计计数器 delta ──
        lock_title = "锁等待数过多"
        lock_threshold = max(1, thresholds.get("lock_wait_count", 5) // 5)
        lock_detected = False
        try:
            from tools._agent_client import agent_locks
            lock_rows = agent_locks(instance_id)
            lock_count = len(lock_rows)
            logger.debug("实时锁等待检测: instance=%s count=%d threshold=%d", instance_id, lock_count, lock_threshold)
            if lock_count >= lock_threshold:
                lock_detected = True
                firing_titles.add(lock_title)
                incident = self._create_incident(
                    instance_id=instance_id,
                    title=lock_title,
                    description=f"当前活跃锁等待 {lock_count} 个，超过阈值 {lock_threshold}",
                    severity=self._calc_severity(lock_count, lock_threshold),
                    trigger_metrics={"active_lock_waits": lock_count},
                )
                triggered.append(incident)
                self.publish_event("INCIDENT_CREATED", {
                    "incident_id": incident["id"],
                    "instance_id": instance_id,
                    "severity": incident["severity"],
                })
        except Exception as e:
            logger.warning("实时锁等待检测失败 instance=%s: %s", instance_id, e)

        # 兜底：innodb_row_lock_waits 累计计数器 delta 检测
        # Go Agent 采集 Innodb_row_lock_waits（累积值），取最新两条计算增量
        if not lock_detected:
            try:
                lock_rows_db = db_mod.fetchall(
                    "SELECT metric_value FROM metrics "
                    "WHERE instance_id=? AND metric_type='innodb_row_lock_waits' "
                    "ORDER BY collected_at DESC LIMIT 2",
                    (instance_id,),
                )
                if len(lock_rows_db) >= 2:
                    delta = lock_rows_db[0]["metric_value"] - lock_rows_db[1]["metric_value"]
                    logger.debug("innodb_row_lock_waits delta=%s instance=%s", delta, instance_id)
                    if delta >= lock_threshold:
                        firing_titles.add(lock_title)
                        incident = self._create_incident(
                            instance_id=instance_id,
                            title=lock_title,
                            description=f"最近采集周期 innodb_row_lock_waits 增加 {delta:.0f}，超过阈值 {lock_threshold}",
                            severity=self._calc_severity(delta, lock_threshold),
                            trigger_metrics={"innodb_row_lock_waits_delta": delta},
                        )
                        triggered.append(incident)
                        self.publish_event("INCIDENT_CREATED", {
                            "incident_id": incident["id"],
                            "instance_id": instance_id,
                            "severity": incident["severity"],
                        })
            except Exception as e:
                logger.warning("innodb_row_lock_waits delta 检测失败 instance=%s: %s", instance_id, e)

        # ── 4. 自动恢复：关闭不再触发的告警 ─────────────────────────
        self._auto_resolve_incidents(instance_id, firing_titles)

        # 更新健康度评分
        health_score = self._calc_health_score(instance_id)
        db_mod.execute(
            "UPDATE instances SET health_score=?, updated_at=? WHERE id=?",
            (health_score, self._now(), instance_id),
        )
        self.publish_event("HEALTH_UPDATED", {
            "instance_id": instance_id,
            "health_score": health_score,
        })
        return triggered

    def _auto_resolve_incidents(self, instance_id: str, firing_titles: set[str]) -> None:
        """将已不再触发的活跃告警自动关闭（含 open/diagnosing/acknowledged 状态）"""
        active_incidents = db_mod.fetchall(
            "SELECT id, title FROM incidents "
            "WHERE instance_id=? AND status IN ('open','diagnosing','acknowledged')",
            (instance_id,),
        )
        now = self._now()
        for inc in active_incidents:
            if inc["title"] not in firing_titles:
                db_mod.execute(
                    "UPDATE incidents SET status='resolved', resolved_at=?, updated_at=? WHERE id=?",
                    (now, now, inc["id"]),
                )
                logger.info("告警自动恢复: instance=%s title=%s", instance_id, inc["title"])

    # 同一实例+标题的告警，在此窗口内不重复写入（即使上次已 resolved）
    _DEDUP_WINDOW_SECONDS = 300  # 5 分钟

    def _create_incident(self, instance_id: str, title: str, description: str,
                         severity: str, trigger_metrics: dict) -> dict:
        now = datetime.now()

        # 1. 存在活跃告警 → 直接复用，不重复写入
        existing_active = db_mod.fetchone(
            "SELECT id, severity FROM incidents "
            "WHERE instance_id=? AND title=? AND status IN ('open','diagnosing','acknowledged')",
            (instance_id, title),
        )
        if existing_active:
            return existing_active

        # 2. 5 分钟内已创建过同类告警（即使已 resolved）→ 抑制，不重复写入
        dedup_cutoff = (now - timedelta(seconds=self._DEDUP_WINDOW_SECONDS)).isoformat()
        recent = db_mod.fetchone(
            "SELECT id, severity FROM incidents "
            "WHERE instance_id=? AND title=? AND created_at >= ?",
            (instance_id, title, dedup_cutoff),
        )
        if recent:
            logger.debug("告警抑制（5min内重复）: instance=%s title=%s", instance_id, title)
            return recent

        # 3. 写入新告警
        now_str = now.isoformat()
        incident_id = str(uuid.uuid4())
        db_mod.execute(
            "INSERT INTO incidents(id,instance_id,title,description,severity,status,trigger_metrics,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (incident_id, instance_id, title, description, severity, "open",
             json.dumps(trigger_metrics), now_str, now_str),
        )
        return {"id": incident_id, "title": title, "severity": severity}

    @staticmethod
    def _calc_severity(value: float, threshold: float) -> str:
        ratio = value / threshold
        if ratio >= 1.5:
            return "critical"
        if ratio >= 1.2:
            return "high"
        if ratio >= 1.0:
            return "medium"
        return "low"

    def _calc_health_score(self, instance_id: str) -> int:
        """基于最近指标计算健康度 0-100"""
        thresholds = self._config.thresholds
        score = 100
        now = datetime.now()
        stale_cutoff = (now - timedelta(seconds=_STALE_SECONDS)).isoformat()

        # 瞬时指标扣分（只使用新鲜数据）
        instant_deductions = [
            ("cpu_pct", thresholds.get("cpu_usage_pct", 80), 20),
            ("mem_pct", thresholds.get("memory_usage_pct", 85), 15),
            ("lock_waits", thresholds.get("lock_wait_count", 5), 20),
            ("replication_lag", thresholds.get("replication_lag_seconds", 30), 15),
        ]
        for metric_type, threshold, deduct in instant_deductions:
            row = db_mod.fetchone(
                "SELECT metric_value FROM metrics WHERE instance_id=? AND metric_type=? "
                "AND collected_at >= ? ORDER BY collected_at DESC LIMIT 1",
                (instance_id, metric_type, stale_cutoff),
            )
            if row and row["metric_value"] > threshold:
                score -= deduct

        # 慢查询扣分（时间窗口计数）
        window_seconds = getattr(self._config, "check_interval_seconds", 60) * 5
        window_start = (now - timedelta(seconds=window_seconds)).isoformat()
        slow_threshold = thresholds.get("slow_query_count", 10)
        recent_slow = db_mod.fetchone(
            "SELECT COUNT(*) as cnt FROM slow_queries "
            "WHERE instance_id=? AND executed_at >= ?",
            (instance_id, window_start),
        )
        if recent_slow and recent_slow["cnt"] > slow_threshold:
            score -= 15

        # 统计未解决告警
        open_count = db_mod.fetchone(
            "SELECT COUNT(*) as cnt FROM incidents WHERE instance_id=? AND status='open'",
            (instance_id,),
        )
        if open_count and open_count["cnt"] > 0:
            score -= min(open_count["cnt"] * 5, 15)

        return max(0, score)

    def _now(self) -> str:
        return datetime.utcnow().isoformat()
