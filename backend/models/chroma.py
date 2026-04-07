"""ChromaDB client + collection 初始化"""
from __future__ import annotations
import chromadb
from chromadb.config import Settings
from typing import Optional

_client: Optional[chromadb.ClientAPI] = None
_chroma_path: str = ""


def init_chroma(path: str) -> chromadb.ClientAPI:
    """初始化 ChromaDB 持久化客户端并创建三个 collection"""
    global _client, _chroma_path
    _chroma_path = path
    _client = chromadb.PersistentClient(
        path=path,
        settings=Settings(anonymized_telemetry=False),
    )
    # 确保三个 collection 存在
    for name in ("knowledge_base", "skill_descriptions", "incident_vectors"):
        _client.get_or_create_collection(name=name)
    return _client


def get_client() -> chromadb.ClientAPI:
    if _client is None:
        raise RuntimeError("ChromaDB 未初始化，请先调用 init_chroma()")
    return _client


def get_collection(name: str):
    """获取指定 collection"""
    return get_client().get_or_create_collection(name=name)


def reset_client():
    """测试时重置客户端"""
    global _client
    _client = None
