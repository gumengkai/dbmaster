# DBMaster - 数据库运维智能体系统
DBMaster 是一个具备"**感知、诊断、决策、执行、进化**"闭环能力的数据库智能体系统。它不仅是简单的问答机器人，而是能够主动发现、精准定位根因、提供修复方案，并能从历史故障中自我学习、不断进化的智能 DBA 专家。

## 基本技术栈
- **后端**：Python 3.12 + Flask（web 框架）
- **前端**：React 18 + Ant Design 5
- **采集 Agent**：Go 静态二进制（HTTP Exporter 拉取模式）
- **数据存储**：MySQL（关系型）、ChromaDB（向量数据库）
- **LLM**：OpenAI / Qwen / Zhipu / Ollama（可配置，支持多 provider fallback）

---

# 核心能力（当前针对 MySQL 8，后期扩展到 PG 等主流数据库）

## 1. 感知 (Perception)
- **DBMaster Agent**（Go 静态二进制）部署在目标 MySQL 主机，HTTP Exporter 模式（类 Prometheus）
- DBMaster 后端每 30s 主动拉取 Agent 指标，写入 metrics 表
- 实时采集：CPU / 内存 / IO 等主机指标，QTPS / 连接数 / 锁等待等 DB 核心指标
- 慢 SQL：Agent 解析 MySQL slow log，上报 slow_queries 表
- 异常检测：基于规则的实时检测（阈值告警 + 锁等待实时检测）
- 健康度评分：综合多维度指标计算 DB 健康度评分（0-100）

## 2. 深度诊断 (Diagnosis)
- **Skill-as-Markdown**：诊断技能以 Markdown 文档形式存储（`skills/docs/*.md`），描述适用条件、关联工具、诊断步骤
- **ReAct Agent**：AgentExecutor 驱动 Thought → Action → Observation 循环推理（最多 8 轮）
- **RAG 知识增强**：ChromaDB 检索历史故障案例，注入 LLM Prompt
- **LLM 推理**：结合大语言模型语义推理生成结构化诊断报告
- **自动生成执行计划**：根据诊断结果生成可审批的修复执行计划

## 3. 安全执行 (Execution)
- **修复计划**：每个步骤含工具名、参数、风险等级、是否需要审批
- **只读工具自动跳过**：`optimize_query` 等纯分析工具不加入执行计划
- **人机协同**：高风险操作（DDL、kill、配置变更）需要人工在 UI 审批后执行
- **操作审计**：所有步骤记录到 `audit_logs` 表（含工具执行结果 / 错误详情）
- **回滚支持**：`create_index`、`adjust_buffer_pool` 等工具支持 rollback
- **灰度执行**：可配置健康分数 / open incidents 阈值，异常时暂停执行

## 4. 自进化 (Evolution)
- **案例学习**：故障案例自动嵌入 ChromaDB `knowledge_base` collection
- **Skill 迭代**：成功率低于 0.6 的 Tool 自动标记 review_needed
- **反馈闭环**：人工反馈驱动工具和知识库持续优化
- **知识库 CRUD**：前端支持创建 / 编辑 / 删除知识文章

---

# 技术架构

## 系统分层

```
+===========================================================================+
|  PRESENTATION      React + Ant Design                                     |
|  Dashboard / Incidents(告警+诊断+执行一体) / Instances / SlowQueries      |
|  Skills(Skill MD编辑器) / KnowledgeBase / ExecutionApproval               |
+===========================================================================+
         ↕ REST / WebSocket
+===========================================================================+
|  API GATEWAY       Flask (app.py)                                         |
|  /api/instances  /api/metrics  /api/incidents  /api/diagnosis_reports     |
|  /api/execution_plans  /api/knowledge  /api/tools  /api/skills  /api/audit|
|  ws:// /ws/metrics  /ws/incidents  /ws/agent-stream                       |
+===========================================================================+
         ↓
+===========================================================================+
|  AGENT LAYER       EventBus (in-process pub/sub)                          |
|  OrchestratorAgent → PerceptionAgent / DiagnosisAgent                    |
|                    → ExecutionAgent / EvolutionAgent                      |
+===========================================================================+
         ↓
+===========================================================================+
|  TOOL LAYER        ToolRegistry (auto-discover, backend/tools/)           |
|  Perception Tools | Diagnosis Tools | Execution Tools | Evolution Tools   |
+===========================================================================+
|  SKILL DOC LAYER   SkillDocManager (backend/skills/)                      |
|  skills/docs/*.md  — Markdown 诊断指引，供 ReAct Agent 使用               |
+===========================================================================+
         ↓
+===========================================================================+
|  DATA LAYER        MySQL (关系型) + ChromaDB (向量)                      |
+===========================================================================+
         ↓
+===========================================================================+
|  EXTERNAL          Go Agent (HTTP Exporter) + LLM API                    |
+===========================================================================+
```

## 端到端数据流

```
[MySQL Host]
  DBMaster Agent (Go) :9877/metrics
        ↑ pull (30s)
  core/collector.py  →  metrics 表
        ↓ 异常检测 (60s 轮询)
  PerceptionAgent  --INCIDENT_CREATED-->  EventBus
        ↓
  OrchestratorAgent  →  DIAGNOSE_INCIDENT
        ↓
  DiagnosisAgent:
    1. SkillDocManager.match_by_incident() → 匹配 Skill MD
    2. AgentExecutor.run() ReAct 循环（最多 8 轮）
       Thought → call_tool → Observation → ...
    3. final_answer → 结构化诊断报告 + 执行计划
    4. 若 ReAct 失败 → fallback to _diagnose_fallback (直接 LLM)
        ↓
  ExecutionPlan 生成（高风险步骤需人工审批）
        ↓ 审批通过
  ExecutionAgent:
    - 按步骤执行 Tool
    - 每步写 audit_logs（含执行结果 / 错误详情）
    - 灰度监控：健康分数 / open incidents 超阈值则暂停
    - 失败时触发 rollback
        ↓
  EvolutionAgent:
    - case_to_knowledge → ChromaDB
    - skill_feedback_updater → Tool 成功率更新
```

---

## Agent 框架

### 5 种 Agent 类型

| Agent | 职责 | 订阅事件 | 发布事件 |
|-------|------|----------|----------|
| OrchestratorAgent | 全局状态机，调度任务 | INCIDENT_CREATED, DIAGNOSIS_DONE, EXECUTION_COMPLETE | DIAGNOSE_INCIDENT, EXECUTE_PLAN |
| PerceptionAgent | 拉取采集 + 异常检测 + 健康评分 | COLLECT_REQUEST | INCIDENT_CREATED, HEALTH_UPDATED |
| DiagnosisAgent | ReAct RCA + 报告生成 + 执行计划 | DIAGNOSE_INCIDENT | DIAGNOSIS_DONE |
| ExecutionAgent | 执行修复计划 + 审计 + 回滚 + 灰度 | EXECUTE_PLAN | EXECUTION_COMPLETE, EXECUTION_FAILED |
| EvolutionAgent | 案例提炼 + 知识入库 + Tool 更新 | EXECUTION_COMPLETE | KNOWLEDGE_UPDATED |

### BaseAgent 核心接口（`agents/base_agent.py`）

- `handle_task(task: AgentTask) -> AgentTaskResult`
- `subscribed_events() -> list[str]`
- `call_tool(tool_name, params)` — 通过 ToolRegistry 调用 Tool
- `publish_event(msg_type, payload)` — 通过 EventBus 广播
- `run_react(incident_data, skill_doc)` — 调用 AgentExecutor 执行 ReAct 循环

### EventBus（`core/event_bus.py`）

- 线程安全 in-process pub/sub
- 每个 handler 在独立 daemon 线程中异步执行
- 接口：`subscribe / unsubscribe / publish(AgentMessage)`

---

## Tool 框架（`backend/tools/`）

> **概念区分**：Tool = Python 可执行类；Skill = Markdown 诊断指引文档

### BaseTool 核心接口（`tools/base_tool.py`）

- `meta: ToolMetadata` — name, version, category, risk_level, requires_approval, supports_rollback
- `input_schema / output_schema` — JSON Schema 自动校验
- `execute(params, context) -> ToolExecutionResult`
- `rollback(rollback_payload, context) -> bool`

### Tool 目录（20个）

**Perception Tools（`tools/perception/`）**
- `slow_query_analyzer` — slow_queries 表 + performance_schema，输出 top 慢 SQL（含 db_name）
- `lock_wait_detector` — performance_schema data_lock_waits，输出阻塞链
- `connection_pool_analyzer` — SHOW STATUS Threads + max_connections，输出连接趋势
- `index_usage_checker` — sys.schema_unused_indexes + redundant_indexes
- `disk_io_analyzer` — performance_schema file_summary + 主机 IO 指标

**Diagnosis Tools（`tools/diagnosis/`）**
- `rca_cpu_high` — CPU 飙升与慢 SQL 相关性分析
- `rca_slow_query` — EXPLAIN 分析 + 索引建议 + RAG 知识增强
- `rca_lock_deadlock` — SHOW ENGINE INNODB STATUS 死锁解析
- `rca_memory_pressure` — buffer pool 命中率 + memory_summary 分析
- `rca_replication_lag` — SHOW REPLICA STATUS，lag 原因分类

**Execution Tools（`tools/execution/`）**
- `kill_blocking_query` — KILL QUERY，风险: medium，需审批
- `optimize_query` — EXPLAIN + LLM SQL 重写建议，只读，**不加入执行计划**
- `create_index` — CREATE INDEX ALGORITHM=INPLACE，风险: high，需审批，支持回滚；幂等（检查索引是否已存在）
- `adjust_buffer_pool` — SET GLOBAL innodb_buffer_pool_size，风险: medium，需审批，支持回滚
- `flush_logs` — FLUSH {type} LOGS，风险: low，需审批

**Evolution Tools（`tools/evolution/`）**
- `case_to_knowledge` — 故障案例嵌入 → ChromaDB knowledge_base
- `knowledge_retrieval` — ChromaDB query top-k，支持 metadata 过滤
- `skill_feedback_updater` — 更新 Tool success_rate，低于 0.6 标记 review_needed

### ToolRegistry（`tools/registry.py`）

- 单例，`discover_and_load()` 启动时扫描 `tools/` 包自动注册
- 支持版本 pinning：`get(name, version="latest")`
- 排除 `_agent_client`（内部辅助模块，非 Tool）

---

## Skill 文档框架（`backend/skills/`）

### SkillDocManager（`skills/doc_manager.py`）

- `load_all()` — 从 `skills/docs/*.md` + `skill_docs` DB 表加载
- `match_by_incident(incident)` — 关键词 / 条件匹配返回最合适的 Skill MD
- CRUD：create / update / delete Skill MD 文档

### 内置 Skill Docs（`skills/docs/`，7个）

| 文件 | 适用场景 |
|------|---------|
| `slow_query.md` | 慢查询问题 |
| `high_cpu.md` | CPU 高负载 |
| `lock_deadlock.md` | 锁等待 / 死锁 |
| `memory_pressure.md` | 内存压力 |
| `replication_lag.md` | 主从延迟 |
| `index_optimization.md` | 索引优化 |
| `connection_storm.md` | 连接数爆炸 |

---

## ReAct Agent（`core/agent_executor.py`）

```
AgentExecutor.run(incident_data, skill_doc, context)
  └─ 最多 8 轮循环:
       1. 构建 LLM Prompt（rca_analysis_v2.j2）
       2. LLMRouter.complete() → text
       3. _extract_json(text)
       4. action == "call_tool" → call_tool(name, params) → observation
          action == "final_answer" → 返回 AgentExecutorResult
       5. 失败 / 超轮次 → success=False
  DiagnosisAgent:
    if not exec_result.success → _diagnose_fallback()（直接 LLM，无 ReAct）
```

---

## LLM 集成

### LLMRouter（`llm/router.py`）

任务类型路由策略：
- `rca_reasoning` → 配置的 primary provider（默认用 rca_model）
- `report_generation` → 配置的 primary provider（默认用 report_model）
- `embedding` → embedding_model
- `offline_sensitive` → Ollama（本地，零数据外泄）

**多 provider fallback 链**：primary → 其他已配置 provider（按 openai/qwen/poixe/zhipu/ollama 顺序）

**触发 fallback 的条件**：
- HTTP 429 / rate_limit / quota / rpd_limit
- 503 / 502 / timeout / connection error
- `"only support stream"` / `"stream mode"`（stream-only 模型配置不兼容）

### OpenAIClient 流式自适应（`llm/client.py`）

- 默认先尝试非流式调用
- 若模型返回 `"only support stream"` 类错误 → 自动升级 `force_stream=True` 并永久生效
- `force_stream=True` 时 `response_format` 参数自动剥离（stream 不支持）
- JSON 输出时自动从 Markdown 代码块（\`\`\`json ... \`\`\`）提取（兼容 qwq 等模型）

### Prompt 模板（`llm/prompts/`）

- `rca_analysis_v2.j2` — ReAct 循环 RCA prompt（主）
- `rca_analysis.j2` — fallback 直接推理版（非 ReAct）
- `execution_plan.j2` — 执行计划人读版
- `health_report.j2` — 周健康报告
- `query_optimizer.j2` — SQL 重写助手（含 EXPLAIN 上下文）

---

## Go Agent（`backend/collection_agent/go_agent/`）

**定位**：所有与目标 MySQL 实例的交互必须经过 Go Agent，Python 后端不允许直连目标实例。

### Agent HTTP 接口

| 端点 | 方法 | 说明 |
|------|------|------|
| `GET /health` | 状态检查 | `{"ok": true, "version": "2.0.0"}` |
| `GET /metrics` | 指标采集 | CPU/Mem/IO + MySQL QTPS/连接/慢查询等 |
| `POST /query` | 只读 SELECT | `{"sql":"...","params":[...]}` → `{"rows":[...],"count":N}` |
| `POST /exec` | 写操作/DDL | `{"sql":"...","params":[...]}` → `{"ok":true,"rows_affected":N}` |
| `GET /innodb_status` | InnoDB 状态 | `{"status":"..."}` |
| `GET /replica_status` | 主从状态 | `{"is_replica":bool,"rows":[...]}` |
| `GET /locks` | 锁等待阻塞链 | performance_schema data_lock_waits |
| `GET /long_trx` | 长事务列表 | 支持 `?min_seconds=10` |

**Python 统一客户端**：`backend/tools/_agent_client.py`
- `agent_query(instance_id, sql, params=None)` → rows list
- `agent_exec(instance_id, sql, params=None)` → rows_affected
- `agent_innodb_status(instance_id)` → status text
- `agent_replica_status(instance_id)` → {is_replica, rows}
- `agent_locks(instance_id)` → lock wait rows
- 内部通过 `instances` 表查 `host + agent_port` 构造 URL

---

## 数据架构

### MySQL 表（10张）

| 表名 | 用途 |
|------|------|
| instances | MySQL 实例注册，含连接信息 |
| metrics | 时序监控数据，保留 30 天 |
| slow_queries | 慢查询详情（含 db_name、digest） |
| incidents | 异常事件全生命周期 |
| diagnosis_reports | LLM 诊断输出（含 react_chain、prompt/response） |
| execution_plans | 修复执行计划 + 审批状态 |
| audit_logs | 不可变操作审计（含 tool_name、result JSON、rollback_payload） |
| tools | Tool Python 类注册镜像 + 成功率统计 |
| skill_docs | Skill Markdown 文档存储 |
| knowledge_cases | ChromaDB 文档的关系型索引 |

### ChromaDB Collections（3个）

| Collection | 用途 | 嵌入内容 |
|------------|------|---------|
| knowledge_base | 历史故障案例知识库 | 症状 + 根因 + 修复 |
| skill_descriptions | Tool 语义搜索 | 工具名 + 描述 + 标签 |
| incident_vectors | 相似告警聚类 | 告警标题 + 触发指标 + 上下文 |

---

## API 设计

### REST 端点

```
# 实例管理
GET    /api/instances
POST   /api/instances
GET    /api/instances/{id}
PUT    /api/instances/{id}
DELETE /api/instances/{id}
GET    /api/instances/{id}/health
GET    /api/instances/{id}/sessions    # 实时会话
POST   /api/instances/{id}/kill        # KILL QUERY/CONNECTION
GET    /api/instances/{id}/space       # 空间分析
GET    /api/instances/{id}/locks       # 锁等待
GET    /api/instances/{id}/long_trx    # 长事务
POST   /api/instances/{id}/collect     # 手动触发采集 + 同步异常检测

# 指标
POST   /api/collect                    # Agent 上报（兼容旧格式）
GET    /api/metrics
GET    /api/metrics/latest

# 慢查询
GET    /api/slow_queries
GET    /api/slow_queries/stats

# 告警/事件
GET    /api/incidents
GET    /api/incidents/{id}
GET    /api/incidents/groups
GET    /api/incidents/history
POST   /api/incidents/{id}/acknowledge
POST   /api/incidents/{id}/resolve

# 诊断报告
GET    /api/diagnosis_reports
GET    /api/diagnosis_reports/{id}
GET    /api/diagnosis_reports/{id}/detail    # 含 react_chain
GET    /api/diagnosis_reports/by_incident/{incident_id}
POST   /api/diagnosis_reports              # 手动触发诊断

# 执行计划
GET    /api/execution_plans
GET    /api/execution_plans/{id}
POST   /api/execution_plans/{id}/approve
POST   /api/execution_plans/{id}/execute
GET    /api/plans/{id}/status              # 含 audit_logs
POST   /api/plans/{id}/steps/{n}/approve   # 步骤级审批
POST   /api/plans/{id}/steps/{n}/reject

# Tool（Python 可执行工具）
GET    /api/tools
GET    /api/tools/{name}

# Skill（Markdown 诊断文档）
GET    /api/skills
GET    /api/skills/{name}
POST   /api/skills
PUT    /api/skills/{name}
DELETE /api/skills/{name}

# 知识库
GET    /api/knowledge
GET    /api/knowledge/{id}
GET    /api/knowledge/search
POST   /api/knowledge
PUT    /api/knowledge/{id}
DELETE /api/knowledge/{id}

# 审计
GET    /api/audit               # 支持 plan_id 过滤，返回 {items, total}

# Agent
POST   /api/agent/probe
GET    /api/agent/install-command
```

### WebSocket 端点

```
ws:// /ws/metrics          # 实时指标流
ws:// /ws/incidents        # 新告警推送
ws:// /ws/agent-stream     # Agent 执行进度流（审批 UI 用）
```

---

## 项目目录结构

```
DBMaster/
├── backend/
│   ├── app.py                         # Flask 入口 + Blueprint 注册
│   ├── config.py                      # 配置读取（环境变量 + config.yml）
│   ├── requirements.txt
│   │
│   ├── agents/
│   │   ├── base_agent.py              # BaseAgent, AgentMessage, AgentTask
│   │   ├── orchestrator.py            # OrchestratorAgent
│   │   ├── perception.py              # PerceptionAgent（拉取 + 实时锁检测）
│   │   ├── diagnosis.py               # DiagnosisAgent（ReAct + fallback）
│   │   ├── execution.py               # ExecutionAgent（审批等待 + 灰度 + 回滚）
│   │   └── evolution.py               # EvolutionAgent
│   │
│   ├── core/
│   │   ├── event_bus.py               # EventBus
│   │   ├── agent_manager.py           # AgentManager
│   │   ├── agent_executor.py          # ReAct 循环引擎
│   │   ├── app_context.py             # 共享 db session, llm client, config
│   │   ├── collector.py               # 主动拉取 Go Agent 指标
│   │   └── scheduler.py               # APScheduler 定时任务
│   │
│   ├── tools/                         # Python Tool（可执行工具）
│   │   ├── base_tool.py               # BaseTool, ToolMetadata, ToolExecutionResult
│   │   ├── registry.py                # ToolRegistry 单例
│   │   ├── _agent_client.py           # Go Agent 统一客户端
│   │   ├── _crypto.py                 # 连接信息加解密
│   │   ├── perception/                # slow_query_analyzer, lock_wait_detector, etc.
│   │   ├── diagnosis/                 # rca_cpu_high, rca_slow_query, etc.
│   │   ├── execution/                 # kill_blocking_query, create_index, etc.
│   │   └── evolution/                 # case_to_knowledge, knowledge_retrieval, etc.
│   │
│   ├── skills/                        # Skill Markdown 文档
│   │   ├── doc_manager.py             # SkillDocManager: load/match/CRUD
│   │   ├── base_skill.py              # 纯转发（兼容旧代码）
│   │   ├── registry.py                # 纯转发（兼容旧代码）
│   │   └── docs/                      # 7 个内置 Skill MD 文档
│   │       ├── slow_query.md
│   │       ├── high_cpu.md
│   │       ├── lock_deadlock.md
│   │       ├── memory_pressure.md
│   │       ├── replication_lag.md
│   │       ├── index_optimization.md
│   │       └── connection_storm.md
│   │
│   ├── llm/
│   │   ├── client.py                  # LLMClient ABC + OpenAI/Ollama 实现（流式自适应）
│   │   ├── router.py                  # LLMRouter（多 provider fallback + 空响应 fallback）
│   │   ├── embeddings.py              # 嵌入接口
│   │   └── prompts/
│   │       ├── rca_analysis_v2.j2     # ReAct 循环 RCA prompt（主）
│   │       ├── rca_analysis.j2        # 直接 LLM RCA prompt（fallback）
│   │       ├── execution_plan.j2
│   │       ├── health_report.j2
│   │       └── query_optimizer.j2
│   │
│   ├── models/
│   │   ├── db.py                      # pymysql MySQL 初始化
│   │   ├── schema.sql                 # 建表 DDL
│   │   └── chroma.py                  # ChromaDB client + collection 初始化
│   │
│   ├── api/
│   │   ├── instances.py               # Blueprint: /api/instances
│   │   ├── metrics.py                 # Blueprint: /api/metrics + /api/collect
│   │   ├── incidents.py               # Blueprint: /api/incidents
│   │   ├── reports.py                 # Blueprint: /api/diagnosis_reports
│   │   ├── execute.py                 # Blueprint: /api/execution_plans + /api/plans
│   │   ├── audit.py                   # Blueprint: /api/audit（支持 plan_id 过滤）
│   │   ├── knowledge.py               # Blueprint: /api/knowledge
│   │   ├── tools.py                   # Blueprint: /api/tools
│   │   ├── skills.py                  # Blueprint: /api/skills（Skill MD CRUD）
│   │   ├── agent.py                   # Blueprint: /api/agent/probe + install-command
│   │   └── ws.py                      # WebSocket handlers (flask-sock)
│   │
│   └── collection_agent/              # 部署在目标 MySQL 主机
│       ├── install.sh                 # Agent 安装/管理脚本
│       └── go_agent/                  # Go HTTP Exporter
│           ├── main.go
│           ├── config.go
│           ├── host.go                # 主机指标（gopsutil）
│           ├── mysql.go               # MySQL 指标（go-sql-driver）
│           ├── query.go               # POST /query, POST /exec
│           ├── locks.go               # GET /locks, GET /long_trx
│           ├── go.mod
│           ├── dbmaster-agent-linux-amd64
│           └── dbmaster-agent-linux-arm64
│
├── frontend/
│   ├── package.json
│   └── src/
│       ├── App.tsx
│       ├── types/                     # 共享 TypeScript 类型定义
│       ├── services/
│       │   └── api.ts                 # 统一 API client（axios）
│       └── pages/
│           ├── Dashboard.tsx          # 健康评分 + 实例概览 + 指标图表
│           ├── Incidents.tsx          # 告警列表 + 内联诊断详情 + 执行计划审批
│           ├── Instances.tsx          # 实例管理 + Agent 安装向导
│           ├── InstanceDetail.tsx     # 单实例详情（会话 / 锁 / 空间 / 慢查询）
│           ├── SlowQueries.tsx        # 慢查询分析页面
│           ├── ExecutionApproval.tsx  # 执行计划独立审批页
│           ├── Skills.tsx             # Skill MD 编辑器（CRUD）
│           └── KnowledgeBase.tsx      # 知识库管理
│
├── scripts/
│   ├── dev.sh                         # 开发环境启停脚本（推荐使用）
│   ├── e2e_validate.py                # E2E 全链路验证
│   ├── fault_inject.py                # 故障注入工具
│   └── e2e_test.py                    # E2E 测试（旧版）
│
├── data/
│   └── chroma/                        # ChromaDB 持久化目录（不入 git）
│
├── config.yml                         # 配置模板
└── CLAUDE.md
```

---

## 核心工作流

### 慢 SQL 端到端流程

```
1. DBMaster Agent（Go）每 30s 暴露 /metrics
2. core/collector.py 拉取指标写入 metrics 表 + slow_queries 表
3. PerceptionAgent 每 60s 检查：slow_query_count > threshold
4. 触发 slow_query_analyzer Tool → 获取 top SQL（含 db_name）
5. 创建 Incident(severity=medium)，发布 INCIDENT_CREATED
6. OrchestratorAgent → 发布 DIAGNOSE_INCIDENT
7. DiagnosisAgent 执行诊断流水线：
   a. SkillDocManager.match_by_incident() → slow_query.md
   b. AgentExecutor.run() ReAct 循环（最多 8 轮）：
      - call_tool("slow_query_analyzer") — 获取 SQL digest + db_name
      - call_tool("index_usage_checker") — 检查缺失索引
      - call_tool("knowledge_retrieval") — RAG 检索相似案例
      - final_answer → DiagnosisReport + ExecutionPlan
   c. 生成 ExecutionPlan：[create_index]（optimize_query 被过滤掉）
   d. risk_level = "high"，需要人工审批
8. WebSocket /ws/agent-stream 推送审批通知到前端
9. DBA 审查执行计划（含具体 CREATE INDEX SQL），点击"批准"
10. ExecutionAgent 执行：
    a. call_tool("create_index") — 检查索引是否已存在 → 执行 DDL（Go Agent /exec）
    b. 每步写 audit_logs（含工具执行结果 / 错误详情）
    c. 灰度监控：健康分数 < min 或 open incidents > max 则暂停
11. 发布 EXECUTION_COMPLETE → EvolutionAgent
12. EvolutionAgent：
    a. case_to_knowledge → ChromaDB
    b. skill_feedback_updater → 更新 Tool 成功率
13. 关闭 Incident，系统恢复健康评分
```

### 执行计划审批规则

**原则：只有涉及数据库变更的操作才需要审批，只读/分析类操作从执行计划中直接排除。**

| Tool | 是否进入执行计划 | 需要审批 | 说明 |
|------|----------------|----------|------|
| `kill_blocking_query` | ✓ | ✓ | 杀会话，有业务影响 |
| `create_index` | ✓ | ✓ | DDL 变更，可能锁表 |
| `adjust_buffer_pool` | ✓ | ✓ | 修改全局配置 |
| `flush_logs` | ✓ | ✓ | 运维操作 |
| `optimize_query` | ✗ | — | 只读分析，直接排除 |

实现位置：`backend/agents/diagnosis.py` → `_create_execution_plan()` → `_readonly_tools = {"optimize_query"}`

---

## 开发规范

### 重启服务

```bash
bash scripts/dev.sh restart   # 同时重启后端 + 前端
bash scripts/dev.sh stop
bash scripts/dev.sh start
```

**不要**直接用 `pkill` 或 `python3 app.py`。

### E2E 测试

```bash
python3 scripts/e2e_validate.py --scenario slow_query   # 慢 SQL 故障全链路
python3 scripts/e2e_validate.py --scenario lock_wait    # 锁等待故障全链路
python3 scripts/fault_inject.py --type slow_query       # 单独故障注入
```

### Agent 开发

所有与目标 MySQL 的交互必须通过 `_agent_client.py`（Go Agent HTTP API），禁止 Python 后端直连目标实例。

新增 Tool 时：
1. 继承 `BaseTool`，实现 `execute()` + `meta`
2. 若为只读/分析 Tool，加入 `diagnosis.py` 的 `_readonly_tools` 集合
3. 如支持审批，在 `meta` 中设置 `requires_approval=True`
4. 如支持回滚，实现 `rollback()` 并在 `meta` 中设置 `supports_rollback=True`
