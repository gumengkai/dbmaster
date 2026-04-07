# DBMaster

基于事件驱动 + ReAct Agent 架构的智能 MySQL 运维系统，具备"感知 → 诊断 → 执行 → 进化"完整闭环。

## 界面预览

| 告警时间线 & 智能诊断 | 执行计划审批 |
|---|---|
| ![告警时间线](imgs/image%20copy.png) | ![执行计划审批](imgs/image%20copy%203.png) |

| ReAct 推理链详情 | 慢查询分析 |
|---|---|
| ![ReAct 推理链](imgs/image%20copy%204.png) | ![慢查询分析](imgs/image%20copy%205.png) |

| 实例详情监控 | Agent 安装向导 |
|---|---|
| ![实例详情](imgs/image.png) | ![Agent 安装](imgs/image%20copy%206.png) |

<details>
<summary>诊断技能库编辑器</summary>

![诊断技能库](imgs/image%20copy%202.png)

</details>

---

## 核心能力

- **异常感知** — 自动检测慢查询、CPU 过载、锁等待、连接数异常等
- **ReAct 诊断** — LLM 驱动的 Thought→Action→Observation 循环推理，支持多轮工具调用
- **Skill-as-Markdown** — 诊断经验以 Markdown 文档管理，前端可编辑，LLM 即时生效
- **安全执行** — 审批流 + 操作审计 + 自动回滚 + 灰度执行
- **自进化** — 故障案例自动入库 ChromaDB，下次诊断 RAG 增强
- **一键部署 Agent** — Go 静态二进制，无依赖，单行命令安装

---

## 架构概览

![DBMaster 架构图](docs/architecture.png)

```
MySQL Host                          DBMaster Server
┌────────────────────┐              ┌────────────────────────────────────┐
│  DBMaster Agent    │  ← pull 30s  │  Flask API + EventBus              │
│  Go 静态二进制     │──────────────│  PerceptionAgent                   │
│  :9877/metrics     │              │    → DiagnosisAgent (ReAct)        │
│  :9877/query       │  ← DDL/exec  │      → ExecutionAgent              │
│  :9877/exec        │◄─────────────│        → EvolutionAgent            │
└────────────────────┘              └────────────────────────────────────┘
```

**Agent 拉取模式（类 Prometheus）**：
- Agent 运行在 MySQL 主机，暴露 `/metrics`、`/query`、`/exec` 等 HTTP 接口（默认端口 9877）
- Agent 无需知道 DBMaster 地址，DBMaster 后端主动拉取
- 所有对目标 MySQL 的操作（包括 DDL）均通过 Agent 执行，Python 后端不直连目标实例

---

## 快速开始

### 前置要求

- Python 3.12+
- Node.js 18+
- MySQL 8.0+（用于 DBMaster 自身存储）
- ChromaDB（`pip install chromadb`）

### 1. 配置

```bash
cp config.yml.example config.yml
# 编辑 config.yml，填写：
# - DBMaster 自身 MySQL 连接信息
# - LLM provider（openai / qwen / zhipu / ollama）
```

`config.yml` 关键配置项：

```yaml
database:
  host: 127.0.0.1
  port: 3306
  user: root
  password: 'your_password'
  db: dbmaster

llm:
  default_provider: qwen          # 主 provider
  providers:
    qwen:
      api_key: sk-xxx
      base_url: https://dashscope.aliyuncs.com/compatible-mode/v1
      rca_model: qwen-max
      report_model: qwen-plus
      embedding_model: text-embedding-v3
    zhipu:
      api_key: xxx.xxx
      base_url: https://open.bigmodel.cn/api/paas/v4
      rca_model: glm-4-flash
      force_stream: true          # stream-only 模型需设置
    ollama:
      base_url: http://localhost:11434
      model: qwen2.5-coder        # offline_sensitive 任务专用
```

### 2. 启动服务

```bash
bash scripts/dev.sh start
```

或分别启动：

```bash
# 后端
cd backend
pip install -r requirements.txt
python3 app.py

# 前端
cd frontend
npm install
npm run dev
```

访问 `http://localhost:5173`

### 3. 添加 MySQL 实例

1. 进入「实例管理」→ 点击「添加实例」
2. 填写目标 MySQL 连接信息
3. 若 Agent 未安装，复制安装命令到目标主机执行（见下节）
4. 确认添加，30 秒后开始采集指标

---

## DBMaster Agent（Go 版）

### 安装

```bash
# 从 DBMaster 获取安装命令（UI 中「添加实例」向导自动生成）
# 或手动安装：

curl -fsSL 'http://DBMASTER_HOST/static/dbmaster-agent.tar.gz' -o /tmp/dbmaster-agent.tar.gz
mkdir -p ~/dbmaster-agent && tar xzf /tmp/dbmaster-agent.tar.gz -C ~/dbmaster-agent --strip-components=1

chmod +x ~/dbmaster-agent/install.sh
~/dbmaster-agent/install.sh install \
  --mysql-host '127.0.0.1' \
  --mysql-port '3306' \
  --mysql-user 'root' \
  --mysql-password 'your_password' \
  --listen-port '9877'
```

### 管理

```bash
~/dbmaster-agent/install.sh status     # 查看状态
~/dbmaster-agent/install.sh stop       # 停止
~/dbmaster-agent/install.sh restart    # 重启
~/dbmaster-agent/install.sh uninstall  # 卸载
```

### Agent HTTP 接口

| 端点 | 说明 |
|------|------|
| `GET /health` | 健康检查 |
| `GET /metrics` | 指标采集（CPU/Mem/IO/MySQL） |
| `POST /query` | 只读 SQL 查询 |
| `POST /exec` | 写操作 / DDL 执行 |
| `GET /innodb_status` | SHOW ENGINE INNODB STATUS |
| `GET /replica_status` | 主从复制状态 |
| `GET /locks` | 锁等待阻塞链 |
| `GET /long_trx` | 长事务列表 |

### 编译（开发用）

```bash
cd backend/collection_agent/go_agent
go mod tidy

# 本地
go build -o dbmaster-agent .

# 交叉编译 Linux
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build -ldflags="-s -w" -o dbmaster-agent-linux-amd64 .
GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -ldflags="-s -w" -o dbmaster-agent-linux-arm64 .
```

---

## LLM 配置

支持 OpenAI、Qwen（通义千问）、Zhipu（智谱）、Ollama 等兼容 OpenAI 接口的服务。

**多 provider 自动 fallback**：主 provider 限流或不可用时自动切换到下一个已配置的 provider。

**stream-only 模型自适应**：无需手动配置 `force_stream`（glm-4.5 等模型会自动检测并升级）。若已知模型只支持 stream，可在 config 中设置 `force_stream: true` 跳过非流式尝试。

**敏感操作离线模式**：`offline_sensitive` 任务类型固定使用 Ollama 本地模型，确保数据不外泄。

---

## Skill 文档管理

诊断技能以 Markdown 文档形式管理，前端「技能库」页面可直接编辑。

内置 7 个 Skill：`slow_query`、`high_cpu`、`lock_deadlock`、`memory_pressure`、`replication_lag`、`index_optimization`、`connection_storm`

每个 Skill MD 描述：
- 适用条件（用于自动匹配告警）
- 关联 Tool（ReAct Agent 可调用）
- 诊断步骤和决策逻辑

---

## 执行计划审批

**只读/分析类 Tool（如 `optimize_query`）不进入执行计划。** 所有进入执行计划的步骤均需人工审批。

| Tool | 风险 | 说明 |
|------|------|------|
| `create_index` | high | DDL，可能锁表；支持回滚；幂等 |
| `kill_blocking_query` | medium | 杀会话 |
| `adjust_buffer_pool` | medium | 修改全局配置；支持回滚 |
| `flush_logs` | low | 刷新日志 |

审计日志包含每步工具的执行结果和错误详情，便于排查失败原因。

---

## E2E 测试

```bash
# 完整验证（慢 SQL 场景）
python3 scripts/e2e_validate.py --scenario slow_query

# 完整验证（锁等待场景）
python3 scripts/e2e_validate.py --scenario lock_wait

# 单独故障注入
python3 scripts/fault_inject.py --type slow_query
```

---

## 目录结构

```
DBMaster/
├── backend/
│   ├── app.py                    # Flask 入口
│   ├── agents/                   # 5 种 Agent（感知/诊断/执行/进化/编排）
│   ├── core/
│   │   ├── agent_executor.py     # ReAct 循环引擎
│   │   ├── collector.py          # 主动拉取 Agent 指标
│   │   └── event_bus.py          # in-process pub/sub
│   ├── tools/                    # Python Tool（可执行工具）
│   │   ├── _agent_client.py      # Go Agent 统一客户端
│   │   ├── perception/           # 感知工具（5个）
│   │   ├── diagnosis/            # 诊断工具（5个）
│   │   ├── execution/            # 执行工具（5个）
│   │   └── evolution/            # 进化工具（3个）
│   ├── skills/
│   │   ├── doc_manager.py        # Skill MD 加载/匹配/CRUD
│   │   └── docs/                 # 7 个内置 Skill Markdown 文档
│   ├── llm/
│   │   ├── client.py             # OpenAI/Ollama 客户端（流式自适应）
│   │   ├── router.py             # 多 provider fallback 路由
│   │   └── prompts/              # Jinja2 prompt 模板
│   ├── api/                      # Flask Blueprints
│   └── collection_agent/
│       ├── install.sh
│       └── go_agent/             # Go HTTP Exporter 源码 + 预编译二进制
├── frontend/
│   └── src/pages/
│       ├── Dashboard.tsx         # 健康评分 + 实例概览
│       ├── Incidents.tsx         # 告警 + 诊断详情 + 执行审批（一体化）
│       ├── Instances.tsx         # 实例管理 + Agent 安装向导
│       ├── InstanceDetail.tsx    # 单实例详情（会话/锁/空间）
│       ├── SlowQueries.tsx       # 慢查询分析
│       ├── Skills.tsx            # Skill MD 编辑器
│       └── KnowledgeBase.tsx     # 知识库管理
├── scripts/
│   ├── dev.sh                    # 开发启停脚本
│   ├── e2e_validate.py           # E2E 全链路验证
│   └── fault_inject.py           # 故障注入
└── config.yml                    # 配置模板
```

---

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.12 + Flask |
| 前端 | React 18 + Ant Design 5 + TypeScript |
| Agent | Go 1.21+（静态二进制，无依赖） |
| 存储 | MySQL 8 + ChromaDB |
| LLM | OpenAI / Qwen / Zhipu / Ollama（多 provider fallback）|
| AI | ReAct Agent + RAG（ChromaDB 向量检索）|
