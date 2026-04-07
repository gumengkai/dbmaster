# DBMaster 架构设计文档

## 1. 系统概述

DBMaster 是一个具备"**感知、诊断、决策、执行、进化**"闭环能力的数据库智能体系统。

### 1.1 设计目标

- **主动感知**: 从被动响应转向主动发现
- **精准诊断**: 结合专家经验与 AI 推理
- **安全执行**: 人机协同，风险可控
- **持续进化**: 从历史案例中学习成长

### 1.2 核心特性

| 特性 | 描述 |
|------|------|
| 闭环能力 | 感知→诊断→决策→执行→进化完整闭环 |
| Agent 架构 | 5 种 Agent 各司其职，事件驱动协作 |
| Skill 框架 | 16+ 内置技能，可扩展 |
| RAG 增强 | 向量检索 + LLM 推理 |
| 人机协同 | 高风险操作需人工审批 |

---

## 2. 系统架构

### 2.1 分层架构图

```
+===========================================================================+
|  PRESENTATION LAYER                                                       |
|  React + Ant Design Dashboard                                             |
|  - 健康评分仪表盘    - 告警 Timeline    - 诊断报告展示                       |
|  - 执行审批界面      - 知识库浏览      - 配置管理                          |
+===========================================================================+
         ↕ REST API / WebSocket
+===========================================================================+
|  API GATEWAY LAYER                                                        |
|  Flask Application (app.py)                                               |
|  REST Endpoints: /api/instances, /api/metrics, /api/incidents...          |
|  WebSocket: /ws/metrics, /ws/incidents, /ws/agent-stream                  |
+===========================================================================+
         ↓
+===========================================================================+
|  AGENT LAYER                                                              |
|  EventBus (in-process pub/sub)                                            |
|  +----------------+----------------+----------------+----------------+    |
|  | Orchestrator   | Perception     | Diagnosis      | Execution      |    |
|  | Agent          | Agent          | Agent          | Agent          |    |
|  +----------------+----------------+----------------+----------------+    |
|                                    +----------------+                     |
|                                    | Evolution      |                     |
|                                    | Agent          |                     |
|                                    +----------------+                     |
+===========================================================================+
         ↓
+===========================================================================+
|  SKILL LAYER                                                              |
|  SkillRegistry (auto-discover from skills/)                               |
|  +---------------+---------------+---------------+---------------+        |
|  | Perception    | Diagnosis     | Execution     | Evolution     |        |
|  | Skills        | Skills        | Skills        | Skills        |        |
|  +---------------+---------------+---------------+---------------+        |
+===========================================================================+
         ↓
+===========================================================================+
|  DATA LAYER                                                               |
|  +------------------------+------------------------+                       |
|  | MySQL (关系型)          | ChromaDB (向量)        |                       |
|  | - instances             | - knowledge_base      |                       |
|  | - metrics               | - skill_descriptions  |                       |
|  | - incidents             | - incident_vectors    |                       |
|  | - diagnosis_reports     |                        |                       |
|  | - execution_plans       |                        |                       |
|  | - audit_logs            |                        |                       |
|  +------------------------+------------------------+                       |
+===========================================================================+
         ↓
+===========================================================================+
|  EXTERNAL LAYER                                                           |
|  +------------------+------------------+------------------+                |
|  | MySQL 8 实例      | LLM API          | 采集 Agent         |                |
|  | (目标监控)        | (OpenAI/Qwen/   | (部署在目标主机)  |                |
|  |                  |  Ollama)         |                  |                |
|  +------------------+------------------+------------------+                |
+===========================================================================+
```

### 2.2 核心组件说明

#### API Gateway (Flask)

- **职责**: 统一入口，请求路由，认证鉴权
- **关键文件**: `backend/app.py`
- **特性**:
  - Blueprint 模块化路由
  - Flask-SocketIO WebSocket 支持
  - 请求/响应标准化
  - 全局异常处理

#### EventBus

- **职责**: Agent 间异步通信
- **关键文件**: `backend/core/event_bus.py`
- **特性**:
  - 线程安全的发布/订阅
  - 异步事件处理 (独立 daemon 线程)
  - 消息优先级支持
  - 可替换为 Redis Pub/Sub 实现分布式

#### Agent 框架

- **BaseAgent**: 所有 Agent 的基类
- **关键接口**:
  - `handle_task(task)`: 核心处理逻辑
  - `subscribed_events()`: 声明监听事件
  - `call_skill(name, params)`: 调用 Skill
  - `publish_event(type, payload)`: 发布事件

#### Skill 框架

- **BaseSkill**: 所有 Skill 的基类
- **关键接口**:
  - `execute(params, context)`: 执行逻辑
  - `rollback(payload, context)`: 回滚逻辑
  - `input_schema / output_schema`: JSON Schema 校验
- **SkillRegistry**: 单例，自动发现并加载 Skill

---

## 3. 数据流

### 3.1 端到端数据流

```
┌──────────────┐
│  MySQL Host  │
└──────┬───────┘
       │ HTTP POST (每 30s)
       ▼
┌─────────────────────────────────────────────────────────────┐
│  Flask /api/collect                                         │
│  ↓ 存入 metrics 表                                           │
│  ↓ 异常检测 (60s 轮询)                                        │
│  PerceptionAgent 检查阈值                                    │
│  ↓ 发现异常                                                  │
│  发布 INCIDENT_CREATED 事件                                  │
└──────────────┬──────────────────────────────────────────────┘
               │ EventBus
               ▼
┌─────────────────────────────────────────────────────────────┐
│  OrchestratorAgent                                          │
│  ↓ 状态机：incident -> diagnosing                           │
│  发布 DIAGNOSE_INCIDENT 事件                                 │
└──────────────┬──────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────┐
│  DiagnosisAgent                                             │
│  1. call_skill("slow_query_analyzer") - 获取慢 SQL          │
│  2. call_skill("index_usage_checker") - 检查索引            │
│  3. call_skill("knowledge_retrieval") - RAG 检索相似案例     │
│  4. 构建 LLM Prompt + 调用 LLM API                          │
│  5. 解析结构化 DiagnosisReport                              │
│  6. 生成 ExecutionPlan                                      │
│  ↓ 风险评估为 high                                           │
│  发布 APPROVAL_REQUIRED 事件                                 │
└──────────────┬──────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────┐
│  WebSocket /ws/agent-stream                                 │
│  ↓ 推送审批通知到前端                                        │
│  DBA 审查 ExecutionPlan，点击"批准"                          │
│  POST /api/plans/{id}/approve                               │
└──────────────┬──────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────┐
│  ExecutionAgent                                             │
│  1. call_skill("optimize_query") - 生成优化 SQL             │
│  2. call_skill("create_index") - 执行 DDL                   │
│  3. 每步写 audit_log                                        │
│  4. 发送 WebSocket 进度                                      │
│  ↓ 执行完成                                                  │
│  发布 EXECUTION_COMPLETE 事件                                │
└──────────────┬──────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────┐
│  EvolutionAgent                                             │
│  1. call_skill("case_to_knowledge") - 嵌入存入 ChromaDB     │
│  2. call_skill("skill_feedback_updater") - 更新成功率       │
│  3. 关闭 Incident，更新健康评分                              │
└─────────────────────────────────────────────────────────────┘
```

### 3.2 事件类型定义

| 事件类型 | 发布者 | 订阅者 | 载荷 |
|----------|--------|--------|------|
| `INCIDENT_CREATED` | PerceptionAgent | OrchestratorAgent | incident_id, instance_id, severity |
| `DIAGNOSE_INCIDENT` | OrchestratorAgent | DiagnosisAgent | incident_id |
| `DIAGNOSIS_DONE` | DiagnosisAgent | OrchestratorAgent | diagnosis_id, report |
| `APPROVAL_REQUIRED` | DiagnosisAgent | - (WebSocket) | plan_id, risk_level, steps |
| `EXECUTE_PLAN` | OrchestratorAgent | ExecutionAgent | plan_id |
| `EXECUTION_COMPLETE` | ExecutionAgent | EvolutionAgent | plan_id, result |
| `KNOWLEDGE_UPDATED` | EvolutionAgent | - | case_id |

---

## 4. Agent 详细设计

### 4.1 OrchestratorAgent

**职责**: 全局状态机，协调各 Agent 工作

**状态机**:
```
incident_created → diagnosing → pending_approval → executing → resolved
                        ↓              ↓              ↓
                   diagnosis_failed  rejected    execution_failed
```

**核心逻辑**:
```python
class OrchestratorAgent(BaseAgent):
    def subscribed_events(self):
        return ["INCIDENT_CREATED", "DIAGNOSIS_DONE", "EXECUTION_COMPLETE"]
    
    def handle_task(self, task):
        if task.type == "INCIDENT_CREATED":
            self._start_diagnosis(task.payload)
        elif task.type == "DIAGNOSIS_DONE":
            self._handle_diagnosis_result(task.payload)
        elif task.type == "EXECUTION_COMPLETE":
            self._close_incident(task.payload)
```

### 4.2 PerceptionAgent

**职责**: 定时采集指标，检测异常，计算健康评分

**采集频率**:
- 主机指标: 30s
- MySQL 指标: 30s
- 慢查询日志: 60s
- 异常检测: 60s

**异常检测规则**:
```python
THRESHOLDS = {
    "slow_query_count": 10,
    "cpu_usage_pct": 80,
    "memory_usage_pct": 85,
    "connection_usage_pct": 80,
    "lock_wait_count": 5,
    "replication_lag_seconds": 30
}
```

**健康评分算法**:
```python
health_score = (
    cpu_score * 0.2 +
    memory_score * 0.2 +
    connection_score * 0.15 +
    slow_query_score * 0.25 +
    replication_score * 0.2
)
```

### 4.3 DiagnosisAgent

**职责**: 根因分析 (RCA)，生成诊断报告和执行计划

**诊断流水线**:
1. 收集证据 (调用 Perception Skills)
2. RAG 检索 (从 ChromaDB 获取相似案例)
3. LLM 推理 (构建 Prompt，调用 LLM API)
4. 解析输出 (结构化 JSON)
5. 生成执行计划

**LLM Prompt 模板**:
```jinja2
# 根因分析任务

## 现象
- CPU 使用率：{{ metrics.cpu }}%
- 慢查询数量：{{ metrics.slow_query_count }}

## 证据
{% for step in evidence %}
- {{ step.description }}
{% endfor %}

## 历史相似案例
{% for case in similar_cases %}
- {{ case.title }}: {{ case.root_cause }}
{% endfor %}

## 任务
请分析根因并输出 JSON:
{
  "root_cause": "...",
  "confidence": 0.0-1.0,
  "execution_plan": [...]
}
```

### 4.4 ExecutionAgent

**职责**: 安全执行修复计划

**执行流程**:
```python
def execute_plan(self, plan):
    for step in plan.steps:
        # 高风险步骤需单独审批
        if step.requires_approval and not self.pre_approved(step):
            self.request_step_approval(step)
        
        # 执行 Skill
        result = self.call_skill(step.skill_name, step.params)
        
        # 记录审计
        self.write_audit_log(step, result)
        
        # 失败回滚
        if result.status == "failure":
            if step.supports_rollback:
                self.rollback(step.rollback_payload)
            raise ExecutionFailedError()
        
        # WebSocket 推送进度
        self.ws_progress(step, result)
```

### 4.5 EvolutionAgent

**职责**: 案例学习，知识入库，Skill 迭代

**知识库嵌入**:
```python
def case_to_knowledge(self, incident):
    embedding_text = f"""
    症状：{incident.description}
    根因：{incident.diagnosis_report.root_cause}
    修复：{incident.execution_plan.steps}
    """
    
    embedding = self.llm_client.embed(embedding_text)
    
    self.chroma.knowledge_base.add(
        embeddings=[embedding],
        documents=[embedding_text],
        metadatas=[{
            "incident_id": incident.id,
            "category": incident.category,
            "created_at": datetime.now().isoformat()
        }]
    )
```

---

## 5. Skill 详细设计

### 5.1 Skill 分类

#### Perception Skills (5 个)

| Skill | 风险等级 | 描述 |
|-------|----------|------|
| `slow_query_analyzer` | low | 分析慢查询日志，返回 top N |
| `lock_wait_detector` | low | 检测锁等待和阻塞链 |
| `connection_pool_analyzer` | low | 分析连接池使用情况 |
| `index_usage_checker` | low | 检查未使用和冗余索引 |
| `disk_io_analyzer` | low | 分析磁盘 IO 性能 |

#### Diagnosis Skills (5 个)

| Skill | 风险等级 | 描述 |
|-------|----------|------|
| `rca_cpu_high` | low | CPU 飙高根因分析 |
| `rca_slow_query` | low | 慢查询根因分析 |
| `rca_lock_deadlock` | low | 死锁根因分析 |
| `rca_memory_pressure` | low | 内存压力分析 |
| `rca_replication_lag` | low | 复制延迟分析 |

#### Execution Skills (5 个)

| Skill | 风险等级 | 需审批 | 可回滚 | 描述 |
|-------|----------|--------|--------|------|
| `kill_blocking_query` | medium | 否 | 否 | 终止阻塞查询 |
| `optimize_query` | low | 否 | 否 | SQL 优化建议 |
| `create_index` | high | 是 | 是 | 创建索引 |
| `adjust_buffer_pool` | medium | 是 | 是 | 调整 Buffer Pool |
| `flush_logs` | low | 否 | 否 | 刷新日志 |

#### Evolution Skills (3 个)

| Skill | 描述 |
|-------|------|
| `case_to_knowledge` | 故障案例嵌入到 ChromaDB |
| `knowledge_retrieval` | 向量检索相似案例 |
| `skill_feedback_updater` | 更新 Skill 成功率统计 |

### 5.2 Skill 开发模板

```python
from skills.base_skill import BaseSkill, SkillMetadata, SkillExecutionResult
from typing import Dict, Any

@skill
class MyCustomSkill(BaseSkill):
    """自定义 Skill 示例"""
    
    @property
    def meta(self) -> SkillMetadata:
        return SkillMetadata(
            name="my_custom_skill",
            version="1.0.0",
            category="diagnosis",
            description="自定义诊断技能",
            risk_level="low",
            requires_approval=False,
            supports_rollback=False
        )
    
    @property
    def input_schema(self) -> Dict:
        return {
            "type": "object",
            "properties": {
                "instance_id": {"type": "integer"},
                "threshold": {"type": "number", "default": 80}
            },
            "required": ["instance_id"]
        }
    
    @property
    def output_schema(self) -> Dict:
        return {
            "type": "object",
            "properties": {
                "findings": {"type": "array"},
                "recommendation": {"type": "string"}
            }
        }
    
    def execute(self, params: Dict[str, Any], context: Dict) -> SkillExecutionResult:
        # 实现逻辑
        findings = self._analyze(params["instance_id"])
        
        return SkillExecutionResult(
            status="success",
            data={
                "findings": findings,
                "recommendation": "建议..."
            }
        )
    
    def rollback(self, rollback_payload: Dict, context: Dict) -> bool:
        # 回滚逻辑 (如果 supports_rollback=True)
        return True
```

---

## 6. 数据模型

### 6.1 MySQL 表结构

#### instances 表
```sql
CREATE TABLE instances (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name VARCHAR(255) NOT NULL,
    host VARCHAR(255) NOT NULL,
    port INTEGER DEFAULT 3306,
    username VARCHAR(255),
    password_encrypted TEXT,
    status VARCHAR(50) DEFAULT 'active',
    health_score FLOAT DEFAULT 100,
    tags JSON,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

#### incidents 表
```sql
CREATE TABLE incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    instance_id INTEGER NOT NULL,
    title VARCHAR(255) NOT NULL,
    severity VARCHAR(50) NOT NULL,
    status VARCHAR(50) DEFAULT 'active',
    description TEXT,
    triggered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP,
    FOREIGN KEY (instance_id) REFERENCES instances(id)
);
```

#### diagnosis_reports 表
```sql
CREATE TABLE diagnosis_reports (
    id VARCHAR(100) PRIMARY KEY,
    incident_id INTEGER NOT NULL,
    root_cause TEXT,
    evidence JSON,
    llm_prompt TEXT,
    llm_response TEXT,
    status VARCHAR(50) DEFAULT 'processing',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP,
    FOREIGN KEY (incident_id) REFERENCES incidents(id)
);
```

### 6.2 ChromaDB Collections

#### knowledge_base
- **用途**: 历史故障案例知识库
- **嵌入内容**: 症状 + 根因 + 修复方案
- **Metadata**: incident_id, category, severity, created_at

#### skill_descriptions
- **用途**: Skill 语义搜索
- **嵌入内容**: Skill 名称 + 描述 + 标签
- **Metadata**: skill_name, category, version

#### incident_vectors
- **用途**: 相似告警聚类
- **嵌入内容**: 告警标题 + 触发指标 + 上下文
- **Metadata**: incident_id, instance_id, severity

---

## 7. LLM 集成

### 7.1 LLMRouter 路由策略

```python
class LLMRouter:
    ROUTING_RULES = {
        "rca_reasoning": {
            "provider": "openai",
            "model": "gpt-4o",
            "temperature": 0.3,
            "max_tokens": 2000
        },
        "report_generation": {
            "provider": "openai",
            "model": "gpt-3.5-turbo",
            "temperature": 0.7,
            "max_tokens": 1000
        },
        "embedding": {
            "provider": "openai",
            "model": "text-embedding-3-small"
        },
        "offline_sensitive": {
            "provider": "ollama",
            "model": "qwen2.5-coder",
            "temperature": 0.3
        }
    }
```

### 7.2 Prompt 模板目录

```
backend/llm/prompts/
├── rca_analysis.j2        # RCA 分析 (结构化 JSON 输出)
├── execution_plan.j2      # 执行计划 (人读版)
├── health_report.j2       # 周健康报告
└── query_optimizer.j2     # SQL 优化助手
```

---

## 8. 安全设计

### 8.1 认证与授权

- **API Key**: 简单认证 (生产环境升级为 JWT)
- **权限模型**: RBAC (角色：admin, dba, viewer)
- **密码加密**: 使用 Fernet 对称加密存储

### 8.2 审计日志

所有操作记录到 `audit_logs` 表:
- 操作用户
- 操作类型
- 操作对象
- 操作结果
- 时间戳

### 8.3 风险控制

- **风险等级评估**: low, medium, high
- **审批机制**: 高风险操作需人工审批
- **回滚能力**: 支持自动回滚
- **超时控制**: 审批超时自动取消

---

## 9. 扩展性设计

### 9.1 分布式扩展

当前 EventBus 为 in-process，可扩展为 Redis Pub/Sub:

```python
# Redis EventBus 实现
class RedisEventBus(EventBus):
    def __init__(self, redis_url):
        self.redis = redis.from_url(redis_url)
        self.pubsub = self.redis.pubsub()
    
    def publish(self, message):
        self.redis.publish(message.type, json.dumps(message.to_dict()))
    
    def subscribe(self, event_type, handler):
        self.pubsub.subscribe(event_type)
        # 监听消息并调用 handler
```

### 9.2 Skill 扩展

新增 Skill 只需:
1. 在 `skills/` 目录下创建新文件
2. 继承 `BaseSkill` 并实现 `execute()` 方法
3. 添加 `@skill` 装饰器
4. 重启服务自动加载

### 9.3 数据库扩展

当前支持 MySQL 8，可扩展到 PostgreSQL:

```python
# 抽象数据库接口
class DatabaseAdapter(ABC):
    @abstractmethod
    def get_metrics(self) -> Dict:
        pass
    
    @abstractmethod
    def get_slow_queries(self) -> List:
        pass

class MySQLAdapter(DatabaseAdapter):
    # MySQL 实现
    pass

class PostgreSQLAdapter(DatabaseAdapter):
    # PostgreSQL 实现
    pass
```

---

## 10. 性能优化

### 10.1 指标存储优化

- **时序数据**: 保留 30 天，过期自动清理
- **聚合查询**: 按小时/天聚合，减少查询量
- **索引优化**: instance_id, timestamp 联合索引

### 10.2 向量检索优化

- **HNSW 索引**: ChromaDB 默认使用 HNSW
- **批量查询**: 合并多个检索请求
- **缓存**: 热点知识缓存到内存

### 10.3 LLM 调用优化

- **Token 预算**: 限制上下文长度
- **流式输出**: 支持流式响应
- **重试机制**: 指数退避重试

---

## 11. 监控与告警

### 11.1 DBMaster 自身监控

- **服务健康**: HTTP 健康检查端点
- **指标采集**: 采集成功率、延迟
- **Agent 状态**: 各 Agent 运行状态
- **Skill 统计**: 执行次数、成功率

### 11.2 告警配置

```yaml
monitoring:
  health_check_interval: 30  # 健康检查间隔 (秒)
  metrics_collection_timeout: 60  # 采集超时 (秒)
  agent_restart_threshold: 3  # 自动重启阈值
```

---

**最后更新**: 2024-03-23

**维护者**: DBMaster Team