"""测试高级执行功能 - 步骤审批、灰度执行、健康报告"""
import json
import pytest
from datetime import datetime, timezone
from pathlib import Path

from models import db as db_mod


class TestStepApproval:
    """测试步骤审批 API"""

    def test_approve_step(self, client, sample_instance_id):
        """测试批准单个步骤"""
        plan_id = "test-plan-approve-001"
        now = datetime.now(timezone.utc).isoformat()
        db_mod.execute(
            "INSERT INTO execution_plans(id,incident_id,instance_id,steps,risk_level,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (plan_id, "inc-test", sample_instance_id,
             json.dumps([{"skill_name": "test_skill", "requires_approval": True}]),
             "high", "pending", now, now)
        )

        resp = client.post(f"/api/plans/{plan_id}/steps/0/approve", json={"approved_by": "admin"})
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["message"] == "步骤已批准"
        assert data["step_index"] == 0

    def test_reject_step(self, client, sample_instance_id):
        """测试拒绝单个步骤"""
        plan_id = "test-plan-reject-001"
        now = datetime.now(timezone.utc).isoformat()
        db_mod.execute(
            "INSERT INTO execution_plans(id,incident_id,instance_id,steps,risk_level,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (plan_id, "inc-test", sample_instance_id,
             json.dumps([{"skill_name": "test_skill", "requires_approval": True}]),
             "high", "pending", now, now)
        )

        resp = client.post(f"/api/plans/{plan_id}/steps/0/reject", json={
            "rejected_by": "admin",
            "reason": "测试拒绝"
        })
        assert resp.status_code == 200

        plan = db_mod.fetchone("SELECT status FROM execution_plans WHERE id=?", (plan_id,))
        assert plan["status"] == "cancelled"

    def test_step_approval_not_found(self, client, sample_instance_id):
        """测试步骤越界返回 404"""
        plan_id = "test-plan-404"
        now = datetime.now(timezone.utc).isoformat()
        db_mod.execute(
            "INSERT INTO execution_plans(id,incident_id,instance_id,steps,risk_level,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (plan_id, "inc-test", sample_instance_id,
             json.dumps([{"skill_name": "test_skill"}]),
             "medium", "pending", now, now)
        )

        resp = client.post(f"/api/plans/{plan_id}/steps/99/approve")
        assert resp.status_code == 404


class TestPlanStatus:
    """测试计划状态查询"""

    def test_plan_status_with_audit_logs(self, client, sample_instance_id):
        """测试获取计划状态和审计日志"""
        plan_id = "test-plan-status-001"
        now = datetime.now(timezone.utc).isoformat()
        db_mod.execute(
            "INSERT INTO execution_plans(id,incident_id,instance_id,steps,risk_level,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (plan_id, None, sample_instance_id,
             json.dumps([]),
             "low", "completed", now, now)
        )

        resp = client.get(f"/api/plans/{plan_id}/status")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["id"] == plan_id
        assert "audit_logs" in data


class TestInstanceHealth:
    """测试实例健康检查 API"""

    def test_get_instance_health(self, client, sample_instance_id):
        """测试获取实例详细健康状态"""
        now = datetime.now(timezone.utc).isoformat()
        db_mod.execute(
            "INSERT INTO incidents(id,instance_id,title,severity,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?)",
            ("inc-test-001", sample_instance_id, "测试告警", "medium", "open", now, now)
        )

        resp = client.get(f"/api/instances/{sample_instance_id}/health")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["id"] == sample_instance_id
        assert "health_score" in data
        assert "open_incidents" in data
        assert "recent_plans" in data
        assert "metrics_trend" in data


class TestHealthReport:
    """测试健康报告功能"""

    def test_generate_health_report_unit(self, tmp_path, sample_instance_id):
        """测试手动生成健康报告（单元测试）"""
        from reports.health_report import HealthReportGenerator
        
        template_dir = Path(__file__).parent.parent / "llm" / "prompts"
        output_path = tmp_path / "reports"

        generator = HealthReportGenerator(
            template_path=str(template_dir / "health_report.j2"),
            output_path=str(output_path)
        )

        report = generator.generate_report(sample_instance_id, days=7)

        assert report["instance_id"] == sample_instance_id
        assert "path" in report
        assert Path(report["path"]).exists()

    def test_generate_health_report_api(self, client, sample_instance_id):
        """测试通过 API 生成健康报告"""
        resp = client.post("/api/reports/health", json={
            "instance_id": sample_instance_id,
            "days": 7
        })
        assert resp.status_code in (200, 201)

    def test_list_health_reports(self, client):
        """测试查询报告列表"""
        resp = client.get("/api/reports/health?limit=10")
        assert resp.status_code == 200
        data = resp.get_json()
        assert isinstance(data, list)

    def test_get_latest_report(self, client, sample_instance_id):
        """测试获取实例最新报告"""
        resp = client.get(f"/api/reports/health/instance/{sample_instance_id}/latest")
        assert resp.status_code in (200, 404)


class TestCanaryExecution:
    """测试灰度执行"""

    def test_create_plan_with_canary_config(self, client, sample_instance_id):
        """测试创建带灰度配置的执行计划"""
        now = datetime.now(timezone.utc).isoformat()
        plan_id = "test-plan-canary-001"
        
        # 直接插入数据库（因为没有 POST /api/plans 端点）
        db_mod.execute(
            "INSERT INTO execution_plans(id,incident_id,instance_id,steps,risk_level,status,canary_config,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (plan_id, None, sample_instance_id,
             json.dumps([{"skill_name": "test_skill"}]),
             "high", "pending",
             json.dumps({"enabled": True, "batch_size": 1}),
             now, now)
        )

        plan = db_mod.fetchone("SELECT * FROM execution_plans WHERE id=?", (plan_id,))
        assert plan is not None
        assert plan["canary_config"] is not None

    def test_canary_metrics_check(self):
        """测试灰度指标检查逻辑"""
        from agents.execution import ExecutionAgent
        from core.event_bus import EventBus
        
        event_bus = EventBus()
        config = type('Config', (), {'approval_timeout_minutes': 10})()
        
        agent = ExecutionAgent(event_bus, None, config)
        
        # 创建测试实例
        now = datetime.now(timezone.utc).isoformat()
        inst_id = "test-canary-inst"
        db_mod.execute(
            "INSERT INTO instances(id,name,host,port,username,password,status,health_score,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (inst_id, "test", "127.0.0.1", 3306, "root", "pass", "active", 85, now, now)
        )
        
        canary_config = {
            "enabled": True,
            "metrics_threshold": {
                "health_score_min": 60,
                "max_open_incidents": 5
            }
        }
        
        result = agent._check_canary_metrics("test-plan", inst_id, canary_config)
        assert result is True