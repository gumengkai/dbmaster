"""Blueprint: /api/knowledge — 知识库管理"""
import uuid
from datetime import datetime
from flask import Blueprint, request, jsonify
from models import db as db_mod
from models.chroma import get_collection

bp = Blueprint("knowledge", __name__, url_prefix="/api/knowledge")

# knowledge_cases 表实际字段:
#   id, chroma_doc_id, collection, title, category, tags,
#   source_incident_id, feedback_score, feedback_count, created_at


def _now():
    return datetime.utcnow().isoformat()


def _normalize(row: dict) -> dict:
    """将 knowledge_cases 行转换为前端 KnowledgeArticle 格式"""
    tags_raw = row.get("tags") or ""
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()] if isinstance(tags_raw, str) else (tags_raw or [])
    created = row.get("created_at") or row.get("createdAt") or ""
    return {
        "id": row.get("id", ""),
        "chroma_doc_id": row.get("chroma_doc_id", ""),
        "title": row.get("title") or "",
        "category": row.get("category") or "",
        "tags": tags,
        "content": row.get("content") or "",
        "summary": row.get("summary") or "",
        "author": row.get("author") or "system",
        "views": row.get("views") or 0,
        "feedback_score": row.get("feedback_score") or 0.0,
        "feedback_count": row.get("feedback_count") or 0,
        "createdAt": created,
        "updatedAt": created,
        "source": row.get("source") or "",
        "url": row.get("url") or "",
    }


def _fill_chroma_content(items: list[dict]) -> list[dict]:
    """批量从 ChromaDB 回填 content、summary、url（knowledge_cases 表不存储这些字段）"""
    doc_ids = [it["chroma_doc_id"] for it in items if it.get("chroma_doc_id") and not it.get("content")]
    if not doc_ids:
        return items
    try:
        col = get_collection("knowledge_base")
        result = col.get(ids=doc_ids, include=["documents", "metadatas"])
        id_to_doc  = dict(zip(result["ids"], result["documents"]))
        id_to_meta = dict(zip(result["ids"], result["metadatas"]))
    except Exception:
        return items

    for it in items:
        cid = it.get("chroma_doc_id", "")
        if not it.get("content") and cid in id_to_doc:
            full_doc = id_to_doc[cid]
            meta     = id_to_meta.get(cid, {})
            # ChromaDB 存储格式为 "title\n\ncontent"，去掉首行标题
            lines = full_doc.split("\n\n", 1)
            it["content"] = lines[1] if len(lines) > 1 else full_doc
            it["summary"] = meta.get("summary") or it["content"][:200]
            if not it.get("url"):
                it["url"] = meta.get("url", "")
    return items


def _chroma_query(q: str, category: str | None, n_results: int):
    """向 ChromaDB 查询并回查 MySQL，返回 item 列表（容错）"""
    try:
        col = get_collection("knowledge_base")
        where = {"category": category} if category else None
        results = col.query(query_texts=[q], n_results=n_results, where=where)
        ids = results.get("ids", [[]])[0]
        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        items = []
        for i, kid in enumerate(ids):
            row = db_mod.fetchone(
                "SELECT * FROM knowledge_cases WHERE chroma_doc_id=? OR id=?", (kid, kid)
            )
            if row:
                items.append(dict(row))
            else:
                meta = metas[i] if i < len(metas) else {}
                items.append({
                    "id": kid,
                    "chroma_doc_id": kid,
                    "title": meta.get("title", ""),
                    "category": meta.get("category", ""),
                    "tags": meta.get("tags", ""),
                    "content": docs[i] if i < len(docs) else "",
                    "feedback_score": 0.0,
                    "feedback_count": 0,
                    "created_at": "",
                })
        return items
    except Exception:
        return None


@bp.route("", methods=["GET"])
def list_or_search_knowledge():
    q = request.args.get("q", "") or request.args.get("search", "")
    category = request.args.get("category")
    page = int(request.args.get("page", 1))
    page_size = int(request.args.get("pageSize", 20))
    offset = (page - 1) * page_size

    if q:
        items = _chroma_query(q, category, page_size)
        if items is not None:
            normalized = _fill_chroma_content([_normalize(i) for i in items])
            return jsonify({"items": normalized, "total": len(normalized)})
        # ChromaDB 不可用时降级到 SQL 模糊搜索
        rows = db_mod.fetchall(
            "SELECT * FROM knowledge_cases WHERE title LIKE ? ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (f"%{q}%", page_size, offset),
        )
        normalized = _fill_chroma_content([_normalize(r) for r in rows])
        return jsonify({"items": normalized, "total": len(normalized)})

    conditions, params = [], []
    if category:
        conditions.append("category=?")
        params.append(category)
    where_clause = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    rows = db_mod.fetchall(
        f"SELECT * FROM knowledge_cases{where_clause} ORDER BY created_at DESC LIMIT ? OFFSET ?",
        tuple(params + [page_size, offset]),
    )
    total = (db_mod.fetchone(
        f"SELECT COUNT(*) as cnt FROM knowledge_cases{where_clause}", tuple(params)
    ) or {}).get("cnt", 0)
    normalized = _fill_chroma_content([_normalize(r) for r in rows])
    return jsonify({"items": normalized, "total": total, "page": page, "pageSize": page_size})


@bp.route("/search", methods=["GET"])
def search_knowledge():
    q = request.args.get("q", "")
    category = request.args.get("category")
    n_results = int(request.args.get("n", 10))

    if not q:
        return jsonify([])

    items = _chroma_query(q, category, n_results)
    if items is not None:
        normalized = _fill_chroma_content([_normalize(i) for i in items])
        return jsonify(normalized)
    return jsonify([])


@bp.route("", methods=["POST"])
def create_knowledge():
    """手动新增知识条目"""
    data = request.get_json(force=True)
    title = data.get("title", "")
    content = data.get("content", "")
    category = data.get("category", "manual")
    tags = data.get("tags", "")
    if isinstance(tags, list):
        tags = ",".join(tags)

    if not title and not content:
        return jsonify({"error": "title 或 content 不能同时为空"}), 400

    new_id = str(uuid.uuid4())
    chroma_doc_id = new_id
    now = _now()

    # 先写 ChromaDB
    try:
        col = get_collection("knowledge_base")
        col.add(
            ids=[chroma_doc_id],
            documents=[f"{title}\n{content}"],
            metadatas=[{"category": category, "tags": tags, "source": "manual", "title": title}],
        )
    except Exception:
        pass

    db_mod.execute(
        "INSERT INTO knowledge_cases(id,chroma_doc_id,collection,title,category,tags,feedback_score,feedback_count,created_at)"
        " VALUES(?,?,?,?,?,?,?,?,?)",
        (new_id, chroma_doc_id, "knowledge_base", title, category, tags, 0.0, 0, now),
    )
    row = db_mod.fetchone("SELECT * FROM knowledge_cases WHERE id=?", (new_id,))
    return jsonify(_normalize(row)), 201


@bp.route("/<case_id>", methods=["GET"])
def get_knowledge(case_id):
    row = db_mod.fetchone("SELECT * FROM knowledge_cases WHERE id=?", (case_id,))
    if not row:
        return jsonify({"error": "知识案例不存在"}), 404
    items = _fill_chroma_content([_normalize(row)])
    return jsonify(items[0])


@bp.route("/<case_id>", methods=["PUT"])
def update_knowledge(case_id):
    row = db_mod.fetchone("SELECT * FROM knowledge_cases WHERE id=?", (case_id,))
    if not row:
        return jsonify({"error": "知识案例不存在"}), 404

    data = request.get_json(force=True)
    title = data.get("title", row["title"])
    content = data.get("content", "")
    category = data.get("category", row["category"])
    tags = data.get("tags", row.get("tags", ""))
    if isinstance(tags, list):
        tags = ",".join(tags)

    db_mod.execute(
        "UPDATE knowledge_cases SET title=?,category=?,tags=? WHERE id=?",
        (title, category, tags, case_id),
    )

    try:
        chroma_doc_id = row.get("chroma_doc_id") or case_id
        col = get_collection("knowledge_base")
        col.upsert(
            ids=[chroma_doc_id],
            documents=[f"{title}\n{content}"],
            metadatas=[{"category": category, "tags": tags, "source": "manual", "title": title}],
        )
    except Exception:
        pass

    updated = db_mod.fetchone("SELECT * FROM knowledge_cases WHERE id=?", (case_id,))
    return jsonify(_normalize(updated))


@bp.route("/<case_id>", methods=["DELETE"])
def delete_knowledge(case_id):
    row = db_mod.fetchone("SELECT * FROM knowledge_cases WHERE id=?", (case_id,))
    if not row:
        return jsonify({"error": "知识案例不存在"}), 404

    db_mod.execute("DELETE FROM knowledge_cases WHERE id=?", (case_id,))

    try:
        chroma_doc_id = row.get("chroma_doc_id") or case_id
        col = get_collection("knowledge_base")
        col.delete(ids=[chroma_doc_id])
    except Exception:
        pass

    return jsonify({"message": "已删除", "id": case_id})


@bp.route("/<case_id>/feedback", methods=["POST"])
def feedback(case_id):
    data = request.get_json(force=True)
    score = float(data.get("score", 0))

    row = db_mod.fetchone("SELECT * FROM knowledge_cases WHERE id=?", (case_id,))
    if not row:
        return jsonify({"error": "知识案例不存在"}), 404

    new_count = row["feedback_count"] + 1
    new_score = (row["feedback_score"] * row["feedback_count"] + score) / new_count

    db_mod.execute(
        "UPDATE knowledge_cases SET feedback_score=?, feedback_count=? WHERE id=?",
        (new_score, new_count, case_id),
    )
    return jsonify({"message": "反馈已记录", "score": new_score, "count": new_count})
