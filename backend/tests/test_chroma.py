# test_chroma.py
"""ChromaDB 模块测试"""
import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.chroma import init_chroma, get_client, get_collection, reset_client


class TestChromaInit:
    def test_init_creates_collections(self, test_chroma):
        client = test_chroma
        names = [c.name for c in client.list_collections()]
        assert "knowledge_base" in names
        assert "skill_descriptions" in names
        assert "incident_vectors" in names

    def test_get_client_after_init(self, test_chroma):
        client = get_client()
        assert client is not None

    def test_get_client_before_init(self):
        reset_client()
        with pytest.raises(RuntimeError, match="未初始化"):
            get_client()

    def test_get_collection(self, test_chroma):
        col = get_collection("knowledge_base")
        assert col is not None
        assert col.name == "knowledge_base"

    def test_add_and_query(self, test_chroma):
        col = get_collection("knowledge_base")
        col.add(ids=["doc1"], documents=["MySQL 慢查询优化案例"])
        results = col.query(query_texts=["慢查询"], n_results=1)
        assert len(results["ids"][0]) == 1
        assert results["ids"][0][0] == "doc1"

    def test_add_with_metadata(self, test_chroma):
        col = get_collection("knowledge_base")
        col.add(ids=["doc2"], documents=["死锁检测"], metadatas=[{"category": "lock"}])
        results = col.query(query_texts=["死锁"], n_results=1)
        assert results["metadatas"][0][0]["category"] == "lock"
