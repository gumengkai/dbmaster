# DBMaster 端到端测试与故障注入验证指南

## 概述

本目录包含三个测试脚本，覆盖从故障注入到告警、诊断、执行计划审批的完整闭环验证。

| 脚本 | 用途 |
|------|------|
| `fault_inject.py` | 向目标 MySQL 实例注入真实故障（全表扫描、锁等待、死锁等） |
| `e2e_test.py` | 12 步集成测试：指标注入 → 告警检测 → 诊断触发 → 报告质量验证 |
| `e2e_validate.py` | 完整流程验证：故障注入 → 感知 → 诊断 → 执行计划审批 → 审计日志 |

---

## 前提条件

1. **DBMaster 后端已启动**（默认监听 `5001` 端口）
2. **已在 DBMaster 注册 MySQL 实例**（目标实例 `101.43.96.94:3306`）
3. **测试表已初始化**（首次运行需执行 `init` 场景，耗时约 20 分钟）
4. **Python 依赖已安装**：
   ```bash
   pip install requests pymysql
   ```

### 目标 MySQL 连接参数

| 参数 | 默认值 |
|------|--------|
| Host | `101.43.96.94` |
| Port | `3306` |
| User | `root` |
| Database | `slow_test` |

### DBMaster 自身数据库（指标写入）

| 参数 | 值 |
|------|----|
| Host | `127.0.0.1:3306` |
| DB | `dbmaster` |

---

## 一、fault_inject.py — MySQL 故障注入

### 场景列表

| 场景名 | 描述 |
|--------|------|
| `init` | 初始化测试表（`orders` 2000 万行 + `accounts` 100 行），**首次必须执行** |
| `full_scan` | 无索引全表扫描（4 条不同过滤条件的慢 SQL） |
| `lock_wait` | 行锁等待（Session A 持锁，Session B 阻塞，默认 15 秒） |
| `slow_query` | 慢查询（filesort / 临时表 / 子查询全表扫描，5 条 SQL） |
| `conn_burst` | 连接数突增（默认 80 个连接，持续 10 秒） |
| `deadlock` | 死锁注入（TX-AB 与 TX-BA 交叉锁，InnoDB 自动检测回滚） |
| `all` | 依次执行除 `init` 外的全部场景 |

### 常用命令

```bash
# 首次使用：初始化测试表（约 20 分钟）
python3 scripts/fault_inject.py init

# 注入慢查询故障
python3 scripts/fault_inject.py slow_query

# 注入行锁等待（持锁 30 秒）
python3 scripts/fault_inject.py lock_wait --lock-seconds 30

# 注入死锁
python3 scripts/fault_inject.py deadlock

# 连接数突增（100 连接，持续 15 秒）
python3 scripts/fault_inject.py conn_burst --conn-count 100 --conn-hold 15

# 全部场景（不含 init）
python3 scripts/fault_inject.py all

# 指定其他 MySQL 连接
python3 scripts/fault_inject.py slow_query --host 192.168.1.100 --password mypassword
```

### 各场景说明

#### init — 初始化测试表
- 创建 `orders` 表（无 `status`/`amount` 索引，2000 万行）
- 创建 `accounts` 表（100 行，用于锁等待 / 死锁场景）

#### full_scan — 全表扫描
- `SELECT COUNT(*) FROM orders WHERE status = 'paid'`（按无索引列过滤）
- `SELECT ... WHERE amount BETWEEN 500 AND 600 ORDER BY amount DESC`（范围扫描）
- `SELECT ... WHERE remark LIKE '%abc%'`（通配前缀，无法走索引）
- `SELECT ... GROUP BY user_id`（多列无索引组合过滤）

#### lock_wait — 行锁等待
- Session A：`BEGIN` → `UPDATE accounts WHERE id=1` → 持锁 N 秒 → `ROLLBACK`
- Session B：等待 Session A 就绪后，尝试更新同一行（被阻塞）
- 预期：DBMaster 感知到 `lock_waits > 0`，产生锁等待告警

#### slow_query — 慢查询
- 大结果集内存排序（filesort）
- GROUP BY + ORDER BY 不同列（tmp table + filesort）
- 子查询全表扫描
- DISTINCT 无索引列
- 多表笛卡尔积

#### deadlock — 死锁
- TX-AB：先锁 `id=10`，等待 1 秒，再锁 `id=20`
- TX-BA：先锁 `id=20`，等待 1 秒，再锁 `id=10`
- InnoDB 自动检测死锁并回滚其中一个事务

---

## 二、e2e_test.py — 12 步集成测试

### 用法

```bash
# 自动选择第一个注册实例
python3 scripts/e2e_test.py

# 指定 API 地址和实例
python3 scripts/e2e_test.py --base-url http://localhost:5001 --instance-id <uuid>
```

### 测试步骤

| Step | 测试内容 | 通过条件 |
|------|---------|---------|
| 1 | 系统健康检查 | `GET /api/health` 返回 `status=ok`，已加载 ≥10 个 Tool |
| 2 | 目标实例状态 | 实例存在，id 有效 |
| 3 | Skill 文档库 | 已加载 ≥5 个 Skill MD 文档 |
| 4 | Tool 注册表 | 已注册 ≥10 个 Python Tool |
| 5 | CPU 超阈值告警 | 写入 `cpu_pct=95, lock_waits=20`，90s 内产生 CPU/锁等待告警 |
| 6 | 慢查询告警 | 写入 15 条慢查询记录，90s 内产生慢查询告警 |
| 7 | 死锁指标注入 | 写入 `lock_waits=15`，后台运行 deadlock 场景 |
| 8 | 手动触发诊断 | `POST /api/diagnose` 返回 202 |
| 9 | 等待诊断报告 | 150s 内产生与告警关联的诊断报告 |
| 10 | 报告质量检查 | 根因非空（>10字符）、有修复建议、置信度 0<score≤100 |
| 11 | 执行计划生成 | `GET /api/execution_plans` 有记录，risk/status 字段存在 |
| 12 | 告警统计汇总 | 接口正常，按状态统计输出 |

### 测试机制说明

- **指标注入**：通过 `pymysql` 直接写入 DBMaster 的 `metrics` / `slow_queries` 表，模拟 Go Agent 采集
- **告警等待**：轮询 `GET /api/incidents`，每 8 秒检查一次，最长等待 90 秒
- **诊断等待**：轮询 `GET /api/diagnosis_reports`，每 10 秒检查一次，最长等待 150 秒
- **LLM 响应**：若 LLM 未配置，报告仍可生成（使用默认分析），此项记为 WARN（不计失败）

### 预期输出示例

```
══════ DBMaster 端到端测试 ══════
  目标实例: mysql-prod-01 (abc123...)
  API地址:  http://localhost:5001

[Step 1] 系统健康检查
  ✓ [health_check] PASS  status=ok, tools=16
  ✓ [tools_loaded] PASS  已加载 16 个 Tool（期望≥10）

...

══════ 测试结果汇总 ══════
  PASS  health_check                        ...
  PASS  cpu_alert_generated                 ...
  PASS  diagnosis_report                    ...

结果: 18/19 通过
```

---

## 三、e2e_validate.py — 完整流程端到端验证

### 用法

```bash
# 默认场景（慢查询），自动获取第一个实例
python3 scripts/e2e_validate.py

# 指定场景
python3 scripts/e2e_validate.py --scenario slow_query
python3 scripts/e2e_validate.py --scenario lock_wait
python3 scripts/e2e_validate.py --scenario deadlock

# 运行全部场景（slow_query + lock_wait + deadlock）
python3 scripts/e2e_validate.py --scenario all

# 跳过故障注入（仅手动触发诊断，用于复测已有数据）
python3 scripts/e2e_validate.py --no-inject

# 指定实例 ID
python3 scripts/e2e_validate.py --scenario slow_query --instance-id <uuid>
```

### 10 步验证流程

```
故障注入 → 采集触发 → Incident 等待 → 诊断报告等待
         → 报告质量验证 → 执行计划验证 → 审批 → 执行等待
         → 审计日志验证 → Incident 关闭验证
```

| Step | 内容 | 超时 |
|------|------|------|
| 1 | 向目标 MySQL 注入对应场景的故障 | — |
| 2 | 触发 DBMaster 立即从 Go Agent 拉取指标（连续 2 次） | — |
| 3 | 等待 PerceptionAgent 产生 Incident | 90s |
| 4 | 等待 DiagnosisAgent 生成诊断报告 | 180s |
| 5 | 验证报告质量：rootCause、recommendations、reactChain、skillMatched | — |
| 6 | 验证执行计划结构：steps、riskLevel、requiresApproval | — |
| 7 | 自动批准执行计划（`POST /api/execution_plans/{id}/approve`） | — |
| 8 | 等待执行计划达到终态（completed / failed） | 120s |
| 9 | 验证审计日志：记录数、tool_name 字段 | — |
| 10 | 验证 Incident 是否自动关闭（status=resolved） | — |

### 验证维度

#### 诊断报告质量（`validate_report`）
- `rootCause` 非空
- `recommendations` 列表非空
- 健康评分 `score > 0`
- `reactChain` 非空（ReAct 模式生效）
- `llmResponse` 非空（LLM 已被调用）

#### 执行计划结构（`validate_plan`）
- 计划 `id` 存在
- `steps` 非空
- 每个步骤包含 `riskLevel` 和 `requiresApproval` 字段

#### 审计日志（`validate_audit_logs`）
- 审计日志非空
- 每条记录包含 `tool_name` 字段

### 场景说明

#### slow_query 场景
- 注入 3 轮慢 SQL（全表扫描、filesort、子查询）
- 等待慢查询注入完成后，再触发 Go Agent 采集
- 触发关键词：`慢查询`

#### lock_wait 场景
- Session A 持锁 25 秒，Session B 阻塞
- 主线程不等待锁释放，立即触发采集
- 触发关键词：`锁`

#### deadlock 场景
- 两个事务交叉锁，InnoDB 自动检测回滚
- 触发关键词：`锁`

### 预期输出示例

```
──────────────────────────────────────────────────────────────────────
场景: SLOW_QUERY
──────────────────────────────────────────────────────────────────────

▶ 1. 故障注入
  → 慢查询注入第 1/3 轮...
  → SQL 耗时 3.21s  (SELECT COUNT(*) FROM orders WHERE status = 'paid'...)
  ✓ 故障注入已启动（slow_query）

▶ 2. 触发 DBMaster 从 Go Agent 拉取真实指标+慢查询
  ✓ 采集触发成功: metrics=True slow_queries=12条 detection=True

▶ 3. 等待 PerceptionAgent 产生 Incident
  ✓ 发现 Incident: [WARNING] 慢查询数量超阈值  (id=a1b2c3d4...)

▶ 4. 等待 DiagnosisAgent 生成报告
  ✓ 诊断报告已生成: id=e5f6g7h8...

▶ 5. 验证诊断报告质量与详情
  ✓ 报告质量验证通过
  ✓ ReAct 调用链: 4 轮
  → Round 1: [slow_query_analyzer] success → {"slow_queries": [...
  → Round 2: [index_usage_checker] success → {"missing_indexes": [...
  → Round 3: [knowledge_retrieval] success → {"documents": [...
  → Round 4: 最终答案
  ✓ Skill 匹配: 慢查询诊断
  ✓ RAG 检索: 2 条历史知识

▶ 6. 验证执行计划
  ✓ 执行计划: risk=high  steps=2
  → 步骤 #0: create_index  risk=high  approval=True
  → 步骤 #1: optimize_query  risk=low  approval=True

▶ 7. 批准执行计划
  ✓ 批准响应: 已批准

▶ 8. 等待执行完成
  → 计划状态: executing
  → 计划状态: completed
  ✓ 执行计划完成 ✓

▶ 9. 验证审计日志
  ✓ 审计日志: 3 条记录

▶ 10. 验证 Incident 是否自动关闭
  ✓ Incident 已自动关闭 (status=resolved)

──────────────────────────────────────────────────────────────────────
══ 端到端验证汇总报告 ══
──────────────────────────────────────────────────────────────────────

[SLOW_QUERY]  ✓6 项通过  ✗0 项失败  ⚠0 项警告

总体结论: PASS
  通过 6 项 / 失败 0 项 / 警告 0 项
```

---

## 常见问题与处理

### 未自动产生 Incident

**原因**：PerceptionAgent 检测周期 60s，或指标未超阈值。

**处理**：
1. 脚本会自动降级为手动触发诊断（`POST /api/diagnosis_reports`）
2. 或使用 `--no-inject` 跳过注入，手动通过界面触发

### LLM 响应为空

**原因**：LLM provider 未配置，或 API key 无效（429 rate limit）。

**影响**：诊断报告降级为 Fallback 模式（使用默认分析），`reactChain` 为空。

**处理**：记录为 Warning（不计入失败），检查 `config.yml` 中 LLM 配置是否正确。

### 执行计划状态为 failed

**原因**：Tool 执行时参数不完整，或目标实例不可连接。

**影响**：属正常验证范围，不影响诊断流程的完整性。

### 初始化测试表超时

**原因**：`init` 场景写入 2000 万行数据，耗时 15-30 分钟。

**处理**：只需执行一次，后续测试复用。如已有数据，跳过 `init` 直接运行其他场景。

---

## 快速开始

```bash
# 1. 首次初始化测试表（仅需一次）
python3 scripts/fault_inject.py init

# 2. 运行完整端到端验证（推荐）
python3 scripts/e2e_validate.py --scenario slow_query

# 3. 运行全部场景
python3 scripts/e2e_validate.py --scenario all

# 4. 运行集成测试（12 步）
python3 scripts/e2e_test.py
```
