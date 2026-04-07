#!/usr/bin/env python3
"""
重建 ChromaDB 向量索引
原因：ChromaDB 版本升级导致 HNSW 向量文件格式不兼容

策略：
1. 从旧 ChromaDB 导出所有文档（col.get()，不走向量索引）
2. 备份整个 chroma 目录
3. 清空 HNSW 向量文件，保留 chroma.sqlite3（collection 元数据）
4. 重新 add 文档，触发 ChromaDB 重建向量索引
"""
import sys, os, shutil, time, glob

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))

from config import Config
import chromadb
from chromadb.config import Settings

CFG_PATH = os.path.join(os.path.dirname(__file__), '..', 'config.yml')
cfg = Config(CFG_PATH)
CHROMA_PATH = os.path.abspath(cfg.chroma_path)
COLLECTIONS = ["knowledge_base", "skill_descriptions", "incident_vectors"]
BATCH_SIZE = 200

print(f"ChromaDB 路径: {CHROMA_PATH}")
print(f"ChromaDB 版本: {chromadb.__version__}")


def open_client(path: str):
    return chromadb.PersistentClient(
        path=path,
        settings=Settings(anonymized_telemetry=False),
    )


# ── Step 1: 从现有 ChromaDB 导出所有文档 ─────────────────────────
print("\n[1/4] 读取现有 ChromaDB 文档（不走向量索引）...")
old_data: dict[str, dict] = {}
client = open_client(CHROMA_PATH)
for name in COLLECTIONS:
    try:
        col = client.get_or_create_collection(name=name)
        count = col.count()
        print(f"  {name}: {count} 条文档")
        if count == 0:
            old_data[name] = {"ids": [], "documents": [], "metadatas": []}
            continue
        result = col.get(include=["documents", "metadatas"])
        old_data[name] = {
            "ids": result["ids"],
            "documents": result["documents"] or [""] * len(result["ids"]),
            "metadatas": result["metadatas"] or [{}] * len(result["ids"]),
        }
        print(f"    → 导出 {len(result['ids'])} 条")
    except Exception as e:
        print(f"  ⚠ {name} 读取失败: {e}")
        old_data[name] = {"ids": [], "documents": [], "metadatas": []}

# 关闭旧客户端，释放文件锁
del client
total_docs = sum(len(v["ids"]) for v in old_data.values())
print(f"  共导出 {total_docs} 条文档")

# ── Step 2: 备份 ─────────────────────────────────────────────────
backup_path = CHROMA_PATH + f".bak.{int(time.time())}"
print(f"\n[2/4] 备份到 {backup_path} ...")
shutil.copytree(CHROMA_PATH, backup_path)
print("  备份完成")

# ── Step 3: 清空 HNSW 向量文件，保留 chroma.sqlite3 ─────────────
print(f"\n[3/4] 清空损坏的 HNSW 向量文件...")
for entry in os.listdir(CHROMA_PATH):
    full = os.path.join(CHROMA_PATH, entry)
    if os.path.isdir(full):
        shutil.rmtree(full)
        print(f"  删除向量目录: {entry}")
# 保留 chroma.sqlite3，只确保其可写
sqlite_file = os.path.join(CHROMA_PATH, "chroma.sqlite3")
if os.path.exists(sqlite_file):
    os.chmod(sqlite_file, 0o644)
    print(f"  保留 chroma.sqlite3（{os.path.getsize(sqlite_file)//1024}KB）")

# ── Step 4: 重新初始化并写入文档 ─────────────────────────────────
print(f"\n[4/4] 重新写入文档，建立向量索引...")
new_client = open_client(CHROMA_PATH)

for name in COLLECTIONS:
    data = old_data[name]
    ids, documents, metadatas = data["ids"], data["documents"], data["metadatas"]
    total = len(ids)
    if total == 0:
        new_client.get_or_create_collection(name=name)
        print(f"  {name}: 无数据，跳过")
        continue

    col = new_client.get_or_create_collection(name=name)
    print(f"  {name}: 写入 {total} 条...")
    ok_count, t0 = 0, time.time()

    for start in range(0, total, BATCH_SIZE):
        end = min(start + BATCH_SIZE, total)
        b_ids   = ids[start:end]
        b_docs  = [d if d else " " for d in documents[start:end]]
        b_metas = []
        for m in metadatas[start:end]:
            clean = {k: v for k, v in (m or {}).items()
                     if isinstance(v, (str, int, float, bool))}
            b_metas.append(clean)
        try:
            col.add(ids=b_ids, documents=b_docs, metadatas=b_metas)
            ok_count += len(b_ids)
        except Exception:
            try:
                col.upsert(ids=b_ids, documents=b_docs, metadatas=b_metas)
                ok_count += len(b_ids)
            except Exception as e2:
                print(f"\n    ⚠ batch {start}-{end} 失败: {e2}")

        elapsed = time.time() - t0
        speed = ok_count / elapsed if elapsed > 0 else 0
        print(f"    {ok_count}/{total}  {speed:.0f} docs/s", end="\r", flush=True)

    print(f"    {name}: 完成 {ok_count}/{total}  ({time.time()-t0:.1f}s)        ")

# ── 验证 ─────────────────────────────────────────────────────────
print("\n[验证] 测试向量搜索...")
kb = new_client.get_or_create_collection("knowledge_base")
results = kb.query(query_texts=["slow query index optimization"], n_results=3)
ids_found = results.get("ids", [[]])[0]
metas_found = results.get("metadatas", [[]])[0]
if ids_found:
    print(f"  向量搜索成功，返回 {len(ids_found)} 条:")
    for m in metas_found:
        print(f"    [{m.get('category','')}] {m.get('title','')[:60]}")
    print(f"\n✓ 重建完成！备份: {backup_path}")
    print("  请重启后端服务。")
else:
    print("  ✗ 搜索返回空，请检查")
    sys.exit(1)
