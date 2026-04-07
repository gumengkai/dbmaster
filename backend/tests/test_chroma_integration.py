"""ChromaDB 集成测试：knowledge_retrieval/case_to_knowledge/incident_vectors"""
import uuid
import json
import pytest
from datetime import datetime, timezone

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.chroma import init_chroma, get_collection, get_client, reset_client
from models import db as db_mod
from skills.evolution.knowledge_retrieval import KnowledgeRetrieval
from skills.evolution.case_to_knowledge import CaseToKnowledge


# ─────────────────────────────── helpers ────────────────────────────────────


def _insert_incident_with_report(instance_id: str, title: str):
    """在 test_db 中创建 incident + diagnosis_report，返回 (incident_id, report_id)"""
    now = datetime.now(timezone.utc).isoformat()
    inc_id = str(uuid.uuid4())
    db_mod.execute(
        "INSERT INTO incidents(id,instance_id,title,description,severity,status,"
        "trigger_metrics,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (inc_id, instance_id, title, f"{title} desc", "medium",
         "open", "{}", now, now),
    )
    report_id = str(uuid.uuid4())
    db_mod.execute(
        "INSERT INTO diagnosis_reports(id,incident_id,instance_id,root_cause,"
        "evidence,suggestions,confidence,llm_prompt,llm_response,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (report_id, inc_id, instance_id, "索引缺失", "[]",
         json.dumps([{"action": "创建索引"}]), 0.9, "", "", now),
    )
    return inc_id, report_id


# ─────────────────────────────── KnowledgeRetrieval ─────────────────────────


class TestKnowledgeRetrieval:

    def test_missing_query_returns_failure(self, test_db, test_chroma):
        skill = KnowledgeRetrieval()
        result = skill.execute({}, {})
        assert result.status == "failure"
        assert "query" in result.error

    def test_retrieval_empty_collection(self, test_db, test_chroma):
        """空知识库时返回空 matches"""
        skill = KnowledgeRetrieval()
        result = skill.execute(
            {"query": "慢查询问题", "collection": "knowledge_base", "n_results": 3},
            {}
        )
        assert result.status == "success"
        assert result.data["matches"] == []
        assert result.data["query"] == "慢查询问题"

    def test_retrieval_with_data(self, test_db, test_chroma):
        """存入知识后能检索到"""
        col = get_collection("knowledge_base")
        doc_id = f"test_{uuid.uuid4().hex[:8]}"
        col.add(
            ids=[doc_id],
            documents=["症状: 慢查询\n根因: 缺少索引\n修复: 创建复合索引"],
            metadatas=[{"source": "test"}],
        )

        skill = KnowledgeRetrieval()
        result = skill.execute(
            {"query": "慢查询 索引", "n_results": 1},
            {}
        )
        assert result.status == "success"
        assert len(result.data["matches"]) >= 1
        match = result.data["matches"][0]
        assert "document" in match
        assert "distance" in match

    def test_retrieval_default_collection(self, test_db, test_chroma):
        """默认使用 knowledge_base collection"""
        skill = KnowledgeRetrieval()
        result = skill.execute({"query": "test"}, {})
        assert result.status == "success"
        assert result.data["collection"] == "knowledge_base"

    def test_retrieval_custom_n_results(self, test_db, test_chroma):
        """n_results 参数控制返回数量"""
        col = get_collection("knowledge_base")
        for i in range(5):
            col.add(
                ids=[f"doc_{i}_{uuid.uuid4().hex[:6]}"],
                documents=[f"文档内容 {i}"],
                metadatas=[{"idx": i}],
            )

        skill = KnowledgeRetrieval()
        result = skill.execute({"query": "文档内容", "n_results": 2}, {})
        assert result.status == "success"
        assert len(result.data["matches"]) <= 2

    def test_retrieval_custom_collection(self, test_db, test_chroma):
        """能查询 skill_descriptions collection"""
        col = get_collection("skill_descriptions")
        col.add(
            ids=["skill_test"],
            documents=["slow_query_analyzer: 分析慢查询 SQL"],
            metadatas=[{"category": "perception"}],
        )

        skill = KnowledgeRetrieval()
        result = skill.execute(
            {"query": "慢查询", "collection": "skill_descriptions", "n_results": 1},
            {}
        )
        assert result.status == "success"

    def test_retrieval_result_structure(self, test_db, test_chroma):
        """返回的 match 应包含 id/document/metadata/distance 字段"""
        col = get_collection("knowledge_base")
        col.add(
            ids=["struct_test"],
            documents=["结构测试文档"],
            metadatas=[{"key": "val"}],
        )

        skill = KnowledgeRetrieval()
        result = skill.execute({"query": "结构测试", "n_results": 1}, {})
        if result.data["matches"]:
            m = result.data["matches"][0]
            assert "id" in m
            assert "document" in m
            assert "metadata" in m
            assert "distance" in m


# ─────────────────────────────── CaseToKnowledge ────────────────────────────


class TestCaseToKnowledge:

    def test_missing_incident_id_fails(self, test_db, test_chroma):
        skill = CaseToKnowledge()
        result = skill.execute({}, {})
        assert result.status == "failure"
        assert "incident_id" in result.error

    def test_nonexistent_incident_fails(self, test_db, test_chroma):
        skill = CaseToKnowledge()
        result = skill.execute({"incident_id": "nonexistent"}, {})
        assert result.status == "failure"
        assert "不存在" in result.error

    def test_stores_document_in_chroma(self, test_db, test_chroma, sample_instance_id):
        inc_id, _ = _insert_incident_with_report(sample_instance_id, "慢查询超阈值")

        skill = CaseToKnowledge()
        result = skill.execute(
            {"incident_id": inc_id, "instance_id": sample_instance_id},
            {}
        )
        assert result.status == "success"
        assert "doc_id" in result.data
        doc_id = result.data["doc_id"]

        # 验证文档已存入 ChromaDB
        col = get_collection("knowledge_base")
        fetched = col.get(ids=[doc_id])
        assert len(fetched["documents"]) == 1
        assert "慢查询超阈值" in fetched["documents"][0]

    def test_stores_record_in_knowledge_cases_table(
        self, test_db, test_chroma, sample_instance_id
    ):
        inc_id, _ = _insert_incident_with_report(sample_instance_id, "锁等待超时")

        skill = CaseToKnowledge()
        result = skill.execute(
            {"incident_id": inc_id, "instance_id": sample_instance_id},
            {}
        )
        assert result.status == "success"

        # 验证 knowledge_cases 表有记录
        row = db_mod.fetchone(
            "SELECT * FROM knowledge_cases WHERE incident_id=?", (inc_id,)
        )
        assert row is not None
        assert row["doc_id"] == result.data["doc_id"]
        assert "锁等待超时" in row["doc_text"]

    def test_doc_text_contains_root_cause_and_fix(
        self, test_db, test_chroma, sample_instance_id
    ):
        inc_id, _ = _insert_incident_with_report(sample_instance_id, "内存压力高")

        skill = CaseToKnowledge()
        result = skill.execute(
            {"incident_id": inc_id, "instance_id": sample_instance_id},
            {}
        )
        doc_text = result.data["doc_text"]
        assert "症状:" in doc_text
        assert "根因:" in doc_text
        assert "修复:" in doc_text

    def test_metadata_contains_incident_id(self, test_db, test_chroma, sample_instance_id):
        inc_id, _ = _insert_incident_with_report(sample_instance_id, "CPU飙高")

        skill = CaseToKnowledge()
        result = skill.execute(
            {"incident_id": inc_id, "instance_id": sample_instance_id},
            {}
        )
        metadata = result.data["metadata"]
        assert metadata["incident_id"] == inc_id
        assert metadata["source"] == "case_to_knowledge"

    def test_incident_without_report(self, test_db, test_chroma, sample_instance_id):
        """无诊断报告时，root_cause 应显示 '未知'"""
        now = datetime.now(timezone.utc).isoformat()
        inc_id = str(uuid.uuid4())
        db_mod.execute(
            "INSERT INTO incidents(id,instance_id,title,description,severity,status,"
            "trigger_metrics,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (inc_id, sample_instance_id, "无报告告警", "desc", "low",
             "open", "{}", now, now),
        )

        skill = CaseToKnowledge()
        result = skill.execute({"incident_id": inc_id}, {})
        assert result.status == "success"
        assert "未知" in result.data["doc_text"]


# ─────────────────────────────── incident_vectors ────────────────────────────


class TestIncidentVectors:

    def test_collection_exists_after_init(self, test_chroma):
        """init_chroma 后 incident_vectors collection 应自动创建"""
        client = get_client()
        collections = [c.name for c in client.list_collections()]
        assert "incident_vectors" in collections

    def test_add_and_query_incident_vector(self, test_chroma):
        """向 incident_vectors 写入后能查询相似告警"""
        col = get_collection("incident_vectors")
        doc_id = f"inc_{uuid.uuid4().hex[:8]}"
        col.add(
            ids=[doc_id],
            documents=["CPU使用率过高，触发指标: cpu_pct=95"],
            metadatas={"instance_id": "inst-001", "severity": "critical"},
        )

        result = col.query(
            query_texts=["CPU飙高"],
            n_results=1,
        )
        assert len(result["documents"][0]) >= 1

    def test_all_three_collections_exist(self, test_chroma):
        client = get_client()
        names = [c.name for c in client.list_collections()]
        assert "knowledge_base" in names
        assert "skill_descriptions" in names
        assert "incident_vectors" in names
