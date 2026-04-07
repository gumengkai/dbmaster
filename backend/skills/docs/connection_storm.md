---
name: connection_storm_diagnosis
version: "1.0"
category: diagnosis
tags: [connection, pool, too_many_connections]
applicable_conditions:
  - 连接数 > 80% max_connections
  - Too many connections
  - 连接
  - connection storm
  - connection count high
related_tools:
  - connection_pool_analyzer
  - kill_blocking_query
---

## 症状描述
MySQL 连接数接近或达到 max_connections 上限，新连接无法建立，业务报 "Too many connections" 错误。

## 诊断步骤
1. 调用 `connection_pool_analyzer` 分析连接池状态：活跃连接数、睡眠连接数、连接来源分布
2. 识别大量 sleep 连接的来源（应用未正确关闭连接）或大量活跃连接（应用处理缓慢）
3. kill 长时间 sleep 或阻塞的连接（`kill_blocking_query`）

## 工具调用指引
- `connection_pool_analyzer`：params={instance_id}，返回 total_connections、active_connections、sleep_connections、connection_by_user
- `kill_blocking_query`：params={instance_id, process_id}，终止指定连接，风险 medium

## 判断标准
- sleep_connections > total_connections * 0.7 → 应用连接池泄漏
- active_connections > 500 → 并发处理能力瓶颈
- 大量来自同一 IP 的连接 → 单应用连接池配置过大

## 修复思路
- 立即：kill 长时间 sleep 连接（> wait_timeout）
- 短期：临时提高 max_connections（注意内存消耗）
- 长期：优化应用连接池配置，检查连接泄漏
