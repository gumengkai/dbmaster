"""WebSocket 功能测试"""
import json
import time
import threading
import pytest
from unittest.mock import Mock, patch
from backend.api.ws import (
    WSClient,
    WSMessage,
    ConnectionManager,
    get_connection_manager,
    publish_to_ws,
    _broadcast,
)
from backend.core.event_bus import get_event_bus, AgentMessage


class TestWSMessage:
    """测试 WebSocket 消息格式"""

    def test_message_creation(self):
        """测试消息创建"""
        msg = WSMessage(type="test", data={"key": "value"})
        
        assert msg.type == "test"
        assert msg.data == {"key": "value"}
        assert msg.client_id == ""
        assert msg.timestamp is not None

    def test_message_to_json(self):
        """测试消息 JSON 序列化"""
        msg = WSMessage(type="metrics", data={"cpu": 80.5})
        json_str = msg.to_json()
        
        parsed = json.loads(json_str)
        assert parsed["type"] == "metrics"
        assert parsed["data"]["cpu"] == 80.5
        assert "timestamp" in parsed


class TestConnectionManager:
    """测试连接管理器"""

    def setup_method(self):
        """每个测试前创建新的管理器"""
        self.manager = ConnectionManager()

    def test_add_client(self):
        """测试添加客户端"""
        mock_ws = Mock()
        client = self.manager.add_client(mock_ws, "test-client-1", "metrics")
        
        assert client.client_id == "test-client-1"
        assert "metrics" in client.topics
        
        # 验证客户端在管理器中
        retrieved = self.manager.get_client("test-client-1")
        assert retrieved is not None
        assert retrieved.client_id == "test-client-1"

    def test_remove_client(self):
        """测试移除客户端"""
        mock_ws = Mock()
        self.manager.add_client(mock_ws, "test-client-2", "incidents")
        
        # 验证客户端存在
        assert self.manager.get_client("test-client-2") is not None
        
        # 移除客户端
        self.manager.remove_client("test-client-2")
        
        # 验证客户端已移除
        assert self.manager.get_client("test-client-2") is None

    def test_get_clients_by_topic(self):
        """测试按 topic 获取客户端"""
        mock_ws1 = Mock()
        mock_ws2 = Mock()
        
        self.manager.add_client(mock_ws1, "client-1", "metrics")
        self.manager.add_client(mock_ws2, "client-2", "metrics")
        
        clients = self.manager.get_clients_by_topic("metrics")
        assert len(clients) == 2
        
        # 不同 topic 的客户端不应该出现
        clients_incidents = self.manager.get_clients_by_topic("incidents")
        assert len(clients_incidents) == 0

    def test_get_stats(self):
        """测试获取统计信息"""
        mock_ws = Mock()
        self.manager.add_client(mock_ws, "client-1", "metrics")
        self.manager.add_client(mock_ws, "client-2", "incidents")
        
        stats = self.manager.get_stats()
        
        assert stats["total_clients"] == 2
        assert stats["topic_counts"]["metrics"] == 1
        assert stats["topic_counts"]["incidents"] == 1
        assert stats["topic_counts"]["agent-stream"] == 0

    def test_client_multiple_topics(self):
        """测试客户端订阅多个 topic"""
        mock_ws = Mock()
        client = self.manager.add_client(mock_ws, "client-multi", "metrics")
        client.topics.add("incidents")
        
        metrics_clients = self.manager.get_clients_by_topic("metrics")
        incidents_clients = self.manager.get_clients_by_topic("incidents")
        
        assert len(metrics_clients) == 1
        assert len(incidents_clients) == 1


class TestBroadcast:
    """测试消息广播"""

    def setup_method(self):
        """每个测试前重置管理器"""
        self.manager = ConnectionManager()

    @patch('backend.api.ws._manager')
    def test_broadcast_to_clients(self, mock_manager):
        """测试广播消息到客户端"""
        mock_client = Mock()
        mock_client.client_id = "client-1"
        mock_client.ws = Mock()
        
        mock_manager.get_clients_by_topic.return_value = [mock_client]
        
        msg = WSMessage(type="metrics", data={"value": 100})
        _broadcast("metrics", msg)
        
        # 验证消息发送
        mock_client.ws.send.assert_called_once()
        

class TestPublishToWS:
    """测试便捷发布函数"""

    @patch('backend.api.ws._broadcast')
    def test_publish_to_ws(self, mock_broadcast):
        """测试发布消息到 WebSocket"""
        publish_to_ws("metrics", "metrics", {"cpu": 75.5})
        
        mock_broadcast.assert_called_once()
        args = mock_broadcast.call_args[0]
        assert args[0] == "metrics"
        assert isinstance(args[1], WSMessage)
        assert args[1].type == "metrics"


class TestEventBusIntegration:
    """测试 WebSocket 与 EventBus 的集成"""

    def test_event_bus_subscription(self):
        """测试 EventBus 事件订阅"""
        from backend.api.ws import init_ws
        from flask import Flask
        
        app = Flask(__name__)
        app.config["SECRET_KEY"] = "test-key"
        
        # 初始化 WebSocket（会注册 EventBus 订阅）
        init_ws(app)
        
        bus = get_event_bus()
        
        # 验证订阅已注册
        assert "metrics.collected" in bus._subscribers
        assert "incident.new" in bus._subscribers
        assert "agent.progress" in bus._subscribers

    def test_metrics_event_triggers_ws_broadcast(self):
        """测试 metrics 事件触发 WebSocket 广播"""
        from backend.api.ws import init_ws, _manager
        from flask import Flask
        
        app = Flask(__name__)
        app.config["SECRET_KEY"] = "test-key"
        init_ws(app)
        
        mock_ws = Mock()
        _manager.add_client(mock_ws, "test-client", "metrics")
        
        # 发布 metrics 事件
        bus = get_event_bus()
        event = AgentMessage(
            message_type="metrics.collected",
            payload={"cpu": 85.5, "memory": 70.2},
        )
        bus.publish(event)
        
        # 等待异步处理
        time.sleep(0.1)
        
        # 验证 WebSocket 消息发送
        assert mock_ws.send.called
        call_args = mock_ws.send.call_args[0][0]
        msg_data = json.loads(call_args)
        assert msg_data["type"] == "metrics"


class TestWSClientDataClass:
    """测试 WSClient 数据类"""

    def test_client_creation(self):
        """测试客户端创建"""
        mock_ws = Mock()
        client = WSClient(ws=mock_ws, client_id="test-123")
        
        assert client.client_id == "test-123"
        assert client.ws == mock_ws
        assert len(client.topics) == 0
        assert client.connected_at is not None

    def test_client_to_dict(self):
        """测试转换为字典"""
        mock_ws = Mock()
        client = WSClient(ws=mock_ws, client_id="test-456")
        client.topics.add("metrics")
        
        data = client.to_dict()
        
        assert data["client_id"] == "test-456"
        assert "metrics" in data["topics"]
        assert "connected_at" in data


class TestMessageTypes:
    """测试各种消息类型"""

    def test_connected_message(self):
        """测试连接成功消息"""
        msg = WSMessage(
            type="connected",
            data={
                "client_id": "client-1",
                "message": "WebSocket connection established",
            }
        )
        
        json_str = msg.to_json()
        parsed = json.loads(json_str)
        
        assert parsed["type"] == "connected"
        assert "client-1" in str(parsed["data"])

    def test_heartbeat_message(self):
        """测试心跳消息"""
        msg = WSMessage(
            type="heartbeat",
            data={"timestamp": "2024-01-01T00:00:00Z"}
        )
        
        assert msg.type == "heartbeat"
        assert msg.data["timestamp"] == "2024-01-01T00:00:00Z"

    def test_error_message(self):
        """测试错误消息"""
        msg = WSMessage(
            type="error",
            data={"message": "Authentication failed"}
        )
        
        assert msg.type == "error"
        assert "Authentication failed" in str(msg.data)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])