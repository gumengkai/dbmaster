# DBMaster 前端应用快速启动指南

## 前置要求

- Node.js >= 18.0.0
- npm >= 9.0.0

## 安装步骤

### 1. 安装依赖

```bash
cd /Users/chenhuan/Desktop/DBMaster/frontend
npm install
```

### 2. 配置后端代理

开发环境下，Vite 默认代理到 `http://localhost:8080`。

如果后端地址不同，请修改 `vite.config.ts`：

```typescript
server: {
  proxy: {
    '/api': {
      target: 'http://your-backend-host:your-port', // 修改这里
      changeOrigin: true,
    },
    '/ws': {
      target: 'ws://your-backend-host:your-port', // 修改这里
      ws: true,
    },
  },
}
```

### 3. 启动开发服务器

```bash
npm run dev
```

访问 http://localhost:3000

### 4. 构建生产版本

```bash
npm run build
```

构建产物在 `dist/` 目录

### 5. 预览生产构建

```bash
npm run preview
```

## 页面路由

| 路径 | 页面 | 说明 |
|------|------|------|
| `/` | Dashboard | 仪表盘总览 |
| `/instances` | Instances | 实例管理 |
| `/incidents` | Incidents | 告警时间线 |
| `/reports` | DiagnosisReport | 诊断报告 |
| `/approvals` | ExecutionApproval | 执行审批 |
| `/knowledge` | KnowledgeBase | 知识库 |

## 开发技巧

### 组件导入路径别名

```typescript
// 推荐使用别名导入
import type { Instance } from '@/types';
import apiService from '@/services/api';
import MainLayout from '@/layout/MainLayout';
```

### 添加新页面

1. 在 `src/pages/` 创建新组件
2. 在 `src/main.tsx` 添加路由
3. 在 `src/layout/MainLayout.tsx` 添加菜单项

### 添加新 API

在 `src/services/api.ts` 添加方法：

```typescript
async getNewResource(id: string): Promise<NewResource> {
  return this.api.get(`/resources/${id}`);
}
```

## 常见问题

### Q: WebSocket 连接失败？
A: 检查后端 WebSocket 服务是否启动，确认 `vite.config.ts` 中的代理配置正确。

### Q: 页面样式异常？
A: 确保导入了全局样式 `@/styles/global.css`，检查 Ant Design 组件是否正确引入。

### Q: TypeScript 报错？
A: 运行 `npm run lint` 查看详细错误，确保类型定义完整。

## 下一步

1. 安装依赖后启动开发服务器
2. 根据需求调整页面和组件
3. 连接真实后端 API
4. 测试所有功能模块
5. 构建并部署生产版本

祝开发顺利！🚀