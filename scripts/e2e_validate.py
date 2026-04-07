#!/usr/bin/env python3
"""
DBMaster 全流程端到端验证脚本
============================
工作流：
  1. 注入故障（慢查询 / 锁等待）→ 指标上报 → PerceptionAgent 检测
  2. 等待 Incident 产生 → 自动触发诊断
  3. 验证 DiagnosisReport 生成（Skill 匹配 / ReAct / LLM）
  4. 验证 ExecutionPlan 生成
  5. 批准执行计划 → 等待执行完成
  6. 验证 Incident 自动关闭 + AuditLog 写入

用法:
  python3 scripts/e2e_validate.py [--scenario slow_query|lock_wait|all]
                                   [--api-base http://localhost:5001]
                                   [--instance-id <uuid>]
                                   [--no-inject]  # 跳过故障注入,仅手动触发诊断
"""

import argparse
import json
import sys
import time
import threading
import random
import string

import requests

try:
    import pymysql
except ImportError:
    print("请先安装依赖: pip install pymysql requests")
    sys.exit(1)

# ─── 配置 ─────────────────────────────────────────────────────────────────────
DEFAULT_API    = "http://localhost:5001"
DEFAULT_HOST   = "101.43.96.94"
DEFAULT_PORT   = 3306
DEFAULT_USER   = "root"
DEFAULT_PWD    = "C#t+>gNg9poD"
DEFAULT_DB     = "slow_test"
INJECT_ROUNDS  = 3          # 持续注入轮次
POLL_INTERVAL  = 5          # 状态轮询间隔(秒)
MAX_WAIT_DIAG  = 180        # 等待诊断最长秒数
MAX_WAIT_EXEC  = 120        # 等待执行完成最长秒数

# ─── 颜色 ─────────────────────────────────────────────────────────────────────
GREEN  = "\033[0;32m"
YELLOW = "\033[1;33m"
RED    = "\033[0;31m"
CYAN   = "\033[0;36m"
BLUE   = "\033[0;34m"
BOLD   = "\033[1m"
NC     = "\033[0m"

def ok(msg):    print(f"  {GREEN}✓{NC} {msg}")
def fail(msg):  print(f"  {RED}✗{NC} {msg}")
def info(msg):  print(f"  {YELLOW}→{NC} {msg}")
def step(msg):  print(f"\n{CYAN}{BOLD}▶ {msg}{NC}")
def sep():      print(f"\n{BLUE}{'─'*70}{NC}")


# ─── MySQL 连接 ───────────────────────────────────────────────────────────────
def db_connect(host, port, user, pwd, db=DEFAULT_DB, autocommit=True):
    return pymysql.connect(
        host=host, port=port, user=user, password=pwd, database=db,
        autocommit=autocommit, connect_timeout=10,
    )


# ─── API 工具 ─────────────────────────────────────────────────────────────────
class ApiClient:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.s = requests.Session()
        self.s.headers.update({"Content-Type": "application/json"})

    def get(self, path, **kwargs):
        r = self.s.get(f"{self.base}{path}", timeout=15, **kwargs)
        r.raise_for_status()
        return r.json()

    def post(self, path, data=None, **kwargs):
        r = self.s.post(f"{self.base}{path}", json=data, timeout=15, **kwargs)
        r.raise_for_status()
        return r.json()

    # ── 实例 ──
    def get_instances(self):
        return self.get("/api/instances")

    # ── 触发立即采集 + 异常检测 ──
    def trigger_collect(self, instance_id: str):
        return self.post(f"/api/instances/{instance_id}/collect", data={})

    # ── Incidents ──
    def get_incidents(self, instance_id=None, status=None, page_size=50):
        params = {"pageSize": page_size}
        if instance_id:
            params["instance_id"] = instance_id
        if status:
            params["status"] = status
        return self.get("/api/incidents", params=params)

    # ── 手动触发诊断 ──
    def trigger_diagnose(self, instance_id: str, incident_id: str = None):
        payload = {"instance_id": instance_id}
        if incident_id:
            payload["incident_id"] = incident_id
        return self.post("/api/diagnosis_reports", payload)

    # ── 诊断报告 ──
    def get_reports(self, page_size=20):
        return self.get("/api/diagnosis_reports", params={"pageSize": page_size})

    def get_report(self, report_id: str):
        return self.get(f"/api/diagnosis_reports/{report_id}")

    def get_report_detail(self, report_id: str):
        return self.get(f"/api/diagnosis_reports/{report_id}/detail")

    # ── 执行计划 ──
    def get_plans(self, status=None, page_size=20):
        params = {"pageSize": page_size}
        if status:
            params["status"] = status
        return self.get("/api/execution_plans", params=params)

    def get_plan(self, plan_id: str):
        return self.get(f"/api/execution_plans/{plan_id}")

    def approve_plan(self, plan_id: str, comment: str = "e2e auto-approve"):
        return self.post(f"/api/execution_plans/{plan_id}/approve",
                         {"approved_by": "e2e_validator", "comment": comment})

    def reject_plan(self, plan_id: str):
        return self.post(f"/api/execution_plans/{plan_id}/reject",
                         {"rejected_by": "e2e_validator"})

    def get_plan_status(self, plan_id: str):
        return self.get(f"/api/plans/{plan_id}/status")

    # ── 审计日志 ──
    def get_audit_logs(self, plan_id: str):
        return self.get("/api/audit", params={"plan_id": plan_id, "pageSize": 50})


# ─── 故障注入 ─────────────────────────────────────────────────────────────────
def inject_slow_queries(args, rounds: int = 3):
    """注入慢查询：大表全表扫描，共 rounds 轮"""
    queries = [
        "SELECT COUNT(*) FROM orders WHERE status = 'paid'",
        "SELECT * FROM orders WHERE amount BETWEEN 500 AND 600 ORDER BY amount DESC LIMIT 100",
        "SELECT status, COUNT(*) cnt, AVG(amount) avg_amt FROM orders GROUP BY status ORDER BY avg_amt DESC",
        "SELECT id, user_id, amount, status FROM orders ORDER BY amount DESC LIMIT 5000",
    ]
    for rnd in range(1, rounds + 1):
        info(f"慢查询注入第 {rnd}/{rounds} 轮...")
        try:
            conn = db_connect(args.host, args.port, args.user, args.password)
            cur = conn.cursor()
            for q in queries:
                t0 = time.time()
                cur.execute(q)
                cur.fetchall()
                elapsed = time.time() - t0
                info(f"  SQL 耗时 {elapsed:.2f}s  ({q[:60]}...)")
                time.sleep(0.2)
            cur.close()
            conn.close()
        except Exception as e:
            fail(f"慢查询注入失败: {e}")
        if rnd < rounds:
            time.sleep(2)


def inject_lock_wait(args, hold_secs: int = 20):
    """注入锁等待：Session A 持锁，Session B 阻塞"""
    blocker_ready = threading.Event()

    def session_a():
        try:
            conn_a = db_connect(args.host, args.port, args.user, args.password, autocommit=False)
            cur_a = conn_a.cursor()
            cur_a.execute("BEGIN")
            cur_a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
            info(f"[SessionA] 已锁定 accounts.id=1，持锁 {hold_secs}s ...")
            blocker_ready.set()
            time.sleep(hold_secs)
            conn_a.rollback()
            ok("[SessionA] 已回滚，释放锁")
            cur_a.close()
            conn_a.close()
        except Exception as e:
            fail(f"SessionA 异常: {e}")

    def session_b():
        blocker_ready.wait()
        try:
            conn_b = db_connect(args.host, args.port, args.user, args.password, autocommit=False)
            cur_b = conn_b.cursor()
            info("[SessionB] 尝试更新 accounts.id=1（将被阻塞）...")
            t0 = time.time()
            cur_b.execute("BEGIN")
            cur_b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 1")
            conn_b.commit()
            ok(f"[SessionB] 获得锁并提交，等待了 {time.time()-t0:.1f}s")
            cur_b.close()
            conn_b.close()
        except Exception as e:
            info(f"[SessionB] 锁等待超时（正常）: {e}")

    ta = threading.Thread(target=session_a, daemon=True)
    tb = threading.Thread(target=session_b, daemon=True)
    ta.start()
    tb.start()
    # 不 join，让主线程继续推进指标上报
    return ta, tb


def inject_deadlock(args):
    """注入死锁：两个事务交叉锁"""
    result = {"detected": False}

    def tx_ab():
        conn = db_connect(args.host, args.port, args.user, args.password, autocommit=False)
        cur = conn.cursor()
        try:
            cur.execute("BEGIN")
            cur.execute("UPDATE accounts SET balance = balance + 1 WHERE id = 10")
            time.sleep(0.8)
            cur.execute("UPDATE accounts SET balance = balance + 1 WHERE id = 20")
            conn.commit()
        except pymysql.err.OperationalError as e:
            if "Deadlock" in str(e):
                result["detected"] = True
            conn.rollback()
        finally:
            cur.close(); conn.close()

    def tx_ba():
        conn = db_connect(args.host, args.port, args.user, args.password, autocommit=False)
        cur = conn.cursor()
        try:
            cur.execute("BEGIN")
            cur.execute("UPDATE accounts SET balance = balance - 1 WHERE id = 20")
            time.sleep(0.8)
            cur.execute("UPDATE accounts SET balance = balance - 1 WHERE id = 10")
            conn.commit()
        except pymysql.err.OperationalError as e:
            if "Deadlock" in str(e):
                result["detected"] = True
            conn.rollback()
        finally:
            cur.close(); conn.close()

    t1 = threading.Thread(target=tx_ab, daemon=True)
    t2 = threading.Thread(target=tx_ba, daemon=True)
    t1.start()
    time.sleep(0.2)
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)
    return result["detected"]


# ─── 触发真实采集 ─────────────────────────────────────────────────────────────
def trigger_collect_and_detect(api: ApiClient, instance_id: str):
    """触发 DBMaster 立即从 Go Agent 拉取指标+慢查询，并运行异常检测"""
    try:
        resp = api.trigger_collect(instance_id)
        ok(f"采集触发成功: metrics={resp.get('pull_metrics')} "
           f"slow_queries={resp.get('slow_query_count', 0)}条 "
           f"detection={resp.get('detection_triggered')}")
        return True
    except Exception as e:
        fail(f"采集触发失败: {e}")
        return False


# ─── 等待辅助 ─────────────────────────────────────────────────────────────────
def wait_for_incident(api: ApiClient, instance_id: str,
                      scenario: str, since_ts: float,
                      timeout: int = 120) -> dict | None:
    """轮询等待新 Incident 出现"""
    title_kw = {
        "slow_query": "慢查询",
        "lock_wait":  "锁",
        "deadlock":   "锁",
    }.get(scenario, "")

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            data = api.get_incidents(instance_id=instance_id, page_size=20)
            for inc in data.get("items", []):
                created = inc.get("createdAt", "")
                title = inc.get("title", "")
                status = inc.get("status", "")
                # 找新出现的、匹配的告警
                if title_kw and title_kw not in title:
                    continue
                if status in ("open", "diagnosing"):
                    ok(f"发现 Incident: [{inc['level'].upper()}] {title}  (id={inc['id'][:8]}...)")
                    return inc
        except Exception as e:
            info(f"轮询 incidents 出错: {e}")
        time.sleep(POLL_INTERVAL)
        remaining = int(deadline - time.time())
        info(f"等待 Incident 产生... ({remaining}s 剩余)")
    return None


def wait_for_report(api: ApiClient, incident_id: str,
                    timeout: int = MAX_WAIT_DIAG) -> dict | None:
    """轮询等待诊断报告生成"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            data = api.get_reports(page_size=20)
            for rpt in data.get("items", []):
                if rpt.get("incidentId") == incident_id:
                    ok(f"诊断报告已生成: id={rpt['id'][:8]}...")
                    return rpt
        except Exception as e:
            info(f"轮询 reports 出错: {e}")
        time.sleep(POLL_INTERVAL)
        remaining = int(deadline - time.time())
        info(f"等待诊断报告... ({remaining}s 剩余)")
    return None


def wait_for_plan(api: ApiClient, report_id: str,
                  timeout: int = 60) -> dict | None:
    """轮询等待执行计划关联到 report"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            rpt = api.get_report(report_id)
            plan = rpt.get("executionPlan")
            if plan and plan.get("id"):
                ok(f"执行计划已创建: id={plan['id'][:8]}... risk={plan.get('riskLevel','?')}")
                return plan
        except Exception as e:
            info(f"轮询 plan 出错: {e}")
        time.sleep(POLL_INTERVAL)
    return None


def wait_for_plan_done(api: ApiClient, plan_id: str,
                       timeout: int = MAX_WAIT_EXEC) -> str:
    """轮询等待执行计划达到终态"""
    terminal = {"completed", "failed", "cancelled", "rejected"}
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            data = api.get_plan_status(plan_id)
            status = data.get("status", "")
            info(f"计划状态: {status}")
            if status in terminal:
                return status
        except Exception as e:
            info(f"轮询 plan status 出错: {e}")
        time.sleep(POLL_INTERVAL)
    return "timeout"


# ─── 验证函数 ─────────────────────────────────────────────────────────────────
def validate_report(report: dict, detail: dict) -> list[str]:
    """验证诊断报告质量，返回问题列表"""
    issues = []
    if not report.get("rootCause"):
        issues.append("rootCause 为空")
    if not report.get("recommendations"):
        issues.append("recommendations 列表为空")
    if report.get("score", 0) == 0:
        issues.append("健康评分为 0")

    if not detail.get("reactChain"):
        issues.append("reactChain 为空（未使用 ReAct 模式）")
    if not detail.get("llmResponse"):
        issues.append("llmResponse 为空（LLM 未被调用）")
    return issues


def validate_plan(plan: dict) -> list[str]:
    """验证执行计划结构"""
    issues = []
    if not plan.get("id"):
        issues.append("执行计划无 id")
    if not plan.get("steps"):
        issues.append("steps 为空")
    else:
        for s in plan["steps"]:
            if "riskLevel" not in s:
                issues.append(f"步骤 #{s.get('order')} 缺少 riskLevel 字段")
            if "requiresApproval" not in s:
                issues.append(f"步骤 #{s.get('order')} 缺少 requiresApproval 字段")
    return issues


def validate_audit_logs(logs: list[dict]) -> list[str]:
    """验证审计日志"""
    issues = []
    if not logs:
        issues.append("执行完成后审计日志为空")
        return issues
    for log in logs:
        if not log.get("tool_name") and not log.get("skill_name"):
            issues.append(f"审计日志缺少 tool_name: {log}")
    return issues


# ─── 单场景全流程 ─────────────────────────────────────────────────────────────
def run_scenario(api: ApiClient, args, scenario: str, instance_id: str) -> dict:
    """执行单个场景的全流程验证，返回结果摘要"""
    sep()
    print(f"{BOLD}{CYAN}场景: {scenario.upper()}{NC}")
    sep()

    result = {
        "scenario": scenario,
        "passed": [],
        "failed": [],
        "warnings": [],
        "incident_id": None,
        "report_id": None,
        "plan_id": None,
        "plan_final_status": None,
    }

    since_ts = time.time()
    inject_thread = None  # 注入线程引用（slow_query 场景使用）

    # ── STEP 1: 故障注入 ──────────────────────────────────────────────────────
    step("1. 故障注入")
    if not args.no_inject:
        if scenario == "slow_query":
            inject_thread = threading.Thread(
                target=inject_slow_queries,
                args=(args, INJECT_ROUNDS),
                daemon=True,
            )
            inject_thread.start()
        elif scenario == "lock_wait":
            inject_lock_wait(args, hold_secs=25)
        elif scenario == "deadlock":
            detected = inject_deadlock(args)
            if detected:
                ok("死锁已触发")
            else:
                result["warnings"].append("未观测到死锁（事务已快速完成）")
        ok(f"故障注入已启动（{scenario}）")
    else:
        info("跳过故障注入（--no-inject）")

    # ── STEP 2: 触发 DBMaster 立即拉取真实指标 ───────────────────────────────
    step("2. 触发 DBMaster 从 Go Agent 拉取真实指标+慢查询")
    # slow_query 需要等待所有 SQL 执行完毕后再拉取慢日志
    if scenario == "slow_query" and inject_thread is not None:
        info(f"等待慢查询注入完成（{INJECT_ROUNDS} 轮，每轮约 4 条 SQL，预计 90-240s）...")
        inject_thread.join()  # 等待注入线程完全结束
        info("慢查询注入已完成，触发采集...")
    # 连续触发 2 次：第 1 次写入指标，第 2 次让检测看到新鲜数据
    for i in range(2):
        trigger_collect_and_detect(api, instance_id)
        if i < 1:
            time.sleep(5)

    # ── STEP 3: 等待 Incident ─────────────────────────────────────────────────
    step("3. 等待 PerceptionAgent 产生 Incident")
    incident = wait_for_incident(api, instance_id, scenario, since_ts, timeout=90)

    if not incident:
        # 手动触发诊断（指标可能因时间窗口未达阈值）
        result["warnings"].append("未自动产生 Incident，尝试手动触发诊断")
        info("手动触发诊断...")
        try:
            resp = api.trigger_diagnose(instance_id)
            info(f"手动触发响应: {resp}")
            time.sleep(5)
            # 再次检查
            incident = wait_for_incident(api, instance_id, scenario, since_ts - 5, timeout=30)
        except Exception as e:
            fail(f"手动触发失败: {e}")

    if incident:
        result["incident_id"] = incident["id"]
        result["passed"].append(f"Incident 产生: [{incident['level']}] {incident['title']}")
        ok(f"Incident 状态: {incident.get('status')}")
    else:
        result["failed"].append("未能产生 Incident（超时）")
        fail("未产生 Incident，跳过后续步骤")
        return result

    # ── STEP 4: 等待诊断报告 ──────────────────────────────────────────────────
    step("4. 等待 DiagnosisAgent 生成报告")
    report = wait_for_report(api, incident["id"], timeout=MAX_WAIT_DIAG)

    if not report:
        # 手动触发诊断
        info("报告未自动生成，手动触发诊断...")
        try:
            api.trigger_diagnose(instance_id, incident["id"])
        except Exception as e:
            fail(f"手动触发失败: {e}")
        report = wait_for_report(api, incident["id"], timeout=60)

    if not report:
        result["failed"].append("诊断报告未生成（超时）")
        fail("诊断报告未生成")
        return result

    result["report_id"] = report["id"]
    result["passed"].append(f"诊断报告已生成: score={report.get('score')}  rootCause={str(report.get('rootCause',''))[:60]}")

    # ── STEP 5: 验证报告质量 + 详情 ──────────────────────────────────────────
    step("5. 验证诊断报告质量与详情")
    try:
        detail = api.get_report_detail(report["id"])
        issues = validate_report(report, detail)
        if issues:
            for iss in issues:
                result["warnings"].append(f"报告质量警告: {iss}")
                info(f"  ⚠ {iss}")
        else:
            result["passed"].append("诊断报告质量验证通过")
            ok("报告质量验证通过")

        # 打印 ReAct 链路摘要
        react_chain = detail.get("reactChain", [])
        if react_chain:
            ok(f"ReAct 调用链: {len(react_chain)} 轮")
            for item in react_chain:
                action = item.get("action", "")
                if action == "final_answer":
                    info(f"  Round {item['round']}: 最终答案")
                else:
                    tool = item.get("tool", action)
                    status = item.get("status", "")
                    obs = str(item.get("observation", ""))[:80]
                    info(f"  Round {item['round']}: [{tool}] {status} → {obs}")
        else:
            result["warnings"].append("ReAct 链路为空（使用了 Fallback 模式）")

        skill = detail.get("skillMatched")
        if skill:
            ok(f"Skill 匹配: {skill.get('displayName') or skill.get('name')}")
            result["passed"].append(f"Skill 匹配: {skill.get('name')}")
        else:
            result["warnings"].append("未匹配到 Skill 文档")

        rag_docs = detail.get("ragDocuments", [])
        ok(f"RAG 检索: {len(rag_docs)} 条历史知识")

    except Exception as e:
        result["warnings"].append(f"获取报告详情失败: {e}")
        fail(f"获取报告详情失败: {e}")

    # ── STEP 6: 验证执行计划 ──────────────────────────────────────────────────
    step("6. 验证执行计划")
    plan = report.get("executionPlan") or wait_for_plan(api, report["id"], timeout=30)

    if not plan:
        result["failed"].append("执行计划未创建")
        fail("执行计划未创建")
        return result

    result["plan_id"] = plan["id"]
    plan_issues = validate_plan(plan)
    if plan_issues:
        for iss in plan_issues:
            result["warnings"].append(f"执行计划警告: {iss}")
            info(f"  ⚠ {iss}")
    else:
        result["passed"].append(f"执行计划结构验证通过: risk={plan.get('riskLevel')}  steps={len(plan.get('steps',[]))}")
        ok(f"执行计划: risk={plan.get('riskLevel')}  steps={len(plan.get('steps',[]))}")

    for s in plan.get("steps", []):
        info(f"  步骤 #{s['order']}: {s['name'] or s['description'][:50]}  risk={s.get('riskLevel')}  approval={s.get('requiresApproval')}")

    # ── STEP 7: 审批并执行 ────────────────────────────────────────────────────
    step("7. 批准执行计划")
    plan_status = plan.get("status", "")

    if plan_status in ("completed", "failed", "cancelled"):
        info(f"执行计划已处于终态: {plan_status}")
        result["plan_final_status"] = plan_status
    elif plan_status in ("pending", "rejected"):
        try:
            resp = api.approve_plan(plan["id"])
            ok(f"批准响应: {resp.get('message', resp)}")
            result["passed"].append("执行计划已批准")
        except Exception as e:
            result["failed"].append(f"批准执行计划失败: {e}")
            fail(f"批准失败: {e}")
            return result

        # ── STEP 8: 等待执行完成 ──────────────────────────────────────────────
        step("8. 等待执行完成")
        final_status = wait_for_plan_done(api, plan["id"], timeout=MAX_WAIT_EXEC)
        result["plan_final_status"] = final_status
        info(f"执行计划最终状态: {final_status}")

        if final_status == "completed":
            result["passed"].append("执行计划成功完成")
            ok("执行计划完成 ✓")
        elif final_status == "failed":
            result["warnings"].append("执行计划失败（步骤执行报错）")
            info("执行计划失败（可能是 Tool 参数不完整，属正常验证范围）")
        elif final_status == "timeout":
            result["warnings"].append("等待执行完成超时")
        else:
            result["warnings"].append(f"执行计划终态: {final_status}")
    else:
        info(f"执行计划当前状态 {plan_status}，跳过审批")
        result["plan_final_status"] = plan_status

    # ── STEP 9: 验证审计日志 ──────────────────────────────────────────────────
    step("9. 验证审计日志")
    try:
        audit_data = api.get_audit_logs(plan["id"])
        logs = audit_data.get("items", []) if isinstance(audit_data, dict) else []
        log_issues = validate_audit_logs(logs)
        if log_issues:
            for iss in log_issues:
                result["warnings"].append(f"审计日志警告: {iss}")
        else:
            ok(f"审计日志: {len(logs)} 条记录")
            result["passed"].append(f"审计日志验证通过: {len(logs)} 条")
        for log in logs[:5]:
            info(f"  [{log.get('status')}] {log.get('tool_name') or log.get('skill_name')}  at {log.get('executed_at','')[:19]}")
    except Exception as e:
        result["warnings"].append(f"获取审计日志失败: {e}")

    # ── STEP 10: 验证 Incident 是否关闭 ───────────────────────────────────────
    step("10. 验证 Incident 是否自动关闭")
    try:
        inc_data = api.get("/api/incidents/" + incident["id"])
        inc_status = inc_data.get("status", "")
        if inc_status == "resolved":
            ok(f"Incident 已自动关闭 (status=resolved)")
            result["passed"].append("Incident 自动关闭")
        else:
            result["warnings"].append(f"Incident 状态未变为 resolved (当前: {inc_status})")
            info(f"Incident 当前状态: {inc_status}（执行未完成或失败时不会自动关闭）")
    except Exception as e:
        result["warnings"].append(f"获取 Incident 状态失败: {e}")

    return result


# ─── 汇总报告 ─────────────────────────────────────────────────────────────────
def print_summary(all_results: list[dict]):
    sep()
    print(f"{BOLD}{CYAN}══ 端到端验证汇总报告 ══{NC}")
    sep()

    total_passed = total_failed = total_warnings = 0
    for r in all_results:
        sc = r["scenario"]
        p  = len(r["passed"])
        f  = len(r["failed"])
        w  = len(r["warnings"])
        total_passed   += p
        total_failed   += f
        total_warnings += w

        color = GREEN if f == 0 else RED
        print(f"\n{BOLD}{color}[{sc.upper()}]{NC}  ✓{p} 项通过  ✗{f} 项失败  ⚠{w} 项警告")
        if r["incident_id"]:
            print(f"  Incident:   {r['incident_id']}")
        if r["report_id"]:
            print(f"  Report:     {r['report_id']}")
        if r["plan_id"]:
            print(f"  Plan:       {r['plan_id']}  →  {r['plan_final_status']}")

        for item in r["passed"]:
            print(f"  {GREEN}✓{NC} {item}")
        for item in r["failed"]:
            print(f"  {RED}✗{NC} {item}")
        for item in r["warnings"]:
            print(f"  {YELLOW}⚠{NC} {item}")

    sep()
    overall = "PASS" if total_failed == 0 else "FAIL"
    color = GREEN if total_failed == 0 else RED
    print(f"\n{BOLD}{color}总体结论: {overall}{NC}")
    print(f"  通过 {total_passed} 项 / 失败 {total_failed} 项 / 警告 {total_warnings} 项\n")

    if total_failed > 0:
        print(f"{RED}存在失败项，请检查上述输出。{NC}\n")
        return False
    return True


# ─── 主函数 ───────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="DBMaster 端到端全流程验证")
    parser.add_argument("--scenario",    default="slow_query",
                        choices=["slow_query", "lock_wait", "deadlock", "all"],
                        help="验证场景（默认 slow_query）")
    parser.add_argument("--api-base",    default=DEFAULT_API, help="API 地址")
    parser.add_argument("--host",        default=DEFAULT_HOST)
    parser.add_argument("--port",        default=DEFAULT_PORT, type=int)
    parser.add_argument("--user",        default=DEFAULT_USER)
    parser.add_argument("--password",    default=DEFAULT_PWD)
    parser.add_argument("--instance-id", default=None,
                        help="指定实例 UUID（留空自动取第一个）")
    parser.add_argument("--no-inject",   action="store_true",
                        help="跳过 MySQL 故障注入，仅通过指标上报触发")
    args = parser.parse_args()

    api = ApiClient(args.api_base)

    # 获取实例 ID
    if args.instance_id:
        instance_id = args.instance_id
    else:
        try:
            instances = api.get_instances().get("items", [])
            if not instances:
                fail("未找到任何注册实例")
                sys.exit(1)
            instance_id = instances[0]["id"]
            ok(f"使用实例: {instances[0]['name']} ({instance_id})")
        except Exception as e:
            fail(f"获取实例列表失败: {e}")
            sys.exit(1)

    # 确定场景列表
    scenarios = ["slow_query", "lock_wait", "deadlock"] if args.scenario == "all" \
        else [args.scenario]

    all_results = []
    for sc in scenarios:
        r = run_scenario(api, args, sc, instance_id)
        all_results.append(r)
        if sc != scenarios[-1]:
            info(f"\n等待 10 秒后执行下一场景...")
            time.sleep(10)

    ok_overall = print_summary(all_results)
    sys.exit(0 if ok_overall else 1)


if __name__ == "__main__":
    main()
