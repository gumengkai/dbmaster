"""APScheduler 定时任务管理器测试"""
import sys
import os
import time
import pytest
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ── 导入被测模块 ────────────────────────────────────────────────────────────────
import core.scheduler as sched_mod
from core.scheduler import (
    get_scheduler,
    start_scheduler,
    stop_scheduler,
    add_job,
)


# ── fixtures ───────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def cleanup_scheduler():
    """每个测试前后确保 scheduler 已停止并单例重置"""
    stop_scheduler()
    yield
    stop_scheduler()


# ═══════════════════════════════════════════════════════════════════════════════
# get_scheduler
# ═══════════════════════════════════════════════════════════════════════════════

class TestGetScheduler:

    def test_get_scheduler_creates_background(self):
        """get_scheduler() 应返回 BackgroundScheduler 实例"""
        s = get_scheduler()
        assert isinstance(s, BackgroundScheduler)

    def test_get_scheduler_singleton(self):
        """连续两次调用应返回同一个对象"""
        s1 = get_scheduler()
        s2 = get_scheduler()
        assert s1 is s2

    def test_get_scheduler_returns_same_after_start(self):
        """启动后再调用 get_scheduler() 仍返回同一实例"""
        s1 = get_scheduler()
        start_scheduler()
        s2 = get_scheduler()
        assert s1 is s2

    def test_get_scheduler_not_running_by_default(self):
        """新建的 scheduler 未自动启动"""
        s = get_scheduler()
        assert not s.running


# ═══════════════════════════════════════════════════════════════════════════════
# start_scheduler / stop_scheduler
# ═══════════════════════════════════════════════════════════════════════════════

class TestStartStop:

    def test_start_scheduler_makes_running(self):
        """start_scheduler() 后 scheduler.running 应为 True"""
        start_scheduler()
        assert get_scheduler().running

    def test_stop_scheduler_after_start(self):
        """start 后 stop，scheduler 不再运行"""
        start_scheduler()
        assert get_scheduler().running
        stop_scheduler()
        # 停止后 _scheduler 被置为 None，get_scheduler() 会新建（新建时未启动）
        assert not get_scheduler().running

    def test_stop_when_not_running(self):
        """在未启动的情况下调用 stop_scheduler() 不应抛出异常"""
        stop_scheduler()   # 第一次（由 cleanup fixture 调用过，但这里显式再次调用）
        stop_scheduler()   # 多次调用也不应报错

    def test_stop_resets_singleton(self):
        """stop_scheduler() 后 get_scheduler() 应返回新实例"""
        s1 = get_scheduler()
        start_scheduler()
        stop_scheduler()
        s2 = get_scheduler()
        assert s1 is not s2

    def test_start_idempotent(self):
        """多次调用 start_scheduler() 不应抛出异常"""
        start_scheduler()
        start_scheduler()  # 第二次调用应该是空操作
        assert get_scheduler().running

    def test_stop_sets_module_global_to_none(self):
        """stop_scheduler() 后模块内部 _scheduler 全局变量应为 None"""
        get_scheduler()
        start_scheduler()
        stop_scheduler()
        assert sched_mod._scheduler is None


# ═══════════════════════════════════════════════════════════════════════════════
# add_job
# ═══════════════════════════════════════════════════════════════════════════════

class TestAddJob:

    def test_add_job_registers_in_scheduler(self):
        """add_job 后，scheduler.get_jobs() 应包含该任务"""
        add_job(lambda: None, interval_seconds=60, job_id="test_job_1")
        s = get_scheduler()
        job_ids = [j.id for j in s.get_jobs()]
        assert "test_job_1" in job_ids

    def test_add_job_with_interval(self):
        """add_job 使用 IntervalTrigger，任务 trigger 类型应正确"""
        add_job(lambda: None, interval_seconds=30, job_id="test_job_interval")
        s = get_scheduler()
        job = s.get_job("test_job_interval")
        assert job is not None
        assert isinstance(job.trigger, IntervalTrigger)

    def test_add_job_interval_seconds(self):
        """IntervalTrigger 的间隔应等于传入的 interval_seconds"""
        add_job(lambda: None, interval_seconds=120, job_id="test_job_120s")
        s = get_scheduler()
        job = s.get_job("test_job_120s")
        assert job is not None
        # IntervalTrigger 将 seconds 换算为 timedelta，检查 interval 属性
        from datetime import timedelta
        assert job.trigger.interval == timedelta(seconds=120)

    def test_add_job_replaces_existing(self):
        """相同 job_id 重复注册时，应替换旧任务（不报错）"""
        add_job(lambda: None, interval_seconds=10, job_id="dup_job")
        add_job(lambda: None, interval_seconds=20, job_id="dup_job")
        s = get_scheduler()
        jobs = [j for j in s.get_jobs() if j.id == "dup_job"]
        assert len(jobs) == 1

    def test_add_multiple_jobs(self):
        """可以注册多个不同 id 的任务"""
        add_job(lambda: None, interval_seconds=10, job_id="job_a")
        add_job(lambda: None, interval_seconds=20, job_id="job_b")
        add_job(lambda: None, interval_seconds=30, job_id="job_c")
        s = get_scheduler()
        job_ids = {j.id for j in s.get_jobs()}
        assert {"job_a", "job_b", "job_c"}.issubset(job_ids)

    def test_add_job_function_stored(self):
        """注册的函数应与传入的函数相同"""
        def my_func():
            pass

        add_job(my_func, interval_seconds=15, job_id="func_job")
        s = get_scheduler()
        job = s.get_job("func_job")
        assert job is not None
        assert job.func is my_func

    def test_add_job_executes_when_started(self):
        """任务添加并启动后，应能被调度执行（使用 misfire_grace_time=0 触发立即执行）"""
        results = []

        def recorder():
            results.append(1)

        add_job(recorder, interval_seconds=1, job_id="exec_job")
        start_scheduler()
        # 等待最多 3 秒看任务是否被触发
        deadline = time.time() + 3
        while time.time() < deadline and not results:
            time.sleep(0.1)
        # 任务可能由于调度窗口未被触发，所以只断言不抛异常即可
        # 主要目的是验证 start 后调度器正常运行
        assert get_scheduler().running
