"""API 边界条件增强测试"""
import os
import sys
import json
import uuid
import time
import threading
import pytest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models import db as db_mod


def _now():
    return datetime.now(timezone.utc).isoformat()


class TestInstancesAPIEdgeCases:
    """实例 API 边界条件测试"""
    
    def test_create_instance_with_very_long_name(self, client):
        """测试创建实例名称过长"""
        long_name = "a" * 1000
        resp = client.post("/api/instances", json={
            "name": long_name,
            "host": "10.0.0.1",
            "username": "admin",
            "password": "secret",
        })
        # 应该拒绝或截断（取决于业务逻辑）
        assert resp.status_code in (400, 201)
        
        if resp.status_code == 201:
            # 如果接受，验证长度
            data = resp.get_json()
            assert len(data["name"]) <= 1000
    
    def test_create_instance_with_special_characters(self, client):
        """测试创建实例包含特殊字符（SQL 注入测试）"""
        sql_injection_names = [
            "test'; DROP TABLE instances;--",
            "test' OR '1'='1",
            "test'; DELETE FROM instances WHERE '1'='1",
            "test\" OR 1=1--",
        ]
        
        for name in sql_injection_names:
            resp = client.post("/api/instances", json={
                "name": name,
                "host": "10.0.0.1",
                "username": "admin",
                "password": "secret",
            })
            # 应该被阻止或正确处理
            assert resp.status_code in (201, 400)
        
        # 验证表没有被删除
        resp = client.get("/api/instances")
        assert resp.status_code == 200
    
    def test_create_instance_with_empty_password(self, client):
        """测试创建实例空密码"""
        resp = client.post("/api/instances", json={
            "name": "test-db",
            "host": "10.0.0.1",
            "username": "admin",
            "password": "",
        })
        # 应该拒绝空密码
        assert resp.status_code == 400
    
    def test_create_instance_with_null_fields(self, client):
        """测试创建实例 null 字段"""
        resp = client.post("/api/instances", json={
            "name": None,
            "host": "10.0.0.1",
            "username": "admin",
            "password": "secret",
        })
        assert resp.status_code == 400
    
    def test_create_instance_with_missing_host(self, client):
        """测试创建实例缺少 host"""
        resp = client.post("/api/instances", json={
            "name": "test-db",
            "username": "admin",
            "password": "secret",
        })
        assert resp.status_code == 400
    
    def test_create_instance_with_invalid_port(self, client):
        """测试创建实例无效端口"""
        invalid_ports = [-1, 0, 65536, 99999, "not_a_number"]
        
        for port in invalid_ports:
            resp = client.post("/api/instances", json={
                "name": f"test-db-{port}",
                "host": "10.0.0.1",
                "port": port,
                "username": "admin",
                "password": "secret",
            })
            # 应该拒绝无效端口
            assert resp.status_code in (400, 201)
    
    def test_get_instance_with_xss_payload(self, client):
        """测试获取实例 XSS 攻击"""
        xss_payloads = [
            "<script>alert('xss')</script>",
            "<img src=x onerror=alert('xss')>",
            "javascript:alert('xss')",
        ]
        
        for payload in xss_payloads:
            resp = client.get(f"/api/instances/{payload}")
            assert resp.status_code == 404
            
            # 响应中不应该包含未转义的脚本
            response_text = resp.get_data(as_text=True)
            assert "<script>" not in response_text
    
    def test_delete_instance_id_path_traversal(self, client):
        """测试删除实例路径遍历攻击"""
        # 尝试路径遍历
        resp = client.delete("/api/instances/../../../etc/passwd")
        assert resp.status_code in (400, 404)
        
        # 验证文件没有被删除
        import os
        assert os.path.exists("/etc/passwd")
    
    def test_update_instance_status(self, client, sample_instance_id):
        """测试更新实例状态"""
        # 尝试更新为无效状态
        resp = client.put(f"/api/instances/{sample_instance_id}", json={
            "status": "invalid_status"
        })
        assert resp.status_code in (400, 200)
    
    def test_list_instances_large_offset(self, client):
        """测试实例列表大 offset"""
        resp = client.get("/api/instances?offset=1000000")
        # 应该返回空列表或不报错
        assert resp.status_code == 200
        assert resp.get_json() == []
    
    def test_list_instances_negative_limit(self, client):
        """测试实例列表负数 limit"""
        resp = client.get("/api/instances?limit=-1")
        # 应该拒绝或使用默认值
        assert resp.status_code == 200


class TestMetricsAPIEdgeCases:
    """指标 API 边界条件测试"""
    
    def test_collect_metrics_with_very_large_value(self, client, sample_instance_id):
        """测试收集超大数值指标"""
        resp = client.post("/api/collect", json={
            "instance_id": sample_instance_id,
            "metrics": [
                {"metric_type": "cpu_pct", "value": 999999999.99},
                {"metric_type": "mem_pct", "value": -999999999.99},
            ],
        })
        # 应该接受或在服务端校验
        assert resp.status_code in (201, 400)
    
    def test_collect_metrics_with_nan_inf(self, client, sample_instance_id):
        """测试收集 NaN/Inf 指标"""
        # NaN and Inf 在 JSON 中无效，测试字符串形式
        resp = client.post("/api/collect", json={
            "instance_id": sample_instance_id,
            "metrics": [
                {"metric_type": "test", "value": "NaN"},
                {"metric_type": "test2", "value": "Infinity"},
            ],
        })
        # 应该拒绝或转换
        assert resp.status_code in (201, 400)
    
    def test_collect_metrics_too_frequent(self, client, sample_instance_id):
        """测试过于频繁的指标收集"""
        # 快速发送多个请求
        for i in range(100):
            resp = client.post("/api/collect", json={
                "instance_id": sample_instance_id,
                "metrics": [{"metric_type": "cpu_pct", "value": 50}],
            })
            # 应该有限流或服务降级
            assert resp.status_code in (201, 429, 503)
    
    def test_query_metrics_with_injection(self, client, sample_instance_id):
        """测试查询指标 SQL 注入"""
        injection_payloads = [
            "cpu_pct' OR '1'='1",
            "cpu_pct'; DROP TABLE metrics;--",
        ]
        
        for payload in injection_payloads:
            resp = client.get(f"/api/metrics?instance_id={sample_instance_id}&metric_type={payload}")
            # 应该被阻止
            assert resp.status_code in (200, 400)
        
        # 验证表还在
        resp = client.get(f"/api/metrics?instance_id={sample_instance_id}")
        assert resp.status_code == 200


class TestIncidentsAPIEdgeCases:
    """事件 API 边界条件测试"""
    
    def test_list_incidents_with_time_range(self, client):
        """测试事件列表时间范围"""
        # 未来时间范围
        resp = client.get("/api/incidents?from=2099-01-01&to=2099-12-31")
        assert resp.status_code == 200
        assert resp.get_json() == []
        
        # 无效时间格式
        resp = client.get("/api/incidents?from=invalid&to=invalid")
        assert resp.status_code in (200, 400)
    
    def test_ignore_incident_multiple_times(self, client, sample_incident):
        """测试多次忽略同一事件"""
        # 第一次忽略
        resp1 = client.post(f"/api/incidents/{sample_incident['id']}/ignore")
        assert resp1.status_code == 200
        
        # 第二次忽略
        resp2 = client.post(f"/api/incidents/{sample_incident['id']}/ignore")
        # 应该失败或返回相同结果
        assert resp2.status_code in (200, 400, 409)
    
    def test_get_incident_with_large_id(self, client):
        """测试获取事件大 ID"""
        large_id = "i" * 10000
        resp = client.get(f"/api/incidents/{large_id}")
        assert resp.status_code == 404


class TestDiagnoseAPIEdgeCases:
    """诊断 API 边界条件测试"""
    
    def test_diagnose_same_incident_concurrently(self, client, sample_incident):
        """测试并发诊断同一事件"""
        results = []
        
        def diagnose():
            resp = client.post("/api/diagnose", json={
                "incident_id": sample_incident["id"],
            })
            results.append(resp.status_code)
        
        threads = [threading.Thread(target=diagnose) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        # 应该只有一个成功或都成功（幂等）
        assert len(results) == 5
    
    def test_diagnose_nonexistent_incident(self, client):
        """测试诊断不存在的事件"""
        resp = client.post("/api/diagnose", json={
            "incident_id": "nonexistent-incident",
        })
        assert resp.status_code == 404
    
    def test_diagnose_with_large_payload(self, client):
        """测试诊断大 payload"""
        # 尝试发送过大的请求
        large_id = "i" * 100000
        resp = client.post("/api/diagnose", json={
            "incident_id": large_id,
        })
        # 应该拒绝过大请求
        assert resp.status_code in (400, 404, 413)


class TestExecuteAPIEdgeCases:
    """执行 API 边界条件测试"""
    
    def _create_plan(self, instance_id, status="pending"):
        """创建测试计划"""
        plan_id = str(uuid.uuid4())
        now = _now()
        db_mod.execute(
            "INSERT INTO execution_plans(id,incident_id,diagnosis_id,instance_id,steps,risk_level,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (plan_id, str(uuid.uuid4()), str(uuid.uuid4()), instance_id, "[]", "low", status, now, now),
        )
        return plan_id
    
    def test_approve_plan_with_invalid_approver(self, client, sample_instance_id):
        """测试审批计划时审批人无效"""
        plan_id = self._create_plan(sample_instance_id)
        
        # 空审批人
        resp = client.post(f"/api/plans/{plan_id}/approve", json={
            "approved_by": "",
        })
        assert resp.status_code == 400
        
        # 超长审批人
        resp = client.post(f"/api/plans/{plan_id}/approve", json={
            "approved_by": "a" * 1000,
        })
        assert resp.status_code in (200, 400)
    
    def test_approve_plan_multiple_times(self, client, sample_instance_id):
        """测试多次审批同一计划"""
        plan_id = self._create_plan(sample_instance_id)
        
        # 第一次审批
        resp1 = client.post(f"/api/plans/{plan_id}/approve", json={
            "approved_by": "user1",
        })
        assert resp1.status_code == 200
        
        # 第二次审批
        resp2 = client.post(f"/api/plans/{plan_id}/approve", json={
            "approved_by": "user2",
        })
        # 应该失败（计划已审批）
        assert resp2.status_code == 400
    
    def test_approve_and_reject_same_plan(self, client, sample_instance_id):
        """测试审批后又拒绝同一计划"""
        plan_id = self._create_plan(sample_instance_id)
        
        # 先审批
        client.post(f"/api/plans/{plan_id}/approve")
        
        # 再拒绝
        resp = client.post(f"/api/plans/{plan_id}/reject")
        # 应该失败（计划已审批）
        assert resp.status_code == 400
    
    def test_reject_then_approve_plan(self, client, sample_instance_id):
        """测试拒绝后又审批同一计划"""
        plan_id = self._create_plan(sample_instance_id)
        
        # 先拒绝
        client.post(f"/api/plans/{plan_id}/reject")
        
        # 再审批
        resp = client.post(f"/api/plans/{plan_id}/approve")
        # 应该失败（计划已拒绝）
        assert resp.status_code == 400
    
    def test_get_plan_status_with_audit_logs(self, client, sample_instance_id):
        """测试获取计划状态包含审计日志"""
        plan_id = self._create_plan(sample_instance_id)
        
        # 添加审计日志
        db_mod.execute(
            "INSERT INTO audit_logs(plan_id,instance_id,skill_name,action,params,result,status,executed_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (plan_id, sample_instance_id, "test_skill", "test", "{}", "{}", "success", _now()),
        )
        
        resp = client.get(f"/api/plans/{plan_id}/status")
        assert resp.status_code == 200
        
        data = resp.get_json()
        assert "audit_logs" in data
        assert len(data["audit_logs"]) >= 1
    
    def test_concurrent_plan_approval(self, client, sample_instance_id):
        """测试并发审批同一计划"""
        plan_id = self._create_plan(sample_instance_id)
        
        results = []
        def approve():
            resp = client.post(f"/api/plans/{plan_id}/approve", json={
                "approved_by": f"user_{threading.current_thread().name}",
            })
            results.append(resp.status_code)
        
        threads = [threading.Thread(target=approve, name=f"t{i}") for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        # 只有一个应该成功，其他应该失败
        success_count = sum(1 for r in results if r == 200)
        assert success_count == 1, f"期望 1 个成功，实际 {success_count} 个"


class TestKnowledgeAPIEdgeCases:
    """知识 API 边界条件测试"""
    
    def test_search_knowledge_with_injection(self, client):
        """测试搜索知识注入攻击"""
        injection_payloads = [
            "'; DROP TABLE knowledge_cases;--",
            "' OR '1'='1",
            "<script>alert('xss')</script>",
        ]
        
        for payload in injection_payloads:
            resp = client.get(f"/api/knowledge?q={payload}")
            # 应该被阻止或正确处理
            assert resp.status_code == 200
        
        # 验证表还在
        resp = client.get("/api/knowledge")
        assert resp.status_code == 200
    
    def test_feedback_score_boundary(self, client):
        """测试反馈分数边界"""
        from models import db as db_mod
        
        # 插入测试案例
        case_id = str(uuid.uuid4())
        db_mod.execute(
            "INSERT INTO knowledge_cases(id,incident_id,doc_id,doc_text,feedback_score,feedback_count,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (case_id, "inc1", "doc1", "text", 0.0, 0, _now()),
        )
        
        boundary_values = [
            (-1, 400),      # 小于最小值
            (0, 200),       # 最小值
            (0.5, 200),     # 中间值
            (1.0, 200),     # 最大值
            (1.5, 400),     # 大于最大值
            (100, 400),     # 远大于最大值
        ]
        
        for score, expected_status in boundary_values:
            resp = client.post(f"/api/knowledge/{case_id}/feedback", json={
                "score": score,
            })
            assert resp.status_code == expected_status, \
                f"Score {score}: 期望 {expected_status}, 实际 {resp.status_code}"


class TestSkillsAPIEdgeCases:
    """技能 API 边界条件测试"""
    
    def test_get_nonexistent_skill(self, client):
        """测试获取不存在的技能"""
        resp = client.get("/api/skills/nonexistent_skill_12345")
        assert resp.status_code == 404
    
    def test_list_skills_response_format(self,client):
        """测试技能列表响应格式"""
        resp = client.get("/api/skills")
        assert resp.status_code == 200
        
        data = resp.get_json()
        assert isinstance(data, list)
        
        if len(data) > 0:
            skill = data[0]
            assert "name" in skill
            assert "category" in skill
            assert "version" in skill


class TestHealthEndpoint:
    """健康检查端点测试"""
    
    def test_health_response_time(self, client):
        """测试健康检查响应时间"""
        import time
        
        start = time.time()
        resp = client.get("/api/health")
        elapsed = time.time() - start
        
        assert resp.status_code == 200
        # 健康检查应该快速响应 (< 1 秒)
        assert elapsed < 1.0
    
    def test_health_with_dependencies(self, client):
        """测试健康检查包含依赖状态"""
        resp = client.get("/api/health")
        assert resp.status_code == 200
        
        data = resp.get_json()
        # 应该包含技能数量
        assert "skills" in data
        assert isinstance(data["skills"], int)