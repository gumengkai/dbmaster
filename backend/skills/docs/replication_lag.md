---
name: replication_lag_diagnosis
version: "1.0"
category: diagnosis
tags: [replication, replica, lag, binlog]
applicable_conditions:
  - 主从延迟 > 30s
  - replication lag
  - replica behind
  - 主从
  - 同步延迟
related_tools:
  - rca_replication_lag
---

## 症状描述
MySQL 主从复制延迟超过阈值，从库数据落后主库，可能影响读写分离业务的数据一致性。

## 诊断步骤
1. 调用 `rca_replication_lag` 分析 SHOW REPLICA STATUS，输出延迟原因分类和当前状态
2. 根据返回的 lag_reason 判断延迟类型：网络延迟、大事务、DDL 阻塞、SQL 线程串行瓶颈

## 工具调用指引
- `rca_replication_lag`：params={instance_id}，返回 seconds_behind_master、lag_reason（network/large_trx/ddl/io_bottleneck）、relay_log_pos

## 判断标准
- lag_reason=large_trx → 主库有大事务，需优化为小批量提交
- lag_reason=ddl → DDL 阻塞复制，考虑维护窗口执行
- lag_reason=io_bottleneck → 从库磁盘 IO 不足，考虑硬件升级
- lag_reason=network → 主从网络带宽不足

## 修复思路
- 大事务：主库改为批量小事务提交
- DDL 阻塞：使用 pt-online-schema-change 或 MySQL 8 instant DDL
- IO 瓶颈：升级从库存储，或开启并行复制（slave_parallel_workers）
- 网络：优化主从网络链路
