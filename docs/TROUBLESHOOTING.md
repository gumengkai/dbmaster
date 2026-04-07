# DBMaster 故障排查指南

本指南帮助快速定位和解决 DBMaster 系统常见问题。

---

## 📋 目录

1. [后端问题](#后端问题)
2. [前端问题](#前端问题)
3. [采集 Agent 问题](#采集-agent-问题)
4. [数据库问题](#数据库问题)
5. [LLM 集成问题](#llm-集成问题)
6. [Skill 执行问题](#skill-执行问题)
7. [性能问题](#性能问题)
8. [常见错误码](#常见错误码)

---

## 🔧 后端问题

### 1.1 服务无法启动

**现象**: `python app.py` 报错或无响应

**排查步骤**:

```bash
# 1. 检查端口占用
lsof -i :5000
# 解决：kill 占用进程或修改端口

# 2. 检查 Python 依赖
pip check
# 解决：pip install -r requirements.txt --force-reinstall

# 3. 查看详细错误日志
tail -f backend/logs/error.log

# 4. 检查配置文件
python -c "import yaml; print(yaml.safe_load(open('config.yml')))"
# 解决：修正 config.yml 格式

# 5. 检查数据库初始化
ls -la data/
# 解决：# 重建数据库需要先导出数据，然后执行 deploy/init/01-init.sql && python -c "from models.db import init_db; init_db()"
```

**常见错误**:

```
Error: Address already in use
→ 端口被占用，修改 config.yml 中的 port 或 kill 占用进程

Error: No module named 'flask'
→ 虚拟环境未激活或依赖未安装
→ source .venv/bin/activate && pip install -r requirements.txt

Error: MySQL connection refused or too many connections
→ MySQL 服务未启动或连接数超限
→ 检查 MySQL 服务状态，或调整 max_connections
```

---

### 1.2 API 返回 500 错误

**排查步骤**:

```bash
# 1. 查看错误日志
tail -100 backend/logs/error.log

# 2. 开启调试模式
# config.yml 中设置 debug: true
# 重启服务后查看详细堆栈

# 3. 检查数据库连接
python -c "from models.db import get_session; print(get_session())"

# 4. 检查 LLM API 配置
python -c "from llm.router import LLMRouter; print(LLMRouter.get_client())"
```

**常见原因**:

| 错误 | 原因 | 解决方案 |
|------|------|----------|
| `KeyError: 'api_key'` | LLM API Key 未配置 | 编辑 config.yml 添加 api_key |
| `OperationalError: no such table` | 数据库未初始化 | 删除并重建数据库 |
| `ConnectionRefusedError` | 外部服务不可达 | 检查网络和防火墙 |

---

### 1.3 EventBus 消息不处理

**现象**: Agent 不响应事件

**排查步骤**:

```bash
# 1. 检查 Agent 是否启动
ps aux | grep python

# 2. 查看 Agent 日志
tail -f backend/logs/agent.log

# 3. 测试事件发布
python -c "
from core.event_bus import EventBus
from core.agent_message import AgentMessage

bus = EventBus.get_instance()
bus.publish(AgentMessage(
    message_type='TEST_EVENT',
    payload={'test': True}
))
print('Event published')
"

# 4. 检查 Agent 订阅
python -c "
from agents.base_agent import BaseAgent
for agent in BaseAgent.__subclasses__():
    print(f'{agent.__name__}: {agent(None).subscribed_events()}')
"
```

---

## 🎨 前端问题

### 2.1 页面无法加载

**现象**: 浏览器显示空白或错误

**排查步骤**:

```bash
# 1. 检查开发服务器
cd frontend
npm start

# 2. 检查 API 连接
curl http://localhost:5000/api/instances

# 3. 查看浏览器控制台
F12 → Console → 查看错误

# 4. 检查环境变量
cat frontend/.env
# 确保 REACT_APP_API_URL 正确
```

**常见错误**:

```
Error: Network Error
→ 后端未启动或 CORS 未配置
→ 启动后端并在 app.py 添加 CORS 中间件

Error: Failed to compile
→ 前端依赖问题
→ rm -rf node_modules && npm install
```

---

### 2.2 WebSocket 连接失败

**现象**: 实时指标不更新

**排查步骤**:

```javascript
// 浏览器控制台测试
const ws = new WebSocket('ws://localhost:5000/ws/metrics');
ws.onopen = () => console.log('Connected');
ws.onerror = (e) => console.error('Error:', e);
ws.onclose = () => console.log('Closed');
```

**常见原因**:

| 问题 | 解决方案 |
|------|----------|
| WebSocket 服务未启用 | 检查 flask-sock 是否安装 |
| Nginx 未配置 WebSocket | 添加 proxy_set_header Upgrade $http_upgrade |
| 防火墙阻止 | 开放 5000 端口 |

---

## 📡 采集 Agent 问题

### 3.1 Agent 无法连接 MySQL

**现象**: 采集日志显示连接错误

**排查步骤**:

```bash
# 1. 测试 MySQL 连接
mysql -h localhost -u monitor -p -e "SHOW STATUS;"

# 2. 检查 MySQL 用户权限
mysql -u root -p -e "SHOW GRANTS FOR 'monitor'@'localhost';"

# 3. 检查 Agent 配置
cat agent_config.yml

# 4. 查看 Agent 日志
tail -f agent.log
```

**权限要求**:

```sql
-- 最小权限配置
GRANT PROCESS, REPLICATION CLIENT ON *.* TO 'monitor'@'localhost';
GRANT SELECT ON performance_schema.* TO 'monitor'@'localhost';
GRANT SELECT ON sys.* TO 'monitor'@'localhost';
FLUSH PRIVILEGES;
```

---

### 3.2 指标上报失败

**现象**: DBMaster 后端收不到指标

**排查步骤**:

```bash
# 1. 测试网络连通性
ping dbmaster-server
telnet dbmaster-server 5000

# 2. 手动测试上报
curl -X POST http://dbmaster-server:5000/api/collect \
  -H "Content-Type: application/json" \
  -d '{"instance_id": 1, "metrics": {...}}'

# 3. 检查 Agent 进程
ps aux | grep agent

# 4. 重启 Agent
pkill -f "python agent.py"
nohup python agent.py > agent.log 2>&1 &
```

---

## 🗄️ 数据库问题

### 4.1 MySQL 连接问题

**现象**: 启动时报数据库错误

**解决方案**:

```bash
# 1. 备份现有数据库
# 使用 mysqldump 备份数据库

# 2. 尝试修复
mysqladmin -u dbmaster -p ping

# 3. 如果无法修复，重建数据库
# 重建数据库需要先导出数据，然后执行 deploy/init/01-init.sql
python -c "from models.db import init_db; init_db()"

# 4. 恢复数据 (如果有备份)
# TODO: 添加数据恢复脚本
```

---

### 4.2 ChromaDB 连接错误

**现象**: ChromaDB 无法初始化

**排查步骤**:

```bash
# 1. 检查目录权限
ls -la data/chroma/
chmod -R 755 data/chroma/

# 2. 删除并重建
rm -rf data/chroma/
python -c "from models.chroma import init_chroma; init_chroma()"

# 3. 检查依赖
pip show chromadb
pip install --upgrade chromadb
```

---

## 🤖 LLM 集成问题

### 5.1 OpenAI API 调用失败

**现象**: LLM 响应超时或返回错误

**排查步骤**:

```bash
# 1. 测试 API Key
curl -H "Authorization: Bearer $OPENAI_API_KEY" \
  https://api.openai.com/v1/models

# 2. 检查配置
cat config.yml | grep -A10 "openai:"

# 3. 测试 LLM 客户端
python -c "
from llm.client import LLMClient
client = LLMClient.create('openai')
response = client.complete([{'role': 'user', 'content': 'Hello'}])
print(response)
"

# 4. 检查网络 (国内可能需要代理)
export HTTP_PROXY=http://proxy:port
export HTTPS_PROXY=http://proxy:port
```

**常见错误**:

| 错误 | 原因 | 解决方案 |
|------|------|----------|
| `401 Unauthorized` | API Key 无效 | 检查 config.yml 中的 api_key |
| `429 Too Many Requests` | 请求限流 | 降低调用频率或升级套餐 |
| `503 Service Unavailable` | API 服务不可用 | 稍后重试或切换到其他提供商 |

---

### 5.2 切换到 Qwen/Ollama

**配置修改**:

```yaml
# config.yml
llm:
  default_provider: "qwen"  # 切换为通义千问
  # 或
  default_provider: "ollama"  # 切换为本地 Ollama

  providers:
    qwen:
      api_key: "sk-xxx"
      base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1"
    
    ollama:
      base_url: "http://localhost:11434"
      model: "qwen2.5-coder"
```

**测试 Ollama**:

```bash
# 1. 启动 Ollama
ollama serve

# 2. 测试模型
ollama run qwen2.5-coder "Hello"

# 3. 测试 API
curl http://localhost:11434/api/generate \
  -d '{"model": "qwen2.5-coder", "prompt": "Hello"}'
```

---

## 🛠️ Skill 执行问题

### 6.1 Skill 加载失败

**现象**: SkillRegistry 找不到某些 Skill

**排查步骤**:

```bash
# 1. 检查 Skill 目录结构
ls -la backend/skills/

# 2. 测试 Skill 发现
python -c "
from skills.registry import SkillRegistry
registry = SkillRegistry.get_instance()
registry.discover_and_load()
print(f'Loaded {len(registry.skills)} skills')
for name in registry.skills:
    print(f'  - {name}')
"

# 3. 检查 Skill 语法
python -m py_compile backend/skills/perception/slow_query_analyzer.py

# 4. 查看 Skill 日志
tail -f backend/logs/skills.log
```

**常见原因**:

- Skill 文件缺少 `@skill` 装饰器
- Skill 类未继承 `BaseSkill`
- `__init__.py` 文件缺失
- 依赖库未安装

---

### 6.2 Skill 执行超时

**现象**: Skill 执行时间过长

**排查步骤**:

```python
# 1. 检查 Skill 超时配置
# config.yml 中 timeout 设置

# 2. 添加超时监控
from skills.base_skill import BaseSkill

class MonitoredSkill(BaseSkill):
    def execute(self, params, context):
        import time
        start = time.time()
        try:
            return self._execute(params, context)
        finally:
            duration = time.time() - start
            if duration > 30:
                print(f"Warning: {self.meta.name} took {duration}s")
```

**优化建议**:

- 为数据库查询添加 LIMIT
- 使用异步 IO 处理网络请求
- 缓存重复计算结果
- 批量处理代替循环调用

---

## ⚡ 性能问题

### 7.1 指标查询慢

**现象**: /api/metrics 响应慢

**优化方案**:

```sql
-- 1. 添加索引
CREATE INDEX idx_metrics_instance_time 
ON metrics(instance_id, timestamp);

-- 2. 定期清理旧数据
DELETE FROM metrics 
WHERE timestamp < datetime('now', '-30 days');

-- 3. 使用查询缓存
# 在 api/metrics.py 中添加缓存
from functools import lru_cache

@lru_cache(maxsize=100)
def get_cached_metrics(instance_id, metric_type, hour):
    # 按小时缓存
```

---

### 7.2 内存占用高

**排查步骤**:

```bash
# 1. 监控内存
top -pid $(pgrep -f "python app.py")

# 2. 使用 memory_profiler
pip install memory_profiler
python -m memory_profiler backend/app.py

# 3. 检查内存泄漏
# 常见问题：
# - 数据库连接未关闭
# - 大对象未释放
# - 缓存无限制增长
```

**优化建议**:

```python
# 使用连接池
from sqlalchemy.pool import QueuePool
engine = create_engine('mysql+pymysql://user:pass@host/dbmaster', poolclass=QueuePool, pool_size=10)

# 限制缓存大小
from functools import lru_cache
@lru_cache(maxsize=1000)
def cached_function(...):
    pass

# 及时释放资源
with get_session() as session:
    # 使用 session
    pass  # 自动关闭
```

---

### 7.3 ChromaDB 检索慢

**优化方案**:

```python
# 1. 调整 HNSW 参数
collection = client.get_collection("knowledge_base")
collection.modify(
    hnsw:space="cosine",
    hnsw:construction_ef=128,
    hnsw:search_ef=64
)

# 2. 限制检索数量
results = collection.query(
    query_embeddings=[embedding],
    n_results=5  # 只取 top 5
)

# 3. 定期清理
# 删除旧知识库
```

---

## ❌ 常见错误码

| 错误码 | 说明 | 解决方案 |
|--------|------|----------|
| `E001` | 实例不存在 | 检查 instance_id 是否正确 |
| `E002` | 认证失败 | 检查 API Key 配置 |
| `E003` | 权限不足 | 联系管理员授权 |
| `E004` | 参数无效 | 检查请求参数格式 |
| `E005` | 资源冲突 | 实例已存在或正在使用 |
| `E006` | 服务不可用 | 检查后端服务状态 |
| `E007` | 超时 | 增加 timeout 或优化查询 |
| `E008` | LLM 调用失败 | 检查 LLM 配置和网络 |
| `E009` | Skill 执行失败 | 查看 Skill 日志 |
| `E010` | 数据库错误 | 检查数据库状态和连接 |

---

## 🆘 获取帮助

### 日志位置

| 组件 | 日志路径 |
|------|----------|
| 后端应用 | `backend/logs/error.log` |
| Agent | `backend/logs/agent.log` |
| Skill | `backend/logs/skills.log` |
| 采集 Agent | `collection_agent/agent.log` |
| Systemd | `journalctl -u dbmaster -f` |

### 调试模式

```yaml
# config.yml
app:
  debug: true  # 开启调试模式

execution:
  approval_timeout_minutes: 30  # 延长审批超时便于调试
```

### 收集诊断信息

```bash
# 一键收集诊断信息
./scripts/collect_diagnostics.sh

# 输出包括:
# - 系统信息
# - 服务状态
# - 日志摘要
# - 配置快照
```

### 联系方式

- 📧 技术支持：support@dbmaster.dev
- 🐛 提交 Issue: GitHub Issues
- 💬 社区讨论：Slack #dbmaster-help

---

**最后更新**: 2024-03-23

**提示**: 如果问题未在此文档中找到，请查看详细日志后提交 Issue。