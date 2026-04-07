# DBMaster API 接口文档

本文档描述 DBMaster 系统的所有 REST API 和 WebSocket 接口。

**Base URL:** `http://localhost:5000/api`

**WebSocket URL:** `ws://localhost:5000/ws`

---

## 📋 目录

1. [认证说明](#认证说明)
2. [通用响应格式](#通用响应格式)
3. [实例管理 API](#实例管理-api)
4. [监控指标 API](#监控指标-api)
5. [告警事件 API](#告警事件-api)
6. [诊断 API](#诊断-api)
7. [执行计划 API](#执行计划-api)
8. [知识库 API](#知识库-api)
9. [Skill API](#skill-api)
10. [审计 API](#审计-api)
11. [WebSocket API](#websocket-api)
12. [错误码说明](#错误码说明)
13. [使用示例](#使用示例)

---

## 🔐 认证说明

当前版本使用简单的 API Key 认证（生产环境建议升级为 OAuth2/JWT）。

```bash
# 在请求头中添加 API Key
curl -H "X-API-Key: your-api-key" \
  http://localhost:5000/api/instances
```

---

## 📦 通用响应格式

### 成功响应

```json
{
  "success": true,
  "data": { ... },
  "message": "操作成功",
  "timestamp": "2024-01-01T10:00:00Z"
}
```

### 错误响应

```json
{
  "success": false,
  "error": {
    "code": "INVALID_REQUEST",
    "message": "请求参数无效",
    "details": {
      "field": "instance_id",
      "reason": "必须为正整数"
    }
  },
  "timestamp": "2024-01-01T10:00:00Z"
}
```

### 分页响应

```json
{
  "success": true,
  "data": [ ... ],
  "pagination": {
    "page": 1,
    "page_size": 20,
    "total": 100,
    "total_pages": 5
  }
}
```

---

## 🗄️ 实例管理 API

### GET /api/instances

获取所有 MySQL 实例列表

**请求参数:**

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `status` | string | 否 | 过滤状态：active, inactive, error |
| `tags` | string | 否 | 标签过滤，逗号分隔 |
| `page` | int | 否 | 页码，默认 1 |
| `page_size` | int | 否 | 每页数量，默认 20 |

**响应示例:**

```json
{
  "success": true,
  "data": [
    {
      "id": 1,
      "name": "prod-mysql-01",
      "host": "192.168.1.100",
      "port": 3306,
      "status": "active",
      "health_score": 92,
      "tags": ["production", "core"],
      "created_at": "2024-01-01T10:00:00Z",
      "last_seen": "2024-01-01T12:00:00Z"
    }
  ]
}
```

---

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
  "tags": ["production", "core"],
  "description": "核心生产数据库"
}
```

**字段说明:**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `name` | string | 是 | 实例名称 |
| `host` | string | 是 | MySQL 主机地址 |
| `port` | int | 是 | MySQL 端口，默认 3306 |
| `username` | string | 是 | 监控用户名 |
| `password` | string | 是 | 监控用户密码 |
| `tags` | array | 否 | 实例标签 |
| `description` | string | 否 | 实例描述 |

**响应示例:**

```json
{
  "success": true,
  "data": {
    "id": 1,
    "name": "prod-mysql-01",
    "status": "active",
    "created_at": "2024-01-01T10:00:00Z"
  }
}
```

---

### GET /api/instances/{id}

获取单个实例详情

**路径参数:**

| 参数 | 类型 | 说明 |
|------|------|------|
| `id` | int | 实例 ID |

**响应示例:**

```json
{
  "success": true,
  "data": {
    "id": 1,
    "name": "prod-mysql-01",
    "host": "192.168.1.100",
    "port": 3306,
    "username": "monitor",
    "status": "active",
    "health_score": 92,
    "metrics_summary": {
      "cpu_usage_pct": 45,
      "memory_usage_pct": 60,
      "qps": 1200,
      "tps": 300,
      "connections_active": 50,
      "connections_max": 200
    },
    "tags": ["production", "core"],
    "created_at": "2024-01-01T10:00:00Z",
    "updated_at": "2024-01-01T12:00:00Z"
  }
}
```

---

### DELETE /api/instances/{id}

删除实例

**响应示例:**

```json
{
  "success": true,
  "message": "实例已删除"
}
```

---

### GET /api/instances/{id}/health

获取实例健康评分

**响应示例:**

```json
{
  "success": true,
  "data": {
    "instance_id": 1,
    "health_score": 92,
    "score_breakdown": {
      "cpu": 95,
      "memory": 88,
      "connections": 90,
      "slow_queries": 85,
      "replication": 100
    },
    "level": "healthy",
    "timestamp": "2024-01-01T12:00:00Z"
  }
}
```

**健康等级:**

| 分数范围 | 等级 |
|----------|------|
| 90-100 | healthy |
| 70-89 | warning |
| 0-69 | critical |

---

## 📊 监控指标 API

### GET /api/metrics

查询历史监控指标

**请求参数:**

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `instance_id` | int | 是 | 实例 ID |
| `metric_type` | string | 否 | 指标类型：cpu, memory, connections, slow_queries |
| `from` | datetime | 否 | 开始时间，ISO 8601 格式 |
| `to` | datetime | 否 | 结束时间，ISO 8601 格式 |
| `limit` | int | 否 | 返回数量限制，默认 1000 |

**请求示例:**

```bash
curl "http://localhost:5000/api/metrics?instance_id=1&metric_type=cpu&from=2024-01-01T00:00:00Z&to=2024-01-01T23:59:59Z"
```

**响应示例:**

```json
{
  "success": true,
  "data": [
    {
      "timestamp": "2024-01-01T10:00:00Z",
      "metric_type": "cpu",
      "value": 45.2,
      "unit": "percent"
    },
    {
      "timestamp": "2024-01-01T10:01:00Z",
      "metric_type": "cpu",
      "value": 47.8,
      "unit": "percent"
    }
  ]
}
```

---

### POST /api/collect

采集 Agent 上报指标（内部接口）

**请求体:**

```json
{
  "instance_id": 1,
  "timestamp": "2024-01-01T10:00:00Z",
  "metrics": {
    "host": {
      "cpu_usage_pct": 45.2,
      "memory_usage_pct": 60.1,
      "disk_io_read_bytes": 1024000,
      "disk_io_write_bytes": 512000
    },
    "mysql": {
      "qps": 1200,
      "tps": 300,
      "connections_active": 50,
      "connections_max": 200,
      "slow_query_count": 5,
      "lock_wait_count": 2,
      "replication_lag_seconds": 0
    }
  },
  "slow_queries": [
    {
      "query_digest": "SELECT * FROM users WHERE id = ?",
      "query_time": 5.123,
      "rows_examined": 100000,
      "rows_sent": 1
    }
  ]
}
```

**响应示例:**

```json
{
  "success": true,
  "message": "指标已接收"
}
```

---

## 🚨 告警事件 API

### GET /api/incidents

获取告警事件列表

**请求参数:**

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `status` | string | 否 | 状态：active, diagnosing, pending_approval, resolved, ignored |
| `severity` | string | 否 | 严重程度：low, medium, high, critical |
| `instance_id` | int | 否 | 实例 ID 过滤 |
| `from` | datetime | 否 | 开始时间 |
| `to` | datetime | 否 | 结束时间 |

**响应示例:**

```json
{
  "success": true,
  "data": [
    {
      "id": 1,
      "instance_id": 1,
      "instance_name": "prod-mysql-01",
      "title": "慢查询数量异常",
      "severity": "medium",
      "status": "diagnosing",
      "description": "检测到 5 个慢查询，超过阈值 (10)",
      "triggered_at": "2024-01-01T10:05:00Z",
      "resolved_at": null
    }
  ]
}
```

---

### GET /api/incidents/{id}

获取单个告警详情

**响应示例:**

```json
{
  "success": true,
  "data": {
    "id": 1,
    "instance_id": 1,
    "title": "慢查询数量异常",
    "severity": "medium",
    "status": "resolved",
    "description": "检测到 5 个慢查询，超过阈值 (10)",
    "triggered_at": "2024-01-01T10:05:00Z",
    "resolved_at": "2024-01-01T11:30:00Z",
    "diagnosis_report": {
      "root_cause": "缺少索引导致全表扫描",
      "affected_queries": ["SELECT * FROM users WHERE email = ?"],
      "recommendations": ["在 email 字段创建索引"]
    },
    "execution_plan": {
      "id": 1,
      "steps": [
        {
          "skill": "optimize_query",
          "status": "completed"
        },
        {
          "skill": "create_index",
          "status": "completed"
        }
      ]
    }
  }
}
```

---

### POST /api/incidents/{id}/ignore

忽略告警

**请求体:**

```json
{
  "reason": "预期内的维护操作"
}
```

**响应示例:**

```json
{
  "success": true,
  "message": "告警已忽略"
}
```

---

## 🔍 诊断 API

### POST /api/diagnose

手动触发诊断

**请求体:**

```json
{
  "instance_id": 1,
  "incident_id": 1,
  "diagnosis_type": "full"
}
```

**字段说明:**

| 字段 | 类型 | 说明 |
|------|------|------|
| `instance_id` | int | 实例 ID |
| `incident_id` | int | 可选，关联的告警 ID |
| `diagnosis_type` | string | 诊断类型：quick, full, deep |

**响应示例:**

```json
{
  "success": true,
  "data": {
    "diagnosis_id": "diag_123",
    "status": "processing",
    "estimated_time_seconds": 30
  }
}
```

---

### GET /api/diagnose/{id}

获取诊断报告

**响应示例:**

```json
{
  "success": true,
  "data": {
    "id": "diag_123",
    "instance_id": 1,
    "status": "completed",
    "root_cause": "缺少索引导致全表扫描，CPU 使用率飙升",
    "evidence": [
      {
        "type": "metric",
        "description": "CPU 使用率达到 95%",
        "value": 95,
        "threshold": 80
      },
      {
        "type": "slow_query",
        "description": "检测到 5 个慢查询",
        "query": "SELECT * FROM users WHERE email = ?"
      }
    ],
    "diagnosis_report": "## 根因分析\n\n1. **主要问题**: 缺少索引导致全表扫描\n2. **影响**: CPU 使用率飙升，响应时间增加\n3. **建议**: 在 email 字段创建索引",
    "execution_plan": {
      "steps": [
        {
          "skill": "optimize_query",
          "description": "优化 SQL 查询",
          "params": {"query": "SELECT * FROM users WHERE email = ?"},
          "risk_level": "low"
        },
        {
          "skill": "create_index",
          "description": "创建索引 idx_email",
          "params": {
            "table": "users",
            "index_name": "idx_email",
            "columns": ["email"]
          },
          "risk_level": "high"
        }
      ],
      "risk_assessment": "high",
      "estimated_impact": "需要 5-10 分钟，期间表可正常读写"
    },
    "created_at": "2024-01-01T10:10:00Z",
    "completed_at": "2024-01-01T10:12:00Z"
  }
}
```

---

## ⚡ 执行计划 API

### GET /api/plans/{id}

获取执行计划详情

**响应示例:**

```json
{
  "success": true,
  "data": {
    "id": 1,
    "incident_id": 1,
    "diagnosis_id": "diag_123",
    "status": "pending_approval",
    "risk_level": "high",
    "steps": [
      {
        "id": 1,
        "skill": "optimize_query",
        "description": "优化 SQL 查询",
        "params": {"query": "..."},
        "status": "pending",
        "risk_level": "low",
        "requires_approval": false
      },
      {
        "id": 2,
        "skill": "create_index",
        "description": "创建索引 idx_email",
        "params": {"table": "users", "columns": ["email"]},
        "status": "pending",
        "risk_level": "high",
        "requires_approval": true
      }
    ],
    "created_at": "2024-01-01T10:12:00Z"
  }
}
```

---

### POST /api/plans/{id}/approve

批准执行计划

**请求体:**

```json
{
  "approver": "dba_user",
  "comments": "确认为生产环境，可以执行"
}
```

**响应示例:**

```json
{
  "success": true,
  "message": "执行计划已批准",
  "data": {
    "plan_id": 1,
    "status": "approved",
    "execution_started": true
  }
}
```

---

### POST /api/plans/{id}/reject

拒绝执行计划

**请求体:**

```json
{
  "reason": "需要在维护窗口执行",
  "suggested_time": "2024-01-02T02:00:00Z"
}
```

**响应示例:**

```json
{
  "success": true,
  "message": "执行计划已拒绝"
}
```

---

### GET /api/plans/{id}/status

获取执行状态

**响应示例:**

```json
{
  "success": true,
  "data": {
    "plan_id": 1,
    "status": "executing",
    "current_step": 2,
    "total_steps": 2,
    "progress_pct": 50,
    "steps": [
      {
        "id": 1,
        "skill": "optimize_query",
        "status": "completed",
        "result": "SQL 优化完成",
        "executed_at": "2024-01-01T10:15:00Z"
      },
      {
        "id": 2,
        "skill": "create_index",
        "status": "executing",
        "progress": "创建索引中，完成 30%",
        "started_at": "2024-01-01T10:16:00Z"
      }
    ],
    "estimated_completion": "2024-01-01T10:25:00Z"
  }
}
```

---

### POST /api/plans/{id}/steps/{step_id}/approve

单步审批（用于人机协同）

**请求体:**

```json
{
  "approver": "dba_user",
  "comments": "确认执行此步骤"
}
```

**响应示例:**

```json
{
  "success": true,
  "message": "步骤已批准"
}
```

---

## 📚 知识库 API

### GET /api/knowledge

搜索知识库

**请求参数:**

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `q` | string | 否 | 搜索关键词 |
| `category` | string | 否 | 分类：slow_query, lock, cpu, memory, replication |
| `limit` | int | 否 | 返回数量，默认 10 |

**请求示例:**

```bash
curl "http://localhost:5000/api/knowledge?q=slow+query&category=performance"
```

**响应示例:**

```json
{
  "success": true,
  "data": [
    {
      "id": 1,
      "title": "慢查询优化 - 缺少索引",
      "category": "slow_query",
      "symptoms": ["CPU 使用率高", "查询响应慢"],
      "root_cause": "WHERE 条件字段缺少索引",
      "solution": "在查询字段上创建合适的索引",
      "example_query": "CREATE INDEX idx_email ON users(email)",
      "related_skills": ["slow_query_analyzer", "create_index"],
      "confidence": 0.95,
      "created_at": "2024-01-01T08:00:00Z"
    }
  ]
}
```

---

### POST /api/knowledge/{id}/feedback

提交知识反馈

**请求体:**

```json
{
  "useful": true,
  "rating": 5,
  "comment": "解决方案有效，问题已解决"
}
```

**响应示例:**

```json
{
  "success": true,
  "message": "感谢反馈"
}
```

---

## 🛠️ Skill API

### GET /api/skills

获取所有 Skills 列表

**响应示例:**

```json
{
  "success": true,
  "data": [
    {
      "name": "slow_query_analyzer",
      "version": "1.0.0",
      "category": "perception",
      "description": "分析慢查询并返回 top N 摘要",
      "risk_level": "low",
      "requires_approval": false,
      "supports_rollback": false,
      "success_rate": 0.98,
      "total_executions": 156
    },
    {
      "name": "create_index",
      "version": "1.0.0",
      "category": "execution",
      "description": "在指定表上创建索引",
      "risk_level": "high",
      "requires_approval": true,
      "supports_rollback": true,
      "success_rate": 0.95,
      "total_executions": 42
    }
  ]
}
```

---

### GET /api/skills/{name}

获取 Skill 详情

**响应示例:**

```json
{
  "success": true,
  "data": {
    "name": "slow_query_analyzer",
    "version": "1.0.0",
    "category": "perception",
    "description": "分析慢查询并返回 top N 摘要",
    "input_schema": {
      "type": "object",
      "properties": {
        "instance_id": {"type": "integer"},
        "limit": {"type": "integer", "default": 10}
      },
      "required": ["instance_id"]
    },
    "output_schema": {
      "type": "object",
      "properties": {
        "slow_queries": {
          "type": "array",
          "items": {
            "query_digest": "string",
            "avg_query_time": "number",
            "rows_examined": "integer"
          }
        }
      }
    },
    "risk_level": "low",
    "requires_approval": false,
    "supports_rollback": false,
    "success_rate": 0.98,
    "total_executions": 156
  }
}
```

---

## 📋 审计 API

### GET /api/audit

查询审计日志

**请求参数:**

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `instance_id` | int | 否 | 实例 ID 过滤 |
| `from` | datetime | 否 | 开始时间 |
| `to` | datetime | 否 | 结束时间 |
| `action_type` | string | 否 | 操作类型：execute, approve, reject, rollback |
| `user` | string | 否 | 操作用户 |

**响应示例:**

```json
{
  "success": true,
  "data": [
    {
      "id": 1,
      "timestamp": "2024-01-01T10:15:00Z",
      "action_type": "execute",
      "skill": "create_index",
      "instance_id": 1,
      "user": "system",
      "details": {
        "query": "CREATE INDEX idx_email ON users(email)"
      },
      "status": "success",
      "duration_ms": 5230
    }
  ]
}
```

---

### GET /api/audit/{id}

获取单条审计日志详情

**响应示例:**

```json
{
  "success": true,
  "data": {
    "id": 1,
    "timestamp": "2024-01-01T10:15:00Z",
    "action_type": "execute",
    "skill": "create_index",
    "instance_id": 1,
    "user": "system",
    "plan_id": 1,
    "step_id": 2,
    "details": {
      "query": "CREATE INDEX idx_email ON users(email)",
      "algorithm": "INPLACE",
      "lock_type": "none"
    },
    "status": "success",
    "duration_ms": 5230,
    "rollback_available": true,
    "rollback_payload": {
      "query": "DROP INDEX idx_email ON users"
    }
  }
}
```

---

## 🔌 WebSocket API

### ws:// /ws/metrics

订阅实时指标流

**连接示例:**

```javascript
const ws = new WebSocket('ws://localhost:5000/ws/metrics');

ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  console.log('实时指标:', data);
  // {
  //   "type": "metrics_update",
  //   "instance_id": 1,
  //   "metrics": { "cpu": 45, "memory": 60, ... }
  // }
};
```

---

### ws:// /ws/incidents

订阅告警推送

**消息类型:**

```json
// 新告警
{
  "type": "incident_created",
  "incident_id": 1,
  "instance_id": 1,
  "title": "慢查询数量异常",
  "severity": "medium"
}

// 告警状态更新
{
  "type": "incident_updated",
  "incident_id": 1,
  "status": "resolved"
}
```

---

### ws:// /ws/agent-stream

订阅 Agent 执行进度流

**消息类型:**

```json
// 诊断开始
{
  "type": "diagnosis_started",
  "diagnosis_id": "diag_123",
  "incident_id": 1
}

// 诊断步骤
{
  "type": "diagnosis_step",
  "diagnosis_id": "diag_123",
  "step": "calling_skill",
  "skill": "slow_query_analyzer",
  "message": "正在分析慢查询..."
}

// 审批请求
{
  "type": "approval_required",
  "plan_id": 1,
  "risk_level": "high",
  "steps": [...],
  "deadline": "2024-01-01T10:25:00Z"
}

// 执行进度
{
  "type": "execution_progress",
  "plan_id": 1,
  "current_step": 2,
  "progress_pct": 50,
  "message": "正在创建索引..."
}

// 执行完成
{
  "type": "execution_completed",
  "plan_id": 1,
  "status": "success"
}
```

---

## ❌ 错误码说明

| 错误码 | HTTP 状态码 | 说明 |
|--------|------------|------|
| `SUCCESS` | 200 | 操作成功 |
| `INVALID_REQUEST` | 400 | 请求参数无效 |
| `UNAUTHORIZED` | 401 | 认证失败 |
| `FORBIDDEN` | 403 | 权限不足 |
| `NOT_FOUND` | 404 | 资源不存在 |
| `CONFLICT` | 409 | 资源冲突 |
| `TIMEOUT` | 408 | 请求超时 |
| `INTERNAL_ERROR` | 500 | 服务器内部错误 |
| `SERVICE_UNAVAILABLE` | 503 | 服务不可用 |

---

## 💡 使用示例

### Python 示例

```python
import requests

BASE_URL = "http://localhost:5000/api"

# 1. 注册实例
response = requests.post(f"{BASE_URL}/instances", json={
    "name": "test-mysql",
    "host": "127.0.0.1",
    "port": 3306,
    "username": "monitor",
    "password": "password123"
})
instance_id = response.json()["data"]["id"]

# 2. 查询实例健康度
response = requests.get(f"{BASE_URL}/instances/{instance_id}/health")
print(f"健康评分：{response.json()['data']['health_score']}")

# 3. 获取告警列表
response = requests.get(f"{BASE_URL}/incidents?status=active")
incidents = response.json()["data"]
print(f"活跃告警数：{len(incidents)}")

# 4. 手动触发诊断
response = requests.post(f"{BASE_URL}/diagnose", json={
    "instance_id": instance_id
})
diagnosis_id = response.json()["data"]["diagnosis_id"]

# 5. 获取诊断报告
response = requests.get(f"{BASE_URL}/diagnose/{diagnosis_id}")
report = response.json()["data"]
print(f"根因：{report['root_cause']}")
```

### cURL 示例

```bash
# 查询所有实例
curl http://localhost:5000/api/instances

# 上报指标
curl -X POST http://localhost:5000/api/collect \
  -H "Content-Type: application/json" \
  -d '{"instance_id": 1, "metrics": {...}}'

# 搜索知识库
curl "http://localhost:5000/api/knowledge?q=慢查询"

# 批准执行计划
curl -X POST http://localhost:5000/api/plans/1/approve \
  -H "Content-Type: application/json" \
  -d '{"approver": "dba_user", "comments": "确认可行"}'
```

### JavaScript/WebSocket 示例

```javascript
// 订阅实时告警
const ws = new WebSocket('ws://localhost:5000/ws/incidents');

ws.onopen = () => {
  console.log('已连接到告警流');
};

ws.onmessage = (event) => {
  const msg = JSON.parse(event.data);
  
  if (msg.type === 'incident_created') {
    alert(`新告警：${msg.title}`);
  }
};

ws.onerror = (error) => {
  console.error('WebSocket 错误:', error);
};
```

---

**最后更新**: 2024-03-23

如需帮助，请查看 [README.md](./README.md) 或提交 Issue。