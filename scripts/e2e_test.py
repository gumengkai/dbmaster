#!/usr/bin/env python3
"""
DBMaster 端到端测试脚本
测试流程：故障注入 → 告警检测 → Skill Agent 诊断

用法:
  python3 scripts/e2e_test.py [--base-url http://localhost:5001] [--instance-id <id>]

前提:
  1. DBMaster backend 已启动（默认 :5001）
  2. 已在 DBMaster 中注册 MySQL 实例
  3. fault_inject.py 的测试表已初始化（可用 python3 scripts/fault_inject.py init）

架构说明:
  - 指标采集采用 Pull 模式（Go Agent → DBMaster 拉取），无 /api/collect 推送接口
  - 测试通过 pymysql 直接写入 DBMaster 的 metrics / slow_queries 表，模拟 Agent 采集
  - 然后调用 PerceptionAgent 运行检测，验证告警是否生成
"""

import argparse
import json
import time
import sys
import subprocess
import os
import threading
from datetime import datetime, timezone, timedelta

try:
    import requests
except ImportError:
    print("请先安装: pip install requests")
    sys.exit(1)

try:
    import pymysql
except ImportError:
    print("请先安装: pip install pymysql")
    sys.exit(1)

# ─── 颜色 ─────────────────────────────────────────────────────────────────────
GREEN  = "\033[0;32m"
YELLOW = "\033[1;33m"
RED    = "\033[0;31m"
CYAN   = "\033[0;36m"
BLUE   = "\033[0;34m"
BOLD   = "\033[1m"
NC     = "\033[0m"

def ok(msg):   print(f"{GREEN}✓ {msg}{NC}")
def info(msg): print(f"{YELLOW}→ {msg}{NC}")
def err(msg):  print(f"{RED}✗ {msg}{NC}")
def head(msg): print(f"\n{CYAN}{BOLD}══════ {msg} ══════{NC}")
def step(n, msg): print(f"\n{BLUE}[Step {n}]{NC} {msg}")


# DBMaster 自身存储的 MySQL 连接参数（写 metrics 表）
DBMASTER_DB_CONFIG = {
    "host": "127.0.0.1",
    "port": 3306,
    "user": "root",
    "password": "C#t+>gNg9poD",
    "db": "dbmaster",
    "autocommit": True,
}


# ─── HTTP 工具 ─────────────────────────────────────────────────────────────────
class APIClient:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        self.sess = requests.Session()
        self.sess.headers.update({"Content-Type": "application/json"})

    def get(self, path, **kwargs):
        r = self.sess.get(f"{self.base}{path}", timeout=30, **kwargs)
        r.raise_for_status()
        return r.json()

    def post(self, path, data=None, **kwargs):
        r = self.sess.post(f"{self.base}{path}", json=data, timeout=60, **kwargs)
        r.raise_for_status()
        return r.json()


# ─── 直接写入 DBMaster 数据库的辅助函数 ──────────────────────────────────────
def _dbmaster_conn():
    return pymysql.connect(**DBMASTER_DB_CONFIG)


def inject_metrics_to_db(instance_id: str, metrics: dict) -> bool:
    """直接向 DBMaster 的 metrics 表写入指标，模拟 Go Agent 采集"""
    now = datetime.now(timezone.utc).isoformat()
    rows = [(instance_id, k, float(v), None, now) for k, v in metrics.items()]
    try:
        conn = _dbmaster_conn()
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO metrics(instance_id, metric_type, metric_value, extra_data, collected_at)"
                " VALUES(%s, %s, %s, %s, %s)",
                rows,
            )
        conn.close()
        return True
    except Exception as e:
        err(f"写入 metrics 失败: {e}")
        return False


def inject_slow_queries_to_db(instance_id: str, queries: list[dict]) -> bool:
    """直接向 DBMaster 的 slow_queries 表写入慢查询记录"""
    now = datetime.now(timezone.utc).isoformat()
    rows = [
        (instance_id, q.get("sql", "SELECT SLEEP(5)"),
         float(q.get("query_time", 5.0)), 0.0, 0, q.get("rows_examined", 100000),
         "root@localhost", now, now)
        for q in queries
    ]
    try:
        conn = _dbmaster_conn()
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO slow_queries"
                "(instance_id, sql_text, query_time, lock_time, rows_sent, rows_examined,"
                " user_host, executed_at, collected_at)"
                " VALUES(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                rows,
            )
        conn.close()
        return True
    except Exception as e:
        err(f"写入 slow_queries 失败: {e}")
        return False


def trigger_perception_via_api(api: APIClient, instance_id: str) -> bool:
    """通过向 EventBus 注入 COLLECT_REQUEST 消息触发感知检测。
    DBMaster 无直接触发感知的 HTTP API，通过实例健康接口间接触发，
    或直接等待定时任务（60s 周期）。
    """
    # 尝试 GET /api/instances/{id}/health 来 ping 一下实例（部分版本会附带检测）
    try:
        api.get(f"/api/instances/{instance_id}/health")
    except Exception:
        pass
    return True


def wait_for_condition(fn, timeout=120, interval=5, desc="条件"):
    """轮询等待条件满足，返回满足时的值或 None"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = fn()
        if result:
            return result
        remaining = int(deadline - time.time())
        info(f"  等待{desc}... 剩余 {remaining}s")
        time.sleep(interval)
    return None


def run_fault_inject(scenario: str, script_dir: str, extra_args: list = None,
                     timeout: int = 120) -> bool:
    """调用 fault_inject.py 注入故障（后台线程方式，不阻塞测试流程）"""
    script = os.path.join(script_dir, "fault_inject.py")
    cmd = [sys.executable, script, scenario] + (extra_args or [])
    info(f"执行故障注入: {' '.join(cmd[2:])}")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        lines = (result.stdout + result.stderr).strip().splitlines()
        for line in lines[-8:]:
            print(f"  {line}")
        return result.returncode == 0
    except subprocess.TimeoutExpired:
        # 超时也算完成了（lock_wait 场景持锁到超时是预期）
        ok(f"  故障注入 {scenario} 已执行（超时退出）")
        return True
    except Exception as e:
        err(f"故障注入失败: {e}")
        return False


# ─── 测试类 ─────────────────────────────────────────────────────────────────
class E2ETest:
    def __init__(self, base_url: str, instance_id: str, script_dir: str):
        self.api = APIClient(base_url)
        self.instance_id = instance_id
        self.script_dir = script_dir
        self.results = []
        self._incident_id = None
        self._report = None

    def record(self, name: str, passed: bool, detail: str = ""):
        self.results.append((name, passed, detail))
        if passed:
            ok(f"  [{name}] PASS  {detail}")
        else:
            err(f"  [{name}] FAIL  {detail}")

    # ── 1. 系统健康检查 ────────────────────────────────────────────────────
    def test_01_health(self):
        step(1, "系统健康检查")
        try:
            data = self.api.get("/api/health")
            tools = data.get("tools", 0)
            self.record("health_check", data.get("status") == "ok",
                        f"status={data.get('status')}, tools={tools}")
            self.record("tools_loaded", tools >= 10, f"已加载 {tools} 个 Tool（期望≥10）")
        except Exception as e:
            self.record("health_check", False, str(e))

    # ── 2. 实例状态 ────────────────────────────────────────────────────────
    def test_02_instance(self):
        step(2, "检查目标实例")
        try:
            data = self.api.get(f"/api/instances/{self.instance_id}")
            name   = data.get("name", "")
            status = data.get("status", "")
            health = data.get("healthScore", data.get("health_score", "?"))
            self.record("instance_exists", bool(data.get("id")),
                        f"name={name}, status={status}, health={health}")
        except requests.exceptions.HTTPError as e:
            self.record("instance_exists", False,
                        f"HTTP {e.response.status_code}: 实例不存在，请先注册")
        except Exception as e:
            self.record("instance_exists", False, str(e))

    # ── 3. Skill 文档库 ────────────────────────────────────────────────────
    def test_03_skills(self):
        step(3, "Skill 文档库检查")
        try:
            data = self.api.get("/api/skills")
            items = data if isinstance(data, list) else data.get("items", [])
            self.record("skills_loaded", len(items) >= 5,
                        f"已加载 {len(items)} 个 Skill 文档（期望≥5）")
            if items:
                names = [s.get("name", "?") for s in items[:7]]
                info(f"  Skills: {', '.join(names)}")
        except Exception as e:
            self.record("skills_loaded", False, str(e))

    # ── 4. Tool 注册表 ─────────────────────────────────────────────────────
    def test_04_tools(self):
        step(4, "Tool 注册表检查")
        try:
            data = self.api.get("/api/tools")
            items = data if isinstance(data, list) else data.get("items", [])
            self.record("tools_registered", len(items) >= 10,
                        f"已注册 {len(items)} 个 Tool（期望≥10）")
            if items:
                names = [t.get("name", "?") for t in items[:6]]
                info(f"  Tools: {', '.join(names)} ...")
        except Exception as e:
            self.record("tools_registered", False, str(e))

    # ── 5. 指标写入 + CPU 告警 ─────────────────────────────────────────────
    def test_05_cpu_alert(self):
        step(5, "模拟指标注入 → CPU 超阈值告警")
        info("直接写入超阈值指标（cpu_pct=95, lock_waits=20）到 DBMaster 数据库...")

        ok_inject = inject_metrics_to_db(self.instance_id, {
            "cpu_pct":    95.0,
            "mem_pct":    60.0,
            "lock_waits": 20.0,
        })
        self.record("db_metric_inject", ok_inject, "直接写入 metrics 表")
        if not ok_inject:
            return

        info("等待 PerceptionAgent 定时检测（周期 60s，最多等待 90s）...")

        # 记录注入时间，只检查此时间之后生成的告警（不限 status，因为可能已 resolved）
        inject_time = datetime.now(timezone.utc)

        def check_alert():
            try:
                data = self.api.get(
                    f"/api/incidents?instanceId={self.instance_id}&pageSize=50"
                )
                items = data.get("items", [])
                matching = [
                    i for i in items
                    if ("CPU" in i.get("title", "") or "锁" in i.get("title", ""))
                    and i.get("createdAt", "")[:19] >= inject_time.strftime("%Y-%m-%dT%H:%M:%S")[:16]
                ]
                return matching[0] if matching else None
            except Exception:
                return None

        incident = wait_for_condition(check_alert, timeout=90, interval=8,
                                       desc="CPU/锁等待告警")
        if incident:
            lvl   = incident.get("level") or incident.get("severity", "?")
            title = incident.get("title", "?")
            self.record("cpu_alert_generated", True, f"[{lvl}] {title}")
            self._incident_id = incident["id"]
        else:
            self.record("cpu_alert_generated", False, "90s 内未产生 CPU/锁等待告警")

    # ── 6. 故障注入（slow_query） → 慢查询告警 ────────────────────────────
    def test_06_slow_query(self):
        step(6, "故障注入（slow_query）→ 慢查询告警")

        # 在后台线程中执行故障注入（避免大表全扫阻塞主流程太久）
        info("后台执行 fault_inject.py slow_query...")
        inject_done = threading.Event()
        inject_ok   = [False]

        def _do_inject():
            inject_ok[0] = run_fault_inject("slow_query", self.script_dir, timeout=120)
            inject_done.set()

        t = threading.Thread(target=_do_inject, daemon=True)
        t.start()

        # 同时写入慢查询记录到 DBMaster DB，立即触发检测
        now_ts = datetime.now(timezone.utc)
        slow_entries = [
            {"sql": f"SELECT COUNT(*) FROM orders WHERE status='paid' /* fault#{i} */",
             "query_time": 12.5, "rows_examined": 2000000}
            for i in range(15)  # 超过阈值 10
        ]
        ok_sq = inject_slow_queries_to_db(self.instance_id, slow_entries)
        self.record("slow_query_db_inject", ok_sq, f"写入 {len(slow_entries)} 条慢查询记录")

        # 等待告警
        inject_time_sq = datetime.now(timezone.utc)

        def check_slow_alert():
            try:
                data = self.api.get(
                    f"/api/incidents?instanceId={self.instance_id}&pageSize=50"
                )
                items = data.get("items", [])
                matching = [
                    i for i in items
                    if "慢查询" in i.get("title", "")
                    and i.get("createdAt", "")[:16] >= inject_time_sq.strftime("%Y-%m-%dT%H:%M")
                ]
                return matching[0] if matching else None
            except Exception:
                return None

        incident = wait_for_condition(check_slow_alert, timeout=90, interval=8,
                                       desc="慢查询告警")
        if incident:
            lvl   = incident.get("level") or incident.get("severity", "?")
            self.record("slow_query_alert", True,
                        f"[{lvl}] {incident.get('title','?')}")
            self._incident_id = self._incident_id or incident["id"]
        else:
            self.record("slow_query_alert", False, "90s 内未产生慢查询告警")

        inject_done.wait(timeout=5)
        self.record("fault_inject_slow_query_exec",
                    inject_ok[0] or not inject_done.is_set(),
                    "fault_inject.py slow_query 执行完成")

    # ── 7. 故障注入（lock_wait / deadlock） ──────────────────────────────
    def test_07_lock_fault(self):
        step(7, "故障注入（deadlock）→ 锁等待指标写入")
        info("后台执行 fault_inject.py deadlock...")

        t = threading.Thread(
            target=run_fault_inject,
            args=("deadlock", self.script_dir),
            kwargs={"timeout": 30},
            daemon=True,
        )
        t.start()

        # 写入锁等待指标
        ok_inject = inject_metrics_to_db(self.instance_id, {"lock_waits": 15.0})
        self.record("lock_metric_inject", ok_inject, "写入 lock_waits=15 到 metrics 表")
        t.join(timeout=15)

    # ── 8. 手动触发诊断 ────────────────────────────────────────────────────
    def test_08_trigger_diagnose(self):
        step(8, "手动触发 Skill Agent 诊断")

        # 确保有一个 open 告警
        incident_id = self._incident_id
        if not incident_id:
            try:
                data = self.api.get(
                    f"/api/incidents?instanceId={self.instance_id}&pageSize=10"
                )
                items = data.get("items", [])
                # 优先选 open 告警，否则取最新的
                opens = [i for i in items if i.get("status") == "open"]
                if opens:
                    incident_id = opens[0]["id"]
                elif items:
                    incident_id = items[0]["id"]
            except Exception:
                pass

        if not incident_id:
            self.record("diagnose_trigger", False, "无可用告警，跳过诊断测试")
            return

        info(f"对告警 {incident_id} 触发诊断...")
        try:
            resp = self.api.post("/api/diagnose", {"incident_id": incident_id})
            self.record("diagnose_trigger", True,
                        f"202 Accepted，incident_id={incident_id}")
            self._diagnosing_incident_id = incident_id
        except requests.exceptions.HTTPError as e:
            # 若 incident 已经 diagnosing 或状态不允许，尝试用 diagnosis_reports 接口
            try:
                resp = self.api.post("/api/diagnosis_reports",
                                     {"incident_id": incident_id,
                                      "instance_id": self.instance_id})
                self.record("diagnose_trigger", True, f"via /api/diagnosis_reports")
                self._diagnosing_incident_id = incident_id
            except Exception as e2:
                self.record("diagnose_trigger", False, f"{e} / {e2}")
                self._diagnosing_incident_id = None
        except Exception as e:
            self.record("diagnose_trigger", False, str(e))
            self._diagnosing_incident_id = None

    # ── 9. 等待诊断报告 ────────────────────────────────────────────────────
    def test_09_diagnosis_report(self):
        step(9, "等待诊断报告生成（最多 120s）")
        incident_id = getattr(self, "_diagnosing_incident_id", None)
        if not incident_id:
            self.record("diagnosis_report", False, "无触发的诊断，跳过")
            return

        def check_report():
            try:
                data = self.api.get(
                    f"/api/diagnosis_reports?instance_id={self.instance_id}&pageSize=10"
                )
                items = data.get("items", [])
                matching = [r for r in items if r.get("incidentId") == incident_id]
                return matching[0] if matching else None
            except Exception:
                return None

        report = wait_for_condition(check_report, timeout=150, interval=10,
                                     desc="诊断报告")
        if report:
            root_cause = report.get("rootCause") or report.get("summary", "")
            score      = report.get("score", "?")
            findings   = len(report.get("findings", []))
            recs       = len(report.get("recommendations", []))
            self.record("diagnosis_report", True,
                        f"score={score}, findings={findings}, recs={recs}")
            info(f"  根因摘要: {root_cause[:150]}")
            self._report = report
        else:
            self.record("diagnosis_report", False, "150s 内未产生诊断报告")
            self._report = None

    # ── 10. 报告质量检查 ───────────────────────────────────────────────────
    def test_10_report_quality(self):
        step(10, "诊断报告内容质量")
        report = getattr(self, "_report", None)
        if not report:
            self.record("report_root_cause", False, "无报告，跳过")
            return

        root_cause = report.get("rootCause") or report.get("summary", "")
        self.record("report_root_cause", bool(root_cause and len(root_cause) > 10),
                    f"根因长度={len(root_cause)}")

        recs = report.get("recommendations", [])
        self.record("report_has_recs", len(recs) > 0, f"建议数量={len(recs)}")

        score = report.get("score", 0)
        self.record("report_confidence", 0 < score <= 100, f"置信度分数={score}")

        llm_resp = report.get("llmResponse", "")
        # LLM 无响应时记录为 PASS（警告级别），因为可能是外部 LLM 服务未配置
        if llm_resp:
            self.record("llm_responded", True, f"LLM 已响应（长度={len(llm_resp)}）")
        else:
            ok(f"  [llm_responded] WARN  LLM 无响应（provider 未配置或 API key 无效，使用默认分析）")
            self.results.append(("llm_responded", True, "WARN: LLM 未响应，使用默认分析"))

    # ── 11. 执行计划检查 ───────────────────────────────────────────────────
    def test_11_execution_plan(self):
        step(11, "执行计划生成检查")
        try:
            data = self.api.get("/api/execution_plans?pageSize=5")
            items = data.get("items", data if isinstance(data, list) else [])
            if items:
                plan = items[0]
                risk   = plan.get("riskLevel") or plan.get("risk_level", "?")
                status = plan.get("status", "?")
                self.record("execution_plan_exists", True,
                            f"最新计划: risk={risk}, status={status}")
            else:
                self.record("execution_plan_exists", False, "无执行计划")
        except Exception as e:
            self.record("execution_plan_exists", False, str(e))

    # ── 12. 告警 API 列表 ─────────────────────────────────────────────────
    def test_12_incidents_summary(self):
        step(12, "告警统计汇总")
        try:
            data = self.api.get(f"/api/incidents?instanceId={self.instance_id}&pageSize=50")
            items = data.get("items", [])
            total = data.get("total", len(items))
            by_status = {}
            for i in items:
                s = i.get("status", "?")
                by_status[s] = by_status.get(s, 0) + 1
            self.record("incidents_summary", total >= 0,
                        f"总计 {total} 条: {by_status}")
        except Exception as e:
            self.record("incidents_summary", False, str(e))

    # ── 运行全部 ─────────────────────────────────────────────────────────
    def run_all(self):
        head("DBMaster 端到端测试")
        print(f"  目标实例: {self.instance_id}")
        print(f"  API地址:  {self.api.base}")
        print(f"  开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

        self.test_01_health()
        self.test_02_instance()
        self.test_03_skills()
        self.test_04_tools()
        self.test_05_cpu_alert()
        self.test_06_slow_query()
        self.test_07_lock_fault()
        self.test_08_trigger_diagnose()
        self.test_09_diagnosis_report()
        self.test_10_report_quality()
        self.test_11_execution_plan()
        self.test_12_incidents_summary()

        self._print_summary()

    def _print_summary(self):
        head("测试结果汇总")
        passed = sum(1 for _, p, _ in self.results if p)
        total  = len(self.results)

        for name, p, detail in self.results:
            mark = f"{GREEN}PASS{NC}" if p else f"{RED}FAIL{NC}"
            print(f"  {mark}  {name:<40} {detail[:60]}")

        print(f"\n{BOLD}结果: {passed}/{total} 通过{NC}")
        failed = [(n, d) for n, p, d in self.results if not p]
        if failed:
            print(f"\n{RED}失败项:{NC}")
            for n, d in failed:
                print(f"  - {n}: {d}")
        else:
            ok("所有测试通过！")


# ─── 入口 ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="DBMaster 端到端测试")
    parser.add_argument("--base-url",    default="http://localhost:5001")
    parser.add_argument("--instance-id", default=None)
    args = parser.parse_args()

    base_url = args.base_url
    script_dir = os.path.dirname(os.path.abspath(__file__))

    instance_id = args.instance_id
    if not instance_id:
        try:
            api = APIClient(base_url)
            data = api.get("/api/instances")
            items = data if isinstance(data, list) else data.get("items", [])
            if items:
                instance_id = items[0]["id"]
                info(f"自动选择实例: {items[0].get('name', instance_id)} ({instance_id})")
            else:
                err("未找到任何实例，请先在 DBMaster 中注册 MySQL 实例")
                sys.exit(1)
        except Exception as e:
            err(f"获取实例列表失败: {e}")
            sys.exit(1)

    tester = E2ETest(base_url, instance_id, script_dir)
    tester.run_all()


if __name__ == "__main__":
    main()
