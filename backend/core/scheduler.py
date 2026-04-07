"""APScheduler 定时任务管理器"""
import logging
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None


def get_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = BackgroundScheduler(daemon=True)
    return _scheduler


def start_scheduler() -> None:
    s = get_scheduler()
    if not s.running:
        s.start()
        logger.info("APScheduler 已启动")


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("APScheduler 已停止")
    _scheduler = None


def add_job(func, interval_seconds: int, job_id: str, **kwargs) -> None:
    """添加周期性定时任务"""
    s = get_scheduler()
    if s.get_job(job_id):
        s.remove_job(job_id)
    s.add_job(
        func,
        trigger=IntervalTrigger(seconds=interval_seconds),
        id=job_id,
        replace_existing=True,
        **kwargs,
    )
    logger.info("已添加定时任务 %s，间隔 %ds", job_id, interval_seconds)
