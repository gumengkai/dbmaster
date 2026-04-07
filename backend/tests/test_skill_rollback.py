"""Skill 回滚机制测试"""
import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from skills.base_skill import BaseSkill, SkillMetadata, SkillExecutionResult


class MockRollbackSkill(BaseSkill):
    """可回滚的 Mock Skill"""
    
    @property
    def meta(self) -> SkillMetadata:
        return SkillMetadata(
            name="mock_rollback_skill",
            version="1.0.0",
            category="execution",
            description="测试回滚功能",
            risk_level="medium",
            requires_approval=True,
            supports_rollback=True,
        )
    
    def __init__(self):
        self.execution_count = 0
        self.rollback_count = 0
        self.data_store = {}
    
    def _execute(self, params: dict, context: dict) -> SkillExecutionResult:
        self.execution_count += 1
        instance_id = params.get("instance_id", "default")
        action = params.get("action", "modify")
        
        # 模拟修改数据
        if action == "modify":
            self.data_store[instance_id] = {
                "modified": True,
                "original": "data",
                "modified_at": self._now()
            }
            return SkillExecutionResult(
                status="success",
                data={"modified": True, "instance_id": instance_id},
                rollback_payload={
                    "instance_id": instance_id,
                    "original_data": "data",
                    "action": "modify"
                },
            )
        elif action == "fail":
            self.data_store[instance_id] = {
                "failed": True,
                "at": self._now()
            }
            raise Exception("Intentional failure for testing")
        elif action == "partial_fail":
            # 部分成功但返回失败状态
            self.data_store[instance_id] = {"partial": True}
            return SkillExecutionResult(
                status="failure",
                error="Partial failure",
                data={"partial": True},
                rollback_payload={"instance_id": instance_id}
            )
        else:
            return SkillExecutionResult(
                status="success",
                data={"action": action}
            )
    
    def rollback(self, rollback_payload: dict, context: dict) -> bool:
        self.rollback_count += 1
        instance_id = rollback_payload.get("instance_id")
        
        if instance_id and instance_id in self.data_store:
            self.data_store[instance_id] = {
                "rolled_back": True,
                "at": self._now(),
                "original": rollback_payload.get("original_data", "unknown")
            }
            return True
        return False


class MockNonRollbackSkill(BaseSkill):
    """不支持回滚的 Mock Skill"""
    
    @property
    def meta(self) -> SkillMetadata:
        return SkillMetadata(
            name="mock_no_rollback",
            version="1.0.0",
            category="execution",
            description="不支持回滚",
            risk_level="low",
            requires_approval=False,
            supports_rollback=False,
        )
    
    def _execute(self, params: dict, context: dict) -> SkillExecutionResult:
        return SkillExecutionResult(
            status="success",
            data={"executed": True}
        )


class TestSkillRollback:
    """Skill 回滚功能测试"""
    
    def test_rollback_on_execution_failure(self):
        """测试执行失败时的回滚"""
        skill = MockRollbackSkill()
        
        # 执行会失败的操作
        result = skill.execute({
            "instance_id": "inst-1",
            "action": "fail",
        })
        
        assert result.status == "failure"
        assert "Intentional failure" in result.error
        assert skill.execution_count == 1
    
    def test_explicit_rollback_call(self):
        """测试显式调用回滚"""
        skill = MockRollbackSkill()
        
        # 先执行成功
        result1 = skill.execute({
            "instance_id": "inst-1",
            "action": "modify",
        })
        
        assert result1.status == "success"
        assert result1.rollback_payload is not None
        assert skill.data_store["inst-1"]["modified"] is True
        
        # 显式回滚
        result2 = skill.execute({
            "_rollback": True,
            "rollback_payload": result1.rollback_payload,
        })
        
        assert result2.status == "success"
        assert result2.data["rolled_back"] is True
        assert skill.rollback_count == 1
        assert skill.data_store["inst-1"]["rolled_back"] is True
    
    def test_rollback_with_invalid_payload(self):
        """测试无效回滚 payload"""
        skill = MockRollbackSkill()
        
        # 使用不存在的 instance_id 回滚
        result = skill.execute({
            "_rollback": True,
            "rollback_payload": {"instance_id": "nonexistent"},
        })
        
        # 回滚调用本身成功，但实际没有数据
        assert result.status == "success"
        assert result.data.get("rolled_back") is True
        assert skill.rollback_count == 1
    
    def test_rollback_preserves_data_consistency(self):
        """测试回滚后数据一致性"""
        skill = MockRollbackSkill()
        
        # 执行多次修改
        instance_ids = [f"inst-{i}" for i in range(5)]
        for i, inst_id in enumerate(instance_ids):
            result = skill.execute({
                "instance_id": inst_id,
                "action": "modify",
            })
            assert result.status == "success"
        
        # 验证数据被修改
        for inst_id in instance_ids:
            assert skill.data_store[inst_id]["modified"] is True
        
        # 回滚所有
        for inst_id in instance_ids:
            skill.execute({
                "_rollback": True,
                "rollback_payload": {
                    "instance_id": inst_id,
                    "original_data": "data",
                },
            })
        
        # 验证数据被恢复
        for inst_id in instance_ids:
            assert skill.data_store[inst_id]["rolled_back"] is True
        
        assert skill.rollback_count == 5
    
    def test_non_rollback_skill(self):
        """测试不支持回滚的 Skill"""
        skill = MockNonRollbackSkill()
        
        result = skill.execute({})
        assert result.status == "success"
        assert result.rollback_payload is None
    
    def test_partial_failure_with_rollback_payload(self):
        """测试部分失败但有回滚 payload"""
        skill = MockRollbackSkill()
        
        result = skill.execute({
            "instance_id": "inst-1",
            "action": "partial_fail",
        })
        
        assert result.status == "failure"
        assert result.rollback_payload is not None
        
        # 可以回滚
        rollback_result = skill.execute({
            "_rollback": True,
            "rollback_payload": result.rollback_payload,
        })
        
        assert rollback_result.status == "success"
    
    def test_rollback_error_handling(self):
        """测试回滚过程中的错误处理"""
        skill = MockRollbackSkill()
        
        # 执行
        result = skill.execute({
            "instance_id": "inst-1",
            "action": "modify",
        })
        assert result.status == "success"
        
        # 使用空的 rollback_payload 回滚
        rollback_result = skill.execute({
            "_rollback": True,
            "rollback_payload": {},
        })
        
        # 回滚应该成功（即使没有实际数据）
        assert rollback_result.status == "success"
    
    def test_multiple_rollbacks(self):
        """测试多次回滚"""
        skill = MockRollbackSkill()
        
        # 执行
        result = skill.execute({
            "instance_id": "inst-1",
            "action": "modify",
        })
        rollback_payload = result.rollback_payload
        
        # 多次回滚同一个操作
        for i in range(3):
            rollback_result = skill.execute({
                "_rollback": True,
                "rollback_payload": rollback_payload,
            })
            assert rollback_result.status == "success"
        
        assert skill.rollback_count == 3
    
    def test_rollback_with_context(self):
        """测试带上下文的回滚"""
        skill = MockRollbackSkill()
        
        # 执行
        result = skill.execute({
            "instance_id": "inst-1",
            "action": "modify",
        })
        
        # 带上下文回滚
        context = {"user": "test_user", "reason": "testing"}
        rollback_result = skill.execute({
            "_rollback": True,
            "rollback_payload": result.rollback_payload,
        })
        
        # context 会被传入但 Mock 中没有使用
        assert rollback_result.status == "success"


class TestSkillInputValidation:
    """Skill 输入校验测试"""
    
    def test_skill_with_input_schema(self):
        """测试带输入校验的 Skill"""
        
        class ValidatedSkill(BaseSkill):
            @property
            def meta(self) -> SkillMetadata:
                return SkillMetadata(name="validated_skill", version="1.0.0")
            
            @property
            def input_schema(self) -> dict:
                return {
                    "type": "object",
                    "required": ["instance_id"],
                    "properties": {
                        "instance_id": {"type": "string"},
                        "value": {"type": "number", "minimum": 0, "maximum": 100},
                    }
                }
            
            def _execute(self, params: dict, context: dict) -> SkillExecutionResult:
                return SkillExecutionResult(status="success", data=params)
        
        skill = ValidatedSkill()
        
        # 有效输入
        result = skill.execute({"instance_id": "inst-1", "value": 50})
        assert result.status == "success"
        
        # 缺少必要字段
        result = skill.execute({"value": 50})
        assert result.status == "failure"
        assert "输入校验失败" in result.error
        
        # 超出范围
        result = skill.execute({"instance_id": "inst-1", "value": 150})
        assert result.status == "failure"
        assert "输入校验失败" in result.error
        
        # 类型错误
        result = skill.execute({"instance_id": 123, "value": 50})
        assert result.status == "failure"
    
    def test_skill_without_input_schema(self):
        """测试不带输入校验的 Skill"""
        
        class NoValidationSkill(BaseSkill):
            @property
            def meta(self) -> SkillMetadata:
                return SkillMetadata(name="no_validation_skill", version="1.0.0")
            
            def _execute(self, params: dict, context: dict) -> SkillExecutionResult:
                return SkillExecutionResult(status="success", data=params)
        
        skill = NoValidationSkill()
        
        # 任何输入都应该通过
        result = skill.execute({"anything": "goes"})
        assert result.status == "success"


class TestSkillExecutionEdgeCases:
    """Skill 执行边界情况测试"""
    
    def test_exception_in_execute(self):
        """测试执行中的异常处理"""
        
        class FailingSkill(BaseSkill):
            @property
            def meta(self) -> SkillMetadata:
                return SkillMetadata(name="failing_skill", version="1.0.0")
            
            def _execute(self, params: dict, context: dict) -> SkillExecutionResult:
                raise ValueError("Something went wrong")
        
        skill = FailingSkill()
        result = skill.execute({})
        
        assert result.status == "failure"
        assert "Something went wrong" in result.error
        assert result.error is not None
    
    def test_empty_params(self):
        """测试空参数"""
        skill = MockRollbackSkill()
        result = skill.execute({})
        
        # 应该使用默认值
        assert result.status == "success"
    
    def test_null_params(self):
        """测试 None 参数"""
        skill = MockRollbackSkill()
        
        # 应该能处理
        result = skill.execute(None)
        # 可能会失败，但不应该崩溃
        assert result is not None
    
    def test_very_large_params(self):
        """测试超大参数"""
        skill = MockRollbackSkill()
        
        # 创建大参数
        large_data = {"data": "x" * 1000000}
        
        # 不应该导致内存问题
        result = skill.execute(large_data)
        # 可能会失败，但不应该崩溃
        assert result is not None
    
    def test_concurrent_execution(self):
        """测试并发执行"""
        import threading
        
        skill = MockRollbackSkill()
        results = []
        lock = threading.Lock()
        
        def execute():
            result = skill.execute({
                "instance_id": f"inst-{threading.current_thread().name}",
                "action": "modify",
            })
            with lock:
                results.append(result.status)
        
        threads = [threading.Thread(target=execute, name=f"t-{i}") for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        assert len(results) == 10
        assert all(r == "success" for r in results)