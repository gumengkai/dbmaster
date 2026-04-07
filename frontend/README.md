# DBMaster Frontend

DBMaster 前端应用 - 数据库智能诊断专家平台

## 技术栈

- **React 18** - UI 框架
- **TypeScript** - 类型安全
- **Ant Design 5** - UI 组件库
- **React Router 6** - 路由管理
- **Axios** - HTTP 客户端
- **WebSocket** - 实时通信
- **Vite** - 构建工具

## 项目结构

```
frontend/
├── src/
│   ├── components/        # 可复用组件
│   ├── pages/            # 页面组件
│   │   ├── Dashboard.tsx           # 仪表盘页面
│   │   ├── Instances.tsx           # 实例管理页面
│   │   ├── Incidents.tsx           # 告警时间线页面
│   │   ├── DiagnosisReport.tsx     # 诊断报告页面
│   │   ├── ExecutionApproval.tsx   # 执行审批页面
│   │   └── KnowledgeBase.tsx       # 知识库页面
│   ├── services/         # API 服务层
│   │   ├── api.ts        # REST API 客户端
│   │   └── websocket.ts  # WebSocket 服务
│   ├── hooks/            # 自定义 Hooks
│   │   ├── useInstances.ts
│   │   ├── useIncidents.ts
│   │   └── useWebSocket.ts
│   ├── types/            # TypeScript 类型定义
│   ├── styles/           # 全局样式
│   ├── layout/           # 布局组件
│   ├── utils/            # 工具函数
│   └── main.tsx          # 应用入口
├── package.json
├── tsconfig.json
├── vite.config.ts
└── index.html
```

## 功能模块

### 1. Dashboard 仪表盘
- 实例健康评分概览
- 实时性能监控
- 活动告警统计
- 最近告警列表

### 2. 实例管理
- 实例列表展示
- 添加/编辑/删除实例
- 实例状态监控
- 健康评分跟踪

### 3. 告警时间线
- 告警事件时间线
- 告警级别分类
- 告警确认/解决
- 实时告警推送（WebSocket）

### 4. 诊断报告
- 生成诊断报告
- 问题发现列表
- 优化建议展示
- 报告历史查看

### 5. 执行审批
- 执行计划审批
- 审批流程管理
- 执行步骤查看
- 执行状态跟踪

### 6. 知识库
- 文章浏览/搜索
- 分类管理
- 标签系统
- 文章创建/编辑

## 快速开始

### 安装依赖

```bash
cd frontend
npm install
```

### 开发模式

```bash
npm run dev
```

访问 http://localhost:3000

### 生产构建

```bash
npm run build
```

### 代码检查

```bash
npm run lint
```

## API 配置

开发环境下，Vite 会代理 API 请求到后端服务：

- `/api/*` → `http://localhost:8080/api/*`
- `/ws/*` → `ws://localhost:8080/ws/*`

生产环境请配置实际后端地址。

## API 端点

### REST API

- `GET /api/instances` - 获取实例列表
- `POST /api/instances` - 创建实例
- `PUT /api/instances/:id` - 更新实例
- `DELETE /api/instances/:id` - 删除实例

- `GET /api/incidents` - 获取告警列表
- `POST /api/incidents/:id/acknowledge` - 确认告警
- `POST /api/incidents/:id/resolve` - 解决告警

- `GET /api/diagnosis_reports` - 获取诊断报告列表
- `POST /api/diagnosis_reports` - 创建诊断报告

- `GET /api/execution_plans` - 获取执行计划列表
- `POST /api/execution_plans/:id/approve` - 审批执行计划
- `POST /api/execution_plans/:id/execute` - 执行计划

- `GET /api/knowledge` - 获取知识库文章
- `POST /api/knowledge` - 创建文章
- `PUT /api/knowledge/:id` - 更新文章
- `DELETE /api/knowledge/:id` - 删除文章

### WebSocket

- `/ws/metrics` - 实时性能指标推送
- `/ws/incidents` - 实时告警推送

## 响应式设计

应用支持响应式布局，适配桌面端和移动端：

- 侧边栏可折叠
- 表格支持分页和响应式
- 卡片布局自适应

## 类型安全

完整的 TypeScript 类型定义位于 `src/types/index.ts`，包括：

- `Instance` - 数据库实例
- `Incident` - 告警事件
- `DiagnosisReport` - 诊断报告
- `ExecutionPlan` - 执行计划
- `KnowledgeArticle` - 知识库文章

## 开发规范

- 使用 TypeScript 严格模式
- 遵循 Ant Design 设计规范
- 组件采用函数式 + Hooks
- 代码格式化和 lint 检查

## 许可证

Copyright © 2024 DBMaster Team