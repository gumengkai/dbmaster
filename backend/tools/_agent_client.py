"""Go Agent HTTP 客户端 — 所有与目标实例的交互统一经过 Go Agent"""
from __future__ import annotations
import requests
from models import db as db_mod


def _agent_base(instance_id: str) -> str | None:
    """从 DBMaster DB 查出实例的 agent base URL，例如 http://10.0.0.1:9877"""
    row = db_mod.fetchone(
        "SELECT host, agent_port FROM instances WHERE id=?", (instance_id,)
    )
    if not row:
        return None
    port = row.get("agent_port") or 9877
    return f"http://{row['host']}:{port}"


def agent_query(instance_id: str, sql: str, params: list | None = None) -> list[dict]:
    """向 Go Agent POST /query，返回行列表。失败时抛出 RuntimeError。"""
    base = _agent_base(instance_id)
    if not base:
        raise RuntimeError(f"实例 {instance_id} 不存在")
    resp = requests.post(
        f"{base}/query",
        json={"sql": sql, "params": params or []},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise RuntimeError(data["error"])
    return data.get("rows", [])


def agent_exec(instance_id: str, sql: str, params: list | None = None) -> int:
    """向 Go Agent POST /exec，返回受影响行数。失败时抛出 RuntimeError。"""
    base = _agent_base(instance_id)
    if not base:
        raise RuntimeError(f"实例 {instance_id} 不存在")
    resp = requests.post(
        f"{base}/exec",
        json={"sql": sql, "params": params or []},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise RuntimeError(data["error"])
    return data.get("rows_affected", 0)


def agent_innodb_status(instance_id: str) -> str:
    """向 Go Agent GET /innodb_status，返回 STATUS 文本。"""
    base = _agent_base(instance_id)
    if not base:
        raise RuntimeError(f"实例 {instance_id} 不存在")
    resp = requests.get(f"{base}/innodb_status", timeout=15)
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise RuntimeError(data["error"])
    return data.get("status", "")


def agent_replica_status(instance_id: str) -> dict:
    """向 Go Agent GET /replica_status，返回 {is_replica, rows:[...]}。"""
    base = _agent_base(instance_id)
    if not base:
        raise RuntimeError(f"实例 {instance_id} 不存在")
    resp = requests.get(f"{base}/replica_status", timeout=15)
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise RuntimeError(data["error"])
    return data


def agent_locks(instance_id: str) -> list[dict]:
    """向 Go Agent GET /locks，返回锁等待行列表。"""
    base = _agent_base(instance_id)
    if not base:
        raise RuntimeError(f"实例 {instance_id} 不存在")
    resp = requests.get(f"{base}/locks", timeout=10)
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise RuntimeError(data["error"])
    return data.get("locks", [])
