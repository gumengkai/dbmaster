# DBMaster 版本管理规范

本文档描述 DBMaster 项目的版本命名、发布流程和变更记录规范。

---

## 📋 目录

1. [版本命名规范](#版本命名规范)
2. [发布流程](#发布流程)
3. [变更日志规范](#变更日志规范)
4. [分支策略](#分支策略)
5. [历史版本](#历史版本)

---

## 🏷️ 版本命名规范

DBMaster 遵循 [Semantic Versioning 2.0.0](https://semver.org/) 规范：

```
MAJOR.MINOR.PATCH
```

### 版本号说明

| 版本类型 | 说明 | 示例 |
|----------|------|------|
| **MAJOR** | 不兼容的 API 变更 | 1.0.0 → 2.0.0 |
| **MINOR** | 向后兼容的功能新增 | 1.2.0 → 1.3.0 |
| **PATCH** | 向后兼容的问题修复 | 1.2.3 → 1.2.4 |

### 预发布版本

```
1.0.0-alpha.1    # 内部测试版
1.0.0-beta.1     # 公开测试版
1.0.0-rc.1       # 发布候选版
1.0.0            # 正式发布版
```

### 版本元数据

```
1.2.3+20240323    # 构建元数据 (日期)
```

---

## 🚀 发布流程

### 1. 发布准备

```bash
# 1. 创建发布分支
git checkout -b release/v1.2.0

# 2. 更新版本号
# backend/__version__.py
# frontend/package.json

# 3. 更新 CHANGELOG.md
# 添加新版本变更日志

# 4. 运行完整测试套件
pytest --cov=backend
npm test

# 5. 构建产物
cd backend && python setup.py sdist bdist_wheel
cd frontend && npm run build
```

### 2. 发布检查清单

```markdown
## 发布前检查

- [ ] 所有测试通过
- [ ] 代码格式化完成
- [ ] 文档更新完成
- [ ] CHANGELOG 更新
- [ ] 版本号更新
- [ ] 依赖安全扫描通过
- [ ] 性能回归测试通过
- [ ] 兼容性测试通过
```

### 3. 发布步骤

```bash
# 1. 合并到 main 分支
git checkout main
git merge release/v1.2.0

# 2. 打标签
git tag -a v1.2.0 -m "Release version 1.2.0"

# 3. 推送标签
git push origin v1.2.0

# 4. 创建 GitHub Release
# GitHub → Releases → Draft a new release
# 选择标签，填写发布说明

# 5. 发布 PyPI 包
twine upload dist/*

# 6. 发布前端 npm 包 (如适用)
npm publish
```

### 4. 发布后验证

```bash
# 1. 验证 PyPI 包
pip install dbmaster==1.2.0
dbmaster --version

# 2. 验证 Docker 镜像
docker pull dbmaster/dbmaster:v1.2.0
docker run dbmaster/dbmaster:v1.2.0 --version

# 3. 验证文档
# 访问文档站点确认更新
```

---

## 📝 变更日志规范

### CHANGELOG.md 格式

遵循 [Keep a Changelog](https://keepachangelog.com/) 规范：

```markdown
# 变更日志

## [1.2.0] - 2024-03-23

### Added
- 新增 PostgreSQL 支持
- 新增执行计划审批通知功能
- 新增健康评分趋势图表

### Changed
- 优化慢查询分析算法
- 更新 Ant Design 到 v5.x

### Deprecated
- 弃用旧版 /api/v1/instances 接口

### Removed
- 移除已弃用的配置项

### Fixed
- 修复 EventBus 内存泄漏问题
- 修复 WebSocket 断线重连问题

### Security
- 修复 SQL 注入漏洞
- 升级依赖修复 CVE-2024-XXXX
```

### 变更类型说明

| 类型 | 说明 |
|------|------|
| **Added** | 新增功能 |
| **Changed** | 现有功能的变更 |
| **Deprecated** | 即将废弃的功能 |
| **Removed** | 已移除的功能 |
| **Fixed** | Bug 修复 |
| **Security** | 安全相关修复 |

---

## 🌿 分支策略

### Git Flow 工作流

```
main (production)
  │
  ├───develop (integration)
  │     │
  │     ├───feature/new-skill
  │     ├───feature/ui-improvement
  │     └───bugfix/memory-leak
  │
  ├───release/v1.2.0
  │
  └───hotfix/critical-bug
```

### 分支说明

| 分支 | 命名规范 | 说明 | 从何处创建 | 合并到何处 |
|------|----------|------|------------|------------|
| **主干** | `main` | 生产环境代码 | - | - |
| **开发** | `develop` | 集成分支 | main | main (发布时) |
| **功能** | `feature/xxx` | 新功能开发 | develop | develop |
| **发布** | `release/vX.Y.Z` | 发布准备 | develop | main + develop |
| **热修复** | `hotfix/xxx` | 紧急修复 | main | main + develop |

### 分支保护规则

```yaml
# main 分支保护
- 需要 PR 审查 (至少 1 人)
- 需要 CI 通过
- 禁止强制推送
- 需要版本号更新

# develop 分支保护
- 需要 PR 审查
- 需要 CI 通过
- 禁止直接推送
```

---

## 📜 历史版本

### v1.0.0 (2024-03-01) - 初始发布

**核心功能**:
- ✅ 5 种 Agent 实现 (感知、诊断、执行、进化、编排)
- ✅ 16 个内置 Skills
- ✅ MySQL 8 监控支持
- ✅ React 前端控制台
- ✅ ChromaDB RAG 知识库

### v1.1.0 (2024-03-10)

**新增**:
- 新增 WebSocket 实时推送
- 新增健康评分趋势图表
- 新增执行审批通知功能

**优化**:
- 优化异常检测算法
- 优化 LLM 调用成本

### v1.2.0 (2024-03-23) - 当前版本

**新增**:
- 新增 Qwen 通义千问支持
- 新增 Ollama 本地模型支持
- 新增审计日志查询 API
- 新增 docs/ 技术文档目录

**优化**:
- 优化 Skill 加载性能
- 优化 ChromaDB 检索效率
- 完善 API 文档

---

## 🔮 路线图

### v1.3.0 (计划 2024-04)

- [ ] PostgreSQL 支持
- [ ] 分布式部署支持 (Redis EventBus)
- [ ] 多租户支持
- [ ] 告警通知 (钉钉/企业微信)

### v2.0.0 (计划 2024-Q2)

- [ ] 插件系统架构
- [ ] 可视化编排界面
- [ ] MLSupport
- [ ] 云原生部署 (Kubernetes)

---

## 📦 发布包

### PyPI 包结构

```
dbmaster-1.2.0/
├── dbmaster/
│   ├── __init__.py
│   ├── cli.py
│   └── ...
├── tests/
├── README.md
├── LICENSE
└── setup.py
```

### Docker 镜像

```dockerfile
FROM python:3.10-slim

WORKDIR /app
COPY backend/ /app/

RUN pip install -r requirements.txt

EXPOSE 5000
CMD ["python", "app.py"]
```

### Helm Chart (计划)

```yaml
# charts/dbmaster/Chart.yaml
apiVersion: v2
name: dbmaster
version: 1.2.0
appVersion: "1.2.0"
description: Database Intelligence Platform
```

---

## 🔧 版本管理工具

### 自动化版本号

```python
# backend/__version__.py
__version__ = "1.2.0"
__version_info__ = (1, 2, 0)

def get_version():
    return __version__
```

```json
// frontend/package.json
{
  "name": "dbmaster-frontend",
  "version": "1.2.0"
}
```

### 自动化发布脚本

```bash
#!/bin/bash
# scripts/release.sh

VERSION=$1

if [ -z "$VERSION" ]; then
    echo "Usage: $0 <version>"
    exit 1
fi

# 更新版本号
sed -i "s/__version__ = .*/__version__ = \"$VERSION\"/" backend/__version__.py
sed -i "s/\"version\": .*/\"version\": \"$VERSION\"/" frontend/package.json

# 提交更改
git commit -am "chore: release version $VERSION"
git tag -a "v$VERSION" -m "Release $VERSION"

echo "Release $VERSION completed"
```

---

## 📊 兼容性保证

### API 兼容性

| 版本 | API 兼容性 | 数据兼容性 | 配置兼容性 |
|------|------------|------------|------------|
| 1.0.x | 向后兼容 | 向后兼容 | 向后兼容 |
| 1.x.x | 向后兼容 (MINOR) | 向后兼容 | 向后兼容 |
| 2.0.x | 不兼容 (MAJOR) | 需要迁移 | 需要迁移 |

### 数据库迁移

```sql
-- v1.1.0 → v1.2.0
ALTER TABLE incidents ADD COLUMN category VARCHAR(50);
CREATE INDEX idx_incidents_category ON incidents(category);

-- 迁移脚本
python scripts/migrate_1.1_to_1.2.py
```

### 客户端兼容性

| 客户端 | 最低版本 | 推荐版本 |
|--------|----------|----------|
| Python SDK | 1.0.0 | 1.2.0 |
| Frontend | 1.0.0 | 1.2.0 |
| Collection Agent | 1.0.0 | 1.2.0 |

---

**最后更新**: 2024-03-23

**维护者**: DBMaster Team