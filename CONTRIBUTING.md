# DBMaster 贡献指南

欢迎参与 DBMaster 项目！本指南帮助你了解如何贡献代码、文档和反馈。

## 📋 目录

1. [行为准则](#行为准则)
2. [贡献流程](#贡献流程)
3. [开发环境搭建](#开发环境搭建)
4. [代码规范](#代码规范)
5. [提交规范](#提交规范)
6. [测试指南](#测试指南)
7. [文档规范](#文档规范)
8. [常见问题](#常见问题)

---

## 🤝 行为准则

- **尊重他人**: 友好交流，尊重不同观点
- **建设性反馈**: 提出问题的同时给出建议
- **开放包容**: 欢迎各种技术背景的贡献者
- **安全第一**: 不提交敏感信息，注意数据安全

---

## 📝 贡献流程

### 1. 找到问题

- 浏览 [Issues](../../issues) 查找 `good first issue` 或 `help wanted` 标签
- 提出新功能建议前先开 Issue 讨论
- 修复 Bug 请先确认 Issue 中是否已存在

### 2. Fork 项目

```bash
# Fork 项目到自己的 GitHub 账号
# 然后克隆到本地
git clone https://github.com/YOUR_USERNAME/DBMaster.git
cd DBMaster

# 添加上游仓库
git remote add upstream https://github.com/ORIGINAL_OWNER/DBMaster.git
```

### 3. 创建分支

```bash
# 保持主分支同步
git checkout main
git pull upstream main

# 创建功能分支
git checkout -b feature/your-feature-name
# 或修复分支
git checkout -b fix/issue-123
```

### 4. 开发与提交

```bash
# 编码...

# 提交更改
git add .
git commit -m "feat: add your feature description"

# 推送到远程
git push origin feature/your-feature-name
```

### 5. 创建 Pull Request

1. 在 GitHub 上访问你的 Fork 仓库
2. 点击 "Compare & pull request"
3. 填写 PR 描述，关联相关 Issue
4. 等待 CI 检查和代码审查
5. 根据审查意见修改代码
6. 合并到主分支

---

## 🛠️ 开发环境搭建

### 后端开发

```bash
cd backend

# 创建虚拟环境
python3 -m venv .venv
source .venv/bin/activate

# 安装开发依赖
pip install -r requirements.txt
pip install pytest pytest-cov black flake8 mypy

# 运行测试
pytest

# 代码格式化
black .
flake8 .

# 类型检查
mypy .
```

### 前端开发

```bash
cd frontend

# 安装依赖
npm install

# 启动开发服务器
npm start

# 运行测试
npm test

# 代码格式化
npm run lint
npm run format
```

### 数据库迁移

```bash
# 修改 schema.sql 后
python -c "from models.db import init_db; init_db()"

# 测试数据
# TODO: 添加种子数据脚本
```

---

## 📐 代码规范

### Python 代码规范

遵循 **PEP 8** 标准，使用 [Black](https://black.readthedocs.io/) 格式化：

```python
# ✅ 好的代码
class DiagnosisAgent(BaseAgent):
    """诊断 Agent，负责 RCA 和报告生成"""
    
    def __init__(self, agent_id: str):
        super().__init__(agent_id)
        self.llm_client = LLMRouter.get_client()
    
    def subscribed_events(self) -> List[str]:
        return ["DIAGNOSE_INCIDENT"]
    
    def handle_task(self, task: AgentTask) -> AgentTaskResult:
        # 执行诊断逻辑
        report = self._generate_report(task.payload)
        return AgentTaskResult(status="success", data=report)
```

```python
# ❌ 避免的代码
class diagnosisAgent(BaseAgent):  # 类名应大写
    def __init__(self,agent_id):  # 缺少空格和类型注解
        super().__init__(agent_id)
        self.llm_client=LLMRouter.get_client()  # 缺少空格
```

### 命名规范

| 类型 | 规范 | 示例 |
|------|------|------|
| 类名 | PascalCase | `DiagnosisAgent`, `SkillRegistry` |
| 函数/方法 | snake_case | `handle_task`, `generate_report` |
| 常量 | UPPER_SNAKE_CASE | `MAX_RETRY_ATTEMPTS`, `DEFAULT_TIMEOUT` |
| 私有方法 | 前缀 `_` | `_internal_method`, `_validate_input` |
| 文件/模块 | snake_case | `event_bus.py`, `rca_cpu_high.py` |

### 目录结构规范

```
backend/
├── agents/           # Agent 实现
│   ├── base_agent.py
│   └── diagnosis.py
├── skills/           # Skill 实现
│   ├── base_skill.py
│   ├── registry.py
│   └── perception/   # 按类别分组
├── core/             # 核心框架
├── api/              # API 路由
├── models/           # 数据模型
└── tests/            # 测试用例
```

### 注释规范

```python
def calculate_health_score(
    instance_id: int,
    metrics: Dict[str, float],
    weight_config: Optional[Dict] = None
) -> float:
    """
    计算数据库健康度评分 (0-100)
    
    基于多维度指标加权计算，包括:
    - CPU/内存使用率
    - 连接数使用率
    - 慢查询数量
    - 复制延迟
    
    Args:
        instance_id: 实例 ID
        metrics: 监控指标字典
        weight_config: 可选的权重配置，默认使用系统配置
        
    Returns:
        float: 健康度评分 (0-100)
        
    Raises:
        ValueError: 当指标数据不完整时
        InstanceNotFoundError: 当实例不存在时
        
    Example:
        >>> score = calculate_health_score(1, {"cpu": 50, "memory": 60})
        >>> print(f"健康评分：{score}")
        健康评分：85.5
    """
    # 实现代码...
```

### 错误处理

```python
# ✅ 使用自定义异常
from core.exceptions import InstanceNotFoundError, MetricsCollectionError

async def collect_metrics(instance_id: int) -> Dict:
    try:
        instance = await get_instance(instance_id)
        if not instance:
            raise InstanceNotFoundError(f"Instance {instance_id} not found")
        
        metrics = await self._do_collect(instance)
        return metrics
        
    except ConnectionError as e:
        raise MetricsCollectionError(f"Failed to collect metrics: {e}") from e
```

```python
# ❌ 避免裸 try-except
try:
    do_something()
except:  # 过于宽泛
    pass
```

---

## 📦 提交规范

遵循 [Conventional Commits](https://www.conventionalcommits.org/) 规范:

```
<type>(<scope>): <description>

[optional body]

[optional footer]
```

### 类型说明

| Type | 描述 | 示例 |
|------|------|------|
| `feat` | 新功能 | `feat(agent): add evolution agent` |
| `fix` | 修复 Bug | `fix(perception): resolve memory leak` |
| `docs` | 文档更新 | `docs(readme): update installation guide` |
| `style` | 代码格式 | `style(skills): format with black` |
| `refactor` | 重构代码 | `refactor(core): simplify event bus` |
| `test` | 添加测试 | `test(api): add integration tests` |
| `chore` | 构建/工具 | `chore(deps): upgrade flask version` |

### 提交示例

```bash
# ✅ 好的提交信息
git commit -m "feat(diagnosis): add RCA for CPU high incidents"
git commit -m "fix(perception): handle null metrics gracefully"
git commit -m "docs(api): add websocket examples to API doc"

# ❌ 避免的提交信息
git commit -m "fix stuff"
git commit -m "update"
git commit -m "aaa"
```

### 提交前检查清单

```bash
# ✅ 提交前检查
- [ ] 代码通过 `black .` 格式化
- [ ] 代码通过 `flake8 .` 检查
- [ ] 新增功能包含测试用例
- [ ] 所有测试通过 `pytest`
- [ ] 更新相关文档
- [ ] 提交信息符合规范
```

---

## 🧪 测试指南

### 单元测试

```python
# tests/skills/test_slow_query_analyzer.py
import pytest
from skills.perception.slow_query_analyzer import SlowQueryAnalyzer

class TestSlowQueryAnalyzer:
    """慢查询分析 Skill 测试"""
    
    @pytest.fixture
    def analyzer(self):
        return SlowQueryAnalyzer()
    
    def test_parse_slow_query(self, analyzer):
        """测试慢 SQL 解析"""
        log_line = "# Time: 2024-01-01T10:00:00.000000Z\n# Query_time: 5.123\nSELECT * FROM users;"
        result = analyzer.parse_slow_query(log_line)
        
        assert result["query_time"] == 5.123
        assert "SELECT" in result["query"]
    
    def test_empty_log(self, analyzer):
        """测试空日志处理"""
        result = analyzer.parse_slow_query("")
        assert result is None
```

### 集成测试

```python
# tests/integration/test_diagnosis_flow.py
def test_full_diagnosis_flow(client, db_session):
    """测试完整诊断流程"""
    # 1. 创建实例
    instance = create_test_instance()
    
    # 2. 上报异常指标
    post_metrics(instance.id, {"slow_query_count": 50})
    
    # 3. 触发诊断
    response = client.post(f"/api/diagnose?instance_id={instance.id}")
    assert response.status_code == 200
    
    # 4. 验证诊断报告
    report = get_diagnosis_report(response.json()["report_id"])
    assert report["root_cause"] is not None
    assert len(report["execution_plan"]["steps"]) > 0
```

### 运行测试

```bash
# 运行所有测试
pytest

# 运行带覆盖率
pytest --cov=backend --cov-report=html

# 运行特定测试
pytest tests/skills/test_slow_query_analyzer.py

# 运行标记测试
pytest -m integration
```

---

## 📚 文档规范

### Markdown 规范

```markdown
## 使用二级标题

### 使用三级标题

- 使用短横线列表
- 保持一致的缩进

1. 数字列表
2. 用于排序项

**加粗** 用于强调关键信息

`行内代码` 用于代码引用

```python
# 代码块指定语言
def hello():
    print("Hello, World!")
```

| 表格 | 用于 |
|------|------|
| 数据 | 对比 |
```

### API 文档格式

```markdown
### POST /api/instances

注册新的 MySQL 实例

**请求体:**
```json
{
  "name": "prod-mysql-01",
  "host": "192.168.1.100",
  "port": 3306,
  "username": "monitor",
  "password": "secure-password",
  "tags": ["production", "core"]
}
```

**响应:**
```json
{
  "id": 1,
  "name": "prod-mysql-01",
  "status": "active",
  "created_at": "2024-01-01T10:00:00Z"
}
```

**错误码:**
- `400`: 参数错误
- `409`: 实例已存在
- `500`: 服务器错误
```

### 更新文档

每次功能变更应同步更新:

- [ ] `README.md` - 功能列表和快速开始
- [ ] `API.md` - API 接口变化
- [ ] `INSTALL.md` - 安装配置变化
- [ ] 代码注释 - 函数/类文档字符串
- [ ] Changelog - 版本变更记录

---

## ❓ 常见问题

### Q: 如何开始第一个贡献？

**A:** 从 `good first issue` 标签的 Issue 开始，这些任务难度适中，适合新手：

1. 选择一个 Issue 并评论 "我想尝试这个"
2. Fork 项目并创建分支
3. 按照开发指南完成开发
4. 提交 PR 并等待审查

### Q: 代码审查需要多久？

**A:** 通常在 2-3 个工作日内完成。审查流程:

1. CI 自动检查 (格式化、测试、类型检查)
2. 维护者代码审查
3. 反馈修改意见
4. 通过后合并

### Q: 如何联系维护者？

**A:** 

- 📧 邮件：maintainers@dbmaster.dev
- 💬 Slack: #dbmaster-contributors
- 🐛 Issue: 直接@maintainer 用户名

### Q: 我的 PR 被拒绝了怎么办？

**A:** 不要灰心！审查意见是为了提高代码质量：

1. 仔细阅读审查意见
2. 如有疑问，礼貌询问具体原因
3. 根据意见修改后重新提交
4. 如不同意，可以提供技术论据讨论

### Q: 可以提交商业推广吗？

**A:** 暂不接受纯商业推广。如项目与 DBMaster 生态相关，请先开 Issue 讨论。

---

## 🎉 致谢

感谢所有为 DBMaster 做出贡献的开发者！

每一个 PR、Issue、文档改进都让项目变得更好。

**Hack with ❤️!**

---

最后更新：2024-03-23