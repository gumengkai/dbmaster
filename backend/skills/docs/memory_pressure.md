---
name: memory_pressure_diagnosis
version: "1.0"
category: diagnosis
tags: [memory, buffer_pool, innodb, oom]
applicable_conditions:
  - 内存 > 90%
  - buffer pool 命中率 < 90%
  - 内存
  - memory
  - buffer pool hit rate low
related_tools:
  - rca_memory_pressure
  - adjust_buffer_pool
---

## 症状描述
MySQL 实例内存占用持续高位，buffer pool 命中率下降，可能导致大量磁盘 IO、查询变慢，严重时触发 OOM。

## 诊断步骤
1. 调用 `rca_memory_pressure` 分析内存使用情况：buffer pool 命中率、内存分配摘要
2. 根据分析结果判断是 buffer pool 过小还是内存泄漏
3. 如 buffer pool 命中率 < 90% 且可用内存充足，调用 `adjust_buffer_pool` 扩大缓冲池

## 工具调用指引
- `rca_memory_pressure`：params={instance_id}，返回 buffer_pool_hit_rate（%）、memory_summary、top_memory_consumers
- `adjust_buffer_pool`：params={instance_id, target_size_mb}，风险 medium，支持回滚

## 判断标准
- buffer_pool_hit_rate < 90% 且 free_memory > buffer_pool_size * 0.5 → 扩大 buffer pool
- 内存使用率 > 95% → 警惕 OOM，需立即处理
- 大量 memory_summary 中出现 user/tmp 表 → 临时表过大，检查 sort/group 操作

## 修复思路
- 扩大 innodb_buffer_pool_size（需评估可用内存，支持在线调整）
- 检查并优化占用大内存的查询（`optimize_query`）
- 考虑增加物理内存或减少 buffer pool 中其他缓存
