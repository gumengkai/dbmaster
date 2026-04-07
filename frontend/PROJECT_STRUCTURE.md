```
frontend/
├── src/
│   ├── components/             # 通用组件
│   │   ├── LoadingWrapper.tsx  # 加载包装组件
│   │   ├── HealthScore.tsx     # 健康评分组件
│   │   └── IncidentLevel.tsx   # 告警级别组件
│   │
│   ├── pages/                  # 页面组件
│   │   ├── Dashboard.tsx       # 仪表盘页面
│   │   ├── Instances.tsx       # 实例管理页面
│   │   ├── Incidents.tsx       # 告警时间线页面
│   │   ├── DiagnosisReport.tsx # 诊断报告页面
│   │   ├── ExecutionApproval.tsx # 执行审批页面
│   │   └── KnowledgeBase.tsx   # 知识库页面
│   │
│   ├── services/               # API 服务层
│   │   ├── api.ts              # REST API 客户端
│   │   └── websocket.ts        # WebSocket 服务
│   │
│   ├── hooks/                  # 自定义 Hooks
│   │   ├── useInstances.ts     # 实例数据 Hook
│   │   ├── useIncidents.ts     # 告警数据 Hook
│   │   └── useWebSocket.ts     # WebSocket Hook
│   │
│   ├── types/                  # TypeScript 类型定义
│   │   └── index.ts            # 所有类型定义
│   │
│   ├── styles/                 # 样式文件
│   │   └── global.css          # 全局样式
│   │
│   ├── layout/                 # 布局组件
│   │   └── MainLayout.tsx      # 主布局（侧边栏 + 顶栏）
│   │
│   ├── utils/                  # 工具函数
│   │   └── format.ts           # 格式化工具
│   │
│   └── main.tsx                # 应用入口
│
├── public/                     # 静态资源
│
├── index.html                  # HTML 模板
├── package.json                # 依赖配置
├── tsconfig.json               # TypeScript 配置
├── tsconfig.node.json          # TS Node 配置
├── vite.config.ts              # Vite 构建配置
├── eslint.config.js            # ESLint 配置
├── .gitignore                  # Git 忽略文件
└── README.md                   # 项目文档
```

## 核心文件说明

### 类型定义 (`src/types/index.ts`)
- `Instance` - 数据库实例
- `Incident` - 告警事件
- `DiagnosisReport` - 诊断报告
- `ExecutionPlan` - 执行计划
- `KnowledgeArticle` - 知识库文章

### API 服务 (`src/services/`)
- `api.ts` - RESTful API 客户端，封装所有后端接口调用
- `websocket.ts` - WebSocket 连接管理，支持实时数据推送

### 页面组件 (`src/pages/`)
1. **Dashboard** - 总览仪表盘，显示实例状态和健康评分
2. **Instances** - 实例管理，增删改查数据库实例
3. **Incidents** - 告警时间线，实时查看和处理告警
4. **DiagnosisReport** - 诊断报告，展示问题发现和优化建议
5. **ExecutionApproval** - 执行审批，审批和执行运维操作
6. **KnowledgeBase** - 知识库，浏览和搜索技术文章

### 自定义 Hooks (`src/hooks/`)
- `useInstances` - 获取和管理实例列表
- `useIncidents` - 获取和管理告警列表
- `useWebSocket` - WebSocket 连接和实时数据

### 布局组件 (`src/layout/`)
- `MainLayout` - 应用主布局，包含可折叠侧边栏和顶栏

## 技术特性

✅ **React 18** - 最新 React 特性  
✅ **TypeScript** - 完整类型安全  
✅ **Ant Design 5** - 企业级 UI 组件库  
✅ **React Router 6** - 现代路由管理  
✅ **WebSocket** - 实时数据推送  
✅ **响应式设计** - 适配各种屏幕尺寸  
✅ **Vite** - 快速构建工具  
✅ **ESLint** - 代码质量检查