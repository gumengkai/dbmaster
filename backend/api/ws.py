"""WebSocket handlers (flask-sock) - 实时通信模块

支持三个 WebSocket 端点：
- /ws/metrics - 实时指标推送
- /ws/incidents - 新告警推送  
- /ws/agent-stream - Agent 执行进度流（审批用）

与 EventBus 集成，支持多客户端并发和断线重连
"""
import json
import time
import threading
import logging
from typing import Optional, Set, Dict, Any
from dataclasses import dataclass, field, asdict
from datetime import datetime
from flask import Blueprint, request, session
from flask_sock import Sock
from werkzeug.exceptions import Unauthorized

from core.event_bus import get_event_bus, AgentMessage

logger = logging.getLogger(__name__)

bp = Blueprint("ws", __name__)
sock = Sock()


@dataclass
class WSClient:
    """WebSocket 客户端连接封装"""
    ws: Any
    client_id: str = field(default_factory=lambda: f"client-{int(time.time()*1000)}")
    connected_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    topics: Set[str] = field(default_factory=set)
    
    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class WSMessage:
    """WebSocket 消息格式"""
    type: str  # connected, disconnected, metrics, incident, agent-progress, error
    data: dict
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    client_id: str = ""
    
    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


# 连接管理器
class ConnectionManager:
    """管理 WebSocket 连接的线程安全管理器"""
    
    def __init__(self):
        self._lock = threading.RLock()
        self._clients: Dict[str, WSClient] = {}  # client_id -> WSClient
        self._topic_subscriptions: Dict[str, Set[str]] = {  # topic -> set of client_ids
            "metrics": set(),
            "incidents": set(),
            "agent-stream": set(),
        }
    
    def add_client(self, ws, client_id: str, topic: str) -> WSClient:
        """添加新客户端连接"""
        client = WSClient(ws=ws, client_id=client_id)
        client.topics.add(topic)
        
        with self._lock:
            self._clients[client_id] = client
            if topic in self._topic_subscriptions:
                self._topic_subscriptions[topic].add(client_id)
        
        logger.info(f"Client connected: {client_id} to topic {topic}")
        return client
    
    def remove_client(self, client_id: str) -> None:
        """移除客户端连接"""
        with self._lock:
            client = self._clients.pop(client_id, None)
            if client:
                for topic in client.topics:
                    self._topic_subscriptions.get(topic, set()).discard(client_id)
                logger.info(f"Client disconnected: {client_id}")
    
    def get_clients_by_topic(self, topic: str) -> list[WSClient]:
        """获取订阅某 topic 的所有客户端"""
        with self._lock:
            client_ids = self._topic_subscriptions.get(topic, set())
            return [self._clients[cid] for cid in client_ids if cid in self._clients]
    
    def get_client(self, client_id: str) -> Optional[WSClient]:
        """获取指定客户端"""
        return self._clients.get(client_id)
    
    def get_stats(self) -> dict:
        """获取连接统计"""
        with self._lock:
            return {
                "total_clients": len(self._clients),
                "topic_counts": {topic: len(clients) for topic, clients in self._topic_subscriptions.items()},
            }


# 全局连接管理器
_manager = ConnectionManager()


def init_ws(app):
    """初始化 WebSocket"""
    sock.init_app(app)
    _subscribe_to_eventbus()
    logger.info("WebSocket initialized")


def _subscribe_to_eventbus():
    """订阅 EventBus 事件，实现 WebSocket 与 EventBus 的集成"""
    bus = get_event_bus()
    
    # 订阅指标事件
    def on_metrics_event(msg: AgentMessage):
        if msg.message_type in ["metrics.collected", "metrics.anomaly"]:
            data = msg.payload
            ws_msg = WSMessage(
                type="metrics",
                data=data,
            )
            _broadcast("metrics", ws_msg)
    
    # 订阅告警事件
    def on_incident_event(msg: AgentMessage):
        if msg.message_type in ["incident.new", "incident.resolved", "incident.acknowledged",
                                "INCIDENT_CREATED"]:
            payload = msg.payload or {}
            # 统一为前端期望的驼峰格式
            incident_id = payload.get("incident_id") or payload.get("id")
            data = payload
            if incident_id and "title" not in payload:
                # 从数据库补全 title 等字段
                try:
                    from models import db as _db
                    row = _db.fetchone("SELECT * FROM incidents WHERE id=?", (incident_id,))
                    if row:
                        data = {
                            "id": row["id"],
                            "instanceId": row.get("instance_id", ""),
                            "instanceName": row.get("instance_name") or row.get("instance_id", ""),
                            "level": row.get("level") or row.get("severity", "info"),
                            "title": row.get("title", ""),
                            "description": row.get("description") or row.get("message", ""),
                            "status": row.get("status", "active"),
                            "createdAt": row.get("created_at", ""),
                        }
                except Exception:
                    pass
            ws_msg = WSMessage(
                type="incident",
                data=data,
            )
            _broadcast("incidents", ws_msg)
    
    # 订阅 Agent 事件
    def on_agent_event(msg: AgentMessage):
        if msg.message_type in ["agent.progress", "agent.completed", "agent.error"]:
            data = msg.payload
            data["message_type"] = msg.message_type
            data["correlation_id"] = msg.correlation_id
            ws_msg = WSMessage(
                type="agent-progress",
                data=data,
            )
            _broadcast("agent-stream", ws_msg)
    
    bus.subscribe("metrics.collected", on_metrics_event)
    bus.subscribe("metrics.anomaly", on_metrics_event)
    bus.subscribe("incident.new", on_incident_event)
    bus.subscribe("incident.resolved", on_incident_event)
    bus.subscribe("incident.acknowledged", on_incident_event)
    bus.subscribe("INCIDENT_CREATED", on_incident_event)
    bus.subscribe("agent.progress", on_agent_event)
    bus.subscribe("agent.completed", on_agent_event)
    bus.subscribe("agent.error", on_agent_event)
    
    logger.info("EventBus subscriptions registered")


def _broadcast(topic: str, ws_msg: WSMessage) -> None:
    """广播消息到某 topic 的所有客户端"""
    clients = _manager.get_clients_by_topic(topic)
    msg_json = ws_msg.to_json()
    
    failed_clients = []
    for client in clients:
        try:
            client.ws.send(msg_json)
        except Exception as e:
            logger.warning(f"Failed to send to {client.client_id}: {e}")
            failed_clients.append(client.client_id)
    
    # 清理失败的连接
    for client_id in failed_clients:
        _manager.remove_client(client_id)


def _authenticate_ws() -> Optional[str]:
    """简单的 WebSocket 认证（可选）"""
    # 从查询参数获取 token
    token = request.args.get("token", "")
    
    # 这里可以实现具体的认证逻辑
    # 当前返回一个临时 client_id
    if token:
        return f"client-{token[:8]}-{int(time.time())}"
    
    # 无 token 时允许连接（生产环境应要求认证）
    logger.warning("WebSocket connection without token")
    return f"client-anon-{int(time.time())}"


def _send_connected_msg(ws, client_id: str):
    """发送连接成功消息"""
    msg = WSMessage(
        type="connected",
        data={
            "client_id": client_id,
            "message": "WebSocket connection established",
            "timestamp": datetime.utcnow().isoformat(),
        },
        client_id=client_id,
    )
    ws.send(msg.to_json())


@sock.route("/ws/metrics")
def ws_metrics(ws):
    """实时指标推送端点
    
    客户端连接后会自动收到当前指标，之后当有新指标时实时推送
    """
    # 认证（可选）
    client_id = _authenticate_ws()
    if not client_id:
        ws.send(WSMessage(type="error", data={"message": "Authentication failed"}).to_json())
        return
    
    # 注册客户端
    client = _manager.add_client(ws, client_id, "metrics")
    _send_connected_msg(ws, client_id)
    
    # 发送初始连接信息
    stats = _manager.get_stats()
    ws.send(WSMessage(
        type="info",
        data={"message": "Connected to metrics stream", "stats": stats},
        client_id=client_id,
    ).to_json())
    
    # 保持连接，处理心跳
    try:
        while True:
            data = ws.receive(timeout=30)
            if data is None:
                break
            
            # 处理心跳
            try:
                msg = json.loads(data)
                if msg.get("type") == "heartbeat":
                    ws.send(WSMessage(
                        type="heartbeat",
                        data={"timestamp": datetime.utcnow().isoformat()},
                        client_id=client_id,
                    ).to_json())
            except json.JSONDecodeError:
                pass
                
    except (BrokenPipeError, ConnectionResetError):
        logger.info(f"Client {client_id} connection lost")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
    finally:
        _manager.remove_client(client_id)


@sock.route("/ws/incidents")
def ws_incidents(ws):
    """新告警推送端点
    
    实时推送新告警、告警解决、告警确认等事件
    """
    # 认证（可选）
    client_id = _authenticate_ws()
    if not client_id:
        ws.send(WSMessage(type="error", data={"message": "Authentication failed"}).to_json())
        return
    
    # 注册客户端
    client = _manager.add_client(ws, client_id, "incidents")
    _send_connected_msg(ws, client_id)
    
    # 发送初始连接信息
    stats = _manager.get_stats()
    ws.send(WSMessage(
        type="info",
        data={"message": "Connected to incidents stream", "stats": stats},
        client_id=client_id,
    ).to_json())
    
    # 保持连接，处理心跳
    try:
        while True:
            data = ws.receive(timeout=30)
            if data is None:
                break
            
            # 处理心跳
            try:
                msg = json.loads(data)
                if msg.get("type") == "heartbeat":
                    ws.send(WSMessage(
                        type="heartbeat",
                        data={"timestamp": datetime.utcnow().isoformat()},
                        client_id=client_id,
                    ).to_json())
            except json.JSONDecodeError:
                pass
                
    except (BrokenPipeError, ConnectionResetError):
        logger.info(f"Client {client_id} connection lost")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
    finally:
        _manager.remove_client(client_id)


@sock.route("/ws/agent-stream")
def ws_agent_stream(ws):
    """Agent 执行进度流端点（审批用）
    
    实时推送 Agent 执行进度，支持审批交互
    """
    # 认证（可选）
    client_id = _authenticate_ws()
    if not client_id:
        ws.send(WSMessage(type="error", data={"message": "Authentication failed"}).to_json())
        return
    
    # 注册客户端
    client = _manager.add_client(ws, client_id, "agent-stream")
    _send_connected_msg(ws, client_id)
    
    # 发送初始连接信息
    stats = _manager.get_stats()
    ws.send(WSMessage(
        type="info",
        data={
            "message": "Connected to agent progress stream",
            "stats": stats,
            "supported_events": ["agent.progress", "agent.completed", "agent.error"],
        },
        client_id=client_id,
    ).to_json())
    
    # 保持连接，处理心跳和审批响应
    try:
        while True:
            data = ws.receive(timeout=30)
            if data is None:
                break
            
            # 处理收到的消息
            try:
                msg = json.loads(data)
                msg_type = msg.get("type")
                
                if msg_type == "heartbeat":
                    ws.send(WSMessage(
                        type="heartbeat",
                        data={"timestamp": datetime.utcnow().isoformat()},
                        client_id=client_id,
                    ).to_json())
                
                elif msg_type == "approval":
                    # 处理审批响应
                    approval_data = msg.get("data", {})
                    correlation_id = approval_data.get("correlation_id")
                    approved = approval_data.get("approved", False)
                    
                    logger.info(f"Received approval: correlation_id={correlation_id}, approved={approved}")
                    
                    # 发布审批结果到 EventBus
                    bus = get_event_bus()
                    approval_msg = AgentMessage(
                        message_type="agent.approval",
                        payload={
                            "correlation_id": correlation_id,
                            "approved": approved,
                            "response": approval_data.get("response"),
                        },
                        sender_id=client_id,
                        correlation_id=correlation_id,
                    )
                    bus.publish(approval_msg)
                    
                    # 确认收到审批
                    ws.send(WSMessage(
                        type="approval-ack",
                        data={
                            "correlation_id": correlation_id,
                            "message": "Approval received",
                        },
                        client_id=client_id,
                    ).to_json())
                    
            except json.JSONDecodeError:
                logger.warning(f"Invalid JSON from client {client_id}")
                
    except (BrokenPipeError, ConnectionResetError):
        logger.info(f"Client {client_id} connection lost")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
    finally:
        _manager.remove_client(client_id)


@bp.route("/ws/stats")
def ws_stats():
    """获取 WebSocket 连接统计"""
    return _manager.get_stats()


@bp.route("/ws/clients")
def ws_clients():
    """获取客户端列表（用于调试）"""
    with _manager._lock:
        clients = []
        for client_id, client in _manager._clients.items():
            clients.append({
                "client_id": client_id,
                "topics": list(client.topics),
                "connected_at": client.connected_at,
            })
        return {"clients": clients}


# 便捷发布函数，可在其他模块中调用
def publish_to_ws(topic: str, type_: str, data: dict):
    """发布消息到 WebSocket
    
    使用示例:
        from api.ws import publish_to_ws
        publish_to_ws("metrics", "metrics", {"cpu": 80.5, "memory": 70.2})
    """
    ws_msg = WSMessage(type=type_, data=data)
    _broadcast(topic, ws_msg)


def get_connection_manager() -> ConnectionManager:
    """获取连接管理器（用于测试）"""
    return _manager