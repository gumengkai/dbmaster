"""knowledge_retrieval — 基于向量检索从知识库中召回相关文档"""
from tools.base_tool import BaseTool, ToolMetadata, ToolExecutionResult
from models.chroma import get_collection


class KnowledgeRetrieval(BaseTool):

    @property
    def meta(self) -> ToolMetadata:
        return ToolMetadata(
            name="knowledge_retrieval",
            category="evolution",
            description="基于 ChromaDB 向量检索，从知识库中召回与查询最相关的文档",
            risk_level="low",
            tags=["evolution", "knowledge", "rag", "retrieval"],
        )

    def _execute(self, params: dict, context: dict) -> ToolExecutionResult:
        query = params.get("query")
        collection_name = params.get("collection", "knowledge_base")
        n_results = int(params.get("n_results", 3))

        if not query:
            return ToolExecutionResult(status="failure", error="缺少 query 参数")

        try:
            col = get_collection(collection_name)
            results = col.query(query_texts=[query], n_results=n_results)
        except Exception as e:
            return ToolExecutionResult(
                status="failure", error=f"向量检索失败: {e}"
            )

        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]
        ids = results.get("ids", [[]])[0]

        matches = []
        for i, doc in enumerate(documents):
            matches.append({
                "id": ids[i] if i < len(ids) else None,
                "document": doc,
                "metadata": metadatas[i] if i < len(metadatas) else {},
                "distance": distances[i] if i < len(distances) else None,
            })

        return ToolExecutionResult(
            status="success",
            data={
                "query": query,
                "collection": collection_name,
                "n_results": n_results,
                "matches": matches,
            },
        )
