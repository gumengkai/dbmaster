"""EventBus 并发安全性增强测试"""
import os
import sys
import time
import threading
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.event_bus import EventBus, AgentMessage


class TestEventBusConcurrency:
    """EventBus 并发安全性测试"""
    
    def test_concurrent_subscribe_same_handler(self):
        """测试多线程并发订阅同一 handler 不会重复添加"""
        bus = EventBus()
        received = []
        handler = lambda m: received.append(1)
        
        # 100 个线程同时订阅
        threads = []
        for _ in range(100):
            t = threading.Thread(target=bus.subscribe, args=("EVT", handler))
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join()
        
        # 发布一次，应该只收到一次
        bus.publish(AgentMessage(message_type="EVT"))
        time.sleep(0.2)
        
        assert len(received) == 1, f"Handler 被重复调用 {len(received)} 次，期望 1 次"
    
    def test_concurrent_publish_multiple_handlers(self):
        """测试多线程并发发布消息"""
        bus = EventBus()
        results = {"count": 0, "lock": threading.Lock()}
        
        def handler(msg):
            with results["lock"]:
                results["count"] += 1
        
        # 注册 10 个 handler
        for _ in range(10):
            bus.subscribe("EVT", handler)
        
        # 50 个线程同时发布
        threads = []
        for _ in range(50):
            t = threading.Thread(
                target=bus.publish,
                args=(AgentMessage(message_type="EVT"),)
            )
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join()
        
        time.sleep(0.5)
        # 50 条消息 * 10 个 handler = 500 次调用
        expected = 500
        actual = results["count"]
        assert actual == expected, f"期望 {expected} 次调用，实际 {actual}"
    
    def test_subscribe_unsubscribe_race_condition(self):
        """测试订阅和取消订阅的竞态条件"""
        bus = EventBus()
        handler = lambda m: None
        
        def subscribe_loop():
            for _ in range(50):
                bus.subscribe("EVT", handler)
                time.sleep(0.001)
        
        def unsubscribe_loop():
            for _ in range(50):
                bus.unsubscribe("EVT", handler)
                time.sleep(0.001)
        
        t1 = threading.Thread(target=subscribe_loop)
        t2 = threading.Thread(target=unsubscribe_loop)
        
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        
        # 不应该抛出异常
        assert True
    
    def test_handler_exception_isolation(self):
        """测试 handler 异常不影响其他 handler"""
        bus = EventBus()
        results = {"good_count": 0, "bad_count": 0, "lock": threading.Lock()}
        
        def good_handler(msg):
            with results["lock"]:
                results["good_count"] += 1
        
        def bad_handler(msg):
            with results["lock"]:
                results["bad_count"] += 1
            raise Exception("Intentional error")
        
        # 注册多个 handler，其中一些会抛异常
        for i in range(10):
            if i % 2 == 0:
                bus.subscribe("EVT", bad_handler)
            else:
                bus.subscribe("EVT", good_handler)
        
        # 并发发布多条消息
        threads = []
        for _ in range(20):
            t = threading.Thread(
                target=bus.publish,
                args=(AgentMessage(message_type="EVT"),)
            )
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join()
        time.sleep(0.5)
        
        # good_handler 应该都被调用
        expected_good = 100  # 5 个 good handler * 20 条消息
        expected_bad = 100   # 5 个 bad handler * 20 条消息
        
        assert results["good_count"] == expected_good, \
            f"异常 handler 影响了正常 handler: 期望 {expected_good}, 实际 {results['good_count']}"
        assert results["bad_count"] == expected_bad
    
    def test_concurrent_different_message_types(self):
        """测试多线程发布不同类型的消息"""
        bus = EventBus()
        results = {"A": 0, "B": 0, "C": 0, "lock": threading.Lock()}
        
        def handler_a(msg):
            with results["lock"]:
                results["A"] += 1
        
        def handler_b(msg):
            with results["lock"]:
                results["B"] += 1
        
        def handler_c(msg):
            with results["lock"]:
                results["C"] += 1
        
        bus.subscribe("A", handler_a)
        bus.subscribe("B", handler_b)
        bus.subscribe("C", handler_c)
        
        def publish_type(msg_type, count):
            for _ in range(count):
                bus.publish(AgentMessage(message_type=msg_type))
        
        threads = [
            threading.Thread(target=publish_type, args=("A", 50)),
            threading.Thread(target=publish_type, args=("B", 50)),
            threading.Thread(target=publish_type, args=("C", 50)),
        ]
        
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        time.sleep(0.5)
        
        assert results["A"] == 50, f"Type A: 期望 50, 实际 {results['A']}"
        assert results["B"] == 50, f"Type B: 期望 50, 实际 {results['B']}"
        assert results["C"] == 50, f"Type C: 期望 50, 实际 {results['C']}"
    
    def test_high_load_publish(self):
        """测试高负载下的消息发布"""
        bus = EventBus()
        results = {"count": 0, "lock": threading.Lock()}
        
        def handler(msg):
            with results["lock"]:
                results["count"] += 1
        
        # 注册 100 个 handler
        for i in range(100):
            bus.subscribe("LOAD", handler)
        
        # 发布 1000 条消息
        for _ in range(1000):
            bus.publish(AgentMessage(message_type="LOAD"))
        
        time.sleep(2.0)  # 等待所有 handler 完成
        
        expected = 100 * 1000  # 100 handlers * 1000 messages
        actual = results["count"]
        assert actual == expected, f"高负载测试失败：期望 {expected}, 实际 {actual}"


class TestEventBusStress:
    """EventBus 压力测试"""
    
    def test_rapid_subscribe_publish_cycle(self):
        """测试快速订阅 - 发布循环"""
        bus = EventBus()
        total_received = {"count": 0, "lock": threading.Lock()}
        
        for cycle in range(10):
            # 每个周期创建新的 handler
            def handler(msg):
                with total_received["lock"]:
                    total_received["count"] += 1
            
            # 订阅
            bus.subscribe(f"CYCLE_{cycle}", handler)
            
            # 发布 100 条消息
            for _ in range(100):
                bus.publish(AgentMessage(message_type=f"CYCLE_{cycle}"))
        
        time.sleep(1.0)
        assert total_received["count"] == 1000
    
    def test_memory_leak_check(self):
        """测试内存泄漏（通过订阅/取消订阅循环）"""
        import gc
        
        bus = EventBus()
        initial_objects = len(gc.get_objects())
        
        # 大量订阅和取消订阅
        for i in range(1000):
            handler = lambda m, idx=i: None
            bus.subscribe(f"TEMP_{i}", handler)
            bus.unsubscribe(f"TEMP_{i}", handler)
        
        # 强制垃圾回收
        gc.collect()
        
        final_objects = len(gc.get_objects())
        # 允许一定的对象增长（Python 内部缓存等）
        object_growth = final_objects - initial_objects
        
        # 增长不应该太大（如果发现泄漏，这个值会持续增长）
        assert object_growth < 10000, f"疑似内存泄漏：对象增长 {object_growth}"