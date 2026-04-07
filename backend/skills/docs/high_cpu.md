---
name: high_cpu_diagnosis
version: "1.0"
category: diagnosis
tags: [cpu, performance, slow_query, connection]
applicable_conditions:
  - CPU > 80%
  - CPU 使用率异常增长
  - cpu high
  - cpu usage exceeded
related_tools:
  - slow_query_analyzer
  - rca_cpu_high
  - connection_pool_analyzer
  - kill_blocking_query
---

## 症状描述
MySQL 所在主机 CPU 使用率持续高位（>80%），通常与慢 SQL、高并发、全表扫描、锁等待等相关。

## 诊断步骤
1. 调用 `slow_query_analyzer` 获取当前 TOP 慢 SQL，确认是否为慢查询驱动的 CPU 升高
2. 调用 `rca_cpu_high` 分析 CPU 飙升根因，输出 top CPU 消耗 SQL 和关联分析
3. 调用 `connection_pool_analyzer` 检查连接数是否过高（大量活跃连接会耗尽 CPU）
4. 如发现阻塞查询，调用 `kill_blocking_query` 终止

## 工具调用指引
- `slow_query_analyzer`：params={instance_id, limit:10}，返回 top_queries
- `rca_cpu_high`：params={instance_id}，返回 cpu_consumers（top SQL + 执行计划摘要）
- `connection_pool_analyzer`：params={instance_id}，返回 connection_stats（active/sleep 数量）
- `kill_blocking_query`：params={instance_id, process_id}，风险 medium，终止指定线程

## 判断标准
- top SQL avg_time > 5s 且 count > 50/min → 慢 SQL 驱动 CPU
- active_connections > max_connections * 0.8 → 连接数压力
- 大量相同 SQL 并发执行 → 缺少连接池或 SQL 未优化

## 修复思路
- 优先终止最耗 CPU 的慢 SQL（`kill_blocking_query`）
- 其次优化 SQL（`optimize_query`）或创建索引（`create_index`，需审批）
- 连接数过高时检查应用连接池配置
