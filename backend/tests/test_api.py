"""API 端点测试"""
import os
import sys
import json
import uuid
import pytest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from models import db as db_mod


def _now():
    return datetime.now(timezone.utc).isoformat()


# ── Health ──
class TestHealth:
    def test_health(self, client):
        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["status"] == "ok"
        assert "skills" in data


# ── Instances API ──
class TestInstancesAPI:
    def test_list_empty(self, client):
        resp = client.get("/api/instances")
        assert resp.status_code == 200
        assert resp.get_json() == []

    def test_create_instance(self, client):
        resp = client.post("/api/instances", json={
            "name": "prod-db", "host": "10.0.0.1", "username": "admin", "password": "secret123",
        })
        assert resp.status_code == 201
        data = resp.get_json()
        assert "id" in data

    def test_create_instance_missing_field(self, client):
        resp = client.post("/api/instances", json={"name": "test"})
        assert resp.status_code == 400

    def test_get_instance(self, client, sample_instance_id):
        resp = client.get(f"/api/instances/{sample_instance_id}")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["id"] == sample_instance_id
        assert data["name"] == "test-instance"

    def test_get_instance_not_found(self, client):
        resp = client.get("/api/instances/nonexistent")
        assert resp.status_code == 404

    def test_delete_instance(self, client, sample_instance_id):
        resp = client.delete(f"/api/instances/{sample_instance_id}")
        assert resp.status_code == 200
        # Check status changed to inactive
        row = db_mod.fetchone("SELECT status FROM instances WHERE id=?", (sample_instance_id,))
        assert row["status"] == "inactive"

    def test_delete_nonexistent(self, client):
        resp = client.delete("/api/instances/nope")
        assert resp.status_code == 404

    def test_health_endpoint(self, client, sample_instance_id):
        resp = client.get(f"/api/instances/{sample_instance_id}/health")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "health_score" in data
        assert "open_incidents" in data

    def test_health_not_found(self, client):
        resp = client.get("/api/instances/nope/health")
        assert resp.status_code == 404

    def test_create_and_list(self, client):
        client.post("/api/instances", json={
            "name": "db1", "host": "h1", "username": "u", "password": "p",
        })
        client.post("/api/instances", json={
            "name": "db2", "host": "h2", "username": "u", "password": "p",
        })
        resp = client.get("/api/instances")
        assert len(resp.get_json()) == 2


# ── Metrics API ──
class TestMetricsAPI:
    def test_collect_metrics(self, client, sample_instance_id):
        resp = client.post("/api/collect", json={
            "instance_id": sample_instance_id,
            "metrics": [
                {"metric_type": "cpu_pct", "value": 45},
                {"metric_type": "mem_pct", "value": 60},
            ],
        })
        assert resp.status_code == 201
        assert resp.get_json()["count"] == 2

    def test_collect_missing_instance_id(self, client):
        resp = client.post("/api/collect", json={"metrics": [{"metric_type": "cpu", "value": 1}]})
        assert resp.status_code == 400

    def test_collect_empty_metrics(self, client, sample_instance_id):
        resp = client.post("/api/collect", json={"instance_id": sample_instance_id, "metrics": []})
        assert resp.status_code == 400

    def test_collect_nonexistent_instance(self, client):
        resp = client.post("/api/collect", json={
            "instance_id": "nonexistent",
            "metrics": [{"metric_type": "cpu", "value": 1}],
        })
        assert resp.status_code == 404

    def test_query_metrics(self, client, sample_instance_id):
        client.post("/api/collect", json={
            "instance_id": sample_instance_id,
            "metrics": [{"metric_type": "cpu_pct", "value": 50}],
        })
        resp = client.get(f"/api/metrics?instance_id={sample_instance_id}&metric_type=cpu_pct")
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data) >= 1

    def test_query_metrics_empty(self, client):
        resp = client.get("/api/metrics")
        assert resp.status_code == 200


# ── Incidents API ──
class TestIncidentsAPI:
    def test_list_incidents(self, client, sample_incident):
        resp = client.get("/api/incidents")
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data) >= 1

    def test_list_with_filters(self, client, sample_incident):
        resp = client.get("/api/incidents?status=open&severity=medium")
        data = resp.get_json()
        assert len(data) >= 1

    def test_get_incident(self, client, sample_incident):
        resp = client.get(f"/api/incidents/{sample_incident['id']}")
        assert resp.status_code == 200

    def test_get_incident_not_found(self, client):
        resp = client.get("/api/incidents/nope")
        assert resp.status_code == 404

    def test_ignore_incident(self, client, sample_incident):
        resp = client.post(f"/api/incidents/{sample_incident['id']}/ignore")
        assert resp.status_code == 200
        row = db_mod.fetchone("SELECT status FROM incidents WHERE id=?", (sample_incident["id"],))
        assert row["status"] == "ignored"

    def test_ignore_not_found(self, client):
        resp = client.post("/api/incidents/nope/ignore")
        assert resp.status_code == 404


# ── Diagnose API ──
class TestDiagnoseAPI:
    def test_trigger_diagnose(self, client, sample_incident):
        resp = client.post("/api/diagnose", json={"incident_id": sample_incident["id"]})
        assert resp.status_code == 202

    def test_trigger_diagnose_missing(self, client):
        resp = client.post("/api/diagnose", json={})
        assert resp.status_code == 400

    def test_trigger_diagnose_not_found(self, client):
        resp = client.post("/api/diagnose", json={"incident_id": "nope"})
        assert resp.status_code == 404

    def test_get_report_not_found(self, client):
        resp = client.get("/api/diagnose/nope")
        assert resp.status_code == 404


# ── Execute API ──
class TestExecuteAPI:
    def _create_plan(self, instance_id):
        plan_id = str(uuid.uuid4())
        now = _now()
        db_mod.execute(
            "INSERT INTO execution_plans(id,incident_id,diagnosis_id,instance_id,steps,risk_level,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (plan_id, str(uuid.uuid4()), str(uuid.uuid4()), instance_id, "[]", "low", "pending", now, now),
        )
        return plan_id

    def test_get_plan(self, client, sample_instance_id):
        plan_id = self._create_plan(sample_instance_id)
        resp = client.get(f"/api/plans/{plan_id}")
        assert resp.status_code == 200

    def test_get_plan_not_found(self, client):
        resp = client.get("/api/plans/nope")
        assert resp.status_code == 404

    def test_approve_plan(self, client, sample_instance_id):
        plan_id = self._create_plan(sample_instance_id)
        resp = client.post(f"/api/plans/{plan_id}/approve", json={"approved_by": "tester"})
        assert resp.status_code == 200
        row = db_mod.fetchone("SELECT status FROM execution_plans WHERE id=?", (plan_id,))
        assert row["status"] == "approved"

    def test_approve_not_pending(self, client, sample_instance_id):
        plan_id = self._create_plan(sample_instance_id)
        # First approve
        client.post(f"/api/plans/{plan_id}/approve")
        # Try to approve again
        resp = client.post(f"/api/plans/{plan_id}/approve")
        assert resp.status_code == 400

    def test_reject_plan(self, client, sample_instance_id):
        plan_id = self._create_plan(sample_instance_id)
        resp = client.post(f"/api/plans/{plan_id}/reject")
        assert resp.status_code == 200
        row = db_mod.fetchone("SELECT status FROM execution_plans WHERE id=?", (plan_id,))
        assert row["status"] == "rejected"

    def test_plan_status(self, client, sample_instance_id):
        plan_id = self._create_plan(sample_instance_id)
        resp = client.get(f"/api/plans/{plan_id}/status")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "audit_logs" in data


# ── Knowledge API ──
class TestKnowledgeAPI:
    def test_list_knowledge(self, client):
        resp = client.get("/api/knowledge")
        assert resp.status_code == 200

    def test_search_knowledge(self, client, test_chroma):
        from models.chroma import get_collection
        col = get_collection("knowledge_base")
        col.add(ids=["k1"], documents=["MySQL 慢查询优化"], metadatas=[{"category": "slow_query"}])
        resp = client.get("/api/knowledge?q=慢查询&n=5")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "ids" in data

    def test_feedback_not_found(self, client):
        resp = client.post("/api/knowledge/nope/feedback", json={"score": 0.8})
        assert resp.status_code == 404

    def test_feedback_success(self, client):
        # Insert a knowledge case
        case_id = str(uuid.uuid4())
        db_mod.execute(
            "INSERT INTO knowledge_cases(id,incident_id,doc_id,doc_text,feedback_score,feedback_count,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (case_id, "inc1", "doc1", "text", 0.0, 0, _now()),
        )
        resp = client.post(f"/api/knowledge/{case_id}/feedback", json={"score": 0.9})
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["score"] == 0.9


# ── Skills API ──
class TestSkillsAPI:
    def test_list_skills(self, client, skill_registry):
        resp = client.get("/api/skills")
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data) >= 16
        assert "name" in data[0]
        assert "category" in data[0]

    def test_get_skill(self, client, skill_registry):
        resp = client.get("/api/skills/slow_query_analyzer")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["name"] == "slow_query_analyzer"

    def test_get_skill_not_found(self, client, skill_registry):
        resp = client.get("/api/skills/nonexistent")
        assert resp.status_code == 404


# ── Audit API ──
class TestAuditAPI:
    def test_list_audit_empty(self, client):
        resp = client.get("/api/audit")
        assert resp.status_code == 200
        assert resp.get_json() == []

    def test_list_audit_with_data(self, client, sample_instance_id):
        db_mod.execute(
            "INSERT INTO audit_logs(plan_id,instance_id,skill_name,action,params,result,status,executed_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            ("p1", sample_instance_id, "test_skill", "test", "{}", "{}", "success", _now()),
        )
        resp = client.get(f"/api/audit?instance_id={sample_instance_id}")
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data) >= 1

    def test_list_audit_with_time_range(self, client):
        resp = client.get("/api/audit?from=2020-01-01&to=2030-01-01")
        assert resp.status_code == 200
