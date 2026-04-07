# test_event_bus.py
"""EventBus 事件总线测试"""
import os
import sys
import time
import threading
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.event_bus import EventBus, AgentMessage, get_event_bus, reset_event_bus


class TestAgentMessage:
    def test_defaults(self):
        msg = AgentMessage(message_type="TEST")
        assert msg.message_type == "TEST"
        assert msg.sender_id == "system"
        assert msg.recipient_id is None
        assert msg.priority == 0
        assert msg.id  # UUID generated
        assert msg.timestamp  # timestamp generated

    def test_custom_fields(self):
        msg = AgentMessage(
            message_type="X", payload={"k": "v"}, sender_id="agent1",
            recipient_id="agent2", correlation_id="corr-1", priority=5,
        )
        assert msg.payload == {"k": "v"}
        assert msg.sender_id == "agent1"
        assert msg.recipient_id == "agent2"
        assert msg.correlation_id == "corr-1"
        assert msg.priority == 5


class TestEventBus:
    def test_subscribe_and_publish(self):
        bus = EventBus()
        received = []
        bus.subscribe("EVT", lambda m: received.append(m))
        bus.publish(AgentMessage(message_type="EVT", payload={"data": 1}))
        time.sleep(0.1)
        assert len(received) == 1
        assert received[0].payload == {"data": 1}

    def test_multiple_handlers(self):
        bus = EventBus()
        results = []
        bus.subscribe("EVT", lambda m: results.append("a"))
        bus.subscribe("EVT", lambda m: results.append("b"))
        bus.publish(AgentMessage(message_type="EVT"))
        time.sleep(0.1)
        assert "a" in results
        assert "b" in results

    def test_unsubscribe(self):
        bus = EventBus()
        received = []
        handler = lambda m: received.append(1)
        bus.subscribe("EVT", handler)
        bus.unsubscribe("EVT", handler)
        bus.publish(AgentMessage(message_type="EVT"))
        time.sleep(0.1)
        assert len(received) == 0

    def test_unsubscribe_nonexistent(self):
        bus = EventBus()
        bus.unsubscribe("NOPE", lambda m: None)  # should not raise

    def test_no_handlers(self):
        bus = EventBus()
        bus.publish(AgentMessage(message_type="UNKNOWN"))  # should not raise

    def test_handler_exception_does_not_crash(self):
        bus = EventBus()
        received = []
        bus.subscribe("EVT", lambda m: 1 / 0)  # raises
        bus.subscribe("EVT", lambda m: received.append(1))
        bus.publish(AgentMessage(message_type="EVT"))
        time.sleep(0.2)
        assert len(received) == 1  # second handler still runs

    def test_clear(self):
        bus = EventBus()
        received = []
        bus.subscribe("EVT", lambda m: received.append(1))
        bus.clear()
        bus.publish(AgentMessage(message_type="EVT"))
        time.sleep(0.1)
        assert len(received) == 0

    def test_duplicate_subscribe_ignored(self):
        bus = EventBus()
        received = []
        handler = lambda m: received.append(1)
        bus.subscribe("EVT", handler)
        bus.subscribe("EVT", handler)  # duplicate
        bus.publish(AgentMessage(message_type="EVT"))
        time.sleep(0.1)
        assert len(received) == 1

    def test_different_message_types(self):
        bus = EventBus()
        a_msgs, b_msgs = [], []
        bus.subscribe("A", lambda m: a_msgs.append(1))
        bus.subscribe("B", lambda m: b_msgs.append(1))
        bus.publish(AgentMessage(message_type="A"))
        time.sleep(0.1)
        assert len(a_msgs) == 1
        assert len(b_msgs) == 0


class TestGlobalEventBus:
    def test_singleton(self):
        reset_event_bus()
        b1 = get_event_bus()
        b2 = get_event_bus()
        assert b1 is b2

    def test_reset(self):
        reset_event_bus()
        b1 = get_event_bus()
        reset_event_bus()
        b2 = get_event_bus()
        assert b1 is not b2
